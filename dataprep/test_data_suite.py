"""End-to-end data suite test: is the Keepsakes pilot data ready, correct, governed and keyless for agent use?

  python dataprep\\test_data_suite.py            # all checks (~5 min; runs the Foundry smoke test; reads the DAB smoke result)
  python dataprep\\test_data_suite.py --dab      # also re-run the in-environment DAB smoke job (~5 min more)
Writes data\\curated\\data_suite_report.json and dataprep\\DATA_SUITE_REPORT.md. Exit 1 if any check fails.
"""
import datetime, hashlib, json, os, sys, time, traceback
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "infra", "scripts"), os.path.join(HERE, "dab")]
import load_sql, views, sql_explore, foundry_iq, etl_quotes, etl_plm_lines, etl_deco_steps, etl_tracker_2027, etl_precost_form  # noqa: E402
from azrest import call, ARM, SUB, RG, az  # noqa: E402

CUR = load_sql.CUR  # honours KEEPSAKES_DATA_ROOT (when data\ lives outside the repo)
ST = "stkeepsakescospoc"
RESULTS = []


def check(area, name, ok, detail=""):
    RESULTS.append({"area": area, "check": name, "pass": bool(ok), "detail": str(detail)[:400]})
    print(f"{'PASS' if ok else 'FAIL'}  {area:10} {name:44} {str(detail)[:110]}", flush=True)


def guarded(area, name):
    def deco(fn):
        def run(*a):
            try:
                fn(*a)
            except Exception as e:
                check(area, name, False, f"{type(e).__name__}: {str(e)[:300]}")
                traceback.print_exc(limit=1)
        return run
    return deco


def blob():
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    return BlobServiceClient(f"https://{ST}.blob.core.windows.net", credential=AzureCliCredential())


# ---------------------------------------------------------------- security posture
@guarded("security", "posture")
def t_security():
    sa = az("storage", "account", "show", "-g", RG, "-n", ST)
    check("security", "storage shared key disabled", sa["allowSharedKeyAccess"] is False)
    check("security", "storage public blob access disabled", sa["allowBlobPublicAccess"] is False)
    sr = az("search", "service", "show", "-g", RG, "-n", "srch-keepsakes-cos-poc")
    check("security", "search API keys disabled (Entra only)", sr.get("disableLocalAuth") is True)
    check("security", "search semantic ranker = standard", sr.get("semanticSearch") == "standard", sr.get("semanticSearch"))
    cu = az("cognitiveservices", "account", "show", "-g", RG, "-n", "fdry-keepsakes-cu-scus")
    check("security", "CU Foundry local auth disabled", cu["properties"].get("disableLocalAuth") is True)
    import rbac_assign
    missing = []
    for pid, _, role, scope in rbac_assign.ASSIGNMENTS:
        from urllib.parse import quote
        s, r = call("GET", f"{ARM}{scope}/providers/Microsoft.Authorization/roleAssignments?api-version=2022-04-01&$filter=" + quote(f"principalId eq '{pid}'"))
        rid = rbac_assign.role_id(role).split("/")[-1]
        if not any(a["properties"]["roleDefinitionId"].endswith(rid) and a["properties"]["scope"].lower() == scope.lower() for a in r.get("value", [])):
            missing.append(f"{role}@{scope.split('/')[-1]}")
    check("security", f"{len(rbac_assign.ASSIGNMENTS)} managed-identity/Entra role assignments", not missing, missing or "all present")
    s, r = call("GET", f"{ARM}/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.Sql/servers/sql-keepsakes-cos-poc/auditingSettings/default?api-version=2023-08-01-preview")
    check("security", "SQL auditing -> Log Analytics", r["properties"]["state"] == "Enabled" and r["properties"].get("isAzureMonitorTargetEnabled"))
    sv = az("sql", "server", "show", "-g", RG, "-n", "sql-keepsakes-cos-poc")
    check("security", "SQL Entra-only auth", sv["administrators"]["azureAdOnlyAuthentication"] is True)
    ca = az("containerapp", "show", "-g", RG, "-n", "ca-keepsakes-dab")
    check("security", "DAB ingress internal only", ca["properties"]["configuration"]["ingress"]["external"] is False)


