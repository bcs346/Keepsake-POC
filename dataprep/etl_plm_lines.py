"""PLM line-sheet ETL: 12/02 delivery "KPS PLM Data 2025 2026 2027 11.6.2026.xlsx" -> Parquet + Azure SQL explore tier.

Source: data\\raw\\Keepsake COS AI Data Docs 2026-12-02\\KPS PLM Data 2025 2026 2027 11.6.2026.xlsx (Blob copy
raw/2026-12-02-plm-qty-deco/). Six tabs: "<year> PLM Line Sheet" (straight PLM pull; 2025/2026 pulled 11/6, 2027 on 11/30)
and "<year> Cleaned up" (Ellie, Hallmark: drops rows not in that sell year - carryovers and the Amazon sell-off SKUs - and
adds yellow calc columns that consolidate Fixed Cost 1-4 by type, plus Total Volume = W x H x D).
Writes:
  data\\curated\\fact_plm_line.parquet   one row per line-sheet year x base SKU (all Original-tab rows; in_sell_year_scope
                                          marks the Cleaned-tab rows)
  data\\curated\\plm_tieouts.json
and drops + recreates dbo.fact_plm_line (explore tier: keepsakes_explorer reads dbo schema-wide; not granted to
keepsakes_reader / keepsakes_verifier). Existing PLM-derived tables (dim_sku_year, fact_fixed_cost_component: 10/30 pull,
keyed on Original Sell Year) are left as they are; tie-outs report the deltas. Exit 1 on a parse or tie-out failure.

  set KEEPSAKES_DATA_ROOT=<folder holding data\\>   # when data\\ (gitignored) lives outside the repo
  python dataprep\\etl_plm_lines.py          # parse + load + tie-outs
  python dataprep\\etl_plm_lines.py check    # tie-outs against SQL only
  python dataprep\\etl_plm_lines.py publish  # Parquet + plm_tieouts.json + DATA_DICTIONARY.md -> Blob curated/v1
"""
import datetime, json, os, re, sys, warnings
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L  # noqa: E402

warnings.filterwarnings("ignore", module="openpyxl")
DELIVERY = "Keepsake COS AI Data Docs 2026-12-02"
FNAME = "KPS PLM Data 2025 2026 2027 11.6.2026.xlsx"
SRC = os.path.join(L.DATA_ROOT, "data", "raw", DELIVERY, FNAME)
OUT = L.CUR
TABLE = "fact_plm_line"
ORIGINAL = {2025: ("2025 PLM Line Sheet", "2026-11-06"), 2026: ("2026 PLM Line Sheet", "2026-11-06"),
            2027: ("2027 PLM Line Sheet 11.30", "2026-11-30")}
CLEANED = {2025: "2025 Cleaned up", 2026: "2026 Cleaned up", 2027: "2027 Cleaned up"}
SKU7 = re.compile(r"([A-Z]{3}\d{4})\s*$")
ERR = {"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!"}
# Ellie's consolidated fixed-cost columns: SUMIF over the Fixed Cost 1-4 type slots (exact type text, case-insensitive)
FIXED_TYPES = {"fixed_mold": "Mold", "fixed_paint_mask": "Paint Mask", "fixed_dept_sample": "Department Sample",
               "fixed_working_model": "Working Model", "fixed_mold_handling": "Mold Handling Charge"}
CALC_HDR = {"fixed_mold": "Fixed Tooling Mold Cost (calc)", "fixed_paint_mask": "Fixed Paint Mask Cost (calc)",
            "fixed_dept_sample": "Department Sample Cost (calc)", "fixed_working_model": "Working Model Cost (calc)",
            "fixed_mold_handling": "Mold Handling Charge (calc)", "volume_in3": "Total Volume in^3 (calc)"}
