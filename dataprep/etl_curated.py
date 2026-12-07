"""Workbook ETL: Hallmark Keepsakes xlsx -> curated star tables (Parquet) + tie-out report.

Reads the cached sheet grids built by dataprep\\sheetcache\\cache_sheets.py
(cached cell values; source workbooks are never modified). Writes data\\curated\\*.parquet,
data\\curated\\tieouts.json. Grain and keys: see DATA_DICTIONARY.md.

Run:  python dataprep\\sheetcache\\cache_sheets.py   (once)
      python dataprep\\etl_curated.py
"""
import json, os, sys
import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "dataprep", "sheetcache"))
from common import load_all, num  # noqa: E402

OUT = os.path.join(ROOT, "data", "curated")
SNAPSHOT = "2026-11-19"
FREIGHT = 1.0515
os.makedirs(OUT, exist_ok=True)

COSCOLS = ["material_no_11", "alpha_basic", "merchant", "design_desc", "quarter", "msrp", "wholesale", "in_store",
           "cos_category", "line_planning_category", "rsi_gold_crown", "whsl_rev", "units", "gc_whsl", "gc_units",
           "target_cost_landed", "pre_cost_landed", "final_cost_landed", "target_cost", "pre_cost", "final_cost",
           "cost_status", "fixed_total", "var_cost", "fixed_pp", "best_cost", "freight_rate", "landed",
           "cop_dollars", "cos_ex_tariff", "coo", "tariff_pct", "tariff_amt", "cost_plus_tariff", "cos_incl_tariff"]
NUMCOLS = ["msrp", "wholesale", "whsl_rev", "units", "gc_whsl", "gc_units", "target_cost_landed", "pre_cost_landed",
           "final_cost_landed", "target_cost", "pre_cost", "final_cost", "fixed_total", "var_cost", "fixed_pp",
           "best_cost", "freight_rate", "landed", "cop_dollars", "cos_ex_tariff", "tariff_pct", "tariff_amt",
           "cost_plus_tariff", "cos_incl_tariff"]
PILLARS = {"MAGIC": "magic", "PREMIUM": "premium", "MINIATURE": "miniature", "SERIES": "series",
           "LICENSED": "licensed", "NEW PROPERTY": "new_property", "FIRST IN SERIES": "first_in_series",
           "STORYTELLERS (orn only)": "storytellers", "POWER CORD ornaments": "power_cord",
           "LIMITED QUANTITIES": "limited_qty", "CORE": "core", "REPAINT": "repaint"}


