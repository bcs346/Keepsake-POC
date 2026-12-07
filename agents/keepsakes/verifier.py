"""Verifier: MAF sequential workflow  Sizer -> Rules -> Reviewer -> Gate.  Only writer of pilot.*.

Deterministic stages run first; the paid Reviewer call is skipped when code already decided.
"""
import asyncio, json, os, time, uuid
from dataclasses import dataclass, field
from typing import Optional

from opentelemetry import trace

from . import config, db, llm, overlap, reviewer, rules, sizer, store
from .contracts import Proposal, Sizing, Verdict

tracer = trace.get_tracer("keepsakes.verifier")

HARD_REJECT_RULES = {"B1_BRANDS", "SERIES"}
MIN_BAND_COVERAGE = 0.5  # gap_to_peer_by_band: share of the cohort's measure denominator that found a benchmarked band
# Revision policy (12/03): a proposal gets ONE revision for a quality problem the reviewer found (these codes). Send-backs
# for things a rewrite or a corrected spec fixes (Sizer spec, rule fields, hard-rule wording, reviewer outage) don't use it
# up; a chain still stops at MAX_CHAIN proposals.
CONSUMING_CODES = {"BELOW_QUALITY_BAR", "LEAD_NEEDS_CHECK", "WRONG_OR_MISLEADING", "NOT_SIZED_IN_USD"}
MAX_CHAIN = 4
MAX_REVIEW_HINTS = 5

# Static coaching per weak rubric dimension (generic guidance, not the reviewer's reasoning: no gaming signal)
COACH = {
    "cos_impact": "cos_impact: size a data-grounded saving (gap_to_peer or gap_to_peer_by_band) and separate exposure from savings.",
    "evidence_grounding": "evidence_grounding: avoid assumed percentages and outcome-selected cohorts; benchmark against a like-for-like peer cohort.",
    "actionability": "actionability: name the owner role, the first step in January and the 2028 decision it changes.",
    "fixed_run_supplier_logic": "fixed_run_supplier_logic: recompute fixed per piece at the new run size and account for MOQs and supplier load.",
    "manufacturability": "manufacturability: state DFM, tooling and packaging consequences and how an engineer would verify them.",
    "quality_price_value": "quality_price_value: state the effect on quality, displayworthiness, giftability and price-value.",
    "story_integrity": "story_integrity: show how the story moment survives any tech or design change.",
    "portfolio_balance": "portfolio_balance: say how core traditions, collectors and new audiences are affected.",
    "orthodoxy_handling": "orthodoxy_handling: name the orthodoxy you challenge and the risk if it is right.",
}


@dataclass
class VState:
    proposal: Proposal
    reviewer_model: str
    trace_id: str = ""
    sizer: dict = field(default_factory=dict)
    sizer_error: Optional[str] = None
    rules: list = field(default_factory=list)
    review: Optional[dict] = None
    codes: list = field(default_factory=list)
    hints: list = field(default_factory=list)
    decided: Optional[str] = None  # set when a deterministic stage already decided
    check: Optional[dict] = None  # lead promotion: the proving check's result, computed by code (scripts/lead_checks.py)
    promotes: Optional[str] = None  # lead promotion: the lead's insight_id (excluded from its own feed overlap)
    t0: float = field(default_factory=time.time)