# Original-tab header -> column (headers are unique once the duplicated "Target Landed Cost" pair is suffixed)
COLS = {
    "Original Sell Year -P": "original_sell_year", "Old Matl Num -C": "old_matl_num", "Colorway Name": "colorway_name",
    "Design Description -C": "design_desc", "Product Collection -C": "collection", "Product Development Path -P": "dev_path",
    "Basic Material -P": "material", "Features": "features", "Product Item Story": "item_story", "Power Source": "power_source",
    "Battery Size": "battery_size", "Number Of Batteries -P": "n_batteries", "Initial Display Period -CWS": "display_period",
    "Licensed Product (Property)": "licensed", "Preliminary Licensing Direction -P": "licensing_direction",
    "Licensed Property: Consumer Property Name -P": "licensed_property", "Licensing Embargo -P": "licensing_embargo",
    "Product Name": "product_name", "Sourcing Configuration Name": "sourcing_config", "Initial Country of Origin -C": "coo",
    "Vendor Sample Approval Authority -P": "sample_approval_authority", "Cost Comments": "cost_comments",
    "Quantity (Synced) (Product)": "qty_product", "Quantity (Synced) (Colorway)": "qty_colorway",
    "Cost Sheet Quantity": "qty_cost_sheet", "Current MSRP (Synced) (Product)": "msrp_product",
    "Current MSRP (Synced) (Colorway)": "msrp", "Target COSV %": "target_cosv_pct",
    "Target Landed Cost for Each [L] (Synced) (Product)": "target_landed_product",
    "Target Landed Cost for Each [L] (Synced) (Colorway)": "target_landed",
    "Pre-Cost 1 -PS": "pre_cost", "FOB Cost": "fob_cost", "Profit Center (Synced) (Product)": "profit_center_product",
    "Profit Center (Synced) (Colorway)": "profit_center", "Target Wholesale Revenue (Synced) (Product)": "target_whsl_rev_product",
    "Target Wholesale Revenue (Synced) (Colorway)": "target_whsl_rev", "Materials Cost": "materials_cost",
    "Packaging Cost": "packaging_cost", "Total Fixed Cost": "fixed_total",
    "Fixed Cost 1 Type": "fc1_type", "Fixed Cost 1": "fc1", "Fixed Cost 2 Type": "fc2_type", "Fixed Cost 2": "fc2",
    "Fixed Cost 3 Type": "fc3_type", "Fixed Cost 3": "fc3", "Fixed Cost 4 Type": "fc4_type", "Fixed Cost 4": "fc4",
    "Product Dimension Width -P": "width_in", "Product Dimension Height -P": "height_in",
    "Product Dimension Depth -P": "depth_in", "Product Dimension Net Weight": "net_weight_oz",
}
NUM = ["original_sell_year", "n_batteries", "qty_product", "qty_colorway", "qty_cost_sheet", "msrp_product", "msrp",
       "target_cosv_pct", "target_landed_product", "target_landed", "pre_cost", "fob_cost", "target_whsl_rev_product",
       "target_whsl_rev", "materials_cost", "packaging_cost", "fixed_total", "fc1", "fc2", "fc3", "fc4",
       "width_in", "height_in", "depth_in", "net_weight_oz"]
DROP = ["msrp_product", "target_landed_product", "profit_center_product", "target_whsl_rev_product"]  # = colorway twin (checked)
INT_COLS = ["season_year", "original_sell_year", "n_batteries", "qty_product", "qty_colorway", "qty_cost_sheet",
            "in_sell_year_scope", "carryover_flag", "source_row", "magic_tier_rank", "magic_light", "magic_sound", "magic_motion",
            "storyteller_flag", "radio_link_flag", "power_cord_flag"]
ORDER = ["base_sku", "season_year", "original_sell_year", "carryover_flag", "in_sell_year_scope", "old_matl_num",
         "colorway_name", "product_name", "design_desc", "collection", "dev_path", "material", "features", "magic_tier",
         "magic_tier_rank", "magic_light", "magic_sound", "magic_motion", "storyteller_flag", "radio_link_flag", "power_cord_flag", "item_story",
         "power_source", "battery_size", "n_batteries", "display_period", "licensed", "licensing_direction",
         "licensed_property", "licensing_embargo", "sourcing_config", "coo", "coo_code", "sample_approval_authority", "cost_comments",
         "profit_center", "qty_product", "qty_colorway", "qty_cost_sheet", "msrp", "target_whsl_rev", "target_cosv_pct",
         "target_landed", "pre_cost", "fob_cost", "materials_cost", "packaging_cost", "fixed_total", "fixed_mold",
         "fixed_paint_mask", "fixed_dept_sample", "fixed_working_model", "fixed_mold_handling", "fixed_other",
         "fixed_other_types", "fixed_unslotted", "fixed_per_unit", "width_in", "height_in", "depth_in", "volume_in3", "net_weight_oz",
         "source_sheet", "source_row", "source_file", "snapshot"]


