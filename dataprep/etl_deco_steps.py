"""Deco-steps ETL: 12/02 delivery "Deco Steps Data" (H.K. deco & assembly step logs, sale years 2024-2026) -> Parquet + SQL.

Source: data\\raw\\Keepsake COS AI Data Docs 2026-12-02\\Deco Steps Data\\*.xls (Blob raw/2026-12-02-plm-qty-deco/Deco Steps Data/).
Hallmark H.K. keeps one workbook per sale year, as of end of February. Tab "ALL" holds one row per vendor quote summary in
the same column layout as the Data sheet of the Deco Plastic Vendor Quote Form (fact_vendor_quote), across every vendor.
"by Deco Step" is the same rows re-sorted (checked: same SKU set); "Chart - Average ..." tabs are Hallmark's monitoring KPI
(average deco steps / injection parts by retail-price band vs a target); the dated tabs are working SKU lists (not loaded).
The delivery also held "(sale year 2025)[34].xls": cell-for-cell identical to the 2025 file (only the last-saved-by user
differs), so it is not copied or loaded.
Writes:
  data\\curated\\fact_deco_quote.parquet     one row per quote line on the ALL tab (re-quotes kept; is_latest = 1 picks one)
  data\\curated\\ref_deco_step_kpi.parquet   one row per file x metric x retail-price band x year on the chart tabs
  data\\curated\\deco_tieouts.json
and drops + recreates both tables in Azure SQL (dbo, explore tier; not granted to keepsakes_reader / keepsakes_verifier).
Exit 1 on a parse-consistency or tie-out failure.

  set KEEPSAKES_DATA_ROOT=<folder holding data\\>   # when data\\ (gitignored) lives outside the repo
  python dataprep\\etl_deco_steps.py          # parse + load + tie-outs
  python dataprep\\etl_deco_steps.py check    # tie-outs against SQL only
  python dataprep\\etl_deco_steps.py publish  # Parquet + deco_tieouts.json + DATA_DICTIONARY.md -> Blob curated/v1
Parser traps: xlrd returns error cells (#DIV/0! = 7, #N/A = 42) as ints, so cells are read by type; dates are Excel serials
or text in either m/d/Y or d/m/Y; item numbers carry notes ("QXV1274 (M#101,2019, QXI3749)", "QGO 2574 Guitar MAGIC");
retail price is in cents; the 2024 layout lacks the blank column after "# of injection parts", so columns map by header.
"""
import datetime, json, os, re, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L  # noqa: E402

DELIVERY = "Keepsake COS AI Data Docs 2026-12-02"
SRC = os.path.join(L.DATA_ROOT, "data", "raw", DELIVERY, "Deco Steps Data")
OUT = L.CUR
FILES = {2024: ("Deco steps - as of FEB 29, 2024  (sale year 2024).xls", "2024-02-29"),
         2025: ("Deco steps and injection parts - as of Feb 28, 2025  (sale year 2025).xls", "2025-02-28"),
         2026: ("Deco steps and injection parts - as of FEB 28, 2026  (sale year 2026).xls", "2026-02-28")}