def _sizer_stage(s: VState):
    with tracer.start_as_current_span("verifier.sizer") as sp:
        try:
            s.sizer = sizer.size(s.proposal.sizing)
        except sizer.SizingError as e:
            s.sizer_error, s.decided = str(e), "revise"
            s.codes.append(f"SIZE_SPEC_{e.code}")
            s.hints.append(str(e))
            return
        sp.set_attributes({"computed_value": s.sizer["computed_value"] or 0, "match": s.sizer["match"], "n_skus": s.sizer["n_skus"]})
        if s.sizer["n_skus"] == 0:
            s.decided = "revise"; s.codes.append("EMPTY_COHORT"); s.hints.append("The cohort matches no rows in the claim view.")
        elif not s.sizer["match"]:
            s.decided = "revise"; s.codes.append("SIZE_MISMATCH")
            cv = s.sizer["computed_value"]
            s.hints.append(f"Sizer computed {'no value' if cv is None else format(cv, ',.4f')} ({s.sizer['kind']}) for this cohort vs claimed "
                           f"{s.proposal.sizing.claimed_value:,.4f}. Use the Sizer's number or fix the cohort definition.")
        elif s.sizer.get("peer_overlap"):  # a claim's peer group must not contain the cohort (what-if may explore it)
            s.decided = "revise"; s.codes.append("SIZE_SPEC_PEER_OVERLAP")
            s.hints.append(f"{s.sizer['peer_overlap']} SKU-years are in both the cohort and the peer group; make the groups disjoint.")
        elif s.sizer["is_savings"] and (s.sizer["impact_usd"] or 0) <= 0:
            s.decided = "reject"; s.codes.append("NO_IMPACT")
            s.hints.append("The Sizer finds no saving for this group against its comparison (the gap is zero or runs the other way).")
        elif (s.sizer["is_savings"] and s.proposal.action.type != "none_rediscovery"
              and abs(s.sizer["impact_usd"] or 0) < config.MIN_DISCOVERY_USD):
            s.decided = "reject"; s.codes.append("BELOW_MATERIALITY")  # can never publish; don't pay for a review
            s.hints.append(_materiality_hint(s.sizer))
        elif (s.sizer.get("band_coverage") is not None and s.sizer["band_coverage"] < MIN_BAND_COVERAGE
              and s.proposal.action.type != "none_rediscovery"):
            s.decided = "revise"; s.codes.append("LOW_BAND_COVERAGE")
            b = s.sizer.get("bands") or {}
            s.hints.append(f"Only {s.sizer['band_coverage']:.0%} of the group's volume sits in a band with >= {b.get('min_peer', 3)} "
                           f"comparison SKU-years ({b.get('bands_unmatched', 0)} bands have none), so the $ describes a different "
                           f"group than the claim. Narrow the group to the matched bands, or use coarser bands.")
        elif s.sizer.get("complexity_mismatch") and _is_vendor_claim(s.proposal):
            s.decided = "revise"; s.codes.append("COMPLEXITY_MISMATCH")
            s.hints.append(s.sizer["complexity_mismatch"])
        elif s.sizer.get("magic_mismatch") and not _magic_is_the_mechanism(s.proposal):
            s.decided = "revise"; s.codes.append("MAGIC_TIER_MISMATCH")  # any claim: a tier gap confounds every cost line
            s.hints.append(s.sizer["magic_mismatch"])


VENDOR_COLS = {"coo", "vendor", "vendor_code", "supplier_code", "sourcing_config"}


def _magic_is_the_mechanism(p: Proposal) -> bool:
    """A claim about the magic itself (strip or simplify tech) names the tier difference as its mechanism."""
    return p.lever == "magic_tech" or p.action.type == "remove_tech"


def _is_vendor_claim(p: Proposal) -> bool:
    """A vendor / country comparison: the lever or action says so, or cohort and peer differ on a sourcing column."""
    if p.lever == "vendor_country" or p.action.type == "resource_vendor":
        return True
    peer = (p.sizing.params or {}).get("peer_filters") or []
    key = lambda fs: {(str(f.get("col") if isinstance(f, dict) else f.col).lower(),
                       str(f.get("op") if isinstance(f, dict) else f.op).lower(),
                       json.dumps(f.get("value") if isinstance(f, dict) else f.value, sort_keys=True, default=str))
                      for f in fs}
    diff = key([f.model_dump() for f in p.sizing.cohort.filters]) ^ key(peer)
    return any(col in VENDOR_COLS for col, _, _ in diff)