def k7(x):
    m = SKU7.search(str(x or "").strip().upper())
    return m.group(1) if m else None


def clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        s = re.sub(r"\s+", " ", v).strip()
        return None if not s or s in ERR else s
    return v


def to_num(v):
    v = clean(v)
    if v is None or isinstance(v, (int, float)):
        return v
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def headers(ws):
    seen, out = {}, []
    for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True)):
        h = re.sub(r"\s+", " ", str(c)).strip() if c is not None else None
        if h in seen:
            seen[h] += 1; h = f"{h}__{seen[h]}"
        elif h is not None:
            seen[h] = 0
        out.append(h)
    return out


def read_tab(wb, name):
    ws = wb[name]
    hdr = headers(ws)
    rows = []
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        rec = {h: v for h, v in zip(hdr, r) if h}
        if k7(rec.get("Old Matl Num -C")):
            rec["_row"] = i
            rows.append(rec)
    return hdr, rows


def consolidate(rec):
    """Ellie's SUMIF per type, plus the rest split disjointly so the 7 fixed_* columns sum to fixed_total:
    fixed_other = slots typed something else (e.g. Printing Set Up Charge); fixed_unslotted = Total Fixed Cost beyond the 4 slots."""
    out = {k: 0.0 for k in FIXED_TYPES}
    other, other_types, slots = 0.0, set(), 0.0
    for i in range(1, 5):
        t, a = clean(rec[f"fc{i}_type"]), rec[f"fc{i}"] or 0.0
        slots += a
        key = next((k for k, lab in FIXED_TYPES.items() if t and t.lower() == lab.lower()), None)
        if key:
            out[key] += a
        elif a:
            other += a; other_types.add(t or "(blank type)")
    out["fixed_other"] = round(other, 2)
    out["fixed_other_types"] = "; ".join(sorted(other_types)) or None
    out["fixed_unslotted"] = round((rec["fixed_total"] or 0.0) - slots, 2)
    return out


def magic(rec):
    """Magic tier for like-for-like comparisons (sound / sound+light / sound+light+motion / interactive / storyteller
    radio ~$1.60). storyteller = PLM item story 'Storytellers.'; linked_interactive = other collections whose ornaments link up
    ('Add other ... Collection ornaments' to unlock combined performances: Haunted Mansion, Pirates). Both get radio_link_flag."""
    f = (rec.get("features") or "").lower()
    item = (rec.get("item_story") or "").lower()
    names = " ".join(str(rec.get(k) or "") for k in ("design_desc", "colorway_name", "product_name")).lower()
    st = int(item.startswith("storyteller") or "storyteller" in names)
    linked = int(not st and "interactive" in item and bool(re.search(r"add other .{0,80}collection ornaments|unlock", item)))
    lt, sd, mo = int("light" in f and "grommet" not in f), int("sound" in f), int("motion" in f)
    if st:
        tier, rank = "storyteller", 5
    elif linked:
        tier, rank = "linked_interactive", 5
    elif "recordable" in item:
        tier, rank = "recordable", 4
    elif f.startswith("tech interactive") and re.search(r"r(e)?mo?te|replacement", names):
        tier, rank = "remote_accessory", 0
    elif f.startswith("tech interactive"):
        tier, rank = "interactive", 4
    elif lt + sd + mo:
        tier = "+".join(n for n, v in (("sound", sd), ("light", lt), ("motion", mo)) if v)
        rank = lt + sd + mo
    elif "personalization" in f:
        tier, rank = "personalization", 0
    elif "grommet" in f:
        tier, rank = "light_grommet", 0
    elif f in ("", "not required", "none", "non-tech interactive"):
        tier, rank = ("none" if f != "non-tech interactive" else "non_tech_interactive"), 0
    else:
        tier, rank = "other", 0
    pc = int("power cord" in (rec.get("power_source") or "").lower())
    return {"magic_light": lt, "magic_sound": sd, "magic_motion": mo, "storyteller_flag": st, "radio_link_flag": int(st or linked),
            "power_cord_flag": pc, "magic_tier": tier, "magic_tier_rank": rank}