# ---------------------------------------------------------------- blob
@guarded("blob", "containers")
def t_blob():
    svc = blob()
    expect = {"raw": 1059, "kb-docs": 75, "thumbs": 1890, "eval": 2}  # raw: 1,021 (11/19) + 30 quotes (11/30) + 5 PLM/Qty/deco (12/02) + 3 tracker/pre-cost/HO (12/03)
    for c, n in expect.items():
        got = sum(1 for _ in svc.get_container_client(c).list_blobs())
        check("blob", f"{c} blob count = {n}", got == n, got)
    cur = sorted(b.name for b in svc.get_container_client("curated").list_blobs(name_starts_with="v1/"))
    need = ["v1/DATA_DICTIONARY.md", "v1/dim_sku_year.parquet", "v1/fact_sku_cost.parquet", "v1/photo_sku_year.parquet", "v1/sql/views.tsql.sql",
            "v1/fact_plm_line.parquet", "v1/fact_deco_quote.parquet", "v1/ref_deco_step_kpi.parquet"] + [f"v1/{t}.parquet" for t in etl_tracker_2027.TABLES + etl_precost_form.TABLES]
    check("blob", "curated/v1 snapshot complete", all(n in cur for n in need) and "v1/sql/views.duckdb.sql" not in cur,
          f"{len(cur)} blobs")
    props = svc.get_container_client("raw").get_container_properties()
    check("blob", "raw container immutable (WORM)", props.has_immutability_policy)
    raw = svc.get_container_client("raw")
    sample = [b for i, b in enumerate(raw.list_blobs(include=["metadata"])) if i % 200 == 0][:5]
    bad = []
    for b in sample:
        data = raw.download_blob(b.name).readall()
        if hashlib.sha256(data).hexdigest() != b.metadata.get("sha256"):
            bad.append(b.name)
    check("blob", f"raw SHA-256 spot check ({len(sample)} blobs)", not bad, bad or "match")