def feed_overlap(p: Proposal, pub: list) -> list:
    """Share of this cohort's SKU-years already inside each live discovery / lead (same SKUs = possible double count)."""
    if not pub:
        return []
    where, params = sizer._where(p.sizing)
    _, rows = db.fetch("verifier", f"SELECT base_sku, season_year FROM dbo.[{p.sizing.cohort.view}] WHERE {where}", params)
    mine = {(r[0], int(r[1])) for r in rows}
    out = []
    for x in pub:
        lin = x.get("lineage") or {}
        if x.get("tag") not in ("discovery", "lead") or not mine or lin.get("view") not in sizer_views():
            continue
        try:
            from .contracts import METHODS
            meth = lin.get("method") if lin.get("method") in METHODS else "cohort_count"
            ps = Sizing.model_validate({"method": meth, "claimed_value": 0,
                                        "params": (lin.get("params") or {}) if meth != "cohort_count" else {},
                                        "cohort": {"view": lin["view"], "season_year": lin.get("season_year") or [],
                                                   "filters": lin.get("filters") or []}})
            w, pp = sizer._where(ps)
            _, rr = db.fetch("verifier", f"SELECT base_sku, season_year FROM dbo.[{lin['view']}] WHERE {w}", pp)
        except Exception:
            continue
        both = mine & {(r[0], int(r[1])) for r in rr}
        if both:
            theirs = _bucket(lin.get("method"), lin.get("params"))
            out.append({"insight_id": x.get("insight_id"), "title": x.get("title"), "shared_sku_years": len(both),
                        "share_of_this_cohort": round(len(both) / len(mine), 2), "bucket": theirs,
                        "same_cost_line": same_cost_line(theirs, _bucket(p.sizing.method, p.sizing.params))})
    return out


def sizer_views():
    from .contracts import VIEWS
    return VIEWS


# Cost line a sizing counts (12/03: by quote / PLM line, not one "variable" bucket, so an OH&P or packaging finding on the
# same SKUs as a fee finding isn't treated as the same dollars). "fixed" / "variable" are family totals.
COST_LINE = {"fixed_per_unit": "fixed", "mold_per_unit": "fixed:mold", "mold_per_part": "fixed:mold", "mask_per_unit": "fixed:mask",
             "variable_per_unit": "variable", "deco_per_step": "var:deco", "deco_per_unit": "var:deco",
             "assy_per_unit": "var:assy", "assy_per_step": "var:assy", "molding_per_unit": "var:molding",
             "molding_per_part": "var:molding", "quote_ohp_per_unit": "var:ohp", "ohp_rate": "var:ohp",
             "pkg_per_unit": "var:pkg", "components_per_unit": "var:components", "cos": "cos"}


COST_LINES = set(COST_LINE.values()) | {"var:other"}


def flat_cut_line_ok(method: str, line) -> bool:
    """A flat cut's params.cost_line: a quote / PLM line (or family total) of the cut's own family, never COS."""
    line = str(line or "")
    if line not in COST_LINES or line == "cos":
        return False
    if method == "fixed_cost_cut":
        return line.startswith("fixed")
    return method in ("variable_cost_cut", "per_unit_cut") and (line == "variable" or line.startswith("var:"))


def _bucket(method, params):
    cl = (params or {}).get("cost_line")
    if cl and flat_cut_line_ok(method, cl):  # the line a flat cut targets
        return cl
    m = (params or {}).get("measure") if method in sizer.PEER_METHODS else None
    if m in COST_LINE:
        return COST_LINE[m]
    if method == "fixed_cost_cut":
        return "fixed"
    if method == "variable_cost_cut":
        return "variable"
    if method == "per_unit_cut":
        return "var:other"  # one per-piece charge
    return "cos" if method == "cos_gap_to_target" else (method or "other")


def same_cost_line(a, b) -> bool:
    """Two findings can count the same dollars: same line, a family total and one of its lines, or COS (everything)."""
    if a == b or "cos" in (a, b):
        return True
    fam = lambda x: "fixed" if x.startswith("fixed") else "variable" if x.startswith("var") else None
    return fam(a) is not None and fam(a) == fam(b) and ("fixed" in (a, b) or "variable" in (a, b))