TABLES = ["fact_deco_quote", "ref_deco_step_kpi"]
SKU = re.compile(r"([A-Z]{3})\s?(\d{4})")
# header (row 2, or row 1 for A-F) -> column; first occurrence wins ("Vendor unit cost" appears 3x, only the first is filled)
HDR = {
    "Date": "quote_date_raw", "Item number": "item_number_raw", "Description": "design_desc", "Supplier": "vendor",
    "Retail Price": "retail_price_cents", "LQ": "life_qty", "Total # of mold": "n_molds", "# of injection parts": "n_injection_parts",
    "Ave. cycle time (seconds)": "avg_cycle_time_s", "Total mold cost (us)": "mold_cost_usd", "ABS": "resin_abs_usd_kg",
    "HIPS": "resin_hips_usd_kg", "SAN": "resin_san_usd_kg", "GPPS": "resin_gpps_usd_kg", "FS": "steps_freehand",
    "PM": "steps_plate_mask", "CM": "steps_clamp_mask", "T": "steps_tampo", "A": "steps_antique", "HP": "steps_hand_paint",
    "Actual per BOB": "deco_steps", "Actual Deco steps": "deco_steps",
    "TTL deco step x LQ - PER BOB": "deco_steps_x_lq", "Deco step x LQ": "deco_steps_x_lq",
    "Total resin": "resin_pp", "Molding": "molding_pp", "Molding per shot": "molding_per_shot", "Trimming": "trimming_pp",
    "Paint": "paint_pp", "Paint per step": "paint_per_step", "Deco Labor": "deco_labor_pp",
    "Deco Labor per step": "deco_labor_per_step", "Overall Deco cost per step": "deco_cost_per_step",
    "Assy Labor": "assy_labor_pp", "Assy steps": "assy_steps", "Components": "components_pp", "PCBA cost": "pcba_pp",
    "PCBA Assy": "pcba_assy_pp", "Total basic": "total_basic_pp", "OH & Profit %": "ohp_pct", "Vendor unit cost": "vendor_unit_cost",
    "Assy Labor / Step": "assy_labor_per_step", "Packaging Cost": "packaging_pp",
    "Deco steps (standard)": "deco_steps_std", "Decorating Labor (standard)": "deco_labor_std_pp",
    "AverageDeco cost per step (standard)": "deco_labor_per_step_std", "Deco steps (non-standard)": "deco_steps_nonstd",
    "Decorating Labor (non-standard)": "deco_labor_nonstd_pp", "AverageDeco cost per step (non-standard)": "deco_labor_per_step_nonstd",
    "Number of Assembly step: (Standard)": "assy_steps_std", "Assembly Labor (standard)": "assy_labor_std_pp",
    "Average assmbly cost (standard)": "assy_labor_per_step_std", "Number of Assembly step: (non- standard)": "assy_steps_nonstd",
    "Assembly Labor (non-standard)": "assy_labor_nonstd_pp", "Average assmbly cost (non-standard)": "assy_labor_per_step_nonstd",
}
TEXT = {"quote_date_raw", "item_number_raw", "design_desc", "vendor"}
# vendor name on the log -> supplier code used in the sales files (fact_sales_season.supplier_code); checked in tie-outs
VENDOR_CODE = {"Mona": "MN", "Forward Freeland": "FF", "Jetta": "JT", "Right Source MFG LTD.": "RS", "Apex": "AP",
               "Minimax": "MM", "Success": "SUC", "Handsome (CMI)": "HS", "Wan Ho Holding Inc.": "WH", "BMA Technologies Ltd": "BMA"}
# Hallmark's chart bands (retail price in cents, labels as printed): the labels skip $10.00-12.49, which the chart counts in
# "1250 to 1600" (reproduces the chart's SKU counts exactly, tie-out)
BANDS = [("Below 1000", 0, 999), ("1250 to 1600", 1000, 1649), ("1650 to 2000", 1650, 2049), ("Above 2000", 2050, 10 ** 9)]
INT_COLS = ["season_year", "life_qty", "n_molds", "n_injection_parts", "steps_freehand", "steps_plate_mask", "steps_clamp_mask",
            "steps_tampo", "steps_antique", "steps_hand_paint", "deco_steps", "deco_steps_x_lq", "assy_steps", "deco_steps_std",
            "deco_steps_nonstd", "assy_steps_std", "assy_steps_nonstd", "quote_seq", "n_quotes", "is_latest", "in_hk_chart", "source_row",
            "retail_price_cents", "year", "n_skus"]


class ParseError(Exception):
    pass


def xlrd_mod():
    import xlrd
    return xlrd


