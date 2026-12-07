"""Typed contract between the Analyst and the Verifier ("explore freely, claim deterministically").

The Analyst may discover anything with free SQL and Python, but a claim reaches Hallmark only as a Proposal whose
number the Verifier can recompute from a claim-tier view (v_*) with a whitelisted method.
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

VIEWS = ("v_sku_cost_waterfall", "v_fixed_cost_amortization", "v_qty_change_exposure",
         "v_sell_through_by_attribute", "v_cohort_cos_explorer", "v_coo_vendor_compare", "v_deco_build_explorer",
         "v_sku_cost_2027")
OPS = ("=", "!=", "<", "<=", ">", ">=", "in", "not in", "between", "is null", "is not null", "like")
METHODS = ("cohort_sum", "cohort_count", "ratio", "fixed_cost_cut", "variable_cost_cut", "per_unit_cut", "cos_gap_to_target",
           "gap_to_peer", "gap_to_peer_by_band")
LEVERS = ("fixed_cost_amortization", "run_size", "tooling_reuse", "material", "deco_steps", "undercuts", "moq",
          "size_box", "packaging", "vendor_country", "mix", "magic_tech", "pricing", "cost_process", "other")
ACTIONS = ("reduce_fixed_cost", "reduce_variable_cost", "consolidate_runs", "change_material", "reduce_deco",
           "resource_vendor", "rebalance_mix", "drop_skus", "drop_property", "remove_tech", "change_price",
           "change_process", "investigate", "none_rediscovery")


def _id(prefix):
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8]}"


class Filter(BaseModel):
    col: str
    op: Literal[OPS]  # type: ignore[valid-type]
    value: Any = None


class Cohort(BaseModel):
    view: Literal[VIEWS]  # type: ignore[valid-type]
    season_year: list[int] = Field(description="Always required (rule K1: join/filter on season_year).")
    filters: list[Filter] = []

    @field_validator("season_year", mode="before")
    @classmethod
    def _listify(cls, v):
        return [v] if isinstance(v, int) else v


class Sizing(BaseModel):
    method: Literal[METHODS]  # type: ignore[valid-type]
    cohort: Cohort
    params: dict = Field(default_factory=dict, description=(
        "cohort_sum: {column}; ratio: {numerator, denominator}; fixed_cost_cut / variable_cost_cut: {pct} (0-1); "
        "per_unit_cut: {usd_per_unit}; cos_gap_to_target: {target_cos} (0-1); fixed_cost_cut / variable_cost_cut / per_unit_cut also "
        "take cost_line, the quote / PLM line the cut targets (var:deco, var:assy, var:molding, var:ohp, var:pkg, var:components, "
        "var:other for one flat charge, fixed:mold, fixed:mask; default: the whole fixed or variable cost), so count-once notes "
        "only pair it with ideas on the same money; "
        "gap_to_peer: {measure, peer_filters: [filters], share: 0-1 (default 1)} - the Sizer computes the peer benchmark from "
        "peer_filters (same view and years; groups must not overlap) and sizes the cohort's gap to it. measure: cos | "
        "fixed_per_unit | variable_per_unit (any cost view); on v_deco_build_explorer also deco_per_step (vendor rate only), "
        "deco_per_unit, assy_per_unit, molding_per_unit, quote_ohp_per_unit, pkg_per_unit, mold_per_unit, mask_per_unit, and the rate "
        "measures mold_per_part, molding_per_part ($ per injection part per piece), assy_per_step ($ per assembly step per piece), "
        "ohp_rate (vendor OH&P markup on total basic cost, e.g. 0.174 vs 0.15) and components_per_unit. "
        "gap_to_peer_by_band: {measure, peer_filters, band_cols: 1-3 of unit_band | step_band | parts_band | volume_band | "
        "price_band | licensed_flag | magic_flag | p_series | carryover_flag | material | feature_group | category | "
        "photo_form_factor, min_peer: >= 3 (default 3), share} - like-for-like: the Sizer benchmarks each season x band "
        "against the peers in that same band (bands with fewer than min_peer peers are left out and the coverage is reported) "
        "and adds up the signed gaps. Use it when the groups differ in run size, size or build (deco steps, parts). "
        "Savings over several season_years are reported per season"))
    claimed_value: float = Field(description="The Analyst's number: $ for savings/sum methods, ratio 0-1 for ratio, count for cohort_count.")
    claimed_skus: Optional[int] = None


class Evidence(BaseModel):
    kind: Literal["sql", "doc", "python", "photo"]
    ref: str
    note: str = ""


class Action(BaseModel):
    type: Literal[ACTIONS]  # type: ignore[valid-type]
    description: str


class ProposalDraft(BaseModel):
    """What the Analyst writes. IDs, run and model are stamped by code."""
    revision_of: Optional[str] = Field(None, description="proposal_id of the proposal this revises (one revision allowed).")
    title: str = Field(max_length=120, description="Plain-language headline a merchant understands in 5 seconds (<= 14 words).")
    plain_summary: str = Field("", max_length=400, description=(
        "'In short' for the detail page: 2 short sentences anyone gets in one read: what's going on, what to do, and the Sizer's "
        "per-season $ (impact_usd from what_if, e.g. 'up to $220K a season'). No other $ figure, no jargon. Required "
        "except for rediscoveries."))
    plain_action: str = Field("", max_length=200, description=(
        "'What to do' for the detail page: ONE short plain sentence (<= 25 words) naming who does what, and when, e.g. 'Ask Mona "
        "what the charge covers at the 2028 quote review.' No $ figures, no jargon. Required except for rediscoveries."))
    next_step: str = Field("", max_length=300, description=(
        "'Next step' (the card's one line): what to check first and what to do if it holds, <= 30 words, e.g. 'Get Minimax and "
        "Wan Ho to quote assembly on the same 3 cars. If the gap holds, renegotiate for 2028.' No $ figures, no SKU codes. "
        "Required except for rediscoveries."))
    feasibility_score: Optional[int] = Field(None, ge=1, le=10, description=(
        "Proposed feasibility 1-10 (how easy to act on if the number holds), scored with the insight-writing rubric. Never used "
        "for ranking. Leave empty for rediscoveries."))
    short_name: str = Field("", max_length=60, description=(
        "The idea in 2-5 plain words, used when another idea's count-once note names it (e.g. 'Mona packaging', 'bigger "
        "sculpts', 'paint steps'). No $, no SKU codes. Leave empty for rediscoveries."))
    feasibility_reason: str = Field("", max_length=300, description=(
        "One plain line on what makes it easy or hard to act on (licensor approval, factory move, what customers see). No $."))
    claim: str = Field(description="2-3 plain sentences: what, how big (estimated $ and COP pts), for which SKUs, what to do.")
    lever: Literal[LEVERS]  # type: ignore[valid-type]
    action: Action
    sizing: Sizing
    evidence: list[Evidence] = Field(default_factory=list, description="SQL you ran (ref = the query), docs (ref = doc + page), python.")
    why_non_obvious: str = Field("", description="Why the team would not already see this, or which known finding it rediscovers (R1..R9, F1, F2).")
    confounders: list[str] = []
    confidence: Literal["low", "medium", "high"] = "medium"
    owner_role: Literal["merchant", "art_director", "editor", "engineer", "sourcing", "finance"] = "merchant"
    story_note: str = Field("", description="Required for magic/tech changes: how the story moment survives.")
    licensed_note: str = Field("", description="Required when licensed SKUs change: licensor approval + lead time. Never drop a property.")
    kpi_basis: str = "tracker COS ex-tariff"
    act_year: Optional[int] = Field(None, description=(
        "First season Hallmark can act on this: 2027 (costs locked; freight/allocation only), 2028 (in concept; vendor allocation "
        "not done, the year with room to act) or 2029 (2029 and later). Required for anything except a rediscovery."))
    verify_check: str = Field("", max_length=600, description=(
        "The one check that would prove or disprove this (e.g. 'paired Sri Lanka vs Thailand mold quotes for the 71 SKUs'). "
        "Required for a Lead: a sized discovery that clears every rule but not yet the evidence bar."))

    @field_validator("act_year", mode="before")
    @classmethod
    def _year(cls, v):
        if v in (None, "", 0):
            return None
        y = int(str(v).strip().rstrip("+"))
        return 2029 if y > 2029 else y


class Proposal(ProposalDraft):
    proposal_id: str = Field(default_factory=lambda: _id("prop"))
    run_id: str
    analyst_model: str = ""


class RuleResult(BaseModel):
    rule: str
    status: Literal["pass", "flag", "fail"]
    message: str = ""


class Verdict(BaseModel):
    proposal_id: str
    verdict: Literal["accept", "revise", "reject"]
    reason_codes: list[str] = []
    hints: list[str] = []
    computed_value: Optional[float] = None
    impact_usd: Optional[float] = None
    impact_pts: Optional[float] = None
    n_skus: Optional[int] = None
    tag: Optional[Literal["discovery", "rediscovery", "lead"]] = None
    insight_id: Optional[str] = None
    flags: list[str] = []