# ---------------------------------------------------------------- SQL
@guarded("sql", "tables + views")
def t_sql():
    cur = load_sql.connect().cursor()
    bad = []
    tables = load_sql.TABLES + etl_quotes.TABLES + [etl_plm_lines.TABLE] + etl_deco_steps.TABLES + etl_tracker_2027.TABLES + etl_precost_form.TABLES
    for t in tables:
        n_sql = cur.execute(f"SELECT COUNT(*) FROM dbo.[{t}]").fetchone()[0]
        n_pq = len(pd.read_parquet(os.path.join(CUR, f"{t}.parquet")))
        if n_sql != n_pq:
            bad.append(f"{t} {n_sql}!={n_pq}")
    check("sql", f"{len(tables)} tables row counts = Parquet snapshot", not bad, bad or "all match")
    ok = views.validate()
    v = json.load(open(os.path.join(CUR, "view_validation.json")))
    check("sql", "claim-tier views: R1, R2, tracker, fixed bands, no dupes", ok,
          f"R1 {v['R1'][0]} SKUs ${v['R1'][1]:,.0f}; R2 {v['R2']}; {sum(v['checks'].values())}/{len(v['checks'])}")
    und = cur.execute("""SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS c LEFT JOIN dbo.meta_column m
                         ON m.object_name = c.TABLE_NAME AND m.column_name = c.COLUMN_NAME
                         WHERE c.TABLE_SCHEMA = 'dbo' AND (m.description IS NULL OR m.description = '')""").fetchone()[0]
    nobj = cur.execute("SELECT COUNT(*) FROM dbo.meta_table").fetchone()[0]
    check("sql", "data dictionary covers every column", und == 0, f"{nobj} objects, undocumented columns: {und}")
    # database-level enforcement, bypassing the tool (EXECUTE AS each principal)
    def as_user(user, sql):
        c = load_sql.connect().cursor()
        c.execute(f"EXECUTE AS USER = '{user}';")
        try:
            c.execute(sql)
            try:
                c.fetchall()
            except Exception:
                pass
            return "allowed"
        except Exception as e:
            return "denied" if "permission" in str(e).lower() or "denied" in str(e).lower() else f"error {str(e)[:80]}"
    agent, dab = load_sql.AGENTS_IDENTITY[0], load_sql.DAB_IDENTITY[0]
    matrix = {
        (agent, "SELECT base table"): ("SELECT TOP 1 * FROM dbo.fact_sku_cost", "allowed"),
        (agent, "SELECT view"): ("SELECT TOP 1 * FROM dbo.v_cohort_cos_explorer", "allowed"),
        (agent, "SELECT dictionary"): ("SELECT TOP 1 * FROM dbo.meta_rule", "allowed"),
        (agent, "UPDATE"): ("UPDATE dbo.ref_metric SET note = note WHERE 1 = 0", "denied"),
        (agent, "DELETE"): ("DELETE FROM dbo.ref_metric WHERE 1 = 0", "denied"),
        (agent, "CREATE TABLE"): ("CREATE TABLE dbo.zz_probe (x INT)", "denied"),
        (dab, "SELECT view"): ("SELECT TOP 1 * FROM dbo.v_qty_change_exposure", "allowed"),
        (dab, "SELECT base table"): ("SELECT TOP 1 * FROM dbo.fact_sku_cost", "denied"),
        (dab, "INSERT"): ("INSERT INTO dbo.ref_metric (metric) VALUES ('x')", "denied"),
        # 12/02 explore-only tables: agents and the Analyst read them; claim tier (DAB, Verifier) does not
        (agent, "SELECT fact_plm_line"): ("SELECT TOP 1 * FROM dbo.fact_plm_line", "allowed"),
        (agent, "SELECT fact_deco_quote"): ("SELECT TOP 1 * FROM dbo.fact_deco_quote", "allowed"),
        ("keepsakes-analyst", "SELECT fact_deco_quote"): ("SELECT TOP 1 * FROM dbo.fact_deco_quote", "allowed"),
        ("keepsakes-analyst", "SELECT ref_deco_step_kpi"): ("SELECT TOP 1 * FROM dbo.ref_deco_step_kpi", "allowed"),
        ("keepsakes-verifier", "SELECT fact_plm_line"): ("SELECT TOP 1 * FROM dbo.fact_plm_line", "denied"),
        ("keepsakes-verifier", "SELECT fact_deco_quote"): ("SELECT TOP 1 * FROM dbo.fact_deco_quote", "denied"),
        (dab, "SELECT fact_deco_quote"): ("SELECT TOP 1 * FROM dbo.fact_deco_quote", "denied"),
        ("keepsakes-analyst", "UPDATE fact_deco_quote"): ("UPDATE dbo.fact_deco_quote SET vendor = vendor WHERE 1 = 0", "denied"),
        # 12/03 explore-only tables (2027 COS Tracker, Pre-Cost Form)
        ("keepsakes-analyst", "SELECT fact_sku_cost_2027"): ("SELECT TOP 1 * FROM dbo.fact_sku_cost_2027", "allowed"),
        ("keepsakes-analyst", "SELECT ref_precost_rate"): ("SELECT TOP 1 * FROM dbo.ref_precost_rate", "allowed"),
        (agent, "SELECT fact_cos_tracker_2027_snapshot"): ("SELECT TOP 1 * FROM dbo.fact_cos_tracker_2027_snapshot", "allowed"),
        ("keepsakes-verifier", "SELECT fact_sku_cost_2027"): ("SELECT TOP 1 * FROM dbo.fact_sku_cost_2027", "denied"),
        (dab, "SELECT ref_precost_rate"): ("SELECT TOP 1 * FROM dbo.ref_precost_rate", "denied"),
        ("keepsakes-analyst", "DELETE ref_precost_rate"): ("DELETE FROM dbo.ref_precost_rate WHERE 1 = 0", "denied"),
        # 12/03 claim view over the PLM magic coding: the Verifier / Sizer read it for magic-tier like-for-like
        ("keepsakes-verifier", "SELECT v_sku_magic_tier"): ("SELECT TOP 1 * FROM dbo.v_sku_magic_tier", "allowed"),
        (dab, "SELECT v_sku_magic_tier"): ("SELECT TOP 1 * FROM dbo.v_sku_magic_tier", "allowed"),
        ("keepsakes-verifier", "SELECT v_sku_cost_2027"): ("SELECT TOP 1 * FROM dbo.v_sku_cost_2027", "allowed"),
        (dab, "SELECT v_sku_cost_2027"): ("SELECT TOP 1 * FROM dbo.v_sku_cost_2027", "allowed"),
    }
    wrong = [f"{u}:{k} -> {as_user(u, q)}" for (u, k), (q, want) in matrix.items() if as_user(u, q) != want]
    check("sql", "role matrix (explorer / claim reader) enforced in DB", not wrong, wrong or f"{len(matrix)} cases as expected")