def build():
    import openpyxl
    wb = openpyxl.load_workbook(SRC, data_only=True, read_only=True)
    recs, problems, checks, twin_diffs = [], [], {}, {}
    for year, (tab, snap) in ORIGINAL.items():
        hdr, rows = read_tab(wb, tab)
        miss = [h for h in COLS if h not in hdr]
        if miss:
            raise SystemExit(f"{tab}: missing headers {miss}")
        chdr, crows = read_tab(wb, CLEANED[year])
        cmap = {}
        for r in crows:
            cmap.setdefault(k7(r["Old Matl Num -C"]), []).append(r)
        dup_clean = [k for k, v in cmap.items() if len(v) > 1]
        seen = set()
        cell_mismatch = 0
        calc_mismatch = []
        for r in rows:
            sku = k7(r["Old Matl Num -C"])
            if sku in seen:
                problems.append(f"{tab}: duplicate SKU {sku}"); continue
            seen.add(sku)
            rec = {COLS[h]: clean(r.get(h)) for h in COLS}
            for c in NUM:
                rec[c] = to_num(rec[c])
            for a, b in [("msrp_product", "msrp"), ("target_landed_product", "target_landed"),
                         ("profit_center_product", "profit_center"), ("target_whsl_rev_product", "target_whsl_rev")]:
                if rec[a] != rec[b] and not (rec[a] is None or rec[b] is None):
                    twin_diffs[b] = twin_diffs.get(b, 0) + 1  # product-level value differs; the SKU is the colorway
            rec.update(consolidate(rec))
            rec.update(magic(rec))
            vol = [rec["width_in"], rec["height_in"], rec["depth_in"]]
            rec["volume_in3"] = round(vol[0] * vol[1] * vol[2], 4) if all(v for v in vol) else None
            q = rec["qty_colorway"]
            rec["fixed_per_unit"] = round(rec["fixed_total"] / q, 4) if rec["fixed_total"] is not None and q else None
            c = cmap.get(sku)
            rec["in_sell_year_scope"] = int(bool(c))
            if c:
                c = c[0]
                # Cleaned tab = same PLM values (+ calc columns): every shared numeric must match
                for h in ["Quantity (Synced) (Colorway)", "Cost Sheet Quantity", "FOB Cost", "Total Fixed Cost", "Pre-Cost 1 -PS",
                          "Materials Cost", "Packaging Cost", "Fixed Cost 1", "Fixed Cost 2", "Fixed Cost 3", "Fixed Cost 4"]:
                    if (to_num(c.get(h)) or 0) != (to_num(r.get(h)) or 0):
                        cell_mismatch += 1
                for k, h in CALC_HDR.items():
                    v = to_num(c.get(h))
                    if v is not None and abs(v - (rec[k] or 0)) > 0.01:
                        calc_mismatch.append((sku, k, v, rec[k]))
            rec["coo_code"] = (re.search(r"\[([A-Z]{2})\]", rec["coo"] or "") or [None, None])[1]
            rec.update({"base_sku": sku, "season_year": year, "source_sheet": tab, "source_row": r["_row"],
                        "source_file": FNAME, "snapshot": snap})
            y0 = rec["original_sell_year"]
            rec["carryover_flag"] = int(y0 is not None and y0 < year)
            recs.append(rec)
        orig_in_year = sum(1 for r in rows if to_num(r.get("Original Sell Year -P")) == year)
        not_in_orig = sorted(set(cmap) - seen)
        checks[year] = {"original_rows": len(rows), "cleaned_rows": len(crows), "cleaned_dup_skus": dup_clean,
                        "cleaned_not_in_original": not_in_orig, "original_rows_in_sell_year": orig_in_year,
                        "cleaned_vs_original_value_mismatches": cell_mismatch,
                        "calc_column_mismatches": len(calc_mismatch), "calc_mismatch_examples": calc_mismatch[:5],
                        "cleaned_calc_cached": sum(1 for r in crows if to_num(r.get(CALC_HDR["fixed_mold"])) is not None)}
    df = pd.DataFrame(recs)
    df = df.drop(columns=DROP + [f"fc{i}{s}" for i in range(1, 5) for s in ("", "_type")])
    neg = df[df["fixed_unslotted"] < -0.01]
    if len(neg):
        problems.append(f"fixed_unslotted < 0 on {len(neg)} rows (Fixed Cost 1-4 exceed Total Fixed Cost)")
    parts = ["fixed_mold", "fixed_paint_mask", "fixed_dept_sample", "fixed_working_model", "fixed_mold_handling", "fixed_other",
             "fixed_unslotted"]
    off = df[(df[parts].sum(axis=1) - df["fixed_total"].fillna(0)).abs() > 0.01]
    if len(off):
        problems.append(f"fixed_* parts != fixed_total on {len(off)} rows")
    checks["fixed_unslotted_rows_by_year"] = {int(y): int(n) for y, n in df[df["fixed_unslotted"] > 0.01].groupby("season_year").size().items()}
    checks["fixed_other_rows_by_year"] = {int(y): int(n) for y, n in df[df["fixed_other"] > 0.01].groupby("season_year").size().items()}
    checks["product_vs_colorway_diffs"] = twin_diffs
    df = df[ORDER]
    for c in INT_COLS:
        df[c] = pd.to_numeric(df[c]).round().astype("Int64")
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].astype("string")
    df.to_parquet(os.path.join(OUT, f"{TABLE}.parquet"), index=False)
    print(f"wrote {TABLE}: {len(df)} rows")
    return df, checks, problems