def _rules_stage(s: VState):
    with tracer.start_as_current_span("verifier.rules") as sp:
        if s.sizer_error:
            return
        if not s.proposal.revision_of:  # a fresh copy of a claim that already used its one revision needs a human's OK
            try:
                prior = store.prior_revision_limit(s.proposal)
            except Exception:
                prior = None
            allowed = {x.strip() for x in os.environ.get("KS_RESUBMIT_OVERRIDE", "").split(",") if x.strip()}
            if prior and prior not in allowed:
                s.decided = "reject"; s.codes.append("RESUBMIT_NEEDS_OVERRIDE")
                s.hints.append(f"The same sizing already used its revision ({prior}); a fresh copy needs a person's OK to resubmit.")
                sp.set_attribute("resubmit_of", prior)
                return
        s.rules = rules.check(s.proposal)
        ps = rules.plain_summary_rule(s.proposal, s.sizer)
        if ps:
            s.rules.append(ps)
        pa = rules.plain_action_rule(s.proposal)
        if pa:
            s.rules.append(pa)
        fails = [r for r in s.rules if r.status == "fail"]
        sp.set_attribute("fails", ",".join(r.rule for r in fails))
        for r in fails:
            s.codes.append(f"RULE_{r.rule}")
            s.hints.append(r.message)
        if any(r.rule in HARD_REJECT_RULES or "dropping" in r.message for r in fails):
            s.decided = "reject"
        elif fails and not s.decided:
            s.decided = "revise"


def _review_stage(s: VState):
    with tracer.start_as_current_span("verifier.reviewer") as sp:
        sp.set_attribute("gen_ai.request.model", s.reviewer_model)
        if s.decided:
            sp.set_attribute("skipped", True)
            return
        try:
            full = store.published()
            pub = [{k: x.get(k) for k in ("insight_id", "title", "lever", "tag", "known_id", "impact_usd", "n_skus")} for x in full]
        except Exception:
            full, pub = [], []
        if s.promotes:  # a lead being re-verified isn't a re-slice of itself
            full = [x for x in full if x.get("insight_id") != s.promotes]
            pub = [x for x in pub if x.get("insight_id") != s.promotes]
        try:
            overlap = feed_overlap(s.proposal, full)
        except Exception:
            overlap = []
        if any(o["share_of_this_cohort"] >= 0.5 and o.get("same_cost_line") for o in overlap):
            s.codes.append("FEED_OVERLAP")
        prior = None
        if s.proposal.revision_of:
            try:
                prior = store.proposal_review(s.proposal.revision_of)
            except Exception:
                prior = None
        try:
            s.review = reviewer.review(s.proposal, s.sizer, s.rules, s.reviewer_model, published=pub, overlap=overlap,
                                       prior_review=prior, check_result=s.check)
        except Exception as e:  # reviewer down: never auto-accept
            s.decided = "revise"; s.codes.append("REVIEW_UNAVAILABLE"); s.hints.append(str(e)[:200])
            return
        reviewer.calibrate(s.review, _ornament_dims_apply(s.proposal), s.sizer)
        sp.set_attributes({"novelty": s.review.get("novelty", ""), "cost_usd": s.review.get("_cost_usd", 0.0)})


def _ornament_dims_apply(p: Proposal) -> bool:
    """Displayworthiness, giftability and story only apply when the ornament, its price or the assortment changes."""
    return rules.is_design_change(p) or p.lever == "magic_tech" or p.action.type in (
        "change_price", "drop_skus", "drop_property", "rebalance_mix", "remove_tech", "none_rediscovery")


def _lead_eligible(rv: dict, z: dict, mean: float, ev: float, low: list) -> bool:
    """Lead tier: a sized discovery >= MIN_DISCOVERY_USD that cleared Sizer, rules, novelty and wording, and misses only the
    evidence bar (mean 3.0-3.4 or evidence_grounding 3), with no dimension below 3."""
    return (rv.get("novelty") == "discovery" and not low
            and mean >= config.LEAD_MIN_MEAN and ev >= config.LEAD_MIN_EVIDENCE
            and z.get("is_savings") and (z.get("impact_usd") or 0) >= config.MIN_DISCOVERY_USD)


