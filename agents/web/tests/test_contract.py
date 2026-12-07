"""Contract tests against live Azure SQL, the live hosted agents and App Insights (run from agents/web with az login as an admin).

Writes a handful of rows marked user_upn='contract-test@keepsakes.invalid' (the app role can't delete them):
one Ask turn (with its thread, job and two share rows), one verdict, one answer rating, one app-feedback row per run. Model spend: one Sol Ask (~$0.03-0.06).
"""
import base64, json, re, time

import pytest

from conftest import TEST_USER, appi, read_sql, wait_for

CARD_KEYS = {"insight_id", "title", "tag", "group", "act_year", "impact_usd", "n_skus", "status", "created_at", "verdicts",
             "method", "whatif_available", "run_id", "trace_id", "verify_check"}


# ------------------------------------------------------------------ health / me / config
def test_health(client):
    assert client.get("/healthz").json()["status"] == "ok"
    deep = client.get("/api/health?deep=1").json()
    assert deep["sql"] == "ok" and deep["telemetry"]["annotations"] is True


def test_me_dev_user(client):
    me = client.get("/api/me").json()
    assert me["upn"] == TEST_USER and me["source"] == "dev"
    assert {r["id"] for r in me["roles"]} == {"merchant", "procurement", "engineering", "art_director", "finance", "other"}


def test_me_easy_auth_headers(client):
    p = {"auth_typ": "aad", "claims": [{"typ": "preferred_username", "val": "Tester@Example.invalid"},
                                       {"typ": "name", "val": "Test Person"},
                                       {"typ": "http://schemas.microsoft.com/identity/claims/objectidentifier", "val": "oid-1"}]}
    h = {"X-MS-CLIENT-PRINCIPAL-NAME": "Tester@Example.invalid",
         "X-MS-CLIENT-PRINCIPAL": base64.b64encode(json.dumps(p).encode()).decode()}
    me = client.get("/api/me", headers=h).json()
    assert (me["upn"], me["name"], me["oid"], me["source"]) == ("tester@example.invalid", "Test Person", "oid-1", "easyauth")


def test_unauthenticated_is_401(client, monkeypatch):
    from api import config
    monkeypatch.setattr(config, "DEV_USER", None)
    r = client.get("/api/feed")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "not_signed_in"


def test_config(client):
    c = client.get("/api/config").json()
    assert c["dispositions"] and c["reasons"] and c["ask"]["timeout_s"] > 0
    assert set(c["support"]) == {"teams", "teams_url", "name", "email", "note"} and "@" in c["support"]["email"] and c["support"]["name"]


# ------------------------------------------------------------------ feed / detail
def test_feed_groups(feed, cards):
    assert set(feed["groups"]) >= {"discoveries", "leads", "already_known"}
    assert cards, "feed is empty"
    want = {"discovery": "discoveries", "lead": "leads", "rediscovery": "already_known"}
    for c in cards:
        assert CARD_KEYS <= set(c), c.keys()
        assert c["group"] == want[c["tag"]]
        assert set(c["verdicts"]) >= {"total", "by_disposition", "mine"}
        assert c["ledger"] is None or (c["ledger"]["status"] in ("active", "closed")
                                       and set(c["ledger"]) >= {"status", "disposition", "owner", "next_step"})
        if c["tag"] == "rediscovery" and c["ledger"]["source"] == "default":
            assert (c["ledger"]["status"], c["ledger"]["disposition"]) == ("closed", "already_known")


def test_feed_meta(feed, cards):
    m = feed["meta"]
    assert m["drop_label"] and m["posted_at"] == max(c["created_at"] for c in cards)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", m["data_as_of"]) and m["data_as_of_source"]
    assert {s["name"] for s in m["data_sources"]} >= {"2027 quantity workbook", "COS trackers 2025-2026"}
    assert all(s["as_of"] and s["source"].split(":")[0] in ("sql", "config") for s in m["data_sources"])


def test_impact_period(client, cards):
    from api.insights import impact_period
    two = impact_period([2026, 2025], "gap_to_peer", 400000.0)
    assert two["impact_period"] == {"seasons": [2025, 2026], "label": "2025\u201326 total", "summed": True}
    assert two["impact_per_season_usd"] == 200000.0 and two["impact_per_season_label"] == "average per season"
    one = impact_period([2026], "cohort_sum", 100.0)
    assert one["impact_period"]["label"] == "2026 season" and one["impact_per_season_usd"] is None
    assert impact_period([2025, 2026], "ratio", None)["impact_period"]["label"] == "2025\u201326"
    for c in cards:  # live: derived from each insight's stored lineage, same on feed and detail
        d = client.get(f"/api/insights/{c['insight_id']}").json()
        assert c["impact_period"] == d["impact_period"]
        assert c["impact_period"]["seasons"] == sorted(d["lineage"]["season_year"])
        if c["impact_period"]["summed"]:
            assert c["impact_per_season_usd"] == pytest.approx(c["impact_usd"] / len(c["impact_period"]["seasons"]))
        else:
            assert c["impact_per_season_usd"] is None


