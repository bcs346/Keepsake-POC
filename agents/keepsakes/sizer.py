"""Sizer: deterministic recompute of a proposal's number from a claim-tier view. No model.

Every $ / COS-point figure shown to Hallmark comes from here, never from the Analyst's own SQL.
"""
import threading
from typing import Optional

from . import config, db
from .contracts import Sizing

_cols_cache: dict = {}
_cols_lock = threading.Lock()

UNIT_COLS = ("units", "qty_latest", "units_booked")
PEER_METHODS = ("gap_to_peer", "gap_to_peer_by_band")


def view_columns(view: str) -> set:
    with _cols_lock:
        if view not in _cols_cache:
            _, rows = db.fetch("verifier", "SELECT LOWER(COLUMN_NAME) FROM INFORMATION_SCHEMA.COLUMNS "
                                           "WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = ?", (view,))
            _cols_cache[view] = {r[0] for r in rows}
        return _cols_cache[view]


class SizingError(ValueError):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def _col(view, name):
    n = str(name).lower().strip()
    if n not in view_columns(view):
        raise SizingError("BAD_COLUMN", f"Column '{name}' is not in {view}.")
    return f"[{n}]"


def _where(s: Sizing, filters=None):
    v = s.cohort.view
    parts, params = [], []
    years = [int(y) for y in s.cohort.season_year]
    if not years:
        raise SizingError("NO_YEAR", "season_year is required (rule K1).")
    parts.append(f"[season_year] IN ({','.join('?' * len(years))})")
    params += years
    from .contracts import Filter

    def _f(x):
        if isinstance(x, Filter):
            return x
        try:
            return Filter.model_validate(x)
        except Exception:
            raise SizingError("BAD_FILTER", f"Malformed filter {str(x)[:120]}: need col, op and value.")
    for f in (list(s.cohort.filters) if filters is None else [_f(x) for x in filters]) \
            + _coverage_filter(s):
        c = _col(v, f.col)
        if f.op in ("is null", "is not null"):
            parts.append(f"{c} {f.op.upper()}")
        elif f.op in ("in", "not in"):
            vals = f.value if isinstance(f.value, list) else [f.value]
            if not vals:
                raise SizingError("BAD_FILTER", f"Empty list for {f.col} {f.op}.")
            parts.append(f"{c} {f.op.upper()} ({','.join('?' * len(vals))})")
            params += vals
        elif f.op == "between":
            if not (isinstance(f.value, list) and len(f.value) == 2):
                raise SizingError("BAD_FILTER", f"between needs [low, high] for {f.col}.")
            parts.append(f"{c} BETWEEN ? AND ?")
            params += f.value
        else:
            if isinstance(f.value, (list, dict)):
                raise SizingError("BAD_FILTER", f"Scalar value required for {f.col} {f.op}.")
            parts.append(f"{c} {'LIKE' if f.op == 'like' else f.op} ?")
            params.append(f.value)
    return " AND ".join(parts), params


