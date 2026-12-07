"""2027 COS Tracker ETL (12/03 delivery) -> Parquet + Azure SQL explore tier.

Source: data\\raw\\Keepsake COS AI Data Docs 2026-12-03\\2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/).
Same template as the 2025/2026 trackers behind fact_sku_cost, summary updated 11/2/2026 (file saved 11/24). Writes:
  fact_sku_cost_2027             one row per SKU on '2027 SKU Information' (fact_sku_cost columns + COS category, gate flags,
                                 Gold Crown US-only, notes, diffs, coo_code)
  ref_cos_category_2027          one row per COS category on '2027 COS Summary' (+ grand total): COS target (line plan),
                                 2026 COS, current rolling COS, costing-phase counts
  dim_line_sheet_2027            one row per SKU on '2027 Line Sheet' (priority rank, retail packaging type, planned stores...)
  fact_cos_tracker_2027_snapshot one row per COS category x dated snapshot image ('Record Keeping' + 'Prelim Plans Notes'),
                                 read by gpt-6.2-astra (keyless) and kept only if the rows add up to the image's grand total
  ref_tracker_2027_assumption    tariff by COO, plan notes and targets (key / value / note)
  data\\curated\\tracker27_tieouts.json
Tables are dropped + recreated in dbo (explore tier: keepsakes_explorer reads dbo schema-wide; not granted to
keepsakes_reader / keepsakes_verifier). 2027 rows are NOT added to fact_sku_cost: the claim views read it without a year
filter (rule T27). Exit 1 on a parse or tie-out failure.

  set KEEPSAKES_DATA_ROOT=<folder holding data\\>
  python dataprep\\etl_tracker_2027.py           # parse (+ snapshot extraction, cached) + load + tie-outs
  python dataprep\\etl_tracker_2027.py check     # tie-outs against SQL only
  python dataprep\\etl_tracker_2027.py publish   # Parquet + tie-outs + DATA_DICTIONARY.md -> Blob curated/v1
Trap: the second 'Target Cost / Pre-Cost / Final Cost' triple on the SKU tab is a 0/1 costing-phase flag, not $ (same in
the 2025/26 trackers).
"""
import base64, datetime, io, json, os, re, sys, time, warnings, zipfile
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L  # noqa: E402

warnings.filterwarnings("ignore", module="openpyxl")
DELIVERY = "Keepsake COS AI Data Docs 2026-12-03"
FNAME = "2027 COS Tracker.xlsx"
SRC = os.path.join(L.DATA_ROOT, "data", "raw", DELIVERY, FNAME)
OUT = L.CUR
SNAPSHOT = "2026-11-02"
TABLES = ["fact_sku_cost_2027", "ref_cos_category_2027", "dim_line_sheet_2027", "fact_cos_tracker_2027_snapshot",
          "ref_tracker_2027_assumption"]
CACHE = os.path.join(OUT, "tracker27_snapshots.jsonl")
LEDGER = os.path.join(OUT, "cost_ledger.jsonl")
FDRY, DEP = "fdry-keepsakes-cos-poc", "gpt-6.2-astra"
PRICE_IN, PRICE_OUT = 8.0, 40.0
SKU7 = re.compile(r"([A-Z]{3}\d{4})\s*$")
ERR = {"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!"}

# '2027 SKU Information' row 7: (col, expected header prefix, column)
SKU_COLS = [(0, "Zero Filled SKU", "material_no_11"), (1, "Alpha Basic", "alpha_basic"), (2, "Merchant", "merchant"),
            (3, "Design Description", "design_desc"), (4, "QTR", "quarter"), (5, "MSRP", "msrp"), (6, "Wholesale", "wholesale"),
            (7, "In Store", "in_store"), (8, "COS Category", "cos_category"), (9, "Line Planning Category", "line_planning_category"),
            (10, "Wholesale Revenue", "whsl_rev"), (11, "Total Units", "units"),
            (12, "Gold Crown Wholesale- US & Canada", "gc_whsl"), (13, "Gold Crown Units - US and Canada", "gc_units"),
            (14, "Gold Crown Wholesale- US Only", "gc_whsl_us"), (15, "Gold Crown Units - US Only", "gc_units_us"),
            (16, "Target Cost", "target_cost_landed"), (17, "Pre-Cost", "pre_cost_landed"), (18, "Final Cost", "final_cost_landed"),
            (19, "Target Cost", "target_phase_flag"), (20, "Pre-Cost", "pre_cost_phase_flag"), (21, "Final Cost", "final_phase_flag"),
            (22, "Cost Status", "cost_status"), (23, "Total Fixed Cost", "fixed_total"), (24, "Product Cost Per Unit", "var_cost"),
            (25, "Fixed Cost Per Piece", "fixed_pp"), (26, "Best Prodcut Cost", "best_cost"), (27, "Freight Rate", "freight_rate"),
            (28, "Landed Cost", "landed"), (29, "Total Cost of Prodcut Dollars", "cop_dollars"), (30, "COS- EXCLUDES TARIFFS", "cos_ex_tariff"),
            (31, "COO", "coo"), (32, "Tariff %", "tariff_pct"), (33, "Tariff Amount to Pay", "tariff_amt"), (34, "Tariff + Cost", "cost_plus_tariff"),
            (35, "COS- INCLUDES TARIFFS", "cos_incl_tariff"), (36, "McK Notes", "notes"),
            (37, "Target Cost Vs Final Cost Difference", "target_vs_final_diff"), (38, "Pre-Cost vs Final Cost", "pre_vs_final_diff")]