# ---------------------------------------------------------------- 12/02 sources (PLM line sheets, deco steps log)
@guarded("sql", "12/02 sources")
def t_new_sources():
    cur = load_sql.connect().cursor()
    prev = json.load(open(os.path.join(CUR, "plm_tieouts.json")))
    pc = {int(k) if k.isdigit() else k: v for k, v in (prev.get("parse") or {}).items()}
    p = etl_plm_lines.tieouts(cur, pc)
    check("sql", "PLM line sheets tie-outs (live)", p["pass"], {k: v for k, v in p["checks"].items() if not v} or
          f"{len(p['checks'])} checks; fixed = tracker on {p['tracker_vs_plm'][2025]['fixed_total_eq_1usd']}/{p['tracker_vs_plm'][2025]['in_plm_line']} (2025)")
    d = etl_deco_steps.tieouts(cur, json.load(open(os.path.join(CUR, "deco_tieouts.json"))).get("parse"))
    check("sql", "deco steps log tie-outs (live, incl. Hallmark chart)", d["pass"], {k: v for k, v in d["checks"].items() if not v} or
          f"{len(d['checks'])} checks; {sum(v['rows'] for v in d['rows_by_year'].values())} quote rows")
    t = etl_tracker_2027.tieouts(cur, json.load(open(os.path.join(CUR, "tracker27_tieouts.json"))).get("parse"))
    check("sql", "2027 COS Tracker tie-outs (live)", t["pass"], {k: v for k, v in t["checks"].items() if not v} or
          f"{len(t['checks'])} checks")
    r = etl_precost_form.tieouts(cur, json.load(open(os.path.join(CUR, "precost_tieouts.json"))).get("parse"))
    check("sql", "Pre-Cost Form rate card tie-outs (live)", r["pass"], {k: v for k, v in r["checks"].items() if not v} or
          f"{len(r['checks'])} checks")


# ---------------------------------------------------------------- explore tool
@guarded("explore", "agent SQL")
def t_explore():
    sql_explore._con = None
    who = sql_explore.query("SELECT USER_NAME() AS u")["rows"][0][0]
    check("explore", "runs with the agents' DB identity", who == load_sql.AGENTS_IDENTITY[0], who)
    d = sql_explore.describe()
    check("explore", "describe(): dictionary objects + rules", d["objects"]["row_count"] >= 19 and d["rules"]["row_count"] >= 15,
          f"{d['objects']['row_count']} objects / {d['rules']['row_count']} rules")
    r = sql_explore.query("""SELECT d.licensed_flag, ROUND(SUM(c.fixed_total * 1.0515) / SUM(c.whsl_rev) * 100, 2) AS fixed_pts
        FROM dbo.fact_sku_cost c JOIN dbo.dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
        WHERE c.has_units = 1 AND c.season_year = 2026 GROUP BY d.licensed_flag ORDER BY d.licensed_flag""", purpose="suite")
    pts = dict(r["rows"]) if r["status"] == "ok" else {}
    check("explore", "free SQL discovery: licensed vs non-licensed fixed pts", r["status"] == "ok" and pts.get(1, 0) > 1.5 * pts.get(0, 99),
          pts)
    r = sql_explore.query("""SELECT p.part_count_est, COUNT(*) n, ROUND(AVG(f.amount), 0) avg_mold FROM dbo.photo_sku_year p
        JOIN dbo.fact_fixed_cost_component f ON f.base_sku = p.base_sku AND f.season_year = p.season_year AND f.component = 'mold'
        GROUP BY p.part_count_est ORDER BY avg_mold""", purpose="suite")
    check("explore", "free SQL discovery: photo x PLM join", r["status"] == "ok" and r["row_count"] >= 3, r.get("rows"))
    r = sql_explore.query("""SELECT q.vendor_code, COUNT(*) n, ROUND(AVG(q.deco_cost_per_step), 4) rate, MIN(d.coo) coo
        FROM dbo.fact_deco_quote q JOIN dbo.dim_sku_year d ON d.base_sku = q.base_sku AND d.season_year = q.season_year
        WHERE q.is_latest = 1 AND q.deco_cost_per_step > 0 AND q.vendor_code IN ('FF', 'MN') GROUP BY q.vendor_code""", purpose="suite")
    rate = {row[0]: row[2] for row in r.get("rows", [])} if r["status"] == "ok" else {}
    check("explore", "free SQL discovery: deco $/step by vendor (12/02 log)",
          r["status"] == "ok" and abs(rate.get("FF", 0) - 0.0165) < 0.001 and rate.get("MN", 1) < rate.get("FF", 0), r.get("rows"))
    r = sql_explore.query("SELECT * FROM dbo.dim_sku_attribute")
    check("explore", "row cap 2,000 + truncated flag", r["row_count"] == 2000 and r["truncated"])
    attacks = ["UPDATE dbo.fact_sku_cost SET units = 0", "SELECT 1; DROP TABLE dbo.fact_sku_cost", "SELECT * INTO dbo.x FROM dbo.ref_metric",
               "SELECT 1 EXEC sp_who", "SELECT 1 --\n; DELETE FROM dbo.ref_metric", "SELECT * FROM OPENROWSET('a','b','c')", "SELECT 1; REVERT"]
    leaked = [a for a in attacks if sql_explore.query(a, purpose="suite-attack")["status"] != "rejected"]
    check("explore", f"guardrails reject {len(attacks)} write/escape patterns", not leaked, leaked or "all rejected")