def cell(s, r, c):
    xlrd = xlrd_mod()
    if c >= s.ncols:
        return None
    t, v = s.cell_type(r, c), s.cell_value(r, c)
    if t in (xlrd.XL_CELL_ERROR, xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if t == xlrd.XL_CELL_TEXT:
        v = re.sub(r"\s+", " ", v).strip()
        return v or None
    return v


def num(v):
    if v is None or isinstance(v, float):
        return v
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def parse_date(v, wb):
    """-> (iso date or None, how)."""
    if isinstance(v, float) and v > 30000:
        return xlrd_mod().xldate_as_datetime(v, wb.datemode).date().isoformat(), "excel"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v or "").strip())
    if not m:
        return None, ("blank" if v in (None, "") else "unparsed")
    a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        if a > 12:
            return datetime.date(y, b, a).isoformat(), "text_dmy"
        if b > 12:
            return datetime.date(y, a, b).isoformat(), "text_mdy"
        return datetime.date(y, a, b).isoformat(), "text_mdy_ambiguous"
    except ValueError:
        return None, "invalid"  # e.g. 31/4/2024


def base_sku(item, desc):
    for s in (item, desc):
        if isinstance(s, str):
            m = SKU.search(s.upper())
            if m:
                return m.group(1) + m.group(2)
    return None


def colmap(s, fname):
    cols = {}
    for c in range(s.ncols):
        h = cell(s, 1, c) or cell(s, 0, c)
        h = str(h).strip() if h is not None else None
        if h in HDR and HDR[h] not in cols:
            cols[HDR[h]] = c
    need = set(HDR.values()) - set(cols)
    if need:
        raise ParseError(f"{fname} ALL: missing columns {sorted(need)}")
    return cols


def bds_index(wb, fname):
    """'by Deco Step' = the same quote rows re-sorted (Hallmark's charts read it). SKU -> row, only for SKUs listed once."""
    b = wb.sheet_by_name("by Deco Step")
    cb = colmap(b, fname)
    cut = next((r for r in range(b.nrows) if "not include" in str(cell(b, r, 1) or "").lower()), b.nrows)
    rows, charted = {}, set()
    for r in range(2, b.nrows):
        sku = base_sku(str(cell(b, r, cb["item_number_raw"]) or ""), str(cell(b, r, cb["design_desc"]) or ""))
        if sku:
            rows.setdefault(sku, []).append(r)
            if r < cut:
                charted.add(sku)
    return b, cb, {k: v[0] for k, v in rows.items() if len(v) == 1}, charted


def parse_quotes(year, fname, snap):
    xlrd = xlrd_mod()
    wb = xlrd.open_workbook(os.path.join(SRC, fname))
    s = wb.sheet_by_name("ALL")
    cols = colmap(s, fname)
    b, cb, bidx, charted = bds_index(wb, fname)
    extra_vuc = [c for c in range(s.ncols) if str(cell(s, 1, c) or "").strip() == "Vendor unit cost"][1:]
    rows, skipped, filled = [], [], 0
    for r in range(2, s.nrows):
        rec = {k: cell(s, r, c) for k, c in cols.items()}
        if not any(rec[k] is not None for k in ("item_number_raw", "design_desc", "vendor")):
            continue
        sku = base_sku(None if rec["item_number_raw"] is None else str(rec["item_number_raw"]), rec["design_desc"])
        for k, c in cols.items():
            # error cell on ALL (e.g. #REF!) but a number on 'by Deco Step' for the same single-listed SKU
            if k not in TEXT and s.cell_type(r, c) == xlrd.XL_CELL_ERROR and sku in bidx \
                    and b.cell_type(bidx[sku], cb[k]) == xlrd.XL_CELL_NUMBER:
                rec[k] = b.cell_value(bidx[sku], cb[k]); filled += 1
        for k in rec:
            if k not in TEXT:
                rec[k] = num(rec[k])
        raw = rec["quote_date_raw"]
        rec["quote_date"], rec["quote_date_parse"] = parse_date(raw, wb)
        rec["quote_date_raw"] = None if raw is None else (str(raw) if not isinstance(raw, float) else str(int(raw)))
        rec["item_number_raw"] = None if rec["item_number_raw"] is None else str(rec["item_number_raw"])
        if not sku:
            skipped.append({"row": r + 1, "item": rec["item_number_raw"], "desc": rec["design_desc"]}); continue
        if any(cell(s, r, c) not in (None, "") for c in extra_vuc):
            raise ParseError(f"{fname} row {r + 1}: 2nd/3rd 'Vendor unit cost' column is filled")
        rec.update({"base_sku": sku, "season_year": year, "in_hk_chart": int(sku in charted), "source_row": r + 1,
                    "source_file": fname, "snapshot": snap})
        rows.append(rec)
    return rows, skipped, filled