def _expr(s: Sizing, meta: Optional[dict] = None):
    """Returns (sql_expression, kind) where kind in usd|ratio|count. gap_to_peer puts its benchmark in meta['peer']."""
    v, p, cols = s.cohort.view, s.params or {}, view_columns(s.cohort.view)
    m = s.method
    if m == "cohort_count":
        return "CAST(COUNT(*) AS FLOAT)", "count"
    if m == "cohort_sum":
        if "column" not in p:
            raise SizingError("BAD_PARAMS", "cohort_sum needs params.column.")
        return f"SUM(CAST({_col(v, p['column'])} AS FLOAT))", "usd"
    if m == "ratio":
        if not {"numerator", "denominator"} <= set(p):
            raise SizingError("BAD_PARAMS", "ratio needs params.numerator and params.denominator.")
        return (f"SUM(CAST({_col(v, p['numerator'])} AS FLOAT)) / NULLIF(SUM(CAST({_col(v, p['denominator'])} AS FLOAT)), 0)",
                "ratio")
    if m in ("fixed_cost_cut", "variable_cost_cut", "per_unit_cut") and p.get("cost_line") is not None:
        from .verifier import COST_LINES, flat_cut_line_ok
        if not flat_cut_line_ok(m, p["cost_line"]):
            fam = "fixed" if m == "fixed_cost_cut" else "var"
            raise SizingError("BAD_PARAMS", f"cost_line for {m} must be one of "
                                            f"{sorted(c for c in COST_LINES if c.startswith(fam))}.")
    pct = p.get("pct")
    if m in ("fixed_cost_cut", "variable_cost_cut"):
        if pct is None or not 0 < float(pct) <= 1:
            raise SizingError("BAD_PARAMS", f"{m} needs params.pct between 0 and 1.")
    if m == "fixed_cost_cut":
        if "fixed_landed" in cols:
            return f"{float(pct)} * SUM(CAST([fixed_landed] AS FLOAT))", "usd"
        if "fixed_total" in cols:
            return f"{float(pct)} * {config.FREIGHT} * SUM(CAST([fixed_total] AS FLOAT))", "usd"
        raise SizingError("WRONG_VIEW", f"{v} has no fixed cost; use v_fixed_cost_amortization or v_cohort_cos_explorer.")
    if m == "variable_cost_cut":
        if "variable_landed" in cols:
            return f"{float(pct)} * SUM(CAST([variable_landed] AS FLOAT))", "usd"
        if {"var_cost", "units"} <= cols:
            return f"{float(pct)} * {config.FREIGHT} * SUM(CAST([var_cost] AS FLOAT) * [units])", "usd"
        raise SizingError("WRONG_VIEW", f"{v} has no variable cost; use v_cohort_cos_explorer.")
    if m == "per_unit_cut":
        u = next((c for c in UNIT_COLS if c in cols), None)
        if u is None or "usd_per_unit" not in p:
            raise SizingError("BAD_PARAMS", "per_unit_cut needs params.usd_per_unit and a view with units.")
        return f"{float(p['usd_per_unit'])} * {config.FREIGHT} * SUM(CAST([{u}] AS FLOAT))", "usd"
    if m == "cos_gap_to_target":
        if not {"cop_dollars", "whsl_rev"} <= cols or "target_cos" not in p:
            raise SizingError("BAD_PARAMS", "cos_gap_to_target needs params.target_cos and a view with cop_dollars, whsl_rev.")
        t = float(p["target_cos"])
        return f"SUM(CAST([cop_dollars] AS FLOAT)) - {t} * SUM(CAST([whsl_rev] AS FLOAT))", "usd"
    if m == "gap_to_peer":
        num, den = _peer_measure(s)
        peer, peer_n, overlap = _peer_value(s, num, den)
        try:
            share = 1.0 if p.get("share") is None else float(p["share"])
        except (TypeError, ValueError):
            raise SizingError("BAD_PARAMS", "gap_to_peer share must be a number between 0 and 1.")
        if not 0 < share <= 1:
            raise SizingError("BAD_PARAMS", "gap_to_peer share must be between 0 and 1.")
        if meta is not None:
            meta["peer"], meta["peer_overlap"] = (peer, peer_n), overlap
        return f"{share} * (SUM({num}) - {peer} * SUM({den}))", "usd"
    if m == "gap_to_peer_by_band":
        num, den = _peer_measure(s)
        share = _share(p)
        keys, min_peer = _band_spec(s)
        rates, thin = _band_rates(s, num, den, keys, min_peer)
        r = _rate_case(keys, rates)
        overlap = _peer_overlap(s)
        if meta is not None:
            meta.update(bands={"keys": keys, "min_peer": min_peer, "rates": rates, "thin": thin, "case": r, "num": num, "den": den},
                        peer_overlap=overlap,
                        n_expr=f"CAST(COUNT({r}) AS FLOAT)",
                        rev_expr=(f"SUM(CASE WHEN {r} IS NOT NULL THEN CAST([whsl_rev] AS FLOAT) END)"
                                  if "whsl_rev" in cols else "NULL"))
        return f"{share} * SUM(CASE WHEN {r} IS NOT NULL THEN {num} - {r} * {den} END)", "usd"
    raise SizingError("BAD_METHOD", f"Unknown method {m}.")


def _share(p):
    try:
        share = 1.0 if p.get("share") is None else float(p["share"])
    except (TypeError, ValueError):
        raise SizingError("BAD_PARAMS", "share must be a number between 0 and 1.")
    if not 0 < share <= 1:
        raise SizingError("BAD_PARAMS", "share must be between 0 and 1.")
    return share


# Columns a like-for-like comparison may be banded on (season_year is always a band). Categorical only: banding on an id or a
# continuous column would match nothing or everything.
BAND_COLS = ("unit_band", "step_band", "parts_band", "volume_band", "price_band", "licensed_flag", "magic_flag", "p_series",
             "carryover_flag", "material", "feature_group", "category", "photo_form_factor")
MAX_BANDS = 3
MIN_PEER_PER_BAND = 3   # QA's restatements used >= 3 peers per band; the pooled peer still needs >= 5 SKU-years in total
MIN_PEER_TOTAL = 5


def _band_spec(s: Sizing):
    p = s.params or {}
    raw = p.get("band_cols", p.get("band_col"))
    if isinstance(raw, str):
        raw = [x for x in raw.replace(",", "+").split("+")]
    if not isinstance(raw, list):
        raise SizingError("BAD_PARAMS", f"gap_to_peer_by_band needs params.band_cols: 1-{MAX_BANDS} of {list(BAND_COLS)}.")
    keys = []
    for c in raw:
        c = str(c).strip().lower()
        if c and c != "season_year" and c not in keys:
            keys.append(c)
    if not 1 <= len(keys) <= MAX_BANDS:
        raise SizingError("BAD_PARAMS", f"gap_to_peer_by_band needs 1-{MAX_BANDS} band_cols from {list(BAND_COLS)} "
                                        f"(season_year is always a band).")
    cols = view_columns(s.cohort.view)
    for c in keys:
        if c not in BAND_COLS:
            raise SizingError("BAD_PARAMS", f"band_cols: {c} is not a band column; use {list(BAND_COLS)}.")
        if c not in cols:
            raise SizingError("WRONG_VIEW", f"{s.cohort.view} has no {c}; use v_deco_build_explorer for build and size bands.")
    try:
        min_peer = int(p.get("min_peer") or MIN_PEER_PER_BAND)
    except (TypeError, ValueError):
        raise SizingError("BAD_PARAMS", "min_peer must be a whole number >= 3.")
    if min_peer < MIN_PEER_PER_BAND:
        raise SizingError("BAD_PARAMS", f"min_peer must be >= {MIN_PEER_PER_BAND} peer SKU-years per band.")
    return ["season_year"] + keys, min_peer