def _gate(s: VState) -> Verdict:
    p, z, rv = s.proposal, s.sizer, s.review or {}
    flags = [f"{r.rule}: {r.message}" for r in s.rules if r.status == "flag"]
    v = Verdict(proposal_id=p.proposal_id, verdict="revise", computed_value=z.get("computed_value"),
                impact_usd=z.get("impact_usd"), impact_pts=z.get("impact_pts"), n_skus=z.get("n_skus"), flags=flags)
    if s.decided:
        v.verdict = s.decided
    else:
        ok, mean, low = reviewer.passes(rv)
        nov = rv.get("novelty")
        breaks = [b for b in (rv.get("hard_rule_breaks") or []) if isinstance(b, int) and 1 <= b <= len(reviewer.RUBRIC["hard_rules"])]
        ev = rv.get("dimensions", {}).get("evidence_grounding") or 0
        known = rv.get("matches_known")
        try:
            already = store.published_known(known) if known and not rv.get("wrong_or_misleading") else None
        except Exception:
            already = None
        if already:  # restates a known finding that's already in the feed: point to it, don't publish again
            v.verdict, v.tag = "accept", "rediscovery"
            s.codes.append("ALREADY_PUBLISHED")
        elif rv.get("wrong_or_misleading"):  # never publishes; explained, and a first submission gets its revision
            v.verdict = "revise"; s.codes.append("WRONG_OR_MISLEADING")
            m = rv.get("misleading") if isinstance(rv.get("misleading"), dict) else {}
            if reviewer.misleading_found(rv, p):
                s.hints.append(f"Reviewer: wrong or misleading: \"{str(m.get('quote'))[:300]}\". {str(m.get('why') or '')[:300]} "
                               f"Fix: {str(m.get('fix') or '')[:200]}".strip())
            else:
                s.codes.append("WOM_UNQUOTED")
                s.hints.append("Reviewer: the core claim reads as wrong or misleading (no single passage quoted); see the issues below.")
        elif nov in ("obvious", "generic"):
            v.verdict = "reject"; s.codes.append("OBVIOUS_OR_GENERIC")
            s.hints.append(f"Reviewer judged this {nov}: Hallmark already knows it or it names a lever without a specific cohort, "
                           f"mechanism and owner. Try a different angle.")
        else:
            v.verdict, v.tag = _quality(s, p, z, rv, ok, mean, ev, low, nov)
            if breaks:  # wording breaks never mask the quality hints, and never let a proposal publish
                s.codes.append("HARD_RULE_WORDING")
                s.hints += [f"Hard rule {b}: {reviewer.RUBRIC['hard_rules'][b - 1]}" for b in breaks]
                if v.verdict == "accept":
                    v.verdict, v.tag = "revise", None
                    s.codes[:] = [c for c in s.codes if c != "LEAD_NOT_VERIFIED"]
        if v.verdict != "accept" and rv:
            s.hints += [f"Reviewer: {str(x)[:300]}" for x in (rv.get("issues") or [])[:MAX_REVIEW_HINTS]]
    if v.verdict == "revise":
        _revision_policy(s, p, v)
    v.reason_codes, v.hints = s.codes, ([] if v.verdict == "accept" else s.hints)
    if v.verdict == "accept":
        v.insight_id = f"ins-{uuid.uuid4().hex[:10]}"
    return v