def parse_kpi(year, fname, snap):
    wb = xlrd_mod().open_workbook(os.path.join(SRC, fname))
    out = []
    for sn in wb.sheet_names():
        if not sn.startswith("Chart"):
            continue
        s = wb.sheet_by_name(sn)
        metric = "injection_parts" if "injection" in sn.lower() else "deco_steps"
        hdr = [cell(s, 1, c) for c in range(s.ncols)]  # ['', ' ', 'YYYY Weighted', 'YYYY Average', 'YYYY-1 Average', 'Target', YYYY, YYYY-1]
        cur, prev = int(str(hdr[3]).split()[0]), int(str(hdr[4]).split()[0])
        if cur != year:
            raise ParseError(f"{fname} {sn}: chart year {cur} != sale year {year}")
        for r in range(2, s.nrows):
            band = (cell(s, r, 1) or "").strip()
            if not band or band.startswith("Total"):
                continue
            band = "All" if band == "Average" else band
            for y, ca, cn in ((cur, 3, 6), (prev, 4, 7)):
                n = cell(s, r, cn)
                out.append({"source_file": fname, "snapshot": snap, "metric": metric, "price_band": band, "year": y,
                            "avg_value": num(cell(s, r, ca)), "weighted_avg_value": num(cell(s, r, 2)) if (band == "All" and y == cur) else None,
                            "n_skus": num(n) if not isinstance(n, str) else None, "target": num(cell(s, r, 5))})
        tot = next((r for r in range(s.nrows) if str(cell(s, r, 1) or "").startswith("Total")), None)
        if tot is not None:
            for y, cn in ((cur, 6), (prev, 7)):
                next(x for x in out if x["metric"] == metric and x["price_band"] == "All" and x["year"] == y
                     and x["source_file"] == fname)["n_skus"] = num(cell(s, tot, cn))
    return out