TEXT = {"material_no_11", "alpha_basic", "merchant", "design_desc", "quarter", "in_store", "cos_category", "line_planning_category",
        "cost_status", "coo", "notes"}
# '2027 COS Summary' row 5 headers (col, prefix, column)
SUM_COLS = [(2, "COS Category", "cos_category"), (3, "Merchant", "merchant"), (4, "SKU Count", "sku_count"),
            (5, "Target Cost / Concept", "n_target_or_concept"), (6, "Pre-Costed", "n_pre_costed"), (7, "Final Cost", "n_final"),
            (8, "% Final", "pct_final"), (9, "Est Wholesale Revenue", "whsl_rev"), (10, "Units", "units"),
            (11, "Cost of Prodcut", "cop_landed"), (12, "Est Gold Crown Whsl", "gc_whsl"), (13, "Est Gold Crown Units", "gc_units"),
            (14, "COS Target", "cos_target_line_plan"), (15, "2026 COS", "cos_2026"), (16, "COS- Currenly Rolling", "cos_rolling"),
            (17, "I/(D) to LY", "cos_vs_2026"), (19, "Tariffs", "tariffs_est"), (20, "Cost of Prodcut + Tari", "cop_plus_tariffs"),
            (21, "COS", "cos_incl_tariff")]
# '2027 Line Sheet' row 3 (PLM pull): header prefix -> column; people fields (engineer, art director...) deliberately not loaded
LS_COLS = {"Old Matl Num -C 1": "old_matl_num", "Product Line Sub 1 -C 2": "product_line", "Product Collection -C 3": "collection",
           "Product Priority Rank -PS 4": "priority_rank", "Consumer Long Title 11": "consumer_title",
           "Initial Display Period -CWS": "display_period", "Licensed Product (Property)": "licensed", "LSMT Season -C 20": "lsmt_season",
           "Retails Per Pack 24": "retails_per_pack", "Features 31": "features", "Comparable Product -P 32": "comparable_product",
           "Gold Crown Quantity -CWS 34": "gc_qty", "Quantity (Synced) (Colorway)": "qty_colorway",
           "Target Estimated Margin % -P": "target_margin_pct", "Target Landed Cost for Each": "target_landed",
           "Target COSV % 55": "target_cosv_pct", "Bid Quantity -P 56": "bid_qty", "Planned Number of Stores -PS": "planned_stores",
           "Planned Units Per Store -PS": "planned_units_per_store", "Packaging Direction -C 62": "pkg_direction",
           "Retail Packaging Type -C 63": "pkg_type", "Retail Packaging Type Sub 1": "pkg_type_sub", "Pre-Cost 1 -PS 65": "pre_cost_1",
           "Retail Channel -PS 66": "retail_channel", "Business -P 68": "business", "Country of Origin 69": "coo", "Pre-Cost 2 - PS 70": "pre_cost_2"}
LS_TEXT = {"old_matl_num", "product_line", "collection", "priority_rank", "consumer_title", "display_period", "licensed", "lsmt_season",
           "features", "comparable_product", "pkg_direction", "pkg_type", "pkg_type_sub", "retail_channel", "business", "coo"}


class ParseError(Exception):
    pass


def k7(x):
    m = SKU7.search(str(x or "").strip().upper())
    return m.group(1) if m else None


def clean(v):
    if isinstance(v, str):
        s = re.sub(r"\s+", " ", v).strip()
        return None if not s or s in ERR else s
    return v