def test_compare_block(client, cards):
    seen = 0
    for c in cards:
        d = client.get(f"/api/insights/{c['insight_id']}").json()
        lin = d["lineage"]
        flags = [f for f in lin["filters"] or [] if f["col"].endswith("_flag") and f["op"] == "=" and str(f["value"]) in ("0", "1")]
        if "compare" not in d:
            assert not (lin["method"] == "ratio" and len(flags) == 1), c["insight_id"]
            continue
        cmp = d["compare"]
        assert lin["method"] == "ratio" and len(flags) == 1
        assert set(cmp) == {"filters", "season_year", "n_skus", "numerator", "denominator", "rate", "sums", "sql", "sql_params"}
        assert cmp["season_year"] == lin["season_year"] and cmp["n_skus"] > 0
        flipped = next(f for f in cmp["filters"] if f["col"] == flags[0]["col"])
        assert str(flipped["value"]) != str(flags[0]["value"]) and flipped["label"]
        assert cmp["numerator"]["column"] == lin["params"]["numerator"] and cmp["numerator"]["label"] != cmp["numerator"]["column"]
        assert cmp["rate"] == pytest.approx(cmp["numerator"]["value"] / cmp["denominator"]["value"])
        assert set(cmp["sums"]) == {"cop_dollars", "whsl_rev", "units"} and cmp["sql"].count("?") == len(cmp["sql_params"])
        # the finding's own rate differs from the other group's, and both come from the same view and seasons
        mine = client.get(f"/api/insights/{c['insight_id']}/rows?limit=1").json()["check"]["rerun_value"]
        assert mine != pytest.approx(cmp["rate"])
        seen += 1
    assert seen, "no ratio finding with a single 0/1 flag filter"


def test_plain_column_labels(client, cards):
    for c in cards:
        j = client.get(f"/api/insights/{c['insight_id']}/rows?limit=1").json()
        labels = [col["label"] for col in j["columns"]] + [j["sort"]["label"] if j["sort"] else ""]
        labels += [j["totals"].get("rate", {}).get("rate_label") or ""]
        assert not [x for x in labels if "ex-tariff" in x.lower() or "_" in x], labels


def test_insight_detail(client, cards):
    for c in cards:
        d = client.get(f"/api/insights/{c['insight_id']}").json()
        assert d["claim"] and d["sizer"]["formula"] and d["lineage"]["sql"].upper().startswith("SELECT")
        assert d["run"]["run_id"] == c["run_id"] and d["run"]["trace_id"] == c["trace_id"]
        assert d["models"]["analyst"] and d["models"]["reviewer"]
        assert "caveats" in d and "role_reviews" in d and d["links"]["rows"].endswith("/rows")
        assert d["whatif"]["available"] == (c["method"] in ("gap_to_peer", "gap_to_peer_by_band"))
        assert d["ledger"] == c["ledger"]
        for e in d["evidence"]:
            assert {"kind", "ref"} <= set(e) and e.get("label")
        if d["review"]:  # curated reviewer view, never the raw blob
            assert not {"_cost_usd", "_model", "roles"} & set(d["review"])
    assert client.get("/api/insights/ins-does-not-exist").status_code == 404


# ------------------------------------------------------------------ SKU rows + CSV + thumbs
KINDS = {"money", "money_unit", "count", "pct", "text", "year"}


def test_rows_reproduce_every_insight(client, cards):
    for c in cards:
        r = client.get(f"/api/insights/{c['insight_id']}/rows")
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["check"]["reproduces"] is True, (c["insight_id"], j["check"])
        assert j["sql"].upper().startswith("SELECT TOP") and "dbo.[v_" in j["sql"]
        assert j["totals"]["rows"] == j["check"]["rerun_n"] == j["total_rows"]
        if not j["truncated"]:
            assert j["row_count"] == j["total_rows"] and j["truncation_note"] is None
        for col in j["columns"]:
            assert set(col) == {"name", "label", "kind", "align"} and col["kind"] in KINDS
            assert col["label"] != col["name"] and col["align"] in ("left", "right")
        assert all(len(row) == len(j["columns"]) for row in j["rows"])
        assert "thumb_256" not in {col["name"] for col in j["columns"]}


def test_rows_totals_are_full_cohort(client, gap_card):
    full = client.get(f"/api/insights/{gap_card['insight_id']}/rows").json()
    page = client.get(f"/api/insights/{gap_card['insight_id']}/rows?limit=3").json()
    assert page["row_count"] == 3 and page["truncated"] is True and str(page["total_rows"]) in page["truncation_note"].replace(",", "")
    assert page["totals"] == full["totals"]  # totals don't depend on the page
    names = [col["name"] for col in full["columns"]]
    tv = full["totals"]["values"]
    if not full["truncated"]:
        for k in ("whsl_rev", "cop_dollars", "units"):
            if k in names:
                assert tv[k] == pytest.approx(sum(r[names.index(k)] or 0 for r in full["rows"]), rel=1e-9)
    if {"cos_ex_tariff", "cop_dollars", "whsl_rev"} <= set(tv):
        assert tv["cos_ex_tariff"] == pytest.approx(tv["cop_dollars"] / tv["whsl_rev"], rel=1e-9)
    flags = [i for i, col in enumerate(full["columns"]) if col["name"].endswith("_flag")]
    assert all(r[i] in ("Yes", "No", None) for r in full["rows"] for i in flags)