def build():
    rows, skipped, kpi, problems, filled = [], {}, [], [], {}
    for y, (f, snap) in FILES.items():
        try:
            r, sk, fl = parse_quotes(y, f, snap)
            rows += r; skipped[y] = sk; filled[y] = fl; kpi += parse_kpi(y, f, snap)
        except ParseError as e:
            problems.append(str(e))
    if problems:
        print("PARSE FAILURES:", *problems, sep="\n  "); return None
    df = pd.DataFrame(rows)
    df["vendor_code"] = df["vendor"].map(VENDOR_CODE)
    df["retail_price_cents"] = df["retail_price_cents"]
    df["retail_price_usd"] = (df["retail_price_cents"] / 100).round(2)
    df["price_band_hk"] = df["retail_price_cents"].map(
        lambda p: next((b for b, lo, hi in BANDS if p is not None and lo <= p <= hi), None) if pd.notna(p) else None)
    df["deco_cost_pp"] = (df["paint_pp"].fillna(0) + df["deco_labor_pp"].fillna(0)).round(5)
    df["deco_share_of_vuc"] = (df["deco_cost_pp"] / df["vendor_unit_cost"]).where(df["vendor_unit_cost"] > 0).round(4)
    itemized = ["resin_pp", "molding_pp", "trimming_pp", "paint_pp", "deco_labor_pp", "assy_labor_pp", "components_pp",
                "pcba_pp", "pcba_assy_pp"]
    df["other_basic_pp"] = (df["total_basic_pp"] - df[itemized].fillna(0).sum(axis=1)).where(df["total_basic_pp"] > 0).round(5)
    # re-quotes: latest date wins, then the lower row on the sheet
    df["_d"] = pd.to_datetime(df["quote_date"])
    df = df.sort_values(["season_year", "base_sku", "_d", "source_row"], na_position="first")
    g = df.groupby(["season_year", "base_sku"])
    df["quote_seq"] = g.cumcount() + 1
    df["n_quotes"] = g["base_sku"].transform("size")
    df["is_latest"] = (df["quote_seq"] == df["n_quotes"]).astype(int)
    df = df.drop(columns="_d")
    order = ["base_sku", "season_year", "quote_seq", "n_quotes", "is_latest", "in_hk_chart", "quote_date", "quote_date_parse", "quote_date_raw",
             "item_number_raw", "design_desc", "vendor", "vendor_code", "retail_price_cents", "retail_price_usd", "price_band_hk",
             "life_qty", "n_molds", "n_injection_parts", "avg_cycle_time_s", "mold_cost_usd", "resin_abs_usd_kg",
             "resin_hips_usd_kg", "resin_san_usd_kg", "resin_gpps_usd_kg", "steps_freehand", "steps_plate_mask",
             "steps_clamp_mask", "steps_tampo", "steps_antique", "steps_hand_paint", "deco_steps", "deco_steps_x_lq",
             "deco_steps_std", "deco_steps_nonstd", "resin_pp", "molding_pp", "molding_per_shot", "trimming_pp", "paint_pp",
             "paint_per_step", "deco_labor_pp", "deco_labor_per_step", "deco_cost_per_step", "deco_cost_pp", "deco_share_of_vuc",
             "deco_labor_std_pp", "deco_labor_per_step_std", "deco_labor_nonstd_pp", "deco_labor_per_step_nonstd",
             "assy_steps", "assy_steps_std", "assy_steps_nonstd", "assy_labor_pp", "assy_labor_per_step", "assy_labor_std_pp",
             "assy_labor_per_step_std", "assy_labor_nonstd_pp", "assy_labor_per_step_nonstd", "components_pp", "pcba_pp",
             "pcba_assy_pp", "other_basic_pp", "total_basic_pp", "ohp_pct", "vendor_unit_cost", "packaging_pp", "source_row", "source_file", "snapshot"]
    df = df[order].reset_index(drop=True)
    k = pd.DataFrame(kpi)
    for c in ("avg_value", "weighted_avg_value", "target"):
        k[c] = pd.to_numeric(k[c]).astype("float64")
    dfs = {"fact_deco_quote": df, "ref_deco_step_kpi": k}
    for name, d in dfs.items():
        for c in INT_COLS:
            if c in d:
                d[c] = pd.to_numeric(d[c]).round().astype("Int64")
        for c in d.columns:
            if d[c].dtype == object:
                d[c] = d[c].astype("string")
        d.to_parquet(os.path.join(OUT, f"{name}.parquet"), index=False)
        print(f"wrote {name}: {len(d)} rows")
    return dfs, {"skipped_no_sku": {str(y): v for y, v in skipped.items()},
                 "error_cells_filled_from_by_deco_step": {str(y): v for y, v in filled.items()}}