def _band_rates(s: Sizing, num, den, keys, min_peer):
    """Peer rate per band (season x band columns): {key tuple: (rate, n)} for bands with >= min_peer peer SKU-years.
    `thin` lists peer bands that had rows but too few to benchmark."""
    pf = (s.params or {}).get("peer_filters")
    if not isinstance(pf, list) or not pf:
        raise SizingError("BAD_PARAMS", "gap_to_peer_by_band needs params.peer_filters (the comparison group).")
    where, params = _where(s, filters=pf)
    kc = ", ".join(f"[{k}]" for k in keys)
    nn = " AND ".join(f"[{k}] IS NOT NULL" for k in keys)
    _, rows = db.fetch("verifier", f"SELECT {kc}, SUM({num}) / NULLIF(SUM({den}), 0), COUNT(*) FROM dbo.[{s.cohort.view}] "
                                   f"WHERE {where} AND {nn} GROUP BY {kc}", params)
    cw, cp = _where(s)  # only bands the cohort occupies count toward the benchmark (and the >= MIN_PEER_TOTAL bar)
    _, crow = db.fetch("verifier", f"SELECT DISTINCT {kc} FROM dbo.[{s.cohort.view}] WHERE {cw} AND {nn}", cp)
    occupied = {tuple(r) for r in crow}
    rates, thin = {}, {}
    for r in rows:
        key, val, n = tuple(r[:len(keys)]), r[len(keys)], int(r[len(keys) + 1] or 0)
        if key not in occupied:
            continue
        if val is not None and n >= min_peer:
            rates[key] = (float(val), n)
        elif n:
            thin[key] = n
    if not rates:
        raise SizingError("EMPTY_PEER", f"No band has >= {min_peer} peer SKU-years with this measure; use fewer or coarser bands.")
    if sum(n for _, n in rates.values()) < MIN_PEER_TOTAL:
        raise SizingError("SMALL_PEER", f"Matched peer bands hold only {sum(n for _, n in rates.values())} SKU-years; "
                                        f"need >= {MIN_PEER_TOTAL} for a benchmark.")
    return rates, thin


def _lit(v):
    """SQL literal for a band value read back from the view (never from the proposal)."""
    if isinstance(v, bool) or isinstance(v, int):
        return str(int(v))
    if isinstance(v, float):
        return repr(v)
    return "N'" + str(v).replace("'", "''") + "'"


def _rate_case(keys, rates):
    """CASE expression giving each cohort row its own band's peer rate (NULL when the band has no benchmark). Rates are the
    Sizer's own numbers inlined like gap_to_peer's pooled peer, so the stored SQL reruns as-is."""
    whens = " ".join("WHEN " + " AND ".join(f"[{k}] = {_lit(v)}" for k, v in zip(keys, key)) + f" THEN {rate!r}"
                     for key, (rate, _) in sorted(rates.items(), key=lambda kv: tuple(str(x) for x in kv[0])))
    return f"(CASE {whens} END)"


def _peer_overlap(s: Sizing) -> int:
    pf = (s.params or {}).get("peer_filters") or []
    pw, pp = _where(s, filters=pf)
    cw, cp = _where(s)
    _, ov = db.fetch("verifier", f"SELECT COUNT(*) FROM dbo.[{s.cohort.view}] WHERE ({cw}) AND ({pw})", cp + pp)
    return int(ov[0][0] or 0)


def _band_detail(s: Sizing, bands: dict) -> dict:
    """Per-band cohort vs peer (signed gap per band) and how much of the cohort found a benchmark."""
    keys, r, num, den = bands["keys"], bands["case"], bands["num"], bands["den"]
    where, params = _where(s)
    kc = ", ".join(f"[{k}]" for k in keys)
    _, rows = db.fetch("verifier", f"SELECT {kc}, COUNT(*), SUM({num}), SUM({den}), "
                                   f"SUM(CASE WHEN {r} IS NOT NULL THEN {num} - {r} * {den} END) "
                                   f"FROM dbo.[{s.cohort.view}] WHERE {where} GROUP BY {kc}", params)
    share = _share(s.params or {})
    cells, den_all, den_hit, n_all, n_hit = [], 0.0, 0.0, 0, 0
    for row in rows:
        key, n, cn, cd, g = tuple(row[:len(keys)]), int(row[len(keys)] or 0), row[len(keys) + 1], row[len(keys) + 2], row[len(keys) + 3]
        peer = bands["rates"].get(key)
        n_all += n
        den_all += float(cd or 0)
        if peer:
            n_hit += n
            den_hit += float(cd or 0)
        cells.append({"band": dict(zip(keys, key)), "cohort_n": n,
                      "cohort_rate": (float(cn) / float(cd)) if cn is not None and cd else None,
                      "peer_rate": peer[0] if peer else None, "peer_n": peer[1] if peer else bands["thin"].get(key, 0),
                      "gap_usd": None if (g is None or not peer) else share * float(g)})
    cells.sort(key=lambda c: -abs(c["gap_usd"] or 0))
    peer_n = sum(n for _, n in bands["rates"].values())
    return {"band_cols": keys[1:], "min_peer": bands["min_peer"], "peer_n": peer_n,
            "bands_matched": sum(1 for c in cells if c["peer_rate"] is not None), "bands_unmatched": sum(1 for c in cells if c["peer_rate"] is None),
            "cohort_n_total": n_all, "cohort_n_matched": n_hit,
            "band_coverage": round(den_hit / den_all, 4) if den_all else None,
            "negative_bands": sum(1 for c in cells if (c["gap_usd"] or 0) < 0),
            "cells": cells[:24]}


