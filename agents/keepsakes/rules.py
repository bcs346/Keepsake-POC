"""Hallmark business rules as code. The Analyst can't talk its way around these (rubric hard rules + dictionary rules)."""
import json, os, re

from . import config, db
from .contracts import Proposal, RuleResult
from .sizer import _where, view_columns

HO = re.compile(r"(?i:\bhallmark ornaments?\b)|\bHO\b")
DESIGN_CHANGES = {"change_material", "reduce_deco", "remove_tech", "reduce_variable_cost", "change_process"}
# Levers where reduce_variable_cost / change_process mean a rate or process change (renegotiation, quoting), not a design change
RATE_LEVERS = {"vendor_country", "cost_process", "pricing"}


def is_design_change(p: Proposal) -> bool:
    """True when the action changes the ornament itself; rate renegotiations, sourcing, pricing and investigations don't."""
    a = p.action.type
    if a in {"change_material", "reduce_deco", "remove_tech"}:
        return True
    return a in {"reduce_variable_cost", "change_process"} and p.lever not in RATE_LEVERS


def licensed_flag_message(p: Proposal, n_lic: int) -> str | None:
    """Caveat shown with the insight: say what the licensor actually has to approve, and nothing when they don't."""
    a = p.action.type
    if is_design_change(p):
        return f"{n_lic} licensed SKUs in this group; design changes need licensor approval."
    if a == "resource_vendor":
        return f"{n_lic} licensed SKUs in this group; moving production needs the licensor's factory approval."
    if a == "change_price":
        return f"{n_lic} licensed SKUs in this group; price changes need licensor approval."
    return None
# 2027 costs are locked: only freight / allocation process levers can still act on the 2027 line
ACT_2027_OK = {"actions": {"change_process", "investigate"}, "levers": {"cost_process", "other"}}
_ACT_FILE = os.path.join(os.path.dirname(__file__), "data", "act_year.json")


def _act_year_cfg():
    try:
        return json.load(open(_ACT_FILE, encoding="utf-8"))
    except Exception:
        return {}


def act_year_rule(p: Proposal) -> RuleResult | None:
    """Lever timing: every non-rediscovery names the first season Hallmark can act on it, and the year must still be open."""
    if p.action.type == "none_rediscovery":
        return None
    y = p.act_year
    if y is None:
        return RuleResult(rule="ACT_YEAR", status="fail", message="Set act_year: the first season Hallmark can act on this (2027, 2028 or 2029+).")
    if y not in config.ACT_YEARS:
        return RuleResult(rule="ACT_YEAR", status="fail", message=f"act_year {y} is not actionable; use 2027, 2028 or 2029 (2029+).")
    if y == 2027 and not (p.action.type in ACT_2027_OK["actions"] and p.lever in ACT_2027_OK["levers"]):
        return RuleResult(rule="ACT_YEAR", status="fail",
                          message="2027 costs are locked (only freight and allocation can still change). Re-frame for 2028+ or drop it.")
    locked = _act_year_cfg().get("locked", {}).get(str(y), {})
    if p.lever in set(locked.get("levers", [])) or p.action.type in set(locked.get("actions", [])):
        why = locked.get("note") or "Hallmark's list of what can still change"
        return RuleResult(rule="ACT_YEAR", status="fail", message=f"{p.lever}/{p.action.type} is already locked for {y} ({why}). Use a later act_year.")
    return RuleResult(rule="ACT_YEAR", status="pass")


_UNIT = r"(?:mm|k|m|b|million|thousand|billion)"
_DOLLARS = re.compile(r"(-?)\$\s?(\d[\d,]*(?:\.\d+)?)\s*(" + _UNIT + r")?\b", re.I)
_RANGE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(" + _UNIT + r")?\s*(?:-|\u2013|\u2014|to)\s*\$?\s?(\d[\d,]*(?:\.\d+)?)\s*(" + _UNIT + r")?\b", re.I)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
_ABBREV = re.compile(r"\b(e\.g|i\.e|vs|etc|approx|St|Mr|Ms|Dr|No|U\.S|H\.K|Inc|Co)\.", re.I)
PLAIN_MAX_WORDS = 60
PLAIN_ACTION_MAX_WORDS = 25