def _quality(s: VState, p: Proposal, z: dict, rv: dict, ok: bool, mean: float, ev: float, low: list, nov):
    """(verdict, tag) from the rubric, novelty and the Sizer, before wording; adds codes and hints to s."""
    if nov == "rediscovery" and rv.get("matches_known") and ev >= config.REVIEW_PASS_EVIDENCE:
        return "accept", "rediscovery"  # trust-builders: judged on accuracy, not actionability
    if not ok and _lead_eligible(rv, z, mean, ev, low):
        if p.verify_check.strip():
            s.codes.append("LEAD_NOT_VERIFIED")
            return "accept", "lead"  # published as "Lead, not verified" with its check
        s.codes.append("LEAD_NEEDS_CHECK")
        s.hints.append("Sized and rule-clean but below the evidence bar. Strengthen the evidence, or set verify_check to the one "
                       "check that would prove it (e.g. paired supplier quotes) and it can publish as a Lead, not verified.")
        return "revise", None
    if not ok:
        s.codes.append("BELOW_QUALITY_BAR")
        s.hints.append(f"Rubric mean {mean} (need {config.REVIEW_PASS_MEAN}, evidence_grounding >= {config.REVIEW_PASS_EVIDENCE}). "
                       f"Weak: {', '.join(low) or 'evidence_grounding'}.")
        s.hints += [COACH[d] for d in (low or ["evidence_grounding"]) if d in COACH]
        return "revise", None
    if nov == "rediscovery":
        return "accept", "rediscovery"
    if not z.get("is_savings") or z.get("impact_usd") is None:
        s.codes.append("NOT_SIZED_IN_USD")
        s.hints.append("A discovery needs a $ savings sizing (gap_to_peer, gap_to_peer_by_band, fixed_cost_cut, variable_cost_cut, "
                       "per_unit_cut or cos_gap_to_target); a cohort_sum of revenue or exposure is not a saving.")
        return "revise", None
    if abs(z["impact_usd"]) < config.MIN_DISCOVERY_USD:
        s.codes.append("BELOW_MATERIALITY")
        s.hints.append(_materiality_hint(z))
        return "reject", None
    return "accept", "discovery"


def _materiality_hint(z: dict) -> str:
    return (f"The Sizer's figure is ${abs(z.get('impact_usd') or 0):,.0f} a season, under the ${config.MIN_DISCOVERY_USD:,.0f} bar; "
            f"look for a bigger cohort or a different lever.")


def _chain_codes(parent_id: str):
    """Reason codes of each proposal up the revision chain (parent first), or None if the chain can't be read."""
    out, pid = [], parent_id
    for _ in range(MAX_CHAIN + 2):
        if not pid:
            return out
        row = store.proposal_meta(pid)
        if not row:
            return None
        out.append([c for c in (row.get("reason_codes") or "").split(",") if c])
        pid = row.get("revision_of")
    return out


def _revision_policy(s: VState, p: Proposal, v: Verdict):
    """One revision for a quality problem; free re-sends for spec, rule and wording fixes (REVISION_FREE); MAX_CHAIN in all."""
    consuming = bool(set(s.codes) & CONSUMING_CODES)
    if p.revision_of:
        try:
            chain = _chain_codes(p.revision_of)
        except Exception:
            chain = None
        used = chain is None or any(set(c) & CONSUMING_CODES for c in chain)
        if chain is None or len(chain) + 1 >= MAX_CHAIN or (consuming and used):
            v.verdict = "reject"; s.codes.append("REVISION_LIMIT")
            return
    if not consuming:
        s.codes.append("REVISION_FREE")


def build_workflow(reviewer_model: str):
    """Fresh graph per request (hosted guidance: no shared mutable executors)."""
    from agent_framework import WorkflowBuilder, WorkflowContext, executor

    @executor(id="sizer")
    async def sizer_x(s: VState, ctx: WorkflowContext[VState]) -> None:
        await asyncio.to_thread(_sizer_stage, s); await ctx.send_message(s)

    @executor(id="rules")
    async def rules_x(s: VState, ctx: WorkflowContext[VState]) -> None:
        await asyncio.to_thread(_rules_stage, s); await ctx.send_message(s)

    @executor(id="reviewer")
    async def review_x(s: VState, ctx: WorkflowContext[VState]) -> None:
        await asyncio.to_thread(_review_stage, s); await ctx.send_message(s)

    @executor(id="gate")
    async def gate_x(s: VState, ctx: WorkflowContext[None, dict]) -> None:
        await ctx.yield_output(await asyncio.to_thread(_finish, s))

    return (WorkflowBuilder(name="keepsakes-verify", start_executor=sizer_x)
            .add_chain([sizer_x, rules_x, review_x, gate_x]).build())