MEASURES = {"cos": ("[cop_dollars]", "[whsl_rev]"), "fixed_per_unit": ("[fixed_landed]", "[units]"),
            "variable_per_unit": ("[variable_landed]", "[units]"),
            # v_deco_build_explorer (quote lines from the H.K. deco-steps log x booked units; PLM fixed by type)
            "deco_per_step": ("[deco_landed]", "[deco_step_units]"), "deco_per_unit": ("[deco_landed]", "[units]"),
            "assy_per_unit": ("[assy_landed]", "[units]"), "molding_per_unit": ("[molding_landed]", "[units]"),
            "quote_ohp_per_unit": ("[quote_ohp_landed]", "[units]"), "pkg_per_unit": ("[quote_pkg_landed]", "[units]"),
            "mold_per_unit": ("[fx_mold_landed]", "[units]"), "mask_per_unit": ("[fx_paint_mask_landed]", "[units]"),
            "mold_per_part": ("[fx_mold_landed]", "[part_units]"), "molding_per_part": ("[molding_landed]", "[part_units]"),
            "assy_per_step": ("[assy_landed]", "[assy_step_units]"), "ohp_rate": ("[quote_ohp_landed]", "[quote_basic_landed]"),
            "components_per_unit": ("[components_landed]", "[units]")}
# Rate measures (12/03): mold_per_part / molding_per_part = $ per injection part per piece, assy_per_step = assembly $ per
# assembly step per piece, ohp_rate = the vendor's OH&P markup on total basic cost (e.g. 0.174 vs 0.15), components_per_unit =
# PCBA + components $ per piece. assy_step_units and quote_basic_landed arrive with the 12/03 view update (dataprep/views.py).
# Quote / PLM measures are NULL without a quote or line-sheet row; both groups are restricted to covered SKUs so they don't dilute.
COVERAGE = {**{m: "has_deco_quote" for m in ("deco_per_step", "deco_per_unit", "assy_per_unit", "molding_per_unit",
                                              "quote_ohp_per_unit", "pkg_per_unit", "molding_per_part", "assy_per_step",
                                              "ohp_rate", "components_per_unit")},
            "mold_per_unit": "has_plm_line", "mask_per_unit": "has_plm_line", "mold_per_part": ("has_plm_line", "has_deco_quote")}
# Measures that are a rate (cost per step, vendor overhead, packaging) rather than a build cost: no complexity check needed.
RATE_MEASURES = {"deco_per_step", "quote_ohp_per_unit", "pkg_per_unit", "assy_per_step", "ohp_rate"}
COST_VIEW_MEASURES = ("cos", "fixed_per_unit", "variable_per_unit")
BALANCE_VIEW = "v_deco_build_explorer"
COMPLEXITY_TOLERANCE = {"deco_steps": 1.20, "n_injection_parts": 1.25}
# Magic tier (Hallmark call 12/03): magic isn't one category. From the claim view dbo.v_sku_magic_tier (one row per
# base_sku x season_year, 2025-2027): magic_tier_rank 0 none, 1 one feature (light, sound or motion), 2 two features,
# 3 sound + light + motion, 4 interactive / recordable, 5 storyteller or linked interactive (radio link, about $1.60 more);
# radio_link_flag = Hallmark's STORYTELLERS pillar (incl. the linked sets); power_cord_flag = power cord vs battery.
# A SKU-year missing from the view falls back to the same SKU's nearest season (coding never conflicts across a SKU's rows).
_MT = lambda col: f"COALESCE(mt.[{col}], mf.[{col}])"
MAGIC_ST, MAGIC_PC, MAGIC_MOTION = (f"CAST({_MT('radio_link_flag')} AS FLOAT)", f"CAST({_MT('power_cord_flag')} AS FLOAT)",
                                    f"CAST({_MT('magic_motion')} AS FLOAT)")