def flag(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    s = str(v).strip().upper()
    if s in ("1", "TRUE", "Y", "YES", "1.0"):
        return 1
    if s in ("0", "FALSE", "N", "NO", "0.0", ""):
        return 0
    return None


def clean_str(s):
    s = s.astype("string").str.strip()
    return s.mask(s.isin(["", "nan", "None", "#N/A", "#REF!", "#VALUE!"]))


t, kc = load_all()
xref = []


def log_xref(df, keycol, source, year):
    x = df[[keycol, "k7"]].copy()
    x.columns = ["raw_key", "base_sku"]
    x["raw_key"] = x["raw_key"].astype(str)
    x["season_year"] = year
    x["source"] = source
    xref.append(x)


# ---------------- fact_sku_cost (2025, 2026 COS trackers) ----------------
costs = []
for key, year, fname in [("cos25", 2025, "2025 COS Tracker - Final 1.xlsx"), ("cos26", 2026, "2026 COS Tracker - Final 1.xlsx")]:
    c = t[key].copy()
    log_xref(c, "Zero Filled SKU", fname, year)
    k7 = c["k7"]
    c = c.iloc[:, :35]
    c.columns = COSCOLS
    c["base_sku"] = k7
    c["season_year"] = year
    for col in NUMCOLS:
        c[col] = num(c[col])
    for col in ["material_no_11", "alpha_basic", "merchant", "design_desc", "quarter", "cos_category",
                "line_planning_category", "cost_status", "coo"]:
        c[col] = clean_str(c[col])
    c["cos_category"] = None  # 100% #REF!/#N/A in both trackers (profile section 1)
    c["source_file"] = fname
    c = c[c.base_sku.notna()]
    costs.append(c)
cost = pd.concat(costs, ignore_index=True)
cost["has_units"] = (cost.units.fillna(0) > 0).astype(int)
# A handful of base SKUs repeat inside a tracker (different 11-char material numbers). Keep the row with units.
cost = cost.sort_values(["season_year", "base_sku", "units"], ascending=[True, True, False])
dups_cost = int(cost.duplicated(["season_year", "base_sku"]).sum())
cost = cost.drop_duplicates(["season_year", "base_sku"])

# ---------------- PLM (dedupe: max qty per base SKU x sell year) ----------------
plm = t["plm"].copy()
log_xref(plm, "SKU", "COP KPS PLM Data.xlsx", None)
plm["season_year"] = pd.to_numeric(plm["Original Sell Year -P"], errors="coerce")
plm["qty_colorway"] = num(plm["Quantity (Synced) (Colorway)"])
plm_rows_before = len(plm)
plm = plm[plm.k7.notna() & plm.season_year.notna()]
plm = plm.sort_values("qty_colorway", ascending=False).drop_duplicates(["k7", "season_year"])
plm["season_year"] = plm.season_year.astype(int)
plm_dedupe_removed = plm_rows_before - len(plm)

comp_rows = []
for i in range(1, 5):
    x = plm[["k7", "season_year", f"Fixed Cost {i} Type", f"Fixed Cost {i}"]].copy()
    x.columns = ["base_sku", "season_year", "component_raw", "amount"]
    x["amount"] = num(x["amount"])
    x["slot"] = i
    comp_rows.append(x)
comp = pd.concat(comp_rows, ignore_index=True)
comp["component_raw"] = clean_str(comp.component_raw)
comp = comp[comp.amount.fillna(0) != 0]


def comp_norm(s):
    s = (s or "").lower()
    if s == "mold" or s.startswith("tooling"):
        return "mold"
    if "handling" in s:
        return "mold_handling"
    if "paint" in s or "mask" in s:
        return "paint_mask"
    if "working model" in s:
        return "working_model"
    if "sample" in s:
        return "sample"
    return "other"


comp["component"] = comp.component_raw.map(comp_norm)
comp["source_file"] = "COP KPS PLM Data.xlsx"
comp["snapshot"] = SNAPSHOT

# ---------------- line sheets (attributes) ----------------
ls_all = []
for key, year in [("ls25", 2025), ("ls26", 2026)]:
    ls = t[key].rename(columns={
        "Licensed Product (Property) 17": "licensed", "Features 31": "features", "Packaging Direction -C 62": "pkg_direction",
        "Retail Packaging Type -C 63": "pkg_type", "Comparable Product -P 32": "comp_sku_raw",
        "Preliminary Licensing Direction -P 30": "licensor_ls", "Product Collection -C 3": "collection",
        "Product Line Sub 1 -C 2": "product_line", "Bid Quantity -P 56": "bid_qty", "Gold Crown Quantity -CWS 34": "gc_qty"})
    ls = ls[["k7", "licensed", "features", "pkg_direction", "pkg_type", "comp_sku_raw", "licensor_ls", "collection",
             "product_line", "bid_qty", "gc_qty"]].drop_duplicates("k7").rename(columns={"k7": "base_sku"})
    ls["season_year"] = year
    ls_all.append(ls)
ls = pd.concat(ls_all, ignore_index=True)

# ---------------- sales (season detail + pillar attributes) ----------------
sales, attrs = [], []
for key, year, keycol, pref, fname, as_of in [
        ("s25", 2025, "2025 SKU", "2025", "SKU Sales 2025 Full Season through 12.24.25.xlsx", "2025-12-24"),
        ("st26", 2026, "2026 SKU", "2026", "HOLIDAY 2026 - KEEPSAKES through 10.24.26 updated ST.xlsx", "2026-10-24")]:
    s = t[key].copy()
    log_xref(s, keycol, fname, year)
    s = s[s.k7.notna()].drop_duplicates("k7")
    f = pd.DataFrame({"base_sku": s.k7, "season_year": year})
    f["category"] = clean_str(s[f"{pref} Category"])
    f["sub_category"] = clean_str(s[f"{pref} Sub-Category"])
    f["core_noncore"] = clean_str(s[f"{pref} Core/Non-Core"])
    f["licensor"] = clean_str(s[f"{pref} Licensor"])
    f["property"] = clean_str(s[f"{pref} Property"])
    f["price_bucket"] = clean_str(s["Price Bucket"])
    f["supplier_code"] = clean_str(s["Supplier"]) if "Supplier" in s else None
    f["units_shipped"] = num(s[f"{pref} U Shipped"])
    f["units_sold"] = num(s[f"{pref} STD U Sold"])
    f["dollars_sold"] = num(s[f"{pref} STD $ Sold"])
    f["st_pct"] = num(s[f"{pref} % Sold (Shipped)"])
    f["dollars_per_store"] = num(s[f"{pref} $/Str"])
    f["units_per_store"] = num(s[f"{pref} U/Str"])
    f["sites_selling"] = num(s["# Sites w/ Sls"])
    f["sites_shipping"] = num(s["# Sites w/ Ship"])
    f["as_of_date"] = as_of
    f["season_complete"] = int(year == 2025)
    f["source_file"] = fname
    sales.append(f)
    # pillar headers in BOTH files read "2025 ..." (mislabelled in the 2026 file)
    for col, name in PILLARS.items():
        a = pd.DataFrame({"base_sku": s.k7, "season_year": year, "attribute": name,
                          "value": s[f"2025 {col}"].map(flag), "source": "sales_pillar"})
        attrs.append(a)
sales = pd.concat(sales, ignore_index=True)
attr = pd.concat(attrs, ignore_index=True)
attr = attr[attr.value.notna()]
attr["value"] = attr.value.astype(int)

# ---------------- 2027 qty / cost workbook ----------------
q = t["q27"].copy()
log_xref(q, "Sku", "2027 Qty COS 9.28.26 1.xlsx", 2027)
Q = lambda c: num(q[c])
q27 = pd.DataFrame({
    "base_sku": q.k7, "season_year": 2027,
    "msrp": Q("Current MSRP (Synced) (Colorway)"),
    "target_cos_pct_plm": Q("Target COSV % (Synced) (Colorway)"),
    "creative_status": clean_str(q["Creative Status"]), "sourcing_status": clean_str(q["Sourcing Status"]),
    "qty_latest": Q("Quantity (Synced) (Colorway)"), "qty_cost_sheet": Q("Cost Sheet Quantity"),
    "qty_change": Q("Qty Change vs. Initial Planning Assumption"),
    "qty_change_pct": Q("Qty Change % to Initial Planning Assumption"),
    "qty_band": clean_str(q["Qty Band"]),
    "fixed_total": Q("Total Fixed Cost"), "fixed_amortized_pp": Q("Ammortized Fixed Cost"),
    "var_cost": Q("Total Variable Cost"), "target_cost": Q("Target Cost"), "pre_cost": Q("Pre-Cost"),
    "pre_cost_var_to_target": Q("Pre-Cost Variance to Target"),
    "fob_plm": Q("FOB Cost (PLM. Cost Sheet)"), "fob_actual": Q("Actual FOB Cost (calculated)"),
    "landed_plm": Q("Landed Cost (PLM, Cost Sheet)"), "landed_actual": Q("Actual Landed Cost (calculated)"),
    "landed_diff_pp": Q("Landed Cost Diff"), "landed_diff_total": Q("Landed Cost Diff Total (based on qty)"),
    "ml_cost_impact": Q("Estimated ML Cost Impact"), "excess_var_to_target": Q("Excess Cost Variance from Target"),
    "up_to_80_flag": q["Up to 80% YN"].map(flag),
    "target_cos": Q("Target COS %"), "landed_cos_plm": Q("Landed COS (PLM)"), "actual_landed_cos": Q("Actual Landed COS"),
})
q27["source_file"] = "2027 Qty COS 9.28.26 1.xlsx"
q27["snapshot"] = "2026-09-28"
q27 = q27[q27.base_sku.notna()].drop_duplicates("base_sku")

# ---------------- dim_sku_year ----------------
p_attr = plm.rename(columns={"k7": "base_sku", "Design Description": "design_desc_plm", "Basic Material -P": "material",
                             "Features": "features_plm", "Power Source": "power_source",
                             "Licensed Product (Property)": "licensed_plm", "Product Development Path -P": "dev_path",
                             "Initial Country of Origin -C": "coo_plm", "Sourcing Configuration Name": "sourcing_config",
                             "Product Collection -C": "collection_plm", "Old Matl Num -C": "old_matl_num",
                             "Current MSRP (Synced) (Colorway)": "msrp_plm", "Packaging Cost": "packaging_cost",
                             "Materials Cost": "materials_cost", "FOB Cost": "fob_plm", "Total Fixed Cost": "fixed_total_plm",
                             "Target COSV %": "target_cosv_pct", "Pre-Cost 1 -PS": "pre_cost_plm"})
p_attr = p_attr[["base_sku", "season_year", "design_desc_plm", "material", "features_plm", "power_source", "licensed_plm",
                 "dev_path", "coo_plm", "sourcing_config", "collection_plm", "old_matl_num", "msrp_plm", "qty_colorway",
                 "packaging_cost", "materials_cost", "fob_plm", "fixed_total_plm", "target_cosv_pct", "pre_cost_plm"]]
for col in ["msrp_plm", "packaging_cost", "materials_cost", "fob_plm", "fixed_total_plm", "target_cosv_pct", "pre_cost_plm"]:
    p_attr[col] = num(p_attr[col])

keys = pd.concat([cost[["base_sku", "season_year"]], q27[["base_sku", "season_year"]],
                  sales[["base_sku", "season_year"]], p_attr[p_attr.season_year.between(2025, 2027)][["base_sku", "season_year"]]]
                 ).drop_duplicates()
dim = keys.merge(cost[["base_sku", "season_year", "material_no_11", "alpha_basic", "merchant", "design_desc", "quarter",
                       "msrp", "wholesale", "line_planning_category", "coo"]], on=["base_sku", "season_year"], how="left")
dim = dim.merge(p_attr, on=["base_sku", "season_year"], how="left")
dim = dim.merge(ls, on=["base_sku", "season_year"], how="left")
dim = dim.merge(sales[["base_sku", "season_year", "category", "sub_category", "core_noncore", "licensor", "property",
                       "price_bucket", "supplier_code"]], on=["base_sku", "season_year"], how="left")
dim["design_desc"] = dim.design_desc.fillna(dim.design_desc_plm)
dim["msrp"] = dim.msrp.fillna(dim.msrp_plm).fillna(dim.merge(q27[["base_sku", "season_year", "msrp"]], on=["base_sku", "season_year"],
                                                              how="left", suffixes=("", "_q"))["msrp_q"])
dim["coo"] = dim.coo.fillna(dim.coo_plm)
dim["features"] = clean_str(dim.features.fillna(dim.features_plm))
lic = dim.licensed.fillna(dim.licensed_plm).astype("string").str.strip().str.upper()
dim["licensed_flag"] = np.where(lic.isin(["YES", "Y", "TRUE"]), 1, np.where(lic.isin(["NO", "N", "FALSE"]), 0, np.nan))
pillar_lic = attr[attr.attribute == "licensed"][["base_sku", "season_year", "value"]].rename(columns={"value": "lic_pillar"})
dim = dim.merge(pillar_lic, on=["base_sku", "season_year"], how="left")
dim["licensed_flag"] = dim.licensed_flag.fillna(dim.lic_pillar)
dim["magic_flag"] = np.where(dim.features.isna(), np.nan, (~dim.features.isin(["Not Required", "None"])).astype(float))
dim["feature_group"] = dim.features.fillna("Unknown")
dim["wholesale"] = dim.wholesale.fillna(dim.msrp * 0.5)
dim["price_band"] = pd.cut(dim.msrp, [0, 15, 20, 30, 40, 60, 1e6], labels=["<$15", "$15-20", "$20-30", "$30-40", "$40-60", "$60+"], right=False).astype("string")
dim["carryover_flag"] = 0
prev = set(zip(cost[cost.has_units == 1].base_sku, cost[cost.has_units == 1].season_year + 1))
dim["carryover_flag"] = [int((b, y) in prev) for b, y in zip(dim.base_sku, dim.season_year)]
dim["brand"] = "Keepsakes"
dim = dim.drop(columns=["design_desc_plm", "features_plm", "licensed", "licensed_plm", "msrp_plm", "coo_plm", "lic_pillar"])
dim["snapshot"] = SNAPSHOT

for c in ["licensed_flag", "magic_flag"]:
    dim[c] = dim[c].astype("Int64")

xref_df = pd.concat(xref, ignore_index=True).drop_duplicates()

# ---------------- reference: metrics + targets (from finance baselines summary; no restricted detail) ----------------
ref = pd.DataFrame([
    ("cos_definition", None, None, "COS % = landed cost ex-tariff x units / wholesale revenue (MSRP x 0.5); landed = (variable + fixed/unit) x 1.0515 freight"),
    ("freight_multiplier", None, 1.0515, "Constant on every tracker row"),
    ("dollars_per_cop_point", None, 1322800.0, "2026 Aug LE gross revenue $132.28M / 100 (finance savings sheet base)"),
    ("cop_all_in_2026_le", 2026, 0.368, "All-in COP 36.8% ('37%')"),
    ("cop_target", 2027, 0.350, "Savings target path"),
    ("cop_target", 2028, 0.342, "Savings target path"),
    ("cop_target", 2029, 0.334, "Savings target path"),
    ("savings_target_dollars", 2027, 2400000.0, "-1.81 pt"),
    ("savings_target_dollars", 2028, 1030000.0, "-0.78 pt"),
    ("savings_target_dollars", 2029, 1030000.0, "-0.78 pt"),
], columns=["metric", "year", "value", "note"])

tables = {"dim_sku_year": dim, "fact_sku_cost": cost, "fact_fixed_cost_component": comp, "fact_qty_2027": q27,
          "fact_sales_season": sales, "dim_sku_attribute": attr, "ref_sku_xref": xref_df, "ref_metric": ref}

for name, df in tables.items():
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].astype("string")
    df["snapshot"] = df["snapshot"] if "snapshot" in df else SNAPSHOT
    df.to_parquet(os.path.join(OUT, f"{name}.parquet"), index=False)
    tables[name] = df