def tieouts(cur, parse_checks=None):
    q = lambda s: [tuple(r) for r in cur.execute(s).fetchall()]
    t = {}
    t["rows_by_year"] = {y: (n, s, c) for y, n, s, c in q("""SELECT season_year, COUNT(*), SUM(in_sell_year_scope), SUM(carryover_flag)
        FROM dbo.fact_plm_line GROUP BY season_year ORDER BY 1""")}
    # 2027 vs the 9/28 quantity workbook (tracker)
    r = q("""SELECT COUNT(*), SUM(CASE WHEN p.base_sku IS NOT NULL THEN 1 ELSE 0 END),
                SUM(CASE WHEN ABS(p.qty_cost_sheet - f.qty_cost_sheet) < 0.5 THEN 1 ELSE 0 END),
                SUM(CASE WHEN ABS(p.qty_colorway - f.qty_latest) < 0.5 THEN 1 ELSE 0 END),
                SUM(CASE WHEN ABS(p.fixed_total - f.fixed_total) < 1 THEN 1 ELSE 0 END),
                SUM(CASE WHEN ABS(p.fob_cost - f.fob_plm) < 0.005 THEN 1 ELSE 0 END),
                SUM(f.fixed_total), SUM(CASE WHEN p.base_sku IS NOT NULL THEN p.fixed_total END)
             FROM dbo.fact_qty_2027 f LEFT JOIN dbo.fact_plm_line p ON p.base_sku = f.base_sku AND p.season_year = 2027""")[0]
    t["q2027_vs_fact_qty_2027"] = dict(zip(["fact_qty_2027_rows", "in_plm_2027", "qty_cost_sheet_eq", "qty_latest_eq_qty_colorway",
                                             "fixed_total_eq_1usd", "fob_eq", "fixed_total_tracker", "fixed_total_plm_1130"], r))
    t["q2027_vs_fact_qty_2027"]["not_in_plm_1130"] = [x[0] for x in q("""SELECT f.base_sku FROM dbo.fact_qty_2027 f
        WHERE NOT EXISTS (SELECT 1 FROM dbo.fact_plm_line p WHERE p.base_sku = f.base_sku AND p.season_year = 2027) ORDER BY 1""")]
    # 2025/2026 vs booked COS trackers
    t["tracker_vs_plm"] = {}
    for y in (2025, 2026):
        r = q(f"""SELECT COUNT(*), SUM(CASE WHEN p.base_sku IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN p.in_sell_year_scope = 1 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN ABS(p.fixed_total - c.fixed_total) < 1 THEN 1 ELSE 0 END),
                    SUM(c.fixed_total), SUM(CASE WHEN p.base_sku IS NOT NULL THEN p.fixed_total END),
                    SUM(c.whsl_rev), SUM(CASE WHEN p.base_sku IS NULL THEN c.whsl_rev END),
                    SUM(CASE WHEN p.in_sell_year_scope = 0 THEN 1 ELSE 0 END), SUM(CASE WHEN p.in_sell_year_scope = 0 THEN c.whsl_rev END)
                  FROM dbo.fact_sku_cost c LEFT JOIN dbo.fact_plm_line p ON p.base_sku = c.base_sku AND p.season_year = c.season_year
                  WHERE c.season_year = {y} AND c.has_units = 1""")[0]
        s = q(f"""SELECT COUNT(*), SUM(CASE WHEN c.base_sku IS NULL THEN 1 ELSE 0 END) FROM dbo.fact_plm_line p
                  LEFT JOIN dbo.fact_sku_cost c ON c.base_sku = p.base_sku AND c.season_year = p.season_year AND c.has_units = 1
                  WHERE p.season_year = {y} AND p.in_sell_year_scope = 1""")[0]
        t["tracker_vs_plm"][y] = dict(zip(["tracker_skus_with_units", "in_plm_line", "in_plm_scope", "fixed_total_eq_1usd",
                                           "fixed_total_tracker", "fixed_total_plm", "tracker_rev", "tracker_rev_not_in_plm",
                                           "booked_outside_scope", "booked_outside_scope_rev",
                                           "plm_scope_rows", "plm_scope_not_in_tracker"], r + s))
    # 10/30 pull (dim_sku_year / fact_fixed_cost_component, keyed on Original Sell Year) vs this 11/06-11/30 pull
    t["vs_1030_pull"] = {}
    for y in (2025, 2026, 2027):
        r = q(f"""SELECT COUNT(*),
                    SUM(CASE WHEN d.base_sku IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN d.fixed_total_plm IS NOT NULL AND ABS(p.fixed_total - d.fixed_total_plm) >= 1 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN d.fob_plm IS NOT NULL AND ABS(p.fob_cost - d.fob_plm) >= 0.005 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN d.qty_colorway IS NOT NULL AND ABS(p.qty_colorway - d.qty_colorway) >= 0.5 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN d.fixed_total_plm IS NOT NULL THEN p.fixed_total - d.fixed_total_plm END)
                  FROM dbo.fact_plm_line p LEFT JOIN dbo.dim_sku_year d ON d.base_sku = p.base_sku AND d.season_year = p.season_year
                  WHERE p.season_year = {y} AND p.original_sell_year = {y}""")[0]
        t["vs_1030_pull"][y] = dict(zip(["plm_rows_orig_year", "in_dim_sku_year", "fixed_total_changed", "fob_changed",
                                         "qty_colorway_changed", "fixed_total_delta_usd"], r))
    # Ellie's type consolidation vs our fact_fixed_cost_component normalization (same SKU-year, 2027, 10/30 pull)
    r = q("""SELECT SUM(p.fixed_mold), SUM(x.mold), SUM(p.fixed_paint_mask), SUM(x.paint_mask), SUM(p.fixed_other), SUM(p.fixed_total)
             FROM dbo.fact_plm_line p JOIN (SELECT base_sku, season_year,
                 SUM(CASE WHEN component = 'mold' THEN amount ELSE 0 END) AS mold,
                 SUM(CASE WHEN component = 'paint_mask' THEN amount ELSE 0 END) AS paint_mask
               FROM dbo.fact_fixed_cost_component GROUP BY base_sku, season_year) x
               ON x.base_sku = p.base_sku AND x.season_year = p.season_year
             WHERE p.season_year = 2027 AND p.original_sell_year = 2027""")[0]
    t["components_2027_vs_1030"] = dict(zip(["plm_mold", "ffc_mold_1030", "plm_paint_mask", "ffc_paint_mask_1030",
                                             "plm_fixed_other", "plm_fixed_total"], r))
    r = q("""SELECT season_year, SUM(CASE WHEN volume_in3 > 0 THEN 1 ELSE 0 END), SUM(CASE WHEN net_weight_oz > 0 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN qty_cost_sheet > 0 THEN 1 ELSE 0 END), COUNT(*)
             FROM dbo.fact_plm_line WHERE in_sell_year_scope = 1 GROUP BY season_year ORDER BY 1""")
    t["new_field_coverage_in_scope"] = {y: {"volume": v, "weight": w, "qty_cost_sheet": c, "rows": n} for y, v, w, c, n in r}
    t["magic_tiers"] = {f"{y}|{tier}": n for y, tier, n in q("""SELECT season_year, magic_tier, COUNT(*) FROM dbo.fact_plm_line
        GROUP BY season_year, magic_tier ORDER BY 1, 3 DESC""")}
    st = q("""SELECT COUNT(*), SUM(CASE WHEN p.storyteller_flag = 1 THEN 1 ELSE 0 END), SUM(CASE WHEN p.radio_link_flag = 1 THEN 1 ELSE 0 END)
              FROM dbo.dim_sku_attribute a
              JOIN dbo.fact_plm_line p ON p.base_sku = a.base_sku AND p.season_year = a.season_year
              WHERE a.attribute = 'storytellers' AND a.value = 1""")[0]
    t["storyteller_vs_sales_pillar"] = {"pillar_skus_on_plm": st[0], "flagged_storyteller": st[1], "flagged_radio_link": st[2]}
    if parse_checks:
        t["parse"] = parse_checks
    p = t.get("parse") or {}
    tv, q7 = t["tracker_vs_plm"], t["q2027_vs_fact_qty_2027"]
    checks = {
        "years_loaded": set(t["rows_by_year"]) == {2025, 2026, 2027},
        "cleaned_2025_2026_eq_in_sell_year": all(p.get(y, {}).get("cleaned_rows") == p.get(y, {}).get("original_rows_in_sell_year")
                                                 for y in (2025, 2026)) if p else True,
        "cleaned_subset_of_original": all(not p.get(y, {}).get("cleaned_not_in_original") for y in (2025, 2026, 2027)) if p else True,
        "cleaned_values_eq_original": all(p.get(y, {}).get("cleaned_vs_original_value_mismatches") == 0 for y in (2025, 2026, 2027)) if p else True,
        "calc_columns_reproduced": all(p.get(y, {}).get("calc_column_mismatches") == 0 for y in (2025, 2026, 2027)) if p else True,
        # 4 of 407 (QDB2518-2520 Dream Boxes, QFM3393) left the 2027 line between 9/28 and 11/30
        "fact_qty_2027_in_plm_ge_98pct": q7["in_plm_2027"] >= 0.98 * q7["fact_qty_2027_rows"],
        "q2027_qty_latest_eq_plm": q7["qty_latest_eq_qty_colorway"] == q7["in_plm_2027"],
        # trackers also book non-line-sheet merchandise (QFO/QSB, totes): ~6.7% of revenue
        "tracker_rev_in_plm_ge_90pct": all(tv[y]["tracker_rev_not_in_plm"] <= 0.10 * tv[y]["tracker_rev"] for y in (2025, 2026)),
        "plm_fixed_eq_tracker_fixed_ge_99pct": all(tv[y]["fixed_total_eq_1usd"] >= 0.99 * tv[y]["in_plm_line"] for y in (2025, 2026)),
        # Hallmark's sales-file 'STORYTELLERS (orn only)' pillar = the radio-linked class (Storytellers + Haunted Mansion / Pirates)
        "radio_link_flag_covers_sales_pillar": t["storyteller_vs_sales_pillar"]["flagged_radio_link"]
                                               == t["storyteller_vs_sales_pillar"]["pillar_skus_on_plm"],
    }
    t["checks"], t["pass"] = checks, all(checks.values())
    return t