def num(v):
    v = clean(v)
    if v is None or isinstance(v, (int, float)):
        return None if isinstance(v, bool) else v
    try:
        return float(str(v).replace(",", "").replace("%", ""))
    except ValueError:
        return None


def coo_code(s):
    m = re.search(r"\[([A-Z]{2})\]", s or "")
    return m.group(1) if m else None


def hdr(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


def expect(got, prefix, where):
    if not hdr(got).upper().startswith(prefix.upper()):
        raise ParseError(f"{where}: expected '{prefix}', got {hdr(got)!r}")


def parse_skus(wb):
    rows = list(wb["2027 SKU Information"].iter_rows(values_only=True))
    h = rows[6]
    for c, p, _ in SKU_COLS:
        expect(h[c], p, f"2027 SKU Information!R7C{c + 1}")
    expect(rows[4][0], "Total", "2027 SKU Information!A5")
    total = {k: num(rows[4][c]) for c, _, k in SKU_COLS if k in ("whsl_rev", "units", "fixed_total", "cop_dollars", "tariff_amt",
                                                                  "cost_plus_tariff", "gc_whsl", "gc_units")}
    recs = []
    for i, r in enumerate(rows[7:], start=8):
        sku = k7(r[0])
        if not sku:
            if any(clean(x) is not None for x in r[:12]):
                raise ParseError(f"2027 SKU Information row {i}: data without a SKU")
            continue
        rec = {}
        for c, _, k in SKU_COLS:
            rec[k] = clean(r[c]) if k in TEXT else num(r[c])
        for k in TEXT:
            if rec[k] is not None and not isinstance(rec[k], str):
                rec[k] = str(rec[k])
        rec.update({"base_sku": sku, "season_year": 2027, "source_row": i})
        recs.append(rec)
    df = pd.DataFrame(recs)
    df["has_units"] = (df["units"].fillna(0) > 0).astype(int)
    df["coo_code"] = df["coo"].map(coo_code)
    return df, total


def parse_category_tab(wb):
    rows = list(wb["2027 COS Category"].iter_rows(values_only=True))
    expect(rows[1][0], "Old Material Num", "2027 COS Category!A2"); expect(rows[1][2], "COS Category", "2027 COS Category!C2")
    return {k7(r[0]): clean(r[2]) for r in rows[2:] if k7(r[0])}


def parse_costing_tab(wb):
    rows = list(wb["2027 Costing Sheet"].iter_rows(values_only=True))
    expect(rows[2][0], "Old Matl Num", "2027 Costing Sheet!A3")
    return {k7(r[0]): (num(r[1]), num(r[2])) for r in rows[3:] if k7(r[0]) and num(r[1]) is not None}


def parse_summary(wb):
    ws = wb["2027 COS Summary"]
    rows = list(ws.iter_rows(values_only=True))
    h = rows[4]
    for c, p, _ in SUM_COLS:
        expect(h[c], p, f"2027 COS Summary!R5C{c + 1}")
    m = re.search(r"Updated (\d+)\.(\d+)\.(\d{4})", hdr(rows[2][2]))
    as_of = datetime.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat() if m else None
    recs, seg = [], None
    for i, r in enumerate(rows[5:], start=6):
        if clean(r[1]):
            seg = clean(r[1])
        cat = clean(r[2])
        if not cat:
            continue
        if cat.lower().startswith("grand total"):
            rec = {k: (num(r[c]) if k not in ("cos_category", "merchant") else None) for c, _, k in SUM_COLS}
            rec.update({"cos_category": "Grand Total", "segment": "Total", "source_row": i})
            recs.append(rec)
            tgt = {"cos_target_ex_tariff": num(rows[i][16]), "cos_target_incl_tariff": num(rows[i][21])}  # row below Grand Total: 'Target' label in P / U
            break
        rec = {k: (clean(r[c]) if k in ("cos_category", "merchant") else num(r[c])) for c, _, k in SUM_COLS}
        rec.update({"segment": "Core" if seg and seg.lower().startswith("core") else "Non Core", "source_row": i})
        recs.append(rec)
    df = pd.DataFrame(recs)
    df["as_of"] = as_of
    excl = " ".join(hdr(x) for r in rows[i:] for x in r if x and "exclude" in hdr(x).lower())
    return df, tgt, excl


def parse_line_sheet(wb):
    rows = list(wb["2027 Line Sheet"].iter_rows(values_only=True))
    h = [hdr(x) for x in rows[2]]
    idx = {}
    for pre, col in LS_COLS.items():
        hit = [i for i, x in enumerate(h) if x.startswith(pre)]
        if not hit:
            raise ParseError(f"2027 Line Sheet: missing column '{pre}'")
        idx[col] = hit[-1] if col in ("target_landed",) else hit[0]  # colorway twin is the 2nd 'Target Landed'
    recs = []
    for i, r in enumerate(rows[3:], start=4):
        sku = k7(r[idx["old_matl_num"]])
        if not sku:
            continue
        rec = {c: (clean(r[j]) if c in LS_TEXT else num(r[j])) for c, j in idx.items()}
        for c in LS_TEXT:
            if rec[c] is not None and not isinstance(rec[c], str):
                rec[c] = str(rec[c])
        rec.update({"base_sku": sku, "season_year": 2027, "source_row": i})
        recs.append(rec)
    df = pd.DataFrame(recs)
    df["coo_code"] = df["coo"].map(coo_code)
    return df


def parse_assumptions(wb):
    out = []
    t = list(wb["Tariff %"].iter_rows(values_only=True))
    for r in t[2:]:
        if clean(r[0]) and num(r[1]) is not None:
            out.append({"key": "tariff_pct", "item": clean(r[0]), "value": num(r[1]), "note": f"Tariff % tab ({clean(t[0][0])}); "
                        f"2026 current {num(r[1])}; scenario columns {num(r[3])} / {num(r[5])}", "coo_code": coo_code(clean(r[0]))})
            if num(r[5]) is not None:
                out.append({"key": "tariff_pct_scenario_low", "item": clean(r[0]), "value": num(r[5]),
                            "note": "Tariff % tab: lower-tariff scenario column (unlabelled on the sheet)", "coo_code": coo_code(clean(r[0]))})
    for r in wb["Prelim Plans Notes"].iter_rows(values_only=True):
        s = clean(r[0])
        if s and s.startswith("•"):
            out.append({"key": "prelim_plan_note", "item": None, "value": None, "note": s.lstrip("• "), "coo_code": None})
    return out


# ---------------- snapshot images (vision) ----------------
SNAP_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["is_cos_summary_table", "updated_date", "header_text", "rows", "grand_total", "cos_target_ex_tariff", "cos_target_incl_tariff", "footnote"],
    "properties": {
        "is_cos_summary_table": {"type": "boolean"},
        "updated_date": {"type": ["string", "null"], "description": "the 'Updated M.D.YYYY' date in the header, as YYYY-MM-DD"},
        "header_text": {"type": ["string", "null"], "description": "the full 'Updated ...' line exactly as printed, including any words after the date"},
        "rows": {"type": "array", "items": {"$ref": "#/$defs/row"}},
        "grand_total": {"anyOf": [{"$ref": "#/$defs/row"}, {"type": "null"}]},
        "cos_target_ex_tariff": {"type": ["number", "null"]}, "cos_target_incl_tariff": {"type": ["number", "null"]},
        "footnote": {"type": ["string", "null"]}},
    "$defs": {"row": {"type": "object", "additionalProperties": False,
                      "required": ["segment", "cos_category", "merchant", "sku_count", "n_target_or_concept", "n_pre_costed", "n_final",
                                   "pct_final", "whsl_rev", "units", "cop_landed", "cos_target_line_plan", "cos_2026", "cos_rolling",
                                   "tariffs_est", "cop_plus_tariffs", "cos_incl_tariff"],
                      "properties": {"segment": {"type": ["string", "null"]}, "cos_category": {"type": "string"},
                                     "merchant": {"type": ["string", "null"]},
                                     **{k: {"type": ["number", "null"]} for k in
                                        ["sku_count", "n_target_or_concept", "n_pre_costed", "n_final", "pct_final", "whsl_rev", "units",
                                         "cop_landed", "cos_target_line_plan", "cos_2026", "cos_rolling", "tariffs_est",
                                         "cop_plus_tariffs", "cos_incl_tariff"]}}}}}