MAGIC_TIER_SQL = f"CAST({_MT('magic_tier_rank')} AS FLOAT)"
MAGIC_LABEL_SQL = f"COALESCE({_MT('magic_tier')}, 'unknown')"
MAGIC_VIEW = "v_sku_magic_tier"
MAGIC_JOIN = (f" LEFT JOIN dbo.[{MAGIC_VIEW}] mt ON mt.base_sku = c.base_sku AND mt.season_year = c.season_year"
              f" OUTER APPLY (SELECT TOP 1 f.radio_link_flag, f.power_cord_flag, f.magic_motion, f.magic_tier_rank, f.magic_tier"
              f" FROM dbo.[{MAGIC_VIEW}] f WHERE mt.base_sku IS NULL AND f.base_sku = c.base_sku"
              f" ORDER BY ABS(f.season_year - c.season_year), f.season_year DESC) mf")
# The costlier cohort is a higher magic tier than its peers when (any of): storyteller or power-cord share >= 25 points higher,
# average tier a full tier higher, or a magic mix at least half different (total variation) with the cohort's tier also higher.
MAGIC_SHARE_GAP = 0.25
MAGIC_TIER_GAP = 1.0
MAGIC_MIX_TV = 0.5
MAGIC_MIX_TIER_GAP = 0.1  # the mix only counts when the cohort's tier is also higher (storyteller vs linked interactive: both 5)


def _coverage_filter(s: Sizing):
    from .contracts import Filter
    col = COVERAGE.get((s.params or {}).get("measure")) if s.method in PEER_METHODS else None
    return [Filter(col=c, op="=", value=1) for c in ((col,) if isinstance(col, str) else (col or ()))]


def _peer_measure(s: Sizing):
    meas = (s.params or {}).get("measure")
    if meas not in MEASURES:
        raise SizingError("BAD_PARAMS", f"{s.method} needs params.measure in {list(MEASURES)}.")
    num, den = MEASURES[meas]
    cols = view_columns(s.cohort.view)
    if num.strip("[]") not in cols or den.strip("[]") not in cols:
        better = "v_deco_build_explorer" if meas not in COST_VIEW_MEASURES else "v_cohort_cos_explorer"
        if s.cohort.view == better:
            raise SizingError("WRONG_VIEW", f"{meas} needs {num}/{den}, which {better} doesn't have yet (view update pending).")
        raise SizingError("WRONG_VIEW", f"{s.cohort.view} lacks {num}/{den}; use {better}.")
    return f"CAST({num} AS FLOAT)", f"CAST({den} AS FLOAT)"


def _peer_value(s: Sizing, num, den):
    pf = (s.params or {}).get("peer_filters")
    if not isinstance(pf, list) or not pf:
        raise SizingError("BAD_PARAMS", "gap_to_peer needs params.peer_filters (the comparison cohort).")
    where, params = _where(s, filters=pf)
    _, rows = db.fetch("verifier", f"SELECT SUM({num}) / NULLIF(SUM({den}), 0), COUNT(*) FROM dbo.[{s.cohort.view}] WHERE {where}", params)
    val, n = rows[0]
    if val is None or not n:
        raise SizingError("EMPTY_PEER", "The peer cohort matches no rows.")
    if n < 5:
        raise SizingError("SMALL_PEER", f"Peer cohort has only {n} SKU-years; need >= 5 for a benchmark.")
    cw, cp = _where(s)
    _, ov = db.fetch("verifier", f"SELECT COUNT(*) FROM dbo.[{s.cohort.view}] WHERE ({cw}) AND ({where})", cp + params)
    return float(val), int(n), int(ov[0][0] or 0)


_BAL = [("deco_steps", "deco_steps"), ("n_injection_parts", "n_injection_parts"), ("assy_steps", "assy_steps"),
        ("deco_rate", "deco_rate"), ("ohp_pct", "ohp_pct"), ("weight_oz", "weight_oz"), ("volume_in3", "volume_in3")]