def test_rows_basis(client, cards):
    import csv, io
    seen = 0
    for c in cards:
        j = client.get(f"/api/insights/{c['insight_id']}/rows?limit=50").json()
        names = {col["name"] for col in j["columns"]}
        assert "revenue_basis" not in names  # never shown twice: it becomes `basis`
        if "basis" in j:
            assert len(j["basis"]["values"]) == j["row_count"] and set(j["basis"]["values"]) <= set(j["basis"]["legend"])
            assert "source_column" not in j["basis"]
            if j["view"] == "v_fixed_cost_amortization":
                assert j["basis"]["label"] == "Revenue basis"
                head = next(csv.reader(io.StringIO(client.get(j["csv"]).content.decode("utf-8-sig"))))
                assert head.count("Revenue basis") == 1
                seen += 1
            else:
                assert j["basis"]["label"] == "Cost basis" and "quoted" in j["basis"]["values"]
    assert seen, "no insight on a view with revenue_basis"


EXPECTED_SORT = {"fixed_per_unit": "fixed_landed", "variable_per_unit": "variable_landed", "cos": "cop_dollars",
                 "mold_per_unit": "fx_mold_landed", "mask_per_unit": "fx_paint_mask_landed", "deco_per_unit": "deco_landed",
                 "deco_per_step": "deco_landed", "assy_per_unit": "assy_landed", "molding_per_unit": "molding_landed",
                 "quote_ohp_per_unit": "quote_ohp_landed", "pkg_per_unit": "quote_pkg_landed"}


def test_rows_sorted_by_sized_measure(client, cards):
    for c in cards:
        d = client.get(f"/api/insights/{c['insight_id']}").json()
        j = client.get(f"/api/insights/{c['insight_id']}/rows").json()
        lin = d["lineage"]
        names = [col["name"] for col in j["columns"]]
        assert j["sort"]["direction"] == "desc"
        if lin["method"] == "gap_to_peer":
            s = j["sort"]
            assert (s["column"], s["label"]) == ("above_comparison", "Biggest gap first")
            assert s["peer_rate"] == pytest.approx(d["sizer"]["peer"]["value"])
            i_n, i_d = names.index(s["numerator"]), names.index(s["denominator"])
            vals = [(r[i_n] or 0) - s["peer_rate"] * (r[i_d] or 0) for r in j["rows"]]
            assert vals == sorted(vals, reverse=True)
            assert sum(vals) * float(lin["params"].get("share", 1)) == pytest.approx(d["sizer"]["computed_value"], rel=1e-6) \
                or j["truncated"]  # the rows' gaps add up to the estimate
            # the CSV keeps the same order
            import csv, io
            lines = list(csv.reader(io.StringIO(client.get(j["csv"]).content.decode("utf-8-sig"))))
            i_sku = names.index("base_sku")
            assert [r[i_sku] for r in lines[1:11]] == [r[i_sku] for r in j["rows"][:10]]
            peer = client.get(f"/api/insights/{c['insight_id']}/rows?side=peer").json()
            assert peer["sort"]["column"] == EXPECTED_SORT[lin["params"]["measure"]]
            k = names.index(peer["sort"]["column"])
            pv = [r[k] for r in peer["rows"] if r[k] is not None]
            assert pv == sorted(pv, reverse=True)
            continue
        if lin["method"] == "cohort_sum":
            assert j["sort"]["column"] == lin["params"]["column"]
        assert j["sort"]["label"] != j["sort"]["column"]
        i = names.index(j["sort"]["column"])
        vals = [r[i] for r in j["rows"] if r[i] is not None]
        assert vals == sorted(vals, reverse=True)


def test_peer_side(client, cards):
    gaps = [c for c in cards if c["method"] == "gap_to_peer"]
    assert gaps
    for c in gaps:
        iid = c["insight_id"]
        p = client.get(f"/api/insights/{iid}").json()["peer"]
        assert p["reproduces"] is True and p["rate"] == pytest.approx(p["stored_rate"])
        assert p["filters"] and all(f["label"] and f["label"] != f["col"] for f in p["filters"])
        assert p["sql"].upper().startswith("SELECT COUNT(*)") and p["sql"].count("?") == len(p["sql_params"])
        assert p["n_skus"] >= 5 and p["units"] and p["rate_label"] and p["rate_kind"] in ("pct", "money_unit")
        fin = client.get(f"/api/insights/{iid}/rows?limit=5").json()
        peer = client.get(f"/api/insights/{iid}/rows?side=peer").json()
        assert peer["side"] == "peer" and peer["check"]["reproduces"] is True
        assert peer["total_rows"] == p["n_skus"] and peer["totals"]["rate"]["rate"] == pytest.approx(p["rate"])
        assert [col["name"] for col in peer["columns"]] == [col["name"] for col in fin["columns"]]
        assert peer["sort"]["column"] == EXPECTED_SORT[fin["totals"]["rate"]["measure"]]
        assert fin["sort"]["column"] == "above_comparison" and fin["totals"]["rate"]["measure"] == peer["totals"]["rate"]["measure"]
        assert peer["filters"] == p["filters"]
    other = next((c for c in cards if c["method"] not in ("gap_to_peer", "gap_to_peer_by_band")), None)
    if other:
        assert client.get(f"/api/insights/{other['insight_id']}/rows?side=peer").status_code == 409
    assert client.get(f"/api/insights/{gaps[0]['insight_id']}/rows?side=both").status_code == 422