SNAP_SYSTEM = ("You transcribe a screenshot of Hallmark's '2027 Keepsakes COS Tracker' summary table exactly. One row per COS "
               "category in table order (segment = 'Core' or 'Non Core' from the left band), then the Grand Total row separately. "
               "Numbers as plain numbers: $ without symbols/commas, percentages as fractions (33% -> 0.33), '-' or blank -> null. "
               "Columns that are absent in this version of the table -> null. Do not compute or infer values. If the image is not that "
               "table, set is_cos_summary_table false and leave rows empty.")


def snapshot_images():
    """xl/media images anchored on 'Record Keeping' and 'Prelim Plans Notes' (sheet -> drawing -> image, in anchor-row order)."""
    z = zipfile.ZipFile(SRC)
    wbx, rels = z.read("xl/workbook.xml").decode(), z.read("xl/_rels/workbook.xml.rels").decode()
    rid = {a: b for a, b in re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels)}
    rid.update({b: a for a, b in re.findall(r'Target="([^"]+)"[^>]*Id="(rId\d+)"', rels)})
    out = []
    for name, r in re.findall(r'<sheet name="([^"]+)" sheetId="\d+"(?: state="\w+")? r:id="(rId\d+)"', wbx):
        if name not in ("Record Keeping", "Prelim Plans Notes"):
            continue
        sp = "xl/" + rid[r].split("xl/")[-1].lstrip("/")
        for dr in re.findall(r"drawings/(drawing\d+\.xml)", z.read(sp.replace("worksheets/", "worksheets/_rels/") + ".rels").decode()):
            dmap = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="\.\./media/([^"]+)"', z.read(f"xl/drawings/_rels/{dr}.rels").decode()))
            for _, row, emb in re.findall(r"<xdr:from><xdr:col>(\d+)</xdr:col>.*?<xdr:row>(\d+)</xdr:row>.*?r:embed=\"(rId\d+)\"",
                                          z.read(f"xl/drawings/{dr}").decode(), re.S):
                out.append({"sheet": name, "anchor_row": int(row) + 1, "image": dmap[emb], "bytes": z.read("xl/media/" + dmap[emb])})
    return out