def balance(s: Sizing, bands: Optional[dict] = None) -> Optional[dict]:
    """Cohort vs peer build spec (units-weighted, from the deco-steps log and PLM via v_deco_build_explorer) plus price and mix.
    Deterministic, so the reviewer can see whether a gap is like-for-like or comes from a more complex build.
    gap_to_peer_by_band: only bands with a benchmark count, and the peer is reweighted to the cohort's units in each band (the
    same mix the gap is computed on), so the table shows what is left over after matching."""
    if s.method not in PEER_METHODS or not (s.params or {}).get("peer_filters"):
        return None
    v, cols = s.cohort.view, view_columns(s.cohort.view)
    u = next((c for c in UNIT_COLS if c in cols), None)
    if u is None or "base_sku" not in cols:
        return None
    if s.method == "gap_to_peer_by_band" and not bands:
        return None
    own = v == BALANCE_VIEW
    b = "c" if own else "b"
    join = "" if own else (f" LEFT JOIN dbo.[{BALANCE_VIEW}] b ON b.base_sku = c.base_sku AND b.season_year = c.season_year")
    cu = f"CAST(c.[{u}] AS FLOAT)"
    metrics = [(name, f"SUM(CAST({b}.[{col}] AS FLOAT) * {cu})", f"SUM(CASE WHEN {b}.[{col}] IS NOT NULL THEN {cu} END)")
               for name, col in _BAL]
    metrics.append(("quote_coverage", f"SUM(CASE WHEN {b}.[deco_steps] IS NOT NULL THEN {cu} ELSE 0 END)", f"SUM({cu})"))
    if "whsl_rev" in cols:
        metrics.append(("rev_per_unit", "SUM(CAST(c.[whsl_rev] AS FLOAT))", f"SUM({cu})"))
    for flag in ("licensed_flag", "magic_flag", "p_series"):
        if flag in cols:
            metrics.append((f"{flag}_share", f"SUM(CAST(c.[{flag}] AS FLOAT) * {cu})", f"SUM({cu})"))
    metrics.append(("units_per_sku", f"SUM({cu})", "CAST(COUNT(*) AS FLOAT)"))
    tier = MAGIC_TIER_SQL
    metrics += [("storyteller_share", f"SUM({MAGIC_ST} * {cu})", f"SUM(CASE WHEN {MAGIC_ST} IS NOT NULL THEN {cu} END)"),
                ("power_cord_share", f"SUM({MAGIC_PC} * {cu})", f"SUM(CASE WHEN {MAGIC_PC} IS NOT NULL THEN {cu} END)"),
                ("motion_share", f"SUM({MAGIC_MOTION} * {cu})", f"SUM(CASE WHEN {MAGIC_MOTION} IS NOT NULL THEN {cu} END)"),
                ("magic_tier", f"SUM(({tier}) * {cu})", f"SUM(CASE WHEN ({tier}) IS NOT NULL THEN {cu} END)"),
                ("magic_coverage", f"SUM(CASE WHEN {MAGIC_ST} IS NOT NULL AND ({tier}) IS NOT NULL THEN {cu} ELSE 0 END)", f"SUM({cu})")]
    join += MAGIC_JOIN
    keys = bands["keys"] if bands else []
    kc = [f"c.[{k}]" for k in keys]
    sel = kc + [f"SUM({cu})"] + [x for _, n_, d_ in metrics for x in (n_, d_)]
    group = f" GROUP BY {', '.join(kc)}" if kc else ""
    sides = {}
    for side, filt in (("cohort", None), ("peer", s.params["peer_filters"])):
        where, params = _where(s, filters=filt)
        where = where.replace("[", "c.[")  # every _where column is bracketed
        _, rows = db.fetch("verifier", f"SELECT {', '.join(sel)} FROM dbo.[{v}] c{join} WHERE {where}{group}", params)
        sides[side] = {tuple(r[:len(keys)]): r[len(keys):] for r in rows}
    if bands:  # benchmarked bands only
        sides = {k: {key: x for key, x in d.items() if key in bands["rates"]} for k, d in sides.items()}
    out = {"cohort": {}, "peer": {}}
    for i, (name, _, _) in enumerate(metrics):
        jn, jd = 1 + 2 * i, 2 + 2 * i
        cn = sum(float(x[jn] or 0) for x in sides["cohort"].values())
        cd = sum(float(x[jd] or 0) for x in sides["cohort"].values())
        out["cohort"][name] = round(cn / cd, 4) if cd else None
        if not bands:
            pn = sum(float(x[jn] or 0) for x in sides["peer"].values())
            pd = sum(float(x[jd] or 0) for x in sides["peer"].values())
            out["peer"][name] = round(pn / pd, 4) if pd else None
            continue
        acc = wt = 0.0
        for key, x in sides["cohort"].items():
            p = sides["peer"].get(key)
            w = float(x[0] or 0)
            if p is None or not w or not x[jd] or not p[jd]:
                continue
            acc += w * float(p[jn] or 0) / float(p[jd])
            wt += w
        out["peer"][name] = round(acc / wt, 4) if wt else None
    try:
        out["cohort"]["feature_mix"], out["peer"]["feature_mix"] = _feature_mix(s, v, u, join, kc, keys, bands)
        cm, pm = out["cohort"]["feature_mix"], out["peer"]["feature_mix"]
        out["feature_mix_distance"] = round(0.5 * sum(abs(cm.get(k, 0) - pm.get(k, 0)) for k in set(cm) | set(pm)), 4) if cm and pm else None
    except Exception:  # the mix is context; the shares above still drive the check
        out["feature_mix_distance"] = None
    if bands:
        out["method"] = "benchmarked bands only; peer reweighted to the cohort's units per band"
    return out