def publish():
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("curated")
    for p in [os.path.join(OUT, f"{TABLE}.parquet"), os.path.join(OUT, "plm_tieouts.json"),
              os.path.join(os.path.dirname(__file__), "DATA_DICTIONARY.md")]:
        with open(p, "rb") as f:
            cc.upload_blob(f"v1/{os.path.basename(p)}", f, overwrite=True, metadata={"snapshot": "2026-11-30"})
        print("curated/v1/" + os.path.basename(p))


def default(o):
    return int(o) if hasattr(o, "__int__") else str(o)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "publish":
        publish(); sys.exit(0)
    parse_checks = None
    if arg == "run":
        df, parse_checks, problems = build()
        if problems:
            print("PARSE PROBLEMS:", *problems[:20], sep="\n  "); sys.exit(1)
        con = L.connect(); cur = con.cursor(); L.load_table(cur, TABLE); con.commit()
    else:
        con = L.connect(); cur = con.cursor()
        prev = os.path.join(OUT, "plm_tieouts.json")
        parse_checks = json.load(open(prev)).get("parse") if os.path.exists(prev) else None
        parse_checks = {int(k) if k.isdigit() else k: v for k, v in (parse_checks or {}).items()}
    t = tieouts(cur, parse_checks)
    t["run_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(t, open(os.path.join(OUT, "plm_tieouts.json"), "w"), indent=1, default=default)
    print(json.dumps(t, indent=1, default=default))
    sys.exit(0 if t["pass"] else 1)