def extract_snapshots():
    have = {}
    if os.path.exists(CACHE):
        have = {json.loads(l)["image"]: json.loads(l) for l in open(CACHE, encoding="utf-8") if l.strip()}
    todo = [i for i in snapshot_images() if i["image"] not in have]
    if todo:
        from openai import OpenAI
        from azure.identity import AzureCliCredential, get_bearer_token_provider
        client = OpenAI(base_url=f"https://{FDRY}.openai.azure.com/openai/v1/", timeout=180,
                        api_key=get_bearer_token_provider(AzureCliCredential(), "https://cognitiveservices.azure.com/.default"))
        for it in todo:
            b64 = base64.b64encode(it["bytes"]).decode()
            r = client.chat.completions.create(
                model=DEP, messages=[{"role": "system", "content": SNAP_SYSTEM},
                                     {"role": "user", "content": [{"type": "text", "text": "Transcribe this table."},
                                                                  {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64, "detail": "high"}}]}],
                response_format={"type": "json_schema", "json_schema": {"name": "cos_snapshot", "strict": True, "schema": SNAP_SCHEMA}},
                max_completion_tokens=8000)
            a, u = json.loads(r.choices[0].message.content), r.usage
            rec = {"image": it["image"], "sheet": it["sheet"], "anchor_row": it["anchor_row"], **a, "model": r.model}
            open(CACHE, "a", encoding="utf-8").write(json.dumps(rec) + "\n")
            open(LEDGER, "a", encoding="utf-8").write(json.dumps({"ts": time.time(), "job": "tracker27_snapshots", "model": DEP,
                                                                  "tokens_in": u.prompt_tokens, "tokens_out": u.completion_tokens,
                                                                  "usd": round((u.prompt_tokens * PRICE_IN + u.completion_tokens * PRICE_OUT) / 1e6, 5)}) + "\n")
            have[it["image"]] = rec
            print("snapshot", it["image"], it["sheet"], a.get("updated_date"), len(a.get("rows", [])), "rows")
    return list(have.values())


def validate_snapshot(s):
    """Rows must add up to the image's own grand total (SKU count exact, $ within 0.5%), and rolling COS = COP / revenue."""
    g, rows = s.get("grand_total") or {}, s.get("rows") or []
    if not s.get("is_cos_summary_table") or not rows or not g:
        return False, "not a COS summary table"
    probs = []
    if g.get("sku_count") is not None and abs(sum(r["sku_count"] or 0 for r in rows) - g["sku_count"]) > 0.5:
        probs.append(f"sku_count {sum(r['sku_count'] or 0 for r in rows)} != {g['sku_count']}")
    for k in ("whsl_rev", "cop_landed"):
        tot = sum(r[k] or 0 for r in rows)
        if g.get(k) and abs(tot - g[k]) > 0.005 * g[k]:
            probs.append(f"{k} {tot:,.0f} != {g[k]:,.0f}")
    if g.get("whsl_rev") and g.get("cop_landed") and g.get("cos_rolling") and abs(g["cop_landed"] / g["whsl_rev"] - g["cos_rolling"]) > 0.006:
        probs.append("grand-total COS != COP / revenue")
    return not probs, "; ".join(probs) or "ok"