def _feature_mix(s: Sizing, v, u, join, kc, keys, bands):
    """Units share by magic tier label (v_sku_magic_tier.magic_tier: sound, sound+light, storyteller, ...; cohort, and peer
    reweighted to the cohort's bands for by-band)."""
    cu = f"CAST(c.[{u}] AS FLOAT)"
    sel = kc + [MAGIC_LABEL_SQL, f"SUM({cu})"]
    group = ", ".join(kc + [MAGIC_LABEL_SQL])
    got = {}
    for side, filt in (("cohort", None), ("peer", s.params["peer_filters"])):
        where, params = _where(s, filters=filt)
        where = where.replace("[", "c.[")
        _, rows = db.fetch("verifier", f"SELECT {', '.join(sel)} FROM dbo.[{v}] c{join} WHERE {where} GROUP BY {group}", params)
        d = {}
        for r in rows:
            key = tuple(r[:len(keys)])
            if bands and key not in bands["rates"]:
                continue
            d.setdefault(key, {})[r[len(keys)]] = float(r[len(keys) + 1] or 0)
        got[side] = d
    tot = lambda m: sum(m.values())
    c_all = {}
    for m in got["cohort"].values():
        for k, x in m.items():
            c_all[k] = c_all.get(k, 0) + x
    ct = tot(c_all)
    cmix = {k: round(x / ct, 4) for k, x in sorted(c_all.items(), key=lambda kv: -kv[1])} if ct else {}
    p_all, wt = {}, 0.0
    for key, m in (got["cohort"].items() if bands else [((), {})]):
        pm = got["peer"].get(key) if bands else {k: x for mm in got["peer"].values() for k, x in mm.items()}
        w = tot(m) if bands else 1.0
        if not pm or not tot(pm) or not w:
            continue
        for k, x in pm.items():
            p_all[k] = p_all.get(k, 0) + w * x / tot(pm)
        wt += w
    pmix = {k: round(x / wt, 4) for k, x in sorted(p_all.items(), key=lambda kv: -kv[1])} if wt else {}
    return cmix, pmix


def magic_mismatch(s: Sizing, bal: Optional[dict]) -> Optional[str]:
    """A cost gap where the costlier group is a higher magic tier than its peers (more storytellers, power cords, more
    features) is the tech that moves with the design, not the factory or the line it's claimed on (rule D4, magic tier;
    the HP / LOTR storytellers compared with general magic). Returns a hint, or None."""
    meas = (s.params or {}).get("measure")
    if not bal or meas in RATE_MEASURES:
        return None
    c, p = bal["cohort"], bal["peer"]
    if (c.get("magic_coverage") or 0) < 0.5 or (p.get("magic_coverage") or 0) < 0.5:
        return None
    why = []
    for col, word in (("storyteller_share", "storytellers"), ("power_cord_share", "power-cord pieces")):
        if c.get(col) is not None and p.get(col) is not None and c[col] - p[col] >= MAGIC_SHARE_GAP:
            why.append(f"{c[col]:.0%} {word} vs {p[col]:.0%}")
    ct, pt = c.get("magic_tier"), p.get("magic_tier")
    if ct is not None and pt is not None and ct - pt >= MAGIC_TIER_GAP:
        why.append(f"magic tier {ct:.1f} vs {pt:.1f} (0 none ... 3 sound, light and motion, 4 interactive, 5 storyteller / linked)")
    tv = bal.get("feature_mix_distance")
    if tv is not None and tv >= MAGIC_MIX_TV and (ct or 0) - (pt or 0) >= MAGIC_MIX_TIER_GAP:  # not just a different label, same tier
        why.append(f"a magic mix {tv:.0%} different (cohort mostly {next(iter(c.get('feature_mix') or {'?': 0}))}, "
                   f"peers mostly {next(iter(p.get('feature_mix') or {'?': 0}))})")
    if not why:
        return None
    return (f"The cohort is a higher magic tier than its peers ({'; '.join(why)}), so part of the gap is the magic itself "
            f"(radio, audio, motion, power cord), not the cost the claim names (rule D4, magic tier). Compare like for like: "
            f"keep both groups on the same feature_group (filter or band_cols feature_group with gap_to_peer_by_band) and the "
            f"same storyteller / power-cord status, or make the magic the mechanism (lever magic_tech) and say so.")


def complexity_mismatch(s: Sizing, bal: Optional[dict]) -> Optional[str]:
    """A cost gap claimed between vendors/countries where the costlier group is the more complex build (more deco steps or
    injection parts) is design complexity, not vendor price (rule D4; ins-7ef02a203b). Returns a hint, or None."""
    meas = (s.params or {}).get("measure")
    if not bal or meas in RATE_MEASURES:
        return None
    c, p = bal["cohort"], bal["peer"]
    if (c.get("quote_coverage") or 0) < 0.5 or (p.get("quote_coverage") or 0) < 0.5:
        return None
    for col, tol in COMPLEXITY_TOLERANCE.items():
        if c.get(col) and p.get(col) and c[col] > tol * p[col]:
            return (f"The cohort carries {c[col]:.1f} {col.replace('_', ' ')} per piece vs {p[col]:.1f} in the peer group, so most "
                    f"of the gap is build complexity that moves with the design, not vendor price (rule D4). Compare like for like "
                    f"with method gap_to_peer_by_band (band_cols step_band / parts_band / volume_band on v_deco_build_explorer), "
                    f"or size only the rate part (measure deco_per_step, assy_per_step, ohp_rate, quote_ohp_per_unit or pkg_per_unit).")
    return None


def within(claimed, computed, kind):
    if computed is None or claimed is None:
        return False
    if kind == "count":
        return abs(claimed - computed) < 0.5
    if kind == "ratio":
        return abs(claimed - computed) <= max(0.001, config.SIZE_TOLERANCE * abs(computed))
    return abs(claimed - computed) <= max(1.0, config.SIZE_TOLERANCE * abs(computed))