def _finish(s: VState) -> dict:
    with tracer.start_as_current_span("verifier.gate") as sp:
        v = _gate(s)
        known = (s.review or {}).get("matches_known") if v.tag == "rediscovery" else None
        if v.verdict == "accept" and known:
            try:
                existing = store.published_known(known)
            except Exception:
                existing = None
            if existing:  # a known finding is published once; later matches point to it
                v.insight_id = existing
                if "ALREADY_PUBLISHED" not in v.reason_codes:
                    v.reason_codes = v.reason_codes + ["ALREADY_PUBLISHED"]
        sp.set_attributes({"verdict": v.verdict, "reason_codes": ",".join(v.reason_codes), "tag": v.tag or ""})
    cost = (s.review or {}).get("_cost_usd", 0.0)
    store_error, notes, pin = None, None, None
    publish = v.verdict == "accept" and "ALREADY_PUBLISHED" not in v.reason_codes and not s.promotes  # promotions update the lead
    if publish and v.tag in ("discovery", "lead"):
        try:
            pin = overlap.pin_by_band(s.proposal.sizing)
        except Exception as e:  # unpinned rows are a display problem, never a reason to lose the verdict
            trace.get_current_span().record_exception(e)
        if pin:
            s.sizer = {**s.sizer, "peer_value": pin["peer_value"], "peer_n": pin["peer_rows"]}
    try:
        store.save_proposal(s.proposal, v, s.sizer, s.rules, s.review, s.reviewer_model if s.review else None, cost, s.trace_id)
        if publish:
            store.save_insight(v.insight_id, s.proposal, v, s.sizer, s.review, s.reviewer_model, s.trace_id, known_id=known, pin=pin)
    except Exception as e:  # never lose the verdict because of a write problem; surface it in the trace and the reply
        store_error = f"{type(e).__name__}: {str(e)[:200]}"
        trace.get_current_span().record_exception(e)
    if publish and v.tag in ("discovery", "lead") and not store_error and not store.DRY and config.OVERLAP_NOTES:
        try:  # count-once notes for the new item and every live item it shares pieces with
            notes = len(overlap.refresh_notes("verifier", trigger=v.insight_id))
        except Exception as e:
            trace.get_current_span().record_exception(e)
            notes = f"error: {type(e).__name__}"
    out = json.loads(v.model_dump_json())
    if store_error:
        out["store_error"] = store_error
    if notes is not None:
        out["overlap_notes_changed"] = notes
    out["verify_cost_usd"] = round(cost, 4)
    out["seconds"] = round(time.time() - s.t0, 1)
    return out


async def verify(proposal: dict, reviewer_model: Optional[str] = None, check: Optional[dict] = None,
                 promotes: Optional[str] = None) -> dict:
    """check / promotes: re-verifying a lead once its proving check is back (scripts/lead_checks.py). The check result is
    computed by code and shown to the reviewer; the lead is left out of its own feed overlap; no new insight is written."""
    with tracer.start_as_current_span("verifier.verify") as sp:
        p = Proposal.model_validate(proposal)
        rm = reviewer_model or config.reviewer_model(p.analyst_model or config.ANALYST_MODEL)
        ctx = sp.get_span_context()
        tid = format(ctx.trace_id, "032x") if ctx.is_valid else ""
        sp.set_attributes({"proposal_id": p.proposal_id, "run_id": p.run_id, "lever": p.lever, "reviewer_model": rm})
        res = await build_workflow(rm).run(VState(proposal=p, reviewer_model=rm, trace_id=tid, check=check, promotes=promotes))
        out = res.get_outputs()[0]
        out["trace_id"] = tid
        out["reviewer_model"] = rm
        return out


def size_only(sizing: dict) -> dict:
    """What-if sizing for Ask and widgets: deterministic, no model, no writes."""
    with tracer.start_as_current_span("verifier.size"):
        try:
            return {"status": "ok", **sizer.size(Sizing.model_validate(sizing))}
        except sizer.SizingError as e:
            return {"status": "error", "code": e.code, "error": str(e)}