# ---------------- tie-outs ----------------
def close(a, b, tol):
    return bool(abs(a - b) <= tol)


tie = {}
for y, rev, cosx, tariff in [(2025, 154.3e6, 0.3175, 9.21e6), (2026, 131.0e6, 0.3235, 7.95e6)]:
    f = cost[(cost.season_year == y) & (cost.has_units == 1)]
    r = f.whsl_rev.sum(); cx = f.cop_dollars.sum() / r; ta = f.tariff_amt.sum()
    tie[f"tracker_{y}"] = {"skus_units_gt0": int(len(f)), "whsl_rev": round(r), "cos_ex_tariff": round(cx, 4),
                           "tariff_amt": round(ta), "pass": close(r, rev, 0.06e6) and close(cx, cosx, 0.0006) and close(ta, tariff, 0.01e6)}
    tie[f"tracker_{y}"]["landed_x_units_eq_cop_abs_diff"] = round(float((f.landed * f.units - f.cop_dollars).abs().sum()), 1)
drop = q27.qty_change_pct < -0.10
r1 = q27.loc[drop, "landed_diff_total"].sum()
tie["R1_qty_drop_exposure_2027"] = {"skus": int(drop.sum()), "exposure": round(float(r1)), "expected": 863691,
                                   "pass": int(drop.sum()) == 165 and close(r1, 863691, 1)}
pre_gt = int(((q27.pre_cost > 0) & (q27.pre_cost > q27.target_cost)).sum())
both = int(((q27.pre_cost > 0) & (q27.pre_cost > q27.target_cost) & (q27.landed_actual > q27.target_cost)).sum())
tie["R2_pre_cost_gate_2027"] = {"pre_gt_target": pre_gt, "pre_and_landed_gt_target": both, "expected": [94, 57],
                               "pass": pre_gt == 94 and both == 57}
tie["plm_dedupe"] = {"rows_removed": int(plm_dedupe_removed), "cost_dup_rows_removed": dups_cost}
tie["row_counts"] = {k: int(len(v)) for k, v in tables.items()}
tie["dim_coverage"] = {c: round(float(dim[dim.season_year.isin([2025, 2026])][c].notna().mean()), 3)
                       for c in ["licensed_flag", "magic_flag", "coo", "material", "msrp", "category"]}
json.dump(tie, open(os.path.join(OUT, "tieouts.json"), "w"), indent=1)
print(json.dumps(tie, indent=1))
ok = all(v.get("pass", True) for v in tie.values() if isinstance(v, dict))
print("ALL TIE-OUTS PASS" if ok else "TIE-OUT FAILURE")
sys.exit(0 if ok else 1)