def internal_checks(df):
    """Arithmetic inside each quote row (the log's own formulas)."""
    d = df.astype({c: "Float64" for c in df.columns if c not in ("base_sku", "quote_date", "quote_date_parse", "quote_date_raw",
                                                                    "item_number_raw", "design_desc", "vendor", "vendor_code",
                                                                    "price_band_hk", "source_file", "snapshot")})
    techs = ["steps_freehand", "steps_plate_mask", "steps_clamp_mask", "steps_tampo", "steps_antique", "steps_hand_paint"]
    tsum = d[techs].fillna(0).sum(axis=1)
    has = d["deco_steps"].notna()
    basic = d[["resin_pp", "molding_pp", "trimming_pp", "paint_pp", "deco_labor_pp", "assy_labor_pp", "components_pp", "pcba_pp",
               "pcba_assy_pp"]].fillna(0).sum(axis=1)
    hasb = d["total_basic_pp"].notna() & (d["total_basic_pp"] > 0)
    hasv = hasb & d["vendor_unit_cost"].notna() & d["ohp_pct"].notna()
    hass = has & (d["deco_steps"] > 0) & d["deco_cost_per_step"].notna()
    stdsum = d["deco_steps_std"].fillna(0) + d["deco_steps_nonstd"].fillna(0)
    return {
        "rows": len(d), "rows_with_deco_steps": int(has.sum()),
        "deco_steps_eq_std_plus_nonstd": int(((stdsum - d["deco_steps"]).abs() < 0.5)[has].sum()),
        "info_deco_steps_eq_technique_sum": int(((tsum - d["deco_steps"]).abs() < 0.5)[has].sum()),
        "rows_with_total_basic": int(hasb.sum()),
        "info_total_basic_eq_itemized_1c": int(((basic - d["total_basic_pp"]).abs() <= 0.01)[hasb].sum()),
        "vuc_eq_basic_x_ohp_1c": int(((d["total_basic_pp"] * (1 + d["ohp_pct"]) - d["vendor_unit_cost"]).abs() <= 0.01)[hasv].sum()),
        "rows_vuc_check": int(hasv.sum()),
        "per_step_eq_paint_plus_labor": int(((d["paint_per_step"].fillna(0) + d["deco_labor_per_step"].fillna(0)
                                              - d["deco_cost_per_step"]).abs() <= 0.0005)[hass].sum()),
        "rows_per_step_check": int(hass.sum()),
    }