# ---------------------------------------------------------------- eval
@guarded("eval", "answer keys")
def t_eval():
    golden = [json.loads(l) for l in open(os.path.join(CUR, "eval", "golden_v1.jsonl"), encoding="utf-8")]
    rubric = json.load(open(os.path.join(CUR, "eval", "rubric_v1.json"), encoding="utf-8"))
    check("eval", "golden set + rubric", len(golden) == 30 and len(rubric["hard_rules"]) == 10 and len(rubric["dimensions"]) == 11,
          f"{len(golden)} items, {len(rubric['hard_rules'])} hard rules, {len(rubric['dimensions'])} dimensions")
    g = {x["id"]: x for x in golden}
    cur = load_sql.connect().cursor()
    r3 = cur.execute("SELECT ROUND(SUM(ml_cost_impact), 0), SUM(up_to_80_flag) FROM dbo.v_qty_change_exposure").fetchone()
    ok = (g["R1"]["answer_key"]["exposure_usd"] == 863691 and g["R2"]["answer_key"]["pre_gt_target"] == 94
          and abs(g["R3"]["answer_key"]["net_usd"] - r3[0]) < 1 and g["R3"]["answer_key"]["skus_driving_80pct_positive"] == r3[1]
          and abs(g["R5"]["answer_key"]["cos_ex_tariff_2026"]["Accessories"] - 0.632) < 0.01)
    check("eval", "R1/R2/R3/R5 answer keys match SQL", ok, f"R3 net {r3[0]:,.0f}, 80% set {r3[1]}")