def size(s: Sizing) -> dict:
    """Recompute. Returns computed value, impact $ / pts, SKU count, cohort revenue, top SKUs and the exact SQL.

    Savings sized over several seasons are reported per season (impact_usd = total / seasons) so $, COP points and the
    $100K bar are annual; computed_value stays the total the Analyst claims. The web app (total_usd) converts back to the
    total using impact_basis, so keep that string stable."""
    v = s.cohort.view
    meta: dict = {}
    expr, kind = _expr(s, meta)  # validates method / measure / view before the cohort filter is built
    where, params = _where(s)
    cols = view_columns(v)
    rev = meta.get("rev_expr") or ("SUM(CAST([whsl_rev] AS FLOAT))" if "whsl_rev" in cols else "NULL")
    sql = f"SELECT {expr} AS value, {meta.get('n_expr', 'COUNT(*)')} AS n, {rev} AS rev FROM dbo.[{v}] WHERE {where}"
    _, rows = db.fetch("verifier", sql, params)
    value, n, cohort_rev = rows[0]
    value = None if value is None else float(value)
    if kind == "usd" and s.method == "cos_gap_to_target" and value is not None:
        value = max(0.0, value)
    savings = s.method in ("fixed_cost_cut", "variable_cost_cut", "per_unit_cut", "cos_gap_to_target") + PEER_METHODS
    if s.method in PEER_METHODS and value is not None:
        value = max(0.0, value)
    n_years = len({int(y) for y in s.cohort.season_year})
    impact = value if (kind == "usd") else None
    if impact is not None and savings and n_years > 1:
        impact = impact / n_years
    peer = meta.get("peer")
    p = s.params or {}
    if s.method == "gap_to_peer" and peer:
        num, den = MEASURES[p["measure"]]
        order_expr = f"CAST({num} AS FLOAT) - {peer[0]} * CAST({den} AS FLOAT)"
        order = f"gap_vs_peer_{p['measure']}"
    elif meta.get("bands"):
        bd = meta["bands"]
        order_expr = f"{bd['num']} - {bd['case']} * {bd['den']}"
        order = f"gap_vs_band_peer_{p['measure']}"
    else:
        col = {"cohort_sum": p.get("column"), "variable_cost_cut": "variable_landed", "fixed_cost_cut": "fixed_landed"}.get(s.method)
        col = col.lower() if col and col.lower() in cols else next(
            (c for c in ("fixed_landed", "exposure_landed_diff_total", "cop_dollars", "whsl_rev", "units") if c in cols), None)
        order_expr, order = (f"CAST([{col}] AS FLOAT)", col) if col else (None, None)
    top = []
    if order_expr and n:
        _, top = db.fetch("verifier", f"SELECT TOP 10 [base_sku], [season_year], {order_expr} "
                                      f"FROM dbo.[{v}] WHERE {where} ORDER BY ABS({order_expr}) DESC", params)
    bands = None
    if meta.get("bands"):
        bands = _band_detail(s, meta["bands"])
    cohort_units = None
    if s.method in PEER_METHODS and value is not None:  # the units the gap is spread over (per-piece checks, lead promotion)
        uc = next((c for c in UNIT_COLS if c in cols), None)
        if uc:
            r_ = meta["bands"]["case"] if meta.get("bands") else None
            ue = f"SUM(CASE WHEN {r_} IS NOT NULL THEN CAST([{uc}] AS FLOAT) END)" if r_ else f"SUM(CAST([{uc}] AS FLOAT))"
            cohort_units = db.fetch("verifier", f"SELECT {ue} FROM dbo.[{v}] WHERE {where}", params)[1][0][0]
    bal = None
    try:
        bal = balance(s, meta.get("bands"))
    except Exception as e:  # context for the reviewer; never block sizing on it, but leave a trace (complexity check fails open)
        try:
            from opentelemetry import trace
            trace.get_current_span().record_exception(e)
        except Exception:
            pass
    return {
        "kind": kind, "computed_value": value, "n_skus": int(n or 0),
        "impact_usd": impact, "impact_pts": None if impact is None else impact / config.USD_PER_COP_POINT,
        "impact_basis": f"per season, average of {n_years} seasons" if (impact is not None and savings and n_years > 1) else "as sized",
        "is_savings": savings, "cohort_whsl_rev": None if cohort_rev is None else float(cohort_rev),
        "match": within(s.claimed_value, value, kind),
        "claimed_value": s.claimed_value,
        "top_skus": [{"base_sku": r[0], "season_year": r[1], order: r[2]} for r in top],
        "sql": sql, "params": [str(x) for x in params], "view": v,
        **({"peer_value": peer[0], "peer_n": peer[1], "peer_overlap": meta.get("peer_overlap", 0)} if peer else {}),
        **({"cohort_units": float(cohort_units)} if cohort_units else {}),
        **({"bands": bands, "peer_n": bands["peer_n"], "peer_overlap": meta.get("peer_overlap", 0),
            "band_coverage": bands["band_coverage"]} if bands else {}),
        **({"balance": bal} if bal else {}),
        **({"complexity_mismatch": cm} if (cm := complexity_mismatch(s, bal)) else {}),
        **({"magic_mismatch": mm} if (mm := magic_mismatch(s, bal)) else {}),
    }