def tieouts(cur, parse_stats=None):
    q = lambda s: [tuple(r) for r in cur.execute(s).fetchall()]
    df = pd.DataFrame.from_records(q("SELECT * FROM dbo.fact_deco_quote"),
                                   columns=[c[0] for c in cur.description])
    t = {"internal": internal_checks(df)}
    t["rows_by_year"] = {y: {"rows": n, "skus": s, "requoted_skus": rq, "vendors": v} for y, n, s, rq, v in q(
        """SELECT season_year, COUNT(*), COUNT(DISTINCT base_sku), SUM(CASE WHEN quote_seq = 2 THEN 1 ELSE 0 END),
                  COUNT(DISTINCT vendor) FROM dbo.fact_deco_quote GROUP BY season_year ORDER BY 1""")}
    t["unmapped_vendor_rows"] = q("SELECT vendor, COUNT(*) FROM dbo.fact_deco_quote WHERE vendor_code IS NULL GROUP BY vendor")
    t["date_parse"] = dict(q("SELECT quote_date_parse, COUNT(*) FROM dbo.fact_deco_quote GROUP BY quote_date_parse"))
    if parse_stats is not None:
        t["parse"] = parse_stats
    # Hallmark's chart: our band averages / counts vs the chart tab (current year of each file)
    ours = {(b, y): (n, a) for b, y, n, a in q("""SELECT price_band_hk, season_year, COUNT(*), AVG(CAST(deco_steps AS FLOAT))
        FROM dbo.fact_deco_quote WHERE in_hk_chart = 1 GROUP BY price_band_hk, season_year""")}
    allr = {y: (n, a, w) for y, n, a, w in q("""SELECT season_year, COUNT(*), AVG(CAST(deco_steps AS FLOAT)),
        SUM(CAST(deco_steps AS FLOAT) * life_qty) / NULLIF(SUM(CASE WHEN deco_steps IS NOT NULL THEN life_qty END), 0)
        FROM dbo.fact_deco_quote WHERE in_hk_chart = 1 GROUP BY season_year""")}
    chart = q("""SELECT k.price_band, k.year, k.n_skus, k.avg_value, k.weighted_avg_value, k.target FROM dbo.ref_deco_step_kpi k
        WHERE k.metric = 'deco_steps' AND k.year = CAST(SUBSTRING(k.snapshot, 1, 4) AS INT)""")
    cmp_ = []
    for band, y, n, a, w, tgt in chart:
        o = allr.get(y) if band == "All" else ours.get((band, y))
        if not o:
            cmp_.append({"band": band, "year": y, "chart_n": n, "ours_n": None}); continue
        cmp_.append({"band": band, "year": y, "chart_n": n, "ours_n": o[0], "chart_avg": round(a, 3), "ours_avg": round(o[1], 3),
                     "chart_weighted": w, "ours_weighted": round(o[2], 3) if band == "All" and o[2] else None, "target": tgt})
    t["chart_vs_rows"] = cmp_
    # vendor -> supplier code (sales files) and COO (dim_sku_year) for the same SKU-year
    t["vendor_vs_sales_supplier_code"] = q("""SELECT q.vendor_code, s.supplier_code, COUNT(*) FROM dbo.fact_deco_quote q
        JOIN dbo.fact_sales_season s ON s.base_sku = q.base_sku AND s.season_year = q.season_year
        WHERE q.is_latest = 1 AND s.supplier_code IS NOT NULL GROUP BY q.vendor_code, s.supplier_code ORDER BY 1, 3 DESC""")
    t["vendor_vs_coo"] = q("""SELECT q.vendor, d.coo, COUNT(*) FROM dbo.fact_deco_quote q
        JOIN dbo.dim_sku_year d ON d.base_sku = q.base_sku AND d.season_year = q.season_year
        WHERE q.is_latest = 1 AND d.coo IS NOT NULL AND LTRIM(d.coo) <> '' GROUP BY q.vendor, d.coo ORDER BY 1, 3 DESC""")
    # coverage vs the booked trackers (2025, 2026) and the 11/06 PLM line sheets
    t["coverage"] = {}
    for y in (2025, 2026):
        r = q(f"""SELECT COUNT(*), SUM(CASE WHEN c.base_sku IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN p.base_sku IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN ABS(q.life_qty - c.units) <= 0.02 * c.units THEN 1 ELSE 0 END),
                    SUM(CASE WHEN f.mold IS NOT NULL AND ABS(q.mold_cost_usd - f.mold) < 1 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN f.mold IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN ABS(q.vendor_unit_cost + COALESCE(q.packaging_pp, 0) - c.var_cost) <= 0.01 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN ABS(q.vendor_unit_cost + COALESCE(q.packaging_pp, 0) - c.var_cost) <= 0.05 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN c.base_sku IS NOT NULL AND q.vendor_unit_cost > 0 THEN 1 ELSE 0 END)
                  FROM dbo.fact_deco_quote q
                  LEFT JOIN dbo.fact_sku_cost c ON c.base_sku = q.base_sku AND c.season_year = q.season_year AND c.has_units = 1
                  LEFT JOIN dbo.fact_plm_line p ON p.base_sku = q.base_sku AND p.season_year = q.season_year
                  LEFT JOIN (SELECT base_sku, season_year, SUM(amount) AS mold FROM dbo.fact_fixed_cost_component
                             WHERE component = 'mold' GROUP BY base_sku, season_year) f
                         ON f.base_sku = q.base_sku AND f.season_year = q.season_year
                  WHERE q.season_year = {y} AND q.is_latest = 1""")[0]
        s = q(f"""SELECT COUNT(*), SUM(CASE WHEN q.base_sku IS NOT NULL THEN 1 ELSE 0 END), SUM(c.whsl_rev),
                    SUM(CASE WHEN q.base_sku IS NOT NULL THEN c.whsl_rev END)
                  FROM dbo.fact_sku_cost c LEFT JOIN dbo.fact_deco_quote q
                    ON q.base_sku = c.base_sku AND q.season_year = c.season_year AND q.is_latest = 1
                  WHERE c.season_year = {y} AND c.has_units = 1""")[0]
        t["coverage"][y] = dict(zip(["deco_skus", "in_tracker_with_units", "in_plm_line", "lq_within_2pct_of_units",
                                     "mold_eq_plm_mold_1usd", "with_plm_mold", "vuc_plus_pkg_eq_var_cost_1c",
                                     "vuc_plus_pkg_eq_var_cost_5c", "in_tracker_with_vuc",
                                     "tracker_skus", "tracker_skus_with_deco", "tracker_rev", "tracker_rev_with_deco"], r + s))
    # FF Thailand rate: 2024-26 log vs the 30 2027 quotes (fact_vendor_quote)
    t["ff_rate"] = {"log_2024_2026": q("""SELECT season_year, COUNT(*), AVG(deco_cost_per_step) FROM dbo.fact_deco_quote
                                          WHERE vendor_code = 'FF' AND is_latest = 1 AND deco_cost_per_step > 0 GROUP BY season_year ORDER BY 1"""),
                    "quotes_2027": q("SELECT COUNT(*), AVG(deco_cost_per_step) FROM dbo.fact_vendor_quote")[0]}
    t["rate_by_vendor"] = q("""SELECT vendor_code, COUNT(*), AVG(deco_cost_per_step), MIN(deco_cost_per_step), MAX(deco_cost_per_step),
                                      AVG(CAST(deco_steps AS FLOAT)), SUM(deco_cost_pp * life_qty) / NULLIF(SUM(CAST(deco_steps AS FLOAT) * life_qty), 0)
                               FROM dbo.fact_deco_quote WHERE is_latest = 1 AND deco_cost_per_step > 0 AND deco_steps > 0
                               GROUP BY vendor_code ORDER BY 2 DESC""")
    i, cv = t["internal"], t["coverage"]
    chart_ok = [c for c in cmp_ if c.get("ours_n") is not None]
    checks = {
        "three_sale_years": set(t["rows_by_year"]) == {2024, 2025, 2026},
        "chart_counts_reproduced": all(c["chart_n"] == c["ours_n"] for c in cmp_),
        "chart_averages_reproduced": all(abs(c["chart_avg"] - c["ours_avg"]) < 0.01 for c in chart_ok)
                                     and all(abs(c["chart_weighted"] - c["ours_weighted"]) < 0.01 for c in chart_ok if c.get("chart_weighted")),
        "deco_steps_eq_std_plus_nonstd": i["deco_steps_eq_std_plus_nonstd"] == i["rows_with_deco_steps"],
        "vuc_eq_basic_x_ohp_ge_98pct": i["vuc_eq_basic_x_ohp_1c"] >= 0.98 * i["rows_vuc_check"],
        # Lucky, PTLC, DGLC quote only in 2024, which has no sales file to take a supplier code from
        "vendors_2025_2026_mapped": not q("SELECT 1 FROM dbo.fact_deco_quote WHERE vendor_code IS NULL AND season_year >= 2025"),
        "vendor_code_eq_sales_supplier_code": all(a == b for a, b, _ in t["vendor_vs_sales_supplier_code"]),
        "tracker_overlap_2025_ge_60pct": cv[2025]["in_tracker_with_units"] >= 0.6 * cv[2025]["deco_skus"],
        "tracker_overlap_2026_ge_60pct": cv[2026]["in_tracker_with_units"] >= 0.6 * cv[2026]["deco_skus"],
    }
    t["checks"], t["pass"] = checks, all(checks.values())
    return t