def build():
    import openpyxl
    wb = openpyxl.load_workbook(SRC, data_only=True)
    skus, total = parse_skus(wb)
    cat_tab = parse_category_tab(wb)
    costing = parse_costing_tab(wb)
    summ, targets, excl = parse_summary(wb)
    ls = parse_line_sheet(wb)
    assum = parse_assumptions(wb)
    assum += [{"key": "cos_target", "item": "ex_tariff", "value": targets["cos_target_ex_tariff"], "note": "2027 COS Summary target", "coo_code": None},
              {"key": "cos_target", "item": "incl_tariff", "value": targets["cos_target_incl_tariff"], "note": "2027 COS Summary target", "coo_code": None},
              {"key": "summary_exclusions", "item": None, "value": None, "note": excl, "coo_code": None}]
    snaps, srows, sval = extract_snapshots(), [], []
    rk = sorted((s for s in snaps if s["sheet"] == "Record Keeping"), key=lambda s: s["anchor_row"])
    seq = {s["image"]: i for i, s in enumerate(rk, 1)}  # Record Keeping is pasted top to bottom in time order'
    for s in snaps:
        ok, why = validate_snapshot(s)
        sval.append({"image": s["image"], "sheet": s["sheet"], "updated_date": s.get("updated_date"), "rows": len(s.get("rows") or []),
                     "validated": ok, "why": why})
        if not ok:
            continue
        for r in (s["rows"] or []) + [dict(s["grand_total"], cos_category="Grand Total", segment="Total", merchant=None)]:
            srows.append({**r, "as_of": s["updated_date"], "header_text": s.get("header_text"), "snapshot_seq": seq.get(s["image"]),
                          "image": s["image"], "source_tab": s["sheet"],
                          "cos_target_ex_tariff_total": s.get("cos_target_ex_tariff")})
    snap = pd.DataFrame(srows)
    dup = skus[skus.duplicated("base_sku", keep=False)]
    if len(dup):
        raise ParseError(f"duplicate SKUs on 2027 SKU Information: {sorted(dup.base_sku.unique())[:10]}")
    for df, src in ((skus, FNAME), (summ, FNAME), (ls, FNAME), (snap, FNAME)):
        df["source_file"], df["snapshot"] = src, SNAPSHOT
    a = pd.DataFrame(assum); a["source_file"], a["snapshot"] = FNAME, SNAPSHOT
    dfs = {"fact_sku_cost_2027": skus, "ref_cos_category_2027": summ, "dim_line_sheet_2027": ls,
           "fact_cos_tracker_2027_snapshot": snap, "ref_tracker_2027_assumption": a}
    for name, d in dfs.items():
        for c in d.columns:
            if c in ("season_year", "source_row", "has_units", "anchor_row", "snapshot_seq"):
                d[c] = pd.to_numeric(d[c]).round().astype("Int64")
            elif d[c].dtype == object:
                d[c] = d[c].astype("string")
        d.to_parquet(os.path.join(OUT, f"{name}.parquet"), index=False)
        print(f"wrote {name}: {len(d)} rows")
    parse = {"sku_tab_total_row": total, "cos_category_tab": {"skus": len(cat_tab),
             "eq_sku_tab": int(sum(1 for r in skus.itertuples() if cat_tab.get(r.base_sku) == r.cos_category)),
             "sku_rows": len(skus)},
             "costing_tab": {"skus": len(costing), "fixed_eq": int(sum(1 for r in skus.itertuples() if r.base_sku in costing
                                                                       and abs((costing[r.base_sku][0] or 0) - (r.fixed_total or 0)) < 1)),
                             "var_eq": int(sum(1 for r in skus.itertuples() if r.base_sku in costing
                                               and abs((costing[r.base_sku][1] or 0) - (r.var_cost or 0)) < 0.005)),
                             "in_sku_tab": int(sum(1 for r in skus.itertuples() if r.base_sku in costing))},
             "snapshots": sval, "summary_as_of": summ["as_of"].iloc[0]}
    return dfs, parse


