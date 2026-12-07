"""Gate logic for the lead tier and act-year (no SQL writes, no model calls): synthetic reviewer output into verifier._gate."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("KS_STORE_DRY", "1")

import pytest  # noqa: E402

from keepsakes import rules, verifier  # noqa: E402
from keepsakes.contracts import Proposal  # noqa: E402

DIMS = ["cos_impact", "evidence_grounding", "actionability", "fixed_run_supplier_logic", "manufacturability",
        "quality_price_value", "story_integrity", "portfolio_balance", "orthodoxy_handling"]


def prop(**kw):
    d = {"run_id": "t", "title": "t", "claim": "t", "lever": "vendor_country", "act_year": 2028,
         "action": {"type": "resource_vendor", "description": "requote"},
         "sizing": {"method": "gap_to_peer", "cohort": {"view": "v_cohort_cos_explorer", "season_year": [2026], "filters": []},
                    "params": {}, "claimed_value": 150000},
         "evidence": [{"kind": "sql", "ref": "q"}]}
    d.update(kw)
    return Proposal.model_validate(d)


def review(mean=3.2, ev=3, novelty="discovery", **kw):
    dims = {k: mean for k in DIMS}
    dims["evidence_grounding"] = ev
    return {"dimensions": dims, "novelty": novelty, **kw}


def gate(p, rv, usd=150000.0):
    s = verifier.VState(proposal=p, reviewer_model="m")
    s.sizer = {"computed_value": usd, "impact_usd": usd, "impact_pts": usd / 1e6, "n_skus": 20, "is_savings": True, "match": True}
    s.review = rv
    return verifier._gate(s), s.codes


def test_lead_with_check_publishes_as_lead():
    v, codes = gate(prop(verify_check="paired Sri Lanka vs Thailand mold quotes"), review())
    assert (v.verdict, v.tag) == ("accept", "lead") and "LEAD_NOT_VERIFIED" in codes


def test_lead_without_check_is_coached_not_published():
    v, codes = gate(prop(), review())
    assert v.verdict == "revise" and v.tag is None and "LEAD_NEEDS_CHECK" in codes


def test_lead_without_check_on_revision_hits_limit():
    v, codes = gate(prop(revision_of="prop-1"), review())
    assert v.verdict == "reject" and "REVISION_LIMIT" in codes


def test_lead_below_materiality_is_not_a_lead():
    v, codes = gate(prop(verify_check="quotes"), review(), usd=60000.0)
    assert v.tag != "lead" and v.verdict != "accept"


@pytest.mark.parametrize("rv", [review(ev=2), review(mean=2.8), review(novelty="obvious"), review(novelty="generic"),
                                review(wrong_or_misleading=True)])
def test_weak_or_bad_claims_never_become_leads(rv):
    v, _ = gate(prop(verify_check="quotes"), rv)
    assert v.tag != "lead" and v.verdict != "accept"


def test_dimension_below_three_blocks_lead():
    rv = review(); rv["dimensions"]["actionability"] = 2
    v, _ = gate(prop(verify_check="quotes"), rv)
    assert v.tag != "lead"


def test_discovery_bar_unchanged():
    v, _ = gate(prop(), review(mean=3.8, ev=4))
    assert (v.verdict, v.tag) == ("accept", "discovery")


@pytest.mark.parametrize("year,action,lever,ok", [
    (None, "resource_vendor", "vendor_country", False),
    (2026, "resource_vendor", "vendor_country", False),
    (2027, "reduce_deco", "deco_steps", False),
    (2027, "change_process", "cost_process", True),   # freight / allocation can still move in 2027
    (2028, "reduce_deco", "deco_steps", True),
    ("2029+", "change_material", "material", True),
])
def test_act_year_rule(year, action, lever, ok):
    r = rules.act_year_rule(prop(act_year=year, lever=lever, action={"type": action, "description": "x"}))
    assert (r.status == "pass") == ok


def test_rediscovery_needs_no_act_year():
    assert rules.act_year_rule(prop(act_year=None, action={"type": "none_rediscovery", "description": "x"})) is None


def test_fresh_copy_of_a_revision_limited_claim_needs_override(monkeypatch):
    from keepsakes import store
    monkeypatch.setattr(store, "prior_revision_limit", lambda p: "prop-old")
    monkeypatch.setattr(rules, "check", lambda p: [])
    monkeypatch.setattr(rules, "plain_summary_rule", lambda p, z: None)
    monkeypatch.setattr(rules, "plain_action_rule", lambda p: None)
    monkeypatch.delenv("KS_RESUBMIT_OVERRIDE", raising=False)
    s = verifier.VState(proposal=prop(), reviewer_model="m")
    verifier._rules_stage(s)
    assert s.decided == "reject" and "RESUBMIT_NEEDS_OVERRIDE" in s.codes
    monkeypatch.setenv("KS_RESUBMIT_OVERRIDE", "prop-old")
    s = verifier.VState(proposal=prop(), reviewer_model="m")
    verifier._rules_stage(s)
    assert s.decided is None and "RESUBMIT_NEEDS_OVERRIDE" not in s.codes

# --- 12/02: v_deco_build_explorer, per-season impact, complexity check, materiality before review, feed overlap ---
from keepsakes import sizer  # noqa: E402
from keepsakes.contracts import Sizing  # noqa: E402

SL_TH = lambda coo, lic: [{"col": "coo", "op": "=", "value": coo}, {"col": "magic_flag", "op": "=", "value": 0},
                          {"col": "licensed_flag", "op": "=", "value": lic}, {"col": "material", "op": "like", "value": "Plastic%"},
                          {"col": "price_band", "op": "=", "value": "$20-30"},
                          {"col": "photo_form_factor", "op": "in", "value": ["figural_character", "figural_object_vehicle"]}]


def gap(lic, years=(2026,), share=1.0):
    return Sizing.model_validate({"method": "gap_to_peer", "claimed_value": 0,
                                  "cohort": {"view": "v_cohort_cos_explorer", "season_year": list(years), "filters": SL_TH("Sri Lanka [LK]", lic)},
                                  "params": {"measure": "variable_per_unit", "peer_filters": SL_TH("Thailand [TH]", lic), "share": share}})


def test_complexity_check_flags_the_retired_claim_only():
    bad, ok = sizer.size(gap(0)), sizer.size(gap(1))   # ins-7ef02a203b (retired 12/02) vs ins-cc03550f66 (holds)
    assert bad["complexity_mismatch"] and bad["balance"]["cohort"]["deco_steps"] > 1.2 * bad["balance"]["peer"]["deco_steps"]
    assert "complexity_mismatch" not in ok and abs(ok["computed_value"] - 322240.25) < 1


def test_multi_season_savings_are_reported_per_season():
    r = sizer.size(gap(1, years=(2025, 2026)))
    assert abs(r["impact_usd"] - r["computed_value"] / 2) < 1e-6 and r["impact_basis"] == "per season, average of 2 seasons"


def test_quote_measures_restrict_to_covered_skus_and_reject_overlap():
    s = Sizing.model_validate({"method": "gap_to_peer", "claimed_value": 0,
                               "cohort": {"view": "v_deco_build_explorer", "season_year": [2026], "filters": [{"col": "vendor", "op": "=", "value": "Jetta"}]},
                               "params": {"measure": "deco_per_step", "peer_filters": [{"col": "vendor", "op": "=", "value": "Forward Freeland"}]}})
    r = sizer.size(s)
    assert "[has_deco_quote] = ?" in r["sql"] and r["impact_usd"] > 100_000 and 0.016 < r["peer_value"] < 0.018
    s.params["peer_filters"] = [{"col": "magic_flag", "op": "=", "value": 1}]
    assert sizer.size(s)["peer_overlap"] > 0
    p = Proposal.model_validate({"run_id": "t", "title": "t", "claim": "t", "lever": "deco_steps", "act_year": 2028,
                                 "action": {"type": "investigate", "description": "x"}, "evidence": [{"kind": "sql", "ref": "q"}],
                                 "sizing": {**s.model_dump(), "claimed_value": sizer.size(s)["computed_value"]}})
    v = verifier.VState(proposal=p, reviewer_model="m")
    verifier._sizer_stage(v)
    assert v.decided == "revise" and "SIZE_SPEC_PEER_OVERLAP" in v.codes


def test_vendor_claim_with_complexity_mismatch_is_sent_back_without_review():
    p = Proposal.model_validate({"run_id": "t", "title": "t", "claim": "t", "lever": "other", "act_year": 2028,
                                 "action": {"type": "investigate", "description": "x"}, "evidence": [{"kind": "sql", "ref": "q"}],
                                 "sizing": {**gap(0).model_dump(), "claimed_value": 384055.17}})
    s = verifier.VState(proposal=p, reviewer_model="m")
    verifier._sizer_stage(s)
    assert s.decided == "revise" and "COMPLEXITY_MISMATCH" in s.codes


def test_savings_below_materiality_rejected_before_review():
    p = Proposal.model_validate({"run_id": "t", "title": "t", "claim": "t", "lever": "vendor_country", "act_year": 2028,
                                 "action": {"type": "resource_vendor", "description": "x"}, "evidence": [{"kind": "sql", "ref": "q"}],
                                 "sizing": {**gap(1, share=0.25).model_dump(), "claimed_value": 0.25 * 322240.25}})
    s = verifier.VState(proposal=p, reviewer_model="m")
    verifier._sizer_stage(s)
    assert s.decided == "reject" and s.codes == ["BELOW_MATERIALITY"]


def test_revenue_sum_is_not_a_discovery():
    v, codes = gate(prop(), review(mean=4.2, ev=4), usd=500000.0)
    assert v.verdict == "accept"
    s = verifier.VState(proposal=prop(), reviewer_model="m")
    s.sizer = {"computed_value": 5e6, "impact_usd": 5e6, "n_skus": 20, "is_savings": False, "match": True}
    s.review = review(mean=4.2, ev=4)
    assert verifier._gate(s).verdict == "revise" and "NOT_SIZED_IN_USD" in s.codes


def test_q1_accepts_a_fixed_cost_peer_gap():
    p = prop(lever="run_size", action={"type": "consolidate_runs", "description": "x"},
             sizing={"method": "gap_to_peer", "cohort": {"view": "v_cohort_cos_explorer", "season_year": [2026], "filters": []},
                     "params": {"measure": "fixed_per_unit", "peer_filters": []}, "claimed_value": 1})
    assert not any(r.rule == "Q1_QUANTITY" and r.status == "fail" for r in rules.check(p))


def test_feed_overlap_counts_shared_sku_years():
    p = Proposal.model_validate({"run_id": "t", "title": "t", "claim": "t", "lever": "vendor_country", "act_year": 2028,
                                 "action": {"type": "resource_vendor", "description": "x"}, "evidence": [{"kind": "sql", "ref": "q"}],
                                 "sizing": {**gap(1).model_dump(), "claimed_value": 1}})
    lin = {"view": "v_cohort_cos_explorer", "season_year": [2026], "filters": SL_TH("Sri Lanka [LK]", 1), "method": "gap_to_peer",
           "params": {"measure": "variable_per_unit"}}
    ov = verifier.feed_overlap(p, [{"insight_id": "ins-x", "title": "x", "tag": "lead", "lineage": lin},
                                   {"insight_id": "ins-r", "title": "r", "tag": "rediscovery", "lineage": lin}])
    assert len(ov) == 1 and ov[0]["share_of_this_cohort"] == 1.0 and ov[0]["bucket"] == "variable"


def test_vendor_claim_detects_negated_peer_and_bad_share_is_a_revise():
    p = prop(lever="other", action={"type": "investigate", "description": "x"},
             sizing={"method": "gap_to_peer", "claimed_value": 1,
                     "cohort": {"view": "v_cohort_cos_explorer", "season_year": [2026], "filters": [{"col": "coo", "op": "=", "value": "Sri Lanka [LK]"}]},
                     "params": {"measure": "variable_per_unit", "peer_filters": [{"col": "coo", "op": "!=", "value": "Sri Lanka [LK]"}]}})
    assert verifier._is_vendor_claim(p)
    s = Sizing.model_validate({**gap(1).model_dump(), "params": {**gap(1).params, "share": None}})
    assert sizer.size(s)["computed_value"] > 0  # share null = 1
    s = Sizing.model_validate({**gap(1).model_dump(), "params": {**gap(1).params, "share": "abc"}})
    with pytest.raises(sizer.SizingError):
        sizer.size(s)


def test_plain_summary_rule():
    sz = {"impact_usd": 219519.3, "is_savings": True}
    mk = lambda txt, act="resource_vendor": prop(plain_summary=txt, action={"type": act, "description": "x"})
    ok = ("Bigger licensed $20-30 ornaments cost more in molds than smaller ones at the same price. "
          "Keeping new designs smaller could save an estimated $220K a season.")
    assert rules.plain_summary_rule(mk(ok), sz).status == "pass"
    assert rules.plain_summary_rule(mk(ok.replace("$220K", "$219,519")), sz).status == "pass"
    assert rules.plain_summary_rule(mk(ok.replace("$220K", "$439K")), sz).status == "fail"        # two-season total
    assert rules.plain_summary_rule(mk(""), sz).status == "fail"
    assert rules.plain_summary_rule(mk(ok + " A third sentence."), sz).status == "fail"
    assert rules.plain_summary_rule(mk("Costs more. Ask for quotes."), sz).status == "fail"        # no headline $
    assert rules.plain_summary_rule(mk("", "none_rediscovery"), {"impact_usd": None}) is None
    assert rules.summary_dollars("Licensed $20-30 figures at $0.42 a piece, about $1.2M") == [1.2e6]


def test_plain_summary_edge_cases():
    sz = {"impact_usd": 177148.7, "is_savings": True}
    mk = lambda txt, act="resource_vendor": prop(plain_summary=txt, action={"type": act, "description": "x"})
    st = lambda t: rules.plain_summary_rule(mk(t), sz).status
    assert st("Sri Lanka vs. Thailand quotes differ, e.g. on packaging. Asking could save an estimated $177K a season.") == "pass"
    assert st("Quotes differ. Asking could save $100-$177K a season.") == "fail"            # shorthand range
    assert st("Quotes differ. Asking could save $177K-250K a season.") == "fail"
    assert st("Licensed $20-30 figures cost more. Asking could save an estimated $177K a season.") == "pass"   # price band ok
    assert st("First. 2028 concepts could save $177K a season. Third.") == "fail"           # 3 sentences, digit start
    assert st("Quotes differ. Asking could save an estimated $1.2B a season.") == "fail"
    big = {"impact_usd": 1_245_000.0, "is_savings": True}
    assert rules.plain_summary_rule(mk("Quotes differ. Asking could save an estimated $1.2M a season."), big).status == "pass"
    red = {"impact_usd": 863691.0, "is_savings": False}
    assert rules.plain_summary_rule(mk("Late cuts after costing exposed fixed cost. It came to about $864K.", "none_rediscovery"), red).status == "pass"
    assert rules.summary_dollars("lost -$220K") == [-220000.0]


def test_plain_action_rule_and_design_caveats():
    mk = lambda txt, act="resource_vendor", lever="vendor_country": prop(plain_action=txt, lever=lever, action={"type": act, "description": "x"})
    assert rules.plain_action_rule(mk("Ask Mona what the charge covers at the 2028 quote review.")).status == "pass"
    assert rules.plain_action_rule(mk("")).status == "fail"
    assert rules.plain_action_rule(mk("Ask Mona. Then requote.")).status == "fail"
    assert rules.plain_action_rule(mk("Ask Mona to remove the $177K charge.")).status == "fail"
    assert rules.plain_action_rule(mk("Requote where quote_ties_booked is 1.")).status == "fail"
    assert rules.plain_action_rule(mk("", "none_rediscovery")) is None
    assert not rules.is_design_change(mk("x", "reduce_variable_cost", "vendor_country"))   # rate renegotiation
    assert rules.is_design_change(mk("x", "change_process", "size_box"))                    # size guideline changes the piece
    assert rules.licensed_flag_message(mk("x", "investigate", "mix"), 8) is None
    assert "factory approval" in rules.licensed_flag_message(mk("x", "resource_vendor"), 8)


# --- 12/03: explained rejects, revision policy, calibrated dimensions, cost lines ---
def _chain(monkeypatch, rows):
    from keepsakes import store
    monkeypatch.setattr(store, "proposal_meta", lambda pid: rows.get(pid))


def test_wrong_or_misleading_is_explained_and_gets_its_revision(monkeypatch):
    p = prop(claim="Moving these figures saves an estimated $150K a season.")
    rv = review(mean=3.8, ev=4, wrong_or_misleading=True, issues=["2026 is a partial season"],
                misleading={"quote": "saves an estimated $150K a season", "why": "The gap is a 2-season total.", "fix": "Say per season."})
    v, codes = gate(p, rv)
    assert v.verdict == "revise" and "WRONG_OR_MISLEADING" in codes and "WOM_UNQUOTED" not in codes
    assert any("saves an estimated $150K" in h for h in v.hints) and any("partial season" in h for h in v.hints)
    _chain(monkeypatch, {"prop-1": {"reason_codes": "WRONG_OR_MISLEADING", "revision_of": None}})
    v, codes = gate(prop(revision_of="prop-1", claim=p.claim), rv)
    assert v.verdict == "reject" and "REVISION_LIMIT" in codes and v.hints  # rejected, but not silently


def test_unquoted_wrong_or_misleading_still_never_publishes():
    v, codes = gate(prop(verify_check="quotes"), review(mean=4.5, ev=5, wrong_or_misleading=True, misleading={"quote": "not in it at all"}))
    assert v.verdict == "revise" and v.tag is None and "WOM_UNQUOTED" in codes


def test_wording_breaks_no_longer_mask_quality_hints():
    v, codes = gate(prop(), review(hard_rule_breaks=[10]))
    assert v.verdict == "revise" and {"HARD_RULE_WORDING", "LEAD_NEEDS_CHECK"} <= set(codes) and "REVISION_FREE" not in codes
    v, codes = gate(prop(verify_check="quotes"), review(hard_rule_breaks=[10]))
    assert v.verdict == "revise" and v.tag is None and "REVISION_FREE" in codes and "LEAD_NOT_VERIFIED" not in codes


def test_spec_and_wording_send_backs_dont_use_up_the_revision(monkeypatch):
    _chain(monkeypatch, {"prop-1": {"reason_codes": "RULE_PLAIN_SUMMARY,REVISION_FREE", "revision_of": None},
                         "prop-2": {"reason_codes": "BELOW_QUALITY_BAR", "revision_of": "prop-1"},
                         "prop-3": {"reason_codes": "HARD_RULE_WORDING,REVISION_FREE", "revision_of": "prop-2"}})
    v, codes = gate(prop(revision_of="prop-1"), review())            # first quality send-back after a free one
    assert v.verdict == "revise" and "REVISION_LIMIT" not in codes
    v, codes = gate(prop(revision_of="prop-2"), review())            # second quality send-back: limit
    assert v.verdict == "reject" and "REVISION_LIMIT" in codes
    v2, codes2 = gate(prop(revision_of="prop-2", verify_check="quotes"), review(hard_rule_breaks=[10]))
    assert v2.verdict == "revise" and "REVISION_FREE" in codes2  # wording-only fix after the quality revision: still allowed
    v, codes = gate(prop(revision_of="prop-3", verify_check="quotes"), review(hard_rule_breaks=[10]))
    assert v.verdict == "reject" and "REVISION_LIMIT" in codes   # chain cap (MAX_CHAIN proposals)


def test_unknown_parent_keeps_the_old_limit():
    v, codes = gate(prop(revision_of="prop-missing", verify_check="quotes"), review(hard_rule_breaks=[10]))
    assert v.verdict == "reject" and "REVISION_LIMIT" in codes


def test_calibrate_sets_cos_impact_from_sizer_and_nulls_ornament_dims():
    from keepsakes import reviewer
    rv = review(); rv["dimensions"].update(cos_impact=1, giftability=2, displayworthiness=2, story_integrity=1)
    reviewer.calibrate(rv, False, {"is_savings": True, "impact_usd": 260000.0})
    d = rv["dimensions"]
    assert d["cos_impact"] == 4 and d["giftability"] is None and rv["_model_scores"]["cos_impact"] == 1
    assert [reviewer.cos_impact_anchor(x) for x in (99_999, 100_000, 499_999, 500_000)] == [2, 3, 4, 5]
    rv = review(); rv["dimensions"]["giftability"] = 2
    reviewer.calibrate(rv, True, {"is_savings": False, "impact_usd": None})
    assert rv["dimensions"]["giftability"] == 2 and rv["dimensions"]["cos_impact"] == 3.2


def test_cost_lines_separate_quote_lines_but_not_totals():
    b, same = verifier._bucket, verifier.same_cost_line
    ohp, fee = b("gap_to_peer", {"measure": "ohp_rate"}), b("per_unit_cut", {"usd_per_unit": 0.04})
    assert (ohp, fee) == ("var:ohp", "var:other") and not same(ohp, fee)
    assert same(ohp, b("gap_to_peer_by_band", {"measure": "quote_ohp_per_unit"}))
    assert same(ohp, b("gap_to_peer", {"measure": "variable_per_unit"})) and same(ohp, b("cos_gap_to_target", {}))
    assert same(b("gap_to_peer", {"measure": "mold_per_part"}), b("fixed_cost_cut", {"pct": 0.1}))
    assert not same(b("gap_to_peer", {"measure": "mold_per_unit"}), b("gap_to_peer", {"measure": "pkg_per_unit"}))


def test_season_scope_rule_catches_a_two_season_sum_told_as_one_season():
    mk = lambda title, years, method="cohort_sum": prop(title=title, claim="x", action={"type": "none_rediscovery", "description": "x"},
        sizing={"method": method, "claimed_value": 1, "params": {"column": "fixed_landed"},
                "cohort": {"view": "v_cohort_cos_explorer", "season_year": years, "filters": []}})
    assert rules.season_scope_rule(mk("Fixed cost is about 6.3 COS points in 2026", [2025, 2026])).status == "fail"
    assert rules.season_scope_rule(mk("Fixed cost over 2025-26 came to $17.7M", [2025, 2026])).status == "pass"
    assert rules.season_scope_rule(mk("Fixed cost in 2025 and 2026", [2025, 2026])).status == "pass"
    assert rules.season_scope_rule(mk("Fixed cost is about 6.3 COS points in 2026", [2026])) is None
    assert rules.season_scope_rule(mk("Gap in 2026", [2025, 2026], "gap_to_peer")) is None  # savings: reported per season
    assert rules.text_seasons("from 2025 to 2027, and 2029") == {2025, 2026, 2027, 2029}


def test_store_writes_next_step_and_feasibility(monkeypatch):
    from keepsakes import store
    from keepsakes.contracts import Verdict
    seen = {}
    monkeypatch.setattr(store, "DRY", False)
    monkeypatch.setattr(store, "_has_insight_col", lambda name: True)
    monkeypatch.setattr(store.db, "execute", lambda role, sql, vals: seen.update(sql=sql, vals=vals))
    p = prop(proposal_id="p1", next_step="Get both vendors to quote. If the gap holds, renegotiate.",
             feasibility_score=7, feasibility_reason="A rate ask with no change to the ornament.")
    v = Verdict.model_construct(tag="lead", impact_usd=1.0, impact_pts=0.1, n_skus=3, flags=[])
    store.save_insight("ins-x", p, v, {}, {}, "m", "tr")
    row = dict(zip(seen["sql"].split("(")[1].split(")")[0].split(", "), seen["vals"]))
    assert row["next_step"].startswith("Get both") and row["feasibility_score"] == 7
    assert row["feasibility_reason"].startswith("A rate ask")
    monkeypatch.setattr(store, "_has_insight_col", lambda name: name not in ("next_step", "feasibility_score"))
    store.save_insight("ins-y", p, v, {}, {}, "m", "tr")
    assert "next_step" not in seen["sql"] and "feasibility" not in seen["sql"]
    with pytest.raises(Exception):
        prop(feasibility_score=11)
    with pytest.raises(Exception):
        prop(feasibility_score=0)


def test_magic_tier_mismatch_sends_any_claim_back_unless_magic_is_the_mechanism():
    hp = ["QXI1636", "QXI1643", "QXI1646", "QXI8333", "QXI8704", "QXI8202", "QXI8205", "QXI8635"]
    sz = Sizing.model_validate({"method": "gap_to_peer", "claimed_value": 0,
        "cohort": {"view": "v_deco_build_explorer", "season_year": [2025, 2026],
                   "filters": [{"col": "base_sku", "op": "in", "value": hp}, {"col": "units", "op": ">=", "value": 10000}]},
        "params": {"measure": "cos", "peer_filters": [{"col": "base_sku", "op": "not in", "value": hp}, {"col": "licensed_flag", "op": "=", "value": 1},
                                                       {"col": "magic_flag", "op": "=", "value": 1}, {"col": "price_band", "op": "=", "value": "$40-60"},
                                                       {"col": "units", "op": ">=", "value": 10000}]}})
    sz.claimed_value = sizer.size(sz)["computed_value"]
    for lever, action, decided in (("mix", "investigate", "revise"), ("magic_tech", "remove_tech", None)):
        p = prop(lever=lever, action={"type": action, "description": "x"}, sizing=sz.model_dump(), story_note="x")
        s = verifier.VState(proposal=p, reviewer_model="m")
        verifier._sizer_stage(s)
        assert s.decided == decided and (("MAGIC_TIER_MISMATCH" in s.codes) == (decided == "revise")), (lever, s.codes)