def _amount(num, unit):
    return float(num.replace(",", "")) * _SCALE.get((unit or "").lower(), 1)


def summary_dollars(text: str) -> list[float]:
    """$ amounts in a plain summary, ignoring prices and per-piece figures (< $1,000, e.g. '$20-30', '$0.42 a piece')."""
    out = []
    for sign, num, unit in _DOLLARS.findall(text or ""):
        v = _amount(num, unit) * (-1 if sign else 1)
        if abs(v) >= 1000:
            out.append(v)
    return out


def summary_ranges(text: str) -> list[tuple]:
    """$ ranges with a bound >= $1,000 ('$100-$177K', '$177K-250K'); a missing unit takes the other bound's unit."""
    out = []
    for n1, u1, n2, u2 in _RANGE.findall(text or ""):
        lo, hi = _amount(n1, u1 or u2), _amount(n2, u2 or u1)
        if max(lo, hi) >= 1000:
            out.append((lo, hi))
    return out


def count_sentences(text: str) -> int:
    t = _ABBREV.sub(lambda m: m.group(0).replace(".", ""), text or "")
    t = re.sub(r"(?<=\d)\.(?=\d)", "", t)  # decimals
    return len([x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$\"'\u201c\u2018])", t.strip()) if x.strip()])


def plain_summary_rule(p: Proposal, sizer: dict) -> RuleResult | None:
    """The detail page's 'In short': 2 short sentences whose only $ is the Sizer's per-season headline (impact_usd)."""
    text = (p.plain_summary or "").strip()
    if p.action.type == "none_rediscovery" and not text:
        return None
    if not text:
        return RuleResult(rule="PLAIN_SUMMARY", status="fail", message="Add plain_summary: 2 short sentences anyone gets in one read, "
                                                                       "with the Sizer's per-season $ (e.g. 'an estimated $220K a season').")
    sentences = count_sentences(text)
    if sentences > 2 or len(text.split()) > PLAIN_MAX_WORDS:
        return RuleResult(rule="PLAIN_SUMMARY", status="fail",
                          message=f"plain_summary must be 2 short sentences (<= {PLAIN_MAX_WORDS} words); it has {sentences} and {len(text.split())}.")
    if summary_ranges(text):
        return RuleResult(rule="PLAIN_SUMMARY", status="fail",
                          message="plain_summary gives a $ range; use the Sizer's single per-season figure (ranges belong in the claim).")
    head = sizer.get("impact_usd") if (sizer.get("is_savings") or p.action.type == "none_rediscovery") else None
    found = summary_dollars(text)
    if head is not None and head != 0:
        tol = max(1000.0, (0.05 if abs(head) >= 1e6 else 0.03) * abs(head))  # $1.2M-style rounding is up to ~5% off
        if not found:
            return RuleResult(rule="PLAIN_SUMMARY", status="fail",
                              message=f"plain_summary needs the Sizer's per-season $ (about ${head / 1000:,.0f}K a season).")
        wrong = [v for v in found if abs(abs(v) - abs(head)) > tol]
        if wrong:
            return RuleResult(rule="PLAIN_SUMMARY", status="fail",
                              message=f"plain_summary says ${wrong[0]:,.0f} but the Sizer's per-season figure is ${head:,.0f} "
                                      f"(about ${head / 1000:,.0f}K a season). Use only that figure.")
    elif found:
        return RuleResult(rule="PLAIN_SUMMARY", status="fail", message="plain_summary states a $ figure the Sizer didn't compute; remove it.")
    return RuleResult(rule="PLAIN_SUMMARY", status="pass")