def test_rows_csv_both_sides(client, gap_card):
    import csv, io
    iid = gap_card["insight_id"]
    lines = list(csv.reader(io.StringIO(client.get(f"/api/insights/{iid}/rows.csv?side=both").content.decode("utf-8-sig"))))
    assert lines[0][0] == "Group"
    n_f = client.get(f"/api/insights/{iid}/rows?limit=1").json()["total_rows"]
    n_p = client.get(f"/api/insights/{iid}/rows?side=peer&limit=1").json()["total_rows"]
    cohorts = [r[0] for r in lines[1:]]
    assert cohorts.count("Finding") == n_f and cohorts.count("Compared with") == n_p and set(cohorts) == {"Finding", "Compared with"}
    peer_csv = client.get(f"/api/insights/{iid}/rows.csv?side=peer")
    assert "rows-peer.csv" in peer_csv.headers["content-disposition"]


def test_rows_csv(client, gap_card):
    import csv, io
    j = client.get(f"/api/insights/{gap_card['insight_id']}/rows").json()
    r = client.get(f"/api/insights/{gap_card['insight_id']}/rows.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    lines = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert lines[0][: len(j["columns"])] == [col["label"] for col in j["columns"]]
    assert len(lines) - 1 == j["total_rows"]


def test_rows_limit(client, gap_card):
    j = client.get(f"/api/insights/{gap_card['insight_id']}/rows?limit=3").json()
    assert j["row_count"] == 3 and j["truncated"] is True


def test_thumbnails(client, gap_card):
    urls = [u for u in client.get(f"/api/insights/{gap_card['insight_id']}/rows").json()["thumbs"] if u][:15]
    codes = []
    for u in urls:
        r = client.get(u)
        codes.append(r.status_code)
        if r.status_code == 200:
            assert r.headers["content-type"] == "image/webp" and r.content[:4] == b"RIFF"
            break
    assert 200 in codes, codes
    assert client.get("/api/thumbs/999/2026/QXI1646.webp").status_code == 404
    assert client.get("/api/thumbs/256/2026/..%2Fx.webp").status_code == 404


# ------------------------------------------------------------------ run steps
def test_run_steps(client, cards):
    checked = 0
    for c in cards:
        j = client.get(f"/api/runs/{c['run_id']}/steps").json()
        if j["run"]["status"] == "running":
            continue  # a hunt mid-flight: its insights land before run_end writes the steps
        assert j["count"] > 0, c["run_id"]
        seqs = [s["seq"] for s in j["steps"]]
        assert seqs == sorted(seqs)
        assert all(s["tool"] and s["summary"] for s in j["steps"])
        checked += 1
    assert checked, "no finished run to check"
    assert client.get("/api/runs/run-nope/steps").status_code == 404


def test_run_steps_scoped_to_insight(client, cards):
    checked = 0
    for c in cards:
        full = client.get(f"/api/runs/{c['run_id']}/steps").json()
        if full["run"]["status"] == "running" or not full["count"]:
            continue
        j = client.get(f"/api/runs/{c['run_id']}/steps?insight_id={c['insight_id']}").json()
        assert j["scoped"] is True, (c["insight_id"], j["note"])
        assert j["total_steps"] == full["count"] and j["count"] == len(j["steps"]) <= j["total_steps"]
        assert j["steps"][-1]["tool"] == "submit_proposal" and j["steps"][-1]["seq"] == j["matched_seq"]
        assert j["steps"] == full["steps"][: j["count"]]  # run start through that submission
        assert client.get(f"/api/insights/{c['insight_id']}").json()["links"]["steps"].endswith(f"?insight_id={c['insight_id']}")
        checked += 1
    assert checked
    other = next(c for c in cards if c["run_id"] != cards[0]["run_id"])
    assert client.get(f"/api/runs/{other['run_id']}/steps?insight_id={cards[0]['insight_id']}").status_code == 422


# ------------------------------------------------------------------ What-If (hosted Verifier `size`)
def test_whatif_gap_to_peer(client, gap_card):
    iid = gap_card["insight_id"]
    stored = float(client.get(f"/api/insights/{iid}").json()["whatif"]["defaults"]["share"] or 1)
    r = client.post(f"/api/insights/{iid}/whatif", json={"share": stored / 2})  # gap_to_peer is linear in share
    assert r.status_code == 200, r.text
    j = r.json()
    base = j["baseline"]["impact_usd"]
    assert j["result"]["impact_usd"] == pytest.approx(base * 0.5, rel=0.001)
    assert j["result"]["n_skus"] == j["baseline"]["n_skus"]
    assert j["result"]["peer_value"] == pytest.approx(j["baseline"]["peer_value"], rel=1e-6)
    seasons = j["seasons"]
    assert seasons == sorted(set(seasons)) and j["params"]["season_year"] == seasons
    assert j["impact_per_season_usd"] == pytest.approx(j["result"]["impact_usd"] / len(seasons))
    assert j["impact_per_season_label"] == "average per season"
    assert j["baseline"]["impact_per_season_usd"] == pytest.approx(base / len(j["baseline"]["seasons"]))
    assert j["params"]["share"] == pytest.approx(stored / 2) and j["params"]["measure_label"]
    for f in j["params"]["filters"] + j["params"]["peer_filters"]:
        assert {"col", "op", "value", "label"} <= set(f) and f["label"] != f["col"]


def test_whatif_explicit_empty_filters(client, gap_card):
    iid = gap_card["insight_id"]
    r = client.post(f"/api/insights/{iid}/whatif", json={"filters": []})  # [] = no cohort filters, not "use stored"
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["inputs"]["filters"] == [] and j["result"]["n_skus"] > j["baseline"]["n_skus"]
    r = client.post(f"/api/insights/{iid}/whatif", json={"peer_filters": []})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "BAD_PARAMS"  # Sizer needs a peer cohort


def test_api_docs_off_by_default(client):
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404


def test_whatif_rules(client, cards, gap_card):
    other = next((c for c in cards if c["method"] not in ("gap_to_peer", "gap_to_peer_by_band")), None)
    if other:
        assert client.post(f"/api/insights/{other['insight_id']}/whatif", json={}).status_code == 409
    assert client.post(f"/api/insights/{gap_card['insight_id']}/whatif", json={"share": 2}).status_code == 422
    assert client.post(f"/api/insights/{gap_card['insight_id']}/whatif", json={"sql": "x"}).status_code == 422
    bad = client.post(f"/api/insights/{gap_card['insight_id']}/whatif",
                      json={"filters": [{"col": "no_such_col", "op": "=", "value": 1}]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "BAD_COLUMN"


# ------------------------------------------------------------------ Ask (hosted Analyst)
@pytest.fixture(scope="module")
def ask_turn(client, gap_card, monkeypatch_module):
    from api import foundry
    sent = []
    real = foundry.analyst_create

    def spy(text, previous_response_id=None, traceparent=None, session_id=None):
        sent.append({"text": text, "prev": previous_response_id, "traceparent": traceparent, "session_id": session_id})
        return real(text, previous_response_id, traceparent, session_id=session_id)

    monkeypatch_module.setattr(foundry, "analyst_create", spy)
    r = client.post("/api/ask", json={"question": "In one sentence, how many SKU-years are in this cohort?",
                                      "insight_id": gap_card["insight_id"], "user_role": "art_director"})
    assert r.status_code == 202, r.text
    t = r.json()
    assert t["status"] == "running" and t["poll"]
    phases = set()
    while True:
        v = client.get(f"/api/ask/{t['turn_id']}").json()
        phases.add(v["phase"])
        assert v["elapsed_s"] is not None and v["elapsed_s"] < 200
        if v["final"]:
            break
        time.sleep(1.5)
    # A fast answer can be logged just before the Analyst's run row lands; a later read resolves it by trace id.
    for _ in range(10):
        if v.get("run_id") or v["status"] != "ok":
            break
        time.sleep(2.5)
        v = client.get(f"/api/ask/{t['turn_id']}").json()
    return {"view": v, "sent": sent, "phases": phases, "insight_id": gap_card["insight_id"]}


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_ask_answers_and_logs(ask_turn):
    v = ask_turn["view"]
    assert v["status"] == "ok", v
    assert v["logged"] is True and v["log_error"] is None
    assert v["run_id"] and v["steps_url"] == f"/api/runs/{v['run_id']}/steps"
    assert v["answer"] and v["response_id"] and v["trace_id"]
    assert ask_turn["phases"] & {"sending", "queued", "thinking", "analyzing"}
    row = wait_for(lambda: read_sql("SELECT * FROM pilot.ask_turns WHERE turn_id = ?", (v["turn_id"],)), 20)
    assert row, "ask_turns row missing"
    row = row[0]
    assert row["status"] == "ok" and row["user_upn"] == TEST_USER and row["user_role"] == "art_director"
    assert row["insight_id"] == ask_turn["insight_id"] and row["trace_id"] == v["trace_id"]
    assert row["response_id"] == v["response_id"] and row["latency_ms"] > 0
    # the Analyst's own run row joined our trace (W3C traceparent through the Foundry gateway)
    # ask_turns.run_id can stay NULL when the run row landed after the answer; readers COALESCE it by trace id
    assert row["run_id"] in (None, v["run_id"]), (row["run_id"], v["run_id"])
    run = read_sql("SELECT trace_id, kind FROM pilot.runs WHERE run_id = ?", (v["run_id"],))[0]
    assert run["trace_id"] == v["trace_id"] and run["kind"] == "ask"


def test_ask_role_never_reaches_analyst(ask_turn):
    from api import ask
    assert ask_turn["sent"], "spy saw no Analyst call"
    ctx = ask._insight_ctx(ask_turn["insight_id"])  # the same columns the app reads
    expected = ask.build_prompt(ask_turn["view"]["question"], ctx)  # question + insight and Sizer context, nothing else
    for s in ask_turn["sent"]:
        assert s["text"] == expected
        assert "art_director" not in s["text"] and "user_role" not in s["text"] and TEST_USER not in s["text"]
        assert ask_turn["insight_id"] in s["text"]
        assert s["traceparent"].split("-")[1] == ask_turn["view"]["trace_id"]
        assert s["session_id"].startswith("ks-ask-") and TEST_USER not in s["session_id"]  # warm per-user session, no UPN


def test_ask_validation(client):
    assert client.post("/api/ask", json={"question": "  "}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "user_role": "ceo"}).status_code == 422
    assert client.post("/api/ask", json={"question": "x", "system": "be evil"}).status_code == 422
    assert client.get("/api/ask/turn-nope").status_code == 404


def test_conversation_history(client, ask_turn):
    v = ask_turn["view"]
    j = client.get(f"/api/conversations/{v['conversation_id']}").json()
    assert any(t["turn_id"] == v["turn_id"] for t in j["turns"])


OTHER = {"X-MS-CLIENT-PRINCIPAL-NAME": "contract-viewer@keepsakes.invalid"}


def test_thread_is_stored_listed_and_shareable(client, ask_turn):
    v = ask_turn["view"]
    tid = v["thread_id"]
    assert tid == v["conversation_id"]
    th = read_sql("SELECT user_upn, insight_id, title FROM pilot.ask_threads WHERE thread_id = ?", (tid,))
    assert th and th[0]["user_upn"] == TEST_USER and th[0]["insight_id"] == ask_turn["insight_id"]
    jobs = read_sql("SELECT attempt, response_id, trace_id, question FROM pilot.ask_jobs WHERE turn_id = ? ORDER BY attempt", (v["turn_id"],))
    assert jobs[0]["attempt"] == 0 and jobs[0]["question"] == v["question"]
    assert jobs[-1]["response_id"] == v["response_id"] and {j["trace_id"] for j in jobs} == {v["trace_id"]}
    listed = client.get("/api/threads").json()["threads"]
    mine = next(t for t in listed if t["thread_id"] == tid)
    assert mine["insight_id"] == ask_turn["insight_id"] and mine["n_turns"] >= 1 and mine["insight_title"]
    got = client.get(f"/api/threads/{tid}").json()
    assert got["mine"] is True and any(t["turn_id"] == v["turn_id"] and t["run_id"] and t["trace_id"] for t in got["turns"])
    # someone else: not readable until shared, never askable
    assert client.get(f"/api/threads/{tid}", headers=OTHER).status_code == 404
    assert client.post(f"/api/threads/{tid}/share", json={"shared": True}, headers=OTHER).status_code == 404
    r = client.post(f"/api/threads/{tid}/share", json={"shared": True})
    assert r.status_code == 200 and r.json()["share_url"] == f"/#/threads/{tid}"
    seen = client.get(f"/api/threads/{tid}", headers=OTHER).json()
    assert seen["mine"] is False and seen["owner"] and any(t["turn_id"] == v["turn_id"] for t in seen["turns"])
    assert client.get(f"/api/ask/{v['turn_id']}", headers=OTHER).json()["answer"] == v["answer"]
    assert client.post("/api/ask", json={"question": "x", "thread_id": tid}, headers=OTHER).status_code == 404
    assert client.post(f"/api/ask/{v['turn_id']}/retry", headers=OTHER).status_code == 404
    assert client.post(f"/api/threads/{tid}/share", json={"shared": False}).json()["shared"] is False
    assert client.get(f"/api/threads/{tid}", headers=OTHER).status_code == 404
    assert client.post("/api/ask", json={"question": "x", "thread_id": "conv-does-not-exist"}).status_code == 404


# ------------------------------------------------------------------ feedback + annotation dual-write
def test_feedback_verdict(client, gap_card, annotations):
    r = client.post("/api/feedback", json={"kind": "verdict", "insight_id": gap_card["insight_id"], "user_role": "other",
                                           "role_other": "  Contract   test role ", "disposition": "need_data",
                                           "issues": ["not_alike", "numbers_off"],
                                           "comment": "Contract test verdict. Ignore.", "page": "contract-test",
                                           "trace_id": "0" * 32})  # client-sent keys are ignored
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["annotation"] == "written", j
    row = read_sql("SELECT * FROM pilot.feedback WHERE feedback_id = ?", (j["feedback_id"],))[0]
    assert row["kind"] == "verdict" and row["user_upn"] == TEST_USER and row["user_role"] == "other"
    assert row["role_other"] == "Contract test role"
    assert (row["insight_id"], row["proposal_id"], row["run_id"], row["trace_id"]) == (
        gap_card["insight_id"], gap_card["proposal_id"], gap_card["run_id"], gap_card["trace_id"])
    assert row["disposition"] == "need_data" and row["reasons"] is None and row["route_to"] is None
    assert json.loads(row["issues"]) == ["not_alike", "numbers_off"] and row["confidence"] is None and row["change_mind"] is None
    assert row["annotation"] == "written"
    annotations[j["feedback_id"]] = {"trace_id": gap_card["trace_id"], "score": 1.0, "span": j["annotation_span"]}
    d = client.get(f"/api/insights/{gap_card['insight_id']}?include_test=1").json()
    assert d["verdicts"]["mine"]["feedback_id"] == j["feedback_id"]
    assert d["verdicts"]["mine"]["issues"] == ["not_alike", "numbers_off"] and d["verdicts"]["mine"]["route_to"] is None
    assert d["verdicts"]["by_disposition"].get("need_data", 0) >= 1
    me = client.get("/api/me").json()  # the newest write was "Other", so a new device preselects it with the words
    assert (me["role_hint"], me["role_other_hint"]) == ("other", "Contract test role")
    fresh = client.get("/api/feed").json()
    card = next(c for g in fresh["groups"].values() for c in g if c["insight_id"] == gap_card["insight_id"])
    assert card["verdicts"]["mine"]["feedback_id"] == j["feedback_id"] and card["verdicts"]["mine"]["disposition"] == "need_data"
    plain = client.get(f"/api/insights/{gap_card['insight_id']}").json()  # test rows don't count by default
    assert plain["verdicts"]["total"] <= d["verdicts"]["total"] - 1


def test_feedback_answer_rating(client, ask_turn, annotations):
    v = ask_turn["view"]
    r = client.post("/api/feedback", json={"kind": "answer", "turn_id": v["turn_id"], "rating": -1, "user_role": "engineering",
                                           "comment": "Contract test rating. Ignore."})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["annotation"] == "written" and j["annotation_span"] == "ask_span"
    row = read_sql("SELECT * FROM pilot.feedback WHERE feedback_id = ?", (j["feedback_id"],))[0]
    assert row["turn_id"] == v["turn_id"] and row["rating"] == -1 and row["trace_id"] == v["trace_id"]
    assert row["run_id"] and row["insight_id"] == ask_turn["insight_id"]
    annotations[j["feedback_id"]] = {"trace_id": v["trace_id"], "score": 0.0, "response_id": v["response_id"], "span": "ask_span"}


def test_feedback_app(client):
    r = client.post("/api/feedback", json={"kind": "app", "comment": "Contract test app feedback. Ignore.",
                                           "page": "/feed", "user_role": "merchant", "role_other": "ignored unless Other",
                                           "issues": ["data"], "confidence": "sure"})  # verdict-only fields are dropped
    assert r.status_code == 201 and r.json()["annotation"] == "skipped"
    row = read_sql("SELECT kind, annotation, page, user_role, role_other, issues, confidence FROM pilot.feedback "
                   "WHERE feedback_id = ?", (r.json()["feedback_id"],))[0]
    assert (row["kind"], row["annotation"], row["page"]) == ("app", "skipped", "/feed")
    assert (row["user_role"], row["role_other"], row["issues"], row["confidence"]) == ("merchant", None, None, None)


def test_feedback_outside_my_expertise(client, gap_card):
    """No box: still linked to the run, but no pass/fail annotation, and it can name who should look instead (one or more)."""
    r = client.post("/api/feedback", json={"kind": "verdict", "insight_id": gap_card["insight_id"], "disposition": "outside",
                                           "route_to": ["art_director", "finance"], "user_role": "engineering", "page": "contract-test"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["annotation"] == "skipped" and j["links"]["run_id"] == gap_card["run_id"]
    row = read_sql("SELECT disposition, route_to, comment, issues, run_id, trace_id FROM pilot.feedback WHERE feedback_id = ?",
                   (j["feedback_id"],))[0]
    assert (row["disposition"], row["route_to"], row["comment"], row["issues"]) == ("outside", "art_director,finance", None, None)
    assert (row["run_id"], row["trace_id"]) == (gap_card["run_id"], gap_card["trace_id"])
    mine = client.get(f"/api/insights/{gap_card['insight_id']}?include_test=1").json()["verdicts"]["mine"]
    assert (mine["disposition"], mine["route_to"]) == ("outside", "art_director,finance")
    cfg = client.get("/api/config").json()
    outside = next(x for x in cfg["dispositions"] if x["id"] == "outside")
    assert outside["abstain"] and outside["ledger_tab"] is None and not outside["why_required"]
    assert {r["id"] for r in cfg["route_roles"]} == {"merchant", "procurement", "engineering", "art_director", "finance"}


def test_feedback_known_check_and_feasibility(client, cards, gap_card):
    """Already-known items answer "Does the tool get this number right?"; any call can agree/disagree with the feasibility."""
    known = next(c for c in cards if c["tag"] == "rediscovery")
    r = client.post("/api/feedback", json={"kind": "verdict", "insight_id": known["insight_id"], "disposition": "known_no",
                                           "comment": "Contract test: tooling is double counted. Ignore.", "user_role": "finance",
                                           "feasibility_view": "disagree", "feasibility_shown": 4,
                                           "feasibility_note": "Contract test: the vendor is full. Ignore."})
    assert r.status_code == 201, r.text
    row = read_sql("SELECT disposition, feasibility_view, feasibility_note, feasibility_shown, run_id FROM pilot.feedback "
                   "WHERE feedback_id = ?", (r.json()["feedback_id"],))[0]
    assert (row["disposition"], row["feasibility_view"], row["feasibility_shown"]) == ("known_no", "disagree", 4)
    assert row["feasibility_note"].startswith("Contract test") and row["run_id"] == known["run_id"]
    mine = client.get(f"/api/insights/{known['insight_id']}?include_test=1").json()["verdicts"]["mine"]
    assert (mine["disposition"], mine["feasibility_view"], mine["feasibility_shown"]) == ("known_no", "disagree", 4)
    cfg = client.get("/api/config").json()
    assert cfg["known_question"] and {x["id"] for x in cfg["dispositions"] if x.get("known_check")} == {"known_yes", "known_no", "known_unsure"}
    assert not any(x.get("known_check") and x["ledger_tab"] for x in cfg["dispositions"])

    def v(iid, disp, **kw):
        r = client.post("/api/feedback", json={"kind": "verdict", "insight_id": iid, "disposition": disp, "comment": "x", **kw})
        return (r.json().get("detail") or {}).get("code") if r.status_code == 422 else r.status_code

    gid = gap_card["insight_id"]
    assert gap_card["tag"] != "rediscovery" and v(gid, "known_yes") == "bad_disposition"  # only on already-known items
    assert v(gid, "pursue", feasibility_view="maybe", feasibility_shown=5) == "bad_feasibility"
    assert v(gid, "pursue", feasibility_view="agree", feasibility_shown=11) == "bad_feasibility"
    assert v(gid, "pursue", feasibility_view="agree", feasibility_shown=5, feasibility_note="why") == "bad_feasibility"
    assert v(gid, "pursue", feasibility_view="disagree", feasibility_shown=5, feasibility_note="x" * 1001) == "feasibility_note_too_long"
    assert v(gid, "outside", comment=None, feasibility_view="agree", feasibility_shown=5) == "bad_feasibility"
    # agree / disagree / unsure; only disagree (or r38's harder / easier) takes a note.
    assert v(gid, "pursue", feasibility_view="unsure", feasibility_shown=5, feasibility_note="why") == "bad_feasibility"
    assert v(gid, "pursue", feasibility_view="easier", feasibility_shown=5, feasibility_note="x" * 1001) == "feasibility_note_too_long"


def test_feedback_missed(client):
    r = client.post("/api/feedback", json={"kind": "missed", "comment": "Contract test: look at packaging. Ignore.",
                                           "page": "Drop 1", "user_role": "merchant"})
    assert r.status_code == 201 and r.json()["annotation"] == "skipped"
    row = read_sql("SELECT kind, page, insight_id FROM pilot.feedback WHERE feedback_id = ?", (r.json()["feedback_id"],))[0]
    assert (row["kind"], row["page"], row["insight_id"]) == ("missed", "Drop 1", None)
    assert client.post("/api/feedback", json={"kind": "missed", "comment": " "}).status_code == 422


def test_feedback_validation(client, gap_card):
    post = lambda b: client.post("/api/feedback", json=b).status_code  # noqa: E731

    def v(disp, **kw):  # a verdict that's valid apart from what the test changes; returns the error code
        r = client.post("/api/feedback", json={"kind": "verdict", "insight_id": gap_card["insight_id"], "disposition": disp,
                                               "comment": "x", **kw})
        return (r.json().get("detail") or {}).get("code") if r.status_code == 422 else r.status_code

    assert post({"kind": "verdict", "insight_id": gap_card["insight_id"], "disposition": "love_it"}) == 422
    assert post({"kind": "verdict", "insight_id": gap_card["insight_id"], "disposition": "pursue", "reasons": ["nope"]}) == 422
    assert post({"kind": "verdict", "insight_id": gap_card["insight_id"], "disposition": "pursue", "user_role": "ceo"}) == 422
    assert v("pursue", user_role="sourcing") == "bad_role"  # pre-12/2 role ids are read-only
    assert v("pursue", user_role="other", role_other="x" * 61) == "role_other_too_long"
    for disp in ("pursue", "need_data", "already_known", "drop"):  # the main box is required on every call
        assert v(disp, comment="  ") == "missing_comment", disp
    assert v("pursue", issues=["vibes"]) == "bad_issues"
    assert v("pursue", issues=["holds_up", "number"]) == "bad_issues"
    assert v("pursue", issues=["data", "data"]) == "bad_issues"
    assert v("pursue", issues=["hurts_design", "safe_design"]) == "bad_issues"
    assert v("already_known", issues=["not_alike"]) == "bad_issues"  # Already known doesn't take tags
    assert v("pursue", route_to="art_director") == "bad_route"  # only "Outside my expertise" names who should look
    assert v("outside", route_to="ceo") == "bad_route"
    assert v("outside", route_to=["merchant", "ceo"]) == "bad_route"
    assert v("outside", route_to=["merchant", "merchant"]) == "bad_route"
    assert v("outside", issues=["not_alike"]) == "bad_issues"
    assert v("outside", reasons=["too_small"]) == "bad_reasons"
    assert v("pursue", confidence="very") == "bad_confidence"
    assert v("pursue", change_mind="x" * 1001) == "change_mind_too_long"
    assert post({"kind": "answer", "turn_id": "turn-nope", "rating": 1}) == 404
    assert post({"kind": "app"}) == 422
    assert post({"kind": "other"}) == 422


def test_zz_annotations_landed_in_app_insights(annotations):
    """Ingestion takes 1-5 min. Each annotation must be a customEvent linked to its run's trace."""
    assert len(annotations) == 2, annotations
    ids = ", ".join(f"'{k}'" for k in annotations)
    q = (f"customEvents | where timestamp > ago(2h) and name == 'gen_ai.evaluation.result' "
         f"| extend fid = tostring(customDimensions['microsoft.gen_ai.human_evaluation.id']) | where fid in ({ids}) "
         "| project fid, operation_Id, operation_ParentId, cloud_RoleName, "
         "score = todouble(customDimensions['gen_ai.evaluation.score.value']), "
         "src = tostring(customDimensions['microsoft.gen_ai.human_evaluation.source']), "
         "ename = tostring(customDimensions['gen_ai.evaluation.name']), rid = tostring(customDimensions['gen_ai.response.id'])")
    rows = wait_for(lambda: (lambda r: r if len(r) >= len(annotations) else None)(appi(q)), timeout=420, every=20)
    assert rows, "annotations not visible in App Insights after 7 min"
    got = {r["fid"]: r for r in rows}
    for fid, want in annotations.items():
        r = got[fid]
        assert r["operation_Id"] == want["trace_id"], r
        assert r["score"] == want["score"] and r["src"] == "end_user" and r["ename"] == "task_completion"
        if want.get("response_id"):
            assert r["rid"] == want["response_id"]
