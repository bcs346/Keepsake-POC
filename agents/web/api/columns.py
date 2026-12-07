"""Column metadata for SKU rows: human labels, display kind, alignment and how a full-cohort total is computed.

kind: money (additive $) | money_unit ($ per piece) | count | pct (fraction: 0.3235 = 32.35%) | text | year.
total: "sum" | "weighted:<weight col>" ($ per piece averaged over units) | "ratio:<num>/<den>" | "wavg:<weight col>" | None.
Flags (0/1) are text with Yes/No values. Unknown columns fall back to a humanized name and a type-based kind.
"""
import re

HIDDEN = {"thumb_256"}  # served as /api/thumbs URLs instead
FLAG_SUFFIX = "_flag"

# name: (label, kind, total)
SPEC = {
    "season_year": ("Season", "year", None),
    "base_sku": ("SKU", "text", None),
    "design_desc": ("Design", "text", None),
    "brand": ("Brand", "text", None),
    "category": ("Category", "text", None),
    "sub_category": ("Sub-category", "text", None),
    "feature_group": ("Feature group", "text", None),
    "coo": ("Country of origin", "text", None),
    "supplier_code": ("Supplier", "text", None),
    "sourcing_config": ("Sourcing setup", "text", None),
    "material": ("Material", "text", None),
    "price_band": ("Price band", "text", None),
    "unit_band": ("Unit band", "text", None),
    "qty_band": ("Quantity band", "text", None),
    "dev_path": ("Development path", "text", None),
    "licensor": ("Licensor", "text", None),
    "property": ("Property", "text", None),
    "revenue_basis": ("Revenue basis", "text", None),
    "cost_status": ("Cost status", "text", None),
    "creative_status": ("Creative status", "text", None),
    "sourcing_status": ("Sourcing status", "text", None),
    "source_file": ("Source file", "text", None),
    "snapshot": ("Snapshot", "text", None),
    "as_of_date": ("Sales as of", "text", None),
    # volumes
    "units": ("Units", "count", "sum"),
    "units_shipped": ("Units shipped", "count", "sum"),
    "units_sold": ("Units sold", "count", "sum"),
    "units_booked": ("Units booked", "count", "sum"),
    "qty_cost_sheet": ("Cost-sheet qty", "count", "sum"),
    "qty_latest": ("Latest qty", "count", "sum"),
    "qty_change": ("Qty change", "count", "sum"),
    "sites_selling": ("Stores selling", "count", None),
    "sites_shipping": ("Stores shipped", "count", None),
    # $ totals
    "whsl_rev": ("Wholesale revenue", "money", "sum"),
    "cop_dollars": ("Cost of product", "money", "sum"),
    "variable_landed": ("Variable cost (landed)", "money", "sum"),
    "fixed_landed": ("Fixed cost (landed)", "money", "sum"),
    "fixed_total": ("Fixed cost (tooling)", "money", "sum"),
    "tariff_amt": ("Tariff", "money", "sum"),
    "cost_plus_tariff": ("Cost incl. tariff", "money", "sum"),
    "dollars_sold": ("Retail $ sold", "money", "sum"),
    "exposure_landed_diff_total": ("Exposure (landed cost diff)", "money", "sum"),
    "exposure_fixed_amortization": ("Exposure (fixed amortization)", "money", "sum"),
    "exposure_if_qty_cut_10pct": ("Exposure if qty -10%", "money", "sum"),
    "ml_cost_impact": ("Cost change vs plan", "money", "sum"),
    "fx_mold": ("Mold", "money", "sum"),
    "fx_mold_handling": ("Mold handling", "money", "sum"),
    "fx_paint_mask": ("Paint mask", "money", "sum"),
    "fx_sample": ("Samples", "money", "sum"),
    "fx_working_model": ("Working model", "money", "sum"),
    "fx_other": ("Other fixed", "money", "sum"),
    # $ per piece
    "msrp": ("Retail price", "money_unit", "weighted:units"),
    "wholesale": ("Wholesale price", "money_unit", "weighted:units"),
    "var_cost": ("Variable cost / pc", "money_unit", "weighted:units"),
    "fixed_pp": ("Fixed cost / pc", "money_unit", "weighted:units"),
    "landed": ("Landed cost / pc", "money_unit", "weighted:units"),
    "target_cost": ("Target cost / pc", "money_unit", "weighted:units"),
    "pre_cost": ("Pre-cost / pc", "money_unit", "weighted:units"),
    "fob_plm": ("FOB (PLM) / pc", "money_unit", "weighted:units"),
    "fob_actual": ("FOB (actual) / pc", "money_unit", "weighted:units"),
    "landed_plm": ("Landed (PLM) / pc", "money_unit", "weighted:units"),
    "landed_actual": ("Landed (actual) / pc", "money_unit", "weighted:units"),
    "target_cost_landed": ("Target landed / pc", "money_unit", "weighted:units"),
    "pre_cost_landed": ("Pre-cost landed / pc", "money_unit", "weighted:units"),
    "final_cost_landed": ("Final variable cost / pc", "money_unit", "weighted:units"),
    "landed_vs_target_pp": ("Landed vs target / pc", "money_unit", "weighted:units"),
    "dollars_per_store": ("Retail $ per store", "money_unit", None),
    "units_per_store": ("Units per store", "count", None),
    "freight_rate": ("Freight multiplier", "text", None),
    # ratios
    "cos_ex_tariff": ("COS before tariffs", "pct", "ratio:cop_dollars/whsl_rev"),
    "cos_incl_tariff": ("COS with tariffs", "pct", "wavg:whsl_rev"),
    "variable_cos": ("Variable COS", "pct", "wavg:whsl_rev"),
    "fixed_cos": ("Fixed COS", "pct", "wavg:whsl_rev"),
    "fixed_cos_share": ("Fixed COS points", "pct", "ratio:fixed_landed/whsl_rev"),
    "fixed_share_landed": ("Fixed share of landed", "pct", None),
    "tariff_pct": ("Tariff rate", "pct", None),
    "st_pct": ("Sell-through", "pct", "ratio:units_sold/units_shipped"),
    "qty_change_pct": ("Qty change %", "pct", "ratio:qty_change/qty_cost_sheet"),
    "target_cos": ("Target COS", "pct", None),
    "actual_landed_cos": ("Landed COS (actual)", "pct", None),
    "photo_confidence": ("Photo read confidence", "pct", None),
    # photo attributes (model-extracted signals)
    "photo_form_factor": ("Form factor (photo)", "text", None),
    "photo_silhouette_complexity": ("Silhouette complexity 1-5 (photo)", "count", None),
    "photo_deco_color_count": ("Deco colors (photo)", "text", None),
    "photo_deco_techniques": ("Deco techniques (photo)", "text", None),
    "photo_part_count_est": ("Part count (photo est.)", "text", None),
    "photo_magic_visible": ("Magic visible (photo)", "text", None),
    "photo_story_moment": ("Story moment (photo)", "text", None),
    "photo_display_readability": ("Display readability 1-5 (photo)", "count", None),
    # flags
    "licensed_flag": ("Licensed", "text", None),
    "magic_flag": ("Magic", "text", None),
    "carryover_flag": ("Carryover", "text", None),
    "season_complete": ("Full season", "text", None),
    "over_target_flag": ("Over target", "text", None),
    "pre_cost_over_target_flag": ("Pre-cost over target", "text", None),
    "qty_drop_gt10_flag": ("Qty cut > 10%", "text", None),
    "up_to_80_flag": ("Top 80% of increases", "text", None),
    "p_magic": ("Magic pillar", "text", None),
    "p_premium": ("Premium", "text", None),
    "p_miniature": ("Miniature", "text", None),
    "p_series": ("Series", "text", None),
    "p_licensed": ("Licensed pillar", "text", None),
    "p_new_property": ("New property", "text", None),
    "p_first_in_series": ("First in series", "text", None),
    "p_storytellers": ("Storytellers", "text", None),
    "p_power_cord": ("Power cord", "text", None),
    "p_limited_qty": ("Limited quantity", "text", None),
    "p_core": ("Core", "text", None),
    "p_repaint": ("Repaint", "text", None),
    # v_deco_build_explorer (12/2): H.K. deco-steps quotes x booked units, PLM fixed cost by type, size
    "has_deco_quote": ("Has a deco quote", "text", None),
    "has_plm_line": ("On a PLM line sheet", "text", None),
    "quote_ties_booked": ("Quote matches booked cost", "text", None),
    "vendor": ("Vendor", "text", None),
    "vendor_code": ("Vendor code", "text", None),
    "price_band_hk": ("Price band (H.K. log)", "text", None),
    "step_band": ("Deco steps", "text", None),
    "parts_band": ("Injection parts", "text", None),
    "volume_band": ("Size (cubic inches)", "text", None),
    "volume_in3": ("Size (cubic inches)", "count", None),
    "weight_oz": ("Weight (oz)", "count", None),
    "deco_steps": ("Deco steps", "count", None),
    "deco_steps_nonstd": ("Non-standard deco steps", "count", None),
    "n_injection_parts": ("Injection parts", "count", None),
    "n_molds": ("Molds", "count", None),
    "assy_steps": ("Assembly steps", "count", None),
    "ohp_pct": ("Vendor overhead and profit", "pct", None),
    "deco_rate": ("Deco cost per step", "money_unit", None),
    "deco_step_units": ("Deco steps × units", "count", "sum"),
    "part_units": ("Parts × units", "count", "sum"),
    "assy_step_units": ("Assembly steps × units", "count", "sum"),
    "deco_landed": ("Deco cost (landed)", "money", "sum"),
    "paint_landed": ("Paint (landed)", "money", "sum"),
    "deco_labor_landed": ("Deco labor (landed)", "money", "sum"),
    "assy_landed": ("Assembly (landed)", "money", "sum"),
    "molding_landed": ("Molding (landed)", "money", "sum"),
    "components_landed": ("Components (landed)", "money", "sum"),
    "quote_pkg_landed": ("Packaging (landed)", "money", "sum"),
    "quote_ohp_landed": ("Vendor overhead and profit (landed)", "money", "sum"),
    "quote_var_landed": ("Quoted variable cost (landed)", "money", "sum"),
    "quote_basic_landed": ("Quoted basic cost before overhead (landed)", "money", "sum"),
    "fx_mold_landed": ("Mold (landed)", "money", "sum"),
    "fx_paint_mask_landed": ("Paint mask (landed)", "money", "sum"),
    "fx_sample_landed": ("Samples (landed)", "money", "sum"),
    "fx_working_model_landed": ("Working model (landed)", "money", "sum"),
    "fx_mold_handling_landed": ("Mold handling (landed)", "money", "sum"),
    "fx_other_landed": ("Other fixed (landed)", "money", "sum"),
}
FLAGS = {n for n in SPEC if n.endswith(FLAG_SUFFIX) or n.startswith("p_") or n in ("season_complete", "photo_magic_visible")}
WEIGHT_FALLBACK = ("units", "qty_latest", "units_booked")