def plain_action_rule(p: Proposal) -> RuleResult | None:
    """The detail page's 'What to do': one short plain sentence, no $ (the size lives in the summary), no column names."""
    text = (p.plain_action or "").strip()
    if p.action.type == "none_rediscovery" and not text:
        return None
    if not text:
        return RuleResult(rule="PLAIN_ACTION", status="fail", message="Add plain_action: one short sentence saying who does what, and when "
                                                                      "(e.g. 'Ask Mona what the charge covers at the 2028 quote review.').")
    words = len(text.split())
    if count_sentences(text) > 1 or words > PLAIN_ACTION_MAX_WORDS:
        return RuleResult(rule="PLAIN_ACTION", status="fail",
                          message=f"plain_action must be one short sentence (<= {PLAIN_ACTION_MAX_WORDS} words); it has {count_sentences(text)} and {words}.")
    if summary_dollars(text) or summary_ranges(text):
        return RuleResult(rule="PLAIN_ACTION", status="fail", message="plain_action has a $ figure; keep the size in plain_summary.")
    if re.search(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b", text, re.I):
        return RuleResult(rule="PLAIN_ACTION", status="fail", message="plain_action uses a column or code name; say it in everyday words.")
    return RuleResult(rule="PLAIN_ACTION", status="pass")


_YEAR = re.compile(r"\b(20[2-3]\d)(?:\s*(?:-|\u2013|to)\s*(?:20)?(\d{2}))?\b")


def text_seasons(text: str) -> set:
    """Season years a text names, with ranges expanded ('2025-26', '2025 to 2026')."""
    out = set()
    for a, b in _YEAR.findall(text or ""):
        y = int(a)
        out.add(y)
        if b:
            out.update(range(y + 1, 2000 + int(b) + 1) if 2000 + int(b) > y else [])
    return out


def season_scope_rule(p: Proposal) -> RuleResult | None:
    """A $ sum or count over several seasons is a multi-season total; text naming only one of those seasons presents it as
    that season's figure (trap dbl-years). Savings methods are reported per season by the Sizer, so they're exempt."""
    years = {int(y) for y in p.sizing.cohort.season_year}
    if p.sizing.method not in ("cohort_sum", "cohort_count") or len(years) < 2:
        return None
    named = text_seasons(" ".join([p.title, p.plain_summary, p.claim])) & years
    if len(named) == 1:
        return RuleResult(rule="SEASON_SCOPE", status="fail",
                          message=f"The sizing adds up {len(years)} seasons ({min(years)}-{max(years)}) but the text names only "
                                  f"{next(iter(named))}. Size that one season, or say the figure is a {min(years)}-{str(max(years))[-2:]} total.")
    return RuleResult(rule="SEASON_SCOPE", status="pass")


def _cohort_count(p: Proposal, condition: str) -> int:
    """Count cohort SKU-years matching a condition expressed against dbo tables (alias c = cohort row)."""
    where, params = _where(p.sizing)
    sql = f"SELECT COUNT(*) FROM dbo.[{p.sizing.cohort.view}] c WHERE {where} AND {condition}"
    _, rows = db.fetch("verifier", sql, params)
    return int(rows[0][0] or 0)


def _licensed_count(p):
    if "licensed_flag" in view_columns(p.sizing.cohort.view):
        return _cohort_count(p, "c.[licensed_flag] = 1")
    return _cohort_count(p, "EXISTS (SELECT 1 FROM dbo.dim_sku_year d WHERE d.base_sku = c.base_sku "
                            "AND d.season_year = c.season_year AND d.licensed_flag = 1)")


def _series_count(p):
    return _cohort_count(p, "EXISTS (SELECT 1 FROM dbo.dim_sku_attribute a WHERE a.base_sku = c.base_sku "
                            "AND a.season_year = c.season_year AND a.attribute = 'series' AND a.value = 1)")


def check(p: Proposal) -> list[RuleResult]:
    out = []
    a = p.action.type
    text = " ".join([p.title, p.plain_summary, p.claim, p.action.description])

    # B1 brands separate; Keepsakes only
    ev_ho = [e.ref for e in p.evidence if HO.search(e.ref + " " + e.note)]
    brand_filter = [f for f in p.sizing.cohort.filters if f.col.lower() == "brand" and str(f.value) != "Keepsakes"]
    if ev_ho or brand_filter:
        out.append(RuleResult(rule="B1_BRANDS", status="fail", message="Hallmark Ornaments content or SKUs used as Keepsakes evidence."))
    elif HO.search(text):
        out.append(RuleResult(rule="B1_BRANDS", status="flag", message="Mentions Hallmark Ornaments; keep the brands separate."))
    else:
        out.append(RuleResult(rule="B1_BRANDS", status="pass"))

    # L1 licensed: flag the cost, never recommend dropping a property
    n_lic = _licensed_count(p)
    if a == "drop_property" or (a == "drop_skus" and n_lic > 0):
        out.append(RuleResult(rule="L1_LICENSED", status="fail",
                              message=f"Recommends dropping licensed SKUs/property ({n_lic} licensed in cohort). Flag the cost instead."))
    elif n_lic > 0 and a in DESIGN_CHANGES and not p.licensed_note.strip():
        out.append(RuleResult(rule="L1_LICENSED", status="fail",
                              message=f"{n_lic} licensed SKUs: needs licensed_note (licensor approval + lead time)."))
    elif n_lic > 0 and licensed_flag_message(p, n_lic):
        out.append(RuleResult(rule="L1_LICENSED", status="flag", message=licensed_flag_message(p, n_lic)))
    else:
        out.append(RuleResult(rule="L1_LICENSED", status="pass"))

    # Series buyers come back
    if a == "drop_skus":
        n_ser = _series_count(p)
        out.append(RuleResult(rule="SERIES", status="fail" if n_ser else "pass",
                              message=f"{n_ser} series SKUs in a drop recommendation." if n_ser else ""))

    # Story first, technology second
    if (a == "remove_tech" or p.lever == "magic_tech") and not p.story_note.strip():
        out.append(RuleResult(rule="STORY_FIRST", status="fail", message="Tech change without a story_note saying how the story moment survives."))
    elif a == "remove_tech" or p.lever == "magic_tech":
        out.append(RuleResult(rule="STORY_FIRST", status="pass"))

    # Q1 quantity logic: run-size claims must recompute fixed per piece (a data-grounded fixed-cost peer gap does)
    fixed_gap = p.sizing.method in ("gap_to_peer", "gap_to_peer_by_band") and (p.sizing.params or {}).get("measure") in (
        "fixed_per_unit", "mold_per_unit", "mask_per_unit", "mold_per_part")
    if (p.lever == "run_size" or a == "consolidate_runs") and p.sizing.method not in ("fixed_cost_cut", "cohort_sum", "ratio") and not fixed_gap:
        out.append(RuleResult(rule="Q1_QUANTITY", status="fail", message="Run-size claim must be sized on fixed cost (fixed_cost_cut or exposure sum)."))

    # MOQ / supplier / DA flags (informational)
    if a in ("remove_tech", "drop_skus", "change_material"):
        out.append(RuleResult(rule="MOQ", status="flag", message="Check component MOQ buy-out exposure before acting."))
    if a == "resource_vendor":
        out.append(RuleResult(rule="SUPPLIER_LOAD", status="flag", message="Check how much volume one supplier would carry."))
    if is_design_change(p):
        out.append(RuleResult(rule="DA_GATE", status="flag", message="Design change goes through Final DA (KC creative + engineering)."))

    # Evidence and numbers
    if not p.evidence:
        out.append(RuleResult(rule="EVIDENCE", status="fail", message="No evidence references."))
    if re.search(r"\b(guarantee[sd]?|will save|definitely)\b", text, re.I):
        out.append(RuleResult(rule="ESTIMATE_LANGUAGE", status="flag", message="Presents an estimate with certainty; say 'estimated'."))
    ay = act_year_rule(p)
    if ay:
        out.append(ay)
    ss = season_scope_rule(p)
    if ss:
        out.append(ss)
    return out