def publish():
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("curated")
    for p in [os.path.join(OUT, f"{t}.parquet") for t in TABLES] + [os.path.join(OUT, "deco_tieouts.json"),
                                                                     os.path.join(os.path.dirname(__file__), "DATA_DICTIONARY.md")]:
        with open(p, "rb") as f:
            cc.upload_blob(f"v1/{os.path.basename(p)}", f, overwrite=True, metadata={"snapshot": "2026-12-02"})
        print("curated/v1/" + os.path.basename(p))


def default(o):
    return int(o) if hasattr(o, "__int__") else str(o)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "publish":
        publish(); sys.exit(0)
    parse_stats = None
    if arg == "run":
        res = build()
        if res is None:
            sys.exit(1)
        _, parse_stats = res
        con = L.connect(); cur = con.cursor()
        for t in TABLES:
            L.load_table(cur, t); con.commit()
    else:
        con = L.connect(); cur = con.cursor()
        prev = os.path.join(OUT, "deco_tieouts.json")
        parse_stats = json.load(open(prev)).get("parse") if os.path.exists(prev) else None
    t = tieouts(cur, parse_stats)
    t["run_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(t, open(os.path.join(OUT, "deco_tieouts.json"), "w"), indent=1, default=default)
    print(json.dumps(t, indent=1, default=default))
    sys.exit(0 if t["pass"] else 1)