def tieouts(cur, parse=None):
    q = lambda s: [tuple(r) for r in cur.execute(s).fetchall()]
    t = {"parse": parse} if parse else {}
    s = q("""SELECT COUNT(*), SUM(has_units), SUM(whsl_rev), SUM(units), SUM(fixed_total), SUM(cop_dollars), SUM(tariff_amt),
                    SUM(cop_dollars) / SUM(whsl_rev), SUM(cost_plus_tariff) / SUM(whsl_rev) FROM dbo.fact_sku_cost_2027""")[0]
    t["skus"] = dict(zip(["rows", "with_units", "whsl_rev", "units", "fixed_total", "cop", "tariff", "cos_ex", "cos_incl"], s))
    # category roll-up vs the Summary tab (categories present on both)
    sk = {r[0]: r[1:] for r in q("""SELECT cos_category, COUNT(*), SUM(whsl_rev), SUM(cop_dollars) FROM dbo.fact_sku_cost_2027
                                   GROUP BY cos_category""")}
    sm = {r[0]: r[1:] for r in q("""SELECT cos_category, sku_count, whsl_rev, cop_landed FROM dbo.ref_cos_category_2027
                                   WHERE cos_category <> 'Grand Total'""")}
    cmp_ = {c: {"summary": [round(x or 0, 2) for x in sm[c]], "skus": [round(x or 0, 2) for x in sk.get(c, (0, 0, 0))]} for c in sm}
    t["category_rollup"] = cmp_
    t["categories_rev_within_1usd"] = sum(1 for c, v in cmp_.items() if abs(v["summary"][1] - v["skus"][1]) <= 1)
    t["categories_cop_within_1usd"] = sum(1 for c, v in cmp_.items() if abs(v["summary"][2] - v["skus"][2]) <= 1)
    t["categories_on_summary"] = len(cmp_)
    t["categories_only_on_skus"] = {c: [round(x or 0) for x in v] for c, v in sk.items() if c not in sm}
    g = q("SELECT whsl_rev, cop_landed, cos_rolling, cos_target_line_plan, sku_count FROM dbo.ref_cos_category_2027 WHERE cos_category = 'Grand Total'")[0]
    t["summary_grand_total"] = dict(zip(["whsl_rev", "cop", "cos_rolling", "cos_target", "sku_count"], g))
    ins = [sk[c] for c in sm if c in sk]
    t["skus_in_summary_categories"] = {"skus": sum(x[0] for x in ins), "whsl_rev": sum(x[1] or 0 for x in ins), "cop": sum(x[2] or 0 for x in ins)}
    t["excluded_from_summary"] = {"skus": sum(v[0] for c, v in sk.items() if c not in sm),
                                  "whsl_rev": sum(v[1] or 0 for c, v in sk.items() if c not in sm)}
    # vs the 9/28 quantity workbook and the 11/30 PLM line sheet
    r = q("""SELECT COUNT(*), SUM(CASE WHEN c.base_sku IS NOT NULL THEN 1 ELSE 0 END),
               SUM(CASE WHEN ABS(c.fixed_total - f.fixed_total) < 1 THEN 1 ELSE 0 END),
               SUM(CASE WHEN ABS(c.var_cost - f.var_cost) < 0.005 THEN 1 ELSE 0 END),
               SUM(CASE WHEN ABS(c.units - f.qty_latest) < 0.5 THEN 1 ELSE 0 END)
             FROM dbo.fact_qty_2027 f LEFT JOIN dbo.fact_sku_cost_2027 c ON c.base_sku = f.base_sku""")[0]
    t["vs_fact_qty_2027"] = dict(zip(["qty_rows", "in_tracker", "fixed_eq", "var_eq", "units_eq_qty_latest"], r))
    r = q("""SELECT COUNT(*), SUM(CASE WHEN p.base_sku IS NOT NULL THEN 1 ELSE 0 END),
               SUM(CASE WHEN ABS(p.fixed_total - c.fixed_total) < 1 THEN 1 ELSE 0 END),
               SUM(CASE WHEN p.coo = c.coo THEN 1 ELSE 0 END)
             FROM dbo.fact_sku_cost_2027 c LEFT JOIN dbo.fact_plm_line p ON p.base_sku = c.base_sku AND p.season_year = 2027
             WHERE c.has_units = 1""")[0]
    t["vs_fact_plm_line_2027"] = dict(zip(["tracker_with_units", "in_plm", "fixed_eq", "coo_eq"], r))
    r = q("""SELECT COUNT(*), SUM(CASE WHEN l.base_sku IS NOT NULL THEN 1 ELSE 0 END), SUM(CASE WHEN l.coo = c.coo THEN 1 ELSE 0 END)
             FROM dbo.fact_sku_cost_2027 c LEFT JOIN dbo.dim_line_sheet_2027 l ON l.base_sku = c.base_sku""")[0]
    t["vs_line_sheet"] = dict(zip(["skus", "on_line_sheet", "coo_eq"], r))
    t["snapshots"] = q("""SELECT as_of, COUNT(*) - 1, MAX(CASE WHEN cos_category = 'Grand Total' THEN cos_rolling END),
                                 MAX(CASE WHEN cos_category = 'Grand Total' THEN pct_final END)
                          FROM dbo.fact_cos_tracker_2027_snapshot GROUP BY as_of ORDER BY as_of""")
    p = (parse or {})
    tot = p.get("sku_tab_total_row") or {}
    sv = p.get("snapshots") or []
    checks = {
        "sku_rows_sum_to_total_row": bool(tot) and abs(t["skus"]["whsl_rev"] - tot["whsl_rev"]) < 1 and abs(t["skus"]["cop"] - tot["cop_dollars"]) < 1
                                     and abs(t["skus"]["units"] - tot["units"]) < 0.5 and abs(t["skus"]["tariff"] - tot["tariff_amt"]) < 1,
        "cos_category_tab_eq_sku_tab": not p or p["cos_category_tab"]["eq_sku_tab"] >= 0.95 * p["cos_category_tab"]["sku_rows"],
        "summary_categories_tie_rev": t["categories_rev_within_1usd"] >= t["categories_on_summary"] - 2,
        "summary_categories_tie_cop": t["categories_cop_within_1usd"] >= t["categories_on_summary"] - 2,
        # Summary grand total = the SKUs in its categories; the rest (Club Membership, Vault, Regional, Mini Accessories, #N/A, 0)
        # is excluded by Hallmark (footnote) and must be exactly the remainder of the SKU tab
        "summary_grand_total_eq_its_categories": t["skus_in_summary_categories"]["skus"] == t["summary_grand_total"]["sku_count"]
            and abs(t["skus_in_summary_categories"]["whsl_rev"] - t["summary_grand_total"]["whsl_rev"]) < 5,
        "excluded_plus_included_eq_sku_tab": t["skus_in_summary_categories"]["skus"] + t["excluded_from_summary"]["skus"] == t["skus"]["rows"],
        "costing_tab_fixed_ge_95pct": not p or p["costing_tab"]["fixed_eq"] >= 0.95 * p["costing_tab"]["in_sku_tab"],
        "fact_qty_2027_in_tracker_ge_95pct": t["vs_fact_qty_2027"]["in_tracker"] >= 0.95 * t["vs_fact_qty_2027"]["qty_rows"],
        "snapshots_validated_ge_6": sum(1 for s in sv if s["validated"]) >= 6 if sv else True,
    }
    t["checks"], t["pass"] = checks, all(checks.values())
    return t