def _humanize(name):
    s = re.sub(r"_pct$", " %", name).replace("_pp", " / pc").replace("_", " ").strip()
    return s[:1].upper() + s[1:]


def meta(name: str, sample=None) -> dict:
    n = name.lower()
    if n in SPEC:
        label, kind, _ = SPEC[n]
    else:
        label = _humanize(n)
        kind = "text" if not isinstance(sample, (int, float)) or isinstance(sample, bool) else (
            "pct" if n.endswith("_pct") or "cos" in n else "money" if "cost" in n or "rev" in n or "dollar" in n else "count")
    return {"name": name, "label": label, "kind": kind, "align": "left" if kind == "text" and n not in ("freight_rate",) else "right"}


def is_flag(name):
    return name.lower() in FLAGS


def total_expr(name: str, cols: set):
    """SQL expression for a full-cohort total, plus a short rule string. None when no total makes sense."""
    n = name.lower()
    rule = SPEC.get(n, (None, None, None))[2]
    if rule is None:
        return None, None
    c = f"CAST([{n}] AS FLOAT)"
    if rule == "sum":
        return f"SUM({c})", "sum"
    kind, _, arg = rule.partition(":")
    if kind == "weighted":
        w = arg if arg in cols else next((x for x in WEIGHT_FALLBACK if x in cols), None)
        if not w:
            return None, None
        return (f"SUM({c} * CAST([{w}] AS FLOAT)) / NULLIF(SUM(CASE WHEN [{n}] IS NOT NULL THEN CAST([{w}] AS FLOAT) END), 0)",
                f"average per piece, weighted by {SPEC.get(w, (w,))[0].lower()}")
    if kind == "wavg":
        if arg not in cols:
            return None, None
        return (f"SUM({c} * CAST([{arg}] AS FLOAT)) / NULLIF(SUM(CASE WHEN [{n}] IS NOT NULL THEN CAST([{arg}] AS FLOAT) END), 0)",
                f"weighted by {SPEC[arg][0].lower()}")
    if kind == "ratio":
        num, den = arg.split("/")
        if num not in cols or den not in cols:
            return None, None
        return (f"SUM(CAST([{num}] AS FLOAT)) / NULLIF(SUM(CAST([{den}] AS FLOAT)), 0)",
                f"{SPEC[num][0]} ÷ {SPEC[den][0]}")
    return None, None