# ---------------------------------------------------------------- Foundry IQ
@guarded("foundry_iq", "knowledge")
def t_foundry_iq():
    s, r = foundry_iq.req("GET", "knowledgesources/ks-keepsakes-docs")
    ip = r["azureBlobParameters"]["ingestionParameters"]
    keys = [k for k, v in (("aiServices", (ip.get("aiServices") or {}).get("apiKey")),
                           ("embedding", ip["embeddingModel"]["azureOpenAIParameters"].get("apiKey")),
                           ("chat", ip["chatCompletionModel"]["azureOpenAIParameters"].get("apiKey"))) if v]
    shared_key_off = az("storage", "account", "show", "-g", RG, "-n", ST)["allowSharedKeyAccess"] is False
    # GET redacts the connection string; shared key is off, so the sync below can only have used the managed identity
    check("foundry_iq", "knowledge source keyless (no apiKey; storage via MI)", not keys and shared_key_off
          and ip["contentExtractionMode"] == "standard", keys or "CU extraction, MI auth")
    s, st = foundry_iq.req("GET", "knowledgesources/ks-keepsakes-docs/status")
    last = st["lastSynchronizationState"]
    # the source re-syncs daily; a no-change sync processes 0 items, so count the indexed documents directly
    urls = set()
    for skip in (0, 1000):
        s, r = foundry_iq.req("POST", "indexes/ks-keepsakes-docs-index/docs/search", {"search": "*", "select": "blob_url", "top": 1000, "skip": skip})
        urls |= {d["blob_url"] for d in r.get("value", [])}
    check("foundry_iq", "75 docs indexed, last sync 0 failed", len(urls) == 75 and last["itemsUpdatesFailed"] == 0,
          f"{len(urls)} docs; last sync {last['itemsUpdatesProcessed']} processed / {last['itemsUpdatesFailed']} failed, {last['endTime']}")
    s, n = foundry_iq.req("GET", "indexes/ks-keepsakes-docs-index/docs/$count")
    check("foundry_iq", "index chunks", int(n) > 1100, n)
    s, kb = foundry_iq.req("GET", "knowledgebases/kb-keepsakes")
    check("foundry_iq", "knowledge base keyless (gpt-6.1-sol via MI)", not kb["models"][0]["azureOpenAIParameters"].get("apiKey"))
    qs = [("D1", "In the 2026 Family strategy, what changed on pricing for dated family captions like Mom, Dad, Son and Daughter?", ["14.99", "minimal"]),
          ("D3", "What COP reduction goals were set at the October 2026 kick-off?", ["36", "15"]),
          ("D4", "Which Hallmark Ornaments tree trimmers appear in the 2026 Interests deck? Are they Keepsakes?", ["Hallmark Ornaments", "not"])]
    for qid, q, must in qs:
        t0 = time.time()
        body = {"messages": [{"role": "user", "content": [{"type": "text", "text": q}]}]}
        s, r = foundry_iq.req("POST", "knowledgebases/kb-keepsakes/retrieve", body)
        ans = " ".join(c.get("text", "") for m in r.get("response", []) for c in m.get("content", [])) if isinstance(r, dict) else str(r)
        refs = len(r.get("references", [])) if isinstance(r, dict) else 0
        check("foundry_iq", f"retrieve {qid} grounded + cited", s == 200 and all(m.lower() in ans.lower() for m in must) and refs > 0,
              f"{time.time()-t0:.0f}s, {refs} refs: {ans[:80]}")


# ---------------------------------------------------------------- Foundry project + DAB
@guarded("foundry", "project agent")
def t_foundry_project():
    import foundry_smoketest
    foundry_smoketest.main()
    res = json.load(open(foundry_smoketest.OUT))
    check("foundry", "project agent + KB MCP (project MI)", all(r["pass"] for r in res), f"{sum(r['pass'] for r in res)}/{len(res)}")


@guarded("dab", "claim-tier MCP")
def t_dab(rerun):
    if rerun:
        import run_dab_smoketest
        run_dab_smoketest.main()
    res = json.load(open(os.path.join(CUR, "dab_smoketest.json")))
    for x in res["results"]:
        check("dab", f"SQL MCP Server: {x['check']}", x["pass"], {k: v for k, v in x.items() if k not in ("check", "pass", "sample", "body")})


def report():
    ok = all(r["pass"] for r in RESULTS)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    os.makedirs(CUR, exist_ok=True)
    json.dump({"run": stamp, "pass": ok, "results": RESULTS}, open(os.path.join(CUR, "data_suite_report.json"), "w"), indent=1)
    lines = [f"# Data suite report ({stamp})\n", f"**{sum(r['pass'] for r in RESULTS)}/{len(RESULTS)} checks pass. "
             f"{'Ready for agent consumption.' if ok else 'NOT READY: see failures.'}**\n",
             "Generated by `python dataprep\\test_data_suite.py`.\n", "| Area | Check | Result | Detail |", "|---|---|---|---|"]
    lines += [f"| {r['area']} | {r['check']} | {'✅' if r['pass'] else '❌'} | {r['detail'].replace('|', '/')[:160]} |" for r in RESULTS]
    open(os.path.join(HERE, "DATA_SUITE_REPORT.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"\n{sum(r['pass'] for r in RESULTS)}/{len(RESULTS)} PASS" if ok else f"\nFAILURES: {[r['check'] for r in RESULTS if not r['pass']]}")
    return ok


if __name__ == "__main__":
    t_security(); t_blob(); t_sql(); t_new_sources(); t_explore(); t_eval(); t_foundry_iq(); t_foundry_project(); t_dab("--dab" in sys.argv)
    sys.exit(0 if report() else 1)