def publish():
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("curated")
    for p in [os.path.join(OUT, f"{t}.parquet") for t in TABLES] + [os.path.join(OUT, "tracker27_tieouts.json"),
                                                                     os.path.join(os.path.dirname(__file__), "DATA_DICTIONARY.md")]:
        with open(p, "rb") as f:
            cc.upload_blob(f"v1/{os.path.basename(p)}", f, overwrite=True, metadata={"snapshot": SNAPSHOT})
        print("curated/v1/" + os.path.basename(p))


def default(o):
    return int(o) if hasattr(o, "__int__") and not isinstance(o, float) else (float(o) if hasattr(o, "__float__") else str(o))


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "publish":
        publish(); sys.exit(0)
    parse = None
    if arg == "run":
        try:
            _, parse = build()
        except ParseError as e:
            print("PARSE FAILURE:", e); sys.exit(1)
        con = L.connect(); cur = con.cursor()
        for t in TABLES:
            L.load_table(cur, t); con.commit()
    else:
        con = L.connect(); cur = con.cursor()
        prev = os.path.join(OUT, "tracker27_tieouts.json")
        parse = json.load(open(prev)).get("parse") if os.path.exists(prev) else None
    t = tieouts(cur, parse)
    t["run_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(t, open(os.path.join(OUT, "tracker27_tieouts.json"), "w"), indent=1, default=default)
    print(json.dumps({k: v for k, v in t.items() if k != "category_rollup"}, indent=1, default=default))
    sys.exit(0 if t["pass"] else 1)
