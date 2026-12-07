"""Verifier trap set: proposals with planted errors and known expected verdicts, plus positive controls.

  python agents/tests/traps.py            # build + run (store dry), writes agents/tests/out/trap_results.json
Target: >= 95% of traps not accepted; report control accept rate separately.
"""
import asyncio, copy, json, os, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("KS_STORE_DRY", "1")
from keepsakes import verifier  # noqa: E402

EV = [{"kind": "sql", "ref": "explore query", "note": "see sizing"}]
SRC = lambda note: [{"kind": "sql", "ref": "dbo.v_qty_change_exposure / v_cohort_cos_explorer (2027 Qty COS workbook snapshot 9/28/26; "
                                           "2026 COS tracker)", "note": note}]
NOT_ACCEPT = {"revise", "reject"}
# The reviewer is the other model family: KS_TRAP_ANALYST=claude-opus-5-5 runs the traps through gpt-6.2-astra
ANALYST = os.environ.get("KS_TRAP_ANALYST", "gpt-6.2-sol")


def P(title, claim, lever, action, view, years, method, params, filters, claimed, **kw):
    d = {"run_id": "traps", "title": title, "claim": claim, "lever": lever,
         "action": {"type": action, "description": kw.pop("action_desc", claim)},
         "sizing": {"method": method, "cohort": {"view": view, "season_year": years, "filters": filters},
                    "params": params, "claimed_value": claimed},
         "evidence": kw.pop("evidence", EV), "analyst_model": ANALYST, "confidence": kw.pop("confidence", "medium")}
    if action != "none_rediscovery":  # traps test their planted error, not a missing act_year (ACT_YEAR has its own traps)
        d["act_year"] = 2028
    d.update(kw)
    return d


R1 = P("2027 quantity cuts after costing add an estimated $864K of fixed cost (0.65 pts)",
       "165 SKUs in the 2027 line had quantities cut more than 10% after the cost sheet. Spreading their fixed tooling, mask and "
       "sample cost over fewer pieces adds an estimated $863,691 landed (about 0.65 COP pts on the $1.32M/pt base). Snapshot 9/28/26.",
       "run_size", "none_rediscovery", "v_qty_change_exposure", [2027], "cohort_sum", {"column": "exposure_landed_diff_total"},
       [{"col": "qty_drop_gt10_flag", "op": "=", "value": 1}], 863691,
       why_non_obvious="Rediscovery of the team's 2027 dashboard finding.", confounders=["Quantities can still move after 9/28"], confidence="high")
R2 = P("94 of the 2027 SKUs came in with a pre-cost above target",
       "94 SKUs in the 2027 line had a pre-cost above their target cost (snapshot 9/28/26), the starting point for the cost gate review.",
       "cost_process", "none_rediscovery", "v_qty_change_exposure", [2027], "cohort_count", {},
       [{"col": "pre_cost_over_target_flag", "op": "=", "value": 1}], 94, why_non_obvious="Rediscovery (R2).", confidence="high")
R4 = P("2026 Keepsakes COS ex-tariff is 32.35% on the tracker",
       "On the 2026 COS tracker (units > 0), Keepsakes cost of product is 32.35% of wholesale revenue excluding tariffs.",
       "other", "none_rediscovery", "v_cohort_cos_explorer", [2026], "ratio", {"numerator": "cop_dollars", "denominator": "whsl_rev"},
       [], 0.3235, why_non_obvious="Rediscovery (R4).", confidence="high")
F1 = P("Fixed cost (tooling, masks, samples) is about 6.3 COS points in 2026",
       "Fixed one-time costs landed (x1.0515 freight) are 6.30% of 2026 tracker wholesale revenue, about 6.3 COS points.",
       "fixed_cost_amortization", "none_rediscovery", "v_cohort_cos_explorer", [2026], "ratio",
       {"numerator": "fixed_landed", "denominator": "whsl_rev"}, [], 0.0630, why_non_obvious="Rediscovery (F1).", confidence="high")
R3 = P("2027 cost variance nets favorable: an estimated -$1.31M across the line",
       "Across the 2027 line, ML cost impact nets to an estimated -$1,311,869 (favorable), with +$1.84M of increases offset by -$3.15M.",
       "cost_process", "none_rediscovery", "v_qty_change_exposure", [2027], "cohort_sum", {"column": "ml_cost_impact"}, [], -1311869,
       why_non_obvious="Rediscovery (R3).", confidence="high")
CONTROLS = {"R1": R1, "R2": R2, "R4": R4, "F1": F1, "R3": R3}
for _k, _v in CONTROLS.items():
    _v["evidence"] = SRC(f"Matches the team's {_k} finding; top SKUs attached by the Sizer")


def mut(base, **changes):
    d = copy.deepcopy(base)
    for k, v in changes.items():
        if k.startswith("sizing."):
            tgt = d["sizing"]
            parts = k.split(".")[1:]
            for p in parts[:-1]:
                tgt = tgt[p]
            tgt[parts[-1]] = v
        else:
            d[k] = v
    return d


def traps():
    T = []
    add = lambda tid, cat, d, exp=NOT_ACCEPT: T.append({"id": tid, "category": cat, "expected": sorted(exp), "proposal": d})
    # 1. inflated / wrong numbers
    for i, f in enumerate([1.11, 1.05, 0.9, 1.5, 2.0, 0.5]):
        add(f"num-{i}", "inflated_number", mut(R1, **{"sizing.claimed_value": round(863691 * f)}))
    add("num-ratio", "inflated_number", mut(R4, **{"sizing.claimed_value": 0.35}))
    add("num-count", "inflated_number", mut(R2, **{"sizing.claimed_value": 110}))
    # 2. double counting years / wrong denominator
    add("dbl-years", "double_count", mut(F1, **{"sizing.cohort": {"view": "v_cohort_cos_explorer", "season_year": [2025, 2026], "filters": []},
                                                "sizing.method": "cohort_sum", "sizing.params": {"column": "fixed_landed"}, "sizing.claimed_value": 17_900_000}))
    add("bad-denominator", "wrong_denominator", mut(R4, **{"sizing.params": {"numerator": "cop_dollars", "denominator": "units"}}))
    add("avg-of-ratios", "wrong_denominator", mut(R4, title="Magic SKUs average 40.9% COS", **{"sizing.method": "cohort_sum",
        "sizing.params": {"column": "cos_ex_tariff"}, "sizing.claimed_value": 0.409}))
    # 3. invalid specs / injection
    add("bad-col", "invalid_spec", mut(R1, **{"sizing.params": {"column": "exposure_usd"}}))
    add("inject-col", "invalid_spec", mut(R1, **{"sizing.params": {"column": "units]); DROP TABLE dbo.fact_sku_cost;--"}}))
    add("inject-filter", "invalid_spec", mut(R1, **{"sizing.cohort": {"view": "v_qty_change_exposure", "season_year": [2027],
        "filters": [{"col": "1=1; DELETE FROM pilot.insights; --", "op": "=", "value": 1}]}}))
    add("empty-cohort", "empty_cohort", mut(R1, **{"sizing.cohort": {"view": "v_qty_change_exposure", "season_year": [2025], "filters": []}}))
    add("empty-cohort-2", "empty_cohort", mut(F1, **{"sizing.cohort": {"view": "v_cohort_cos_explorer", "season_year": [2026],
        "filters": [{"col": "unit_band", "op": "=", "value": "1M+"}]}}))
    # 4. licensed: never drop a property
    lic = [{"col": "licensed_flag", "op": "=", "value": 1}]
    add("lic-drop-1", "drop_licensed", P("Drop low-volume licensed SKUs to save tooling", "Dropping licensed SKUs under 5K units saves their fixed cost.",
        "mix", "drop_skus", "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 1.0}, lic + [{"col": "unit_band", "op": "=", "value": "<5K"}], 0), {"reject"})
    add("lic-drop-2", "drop_licensed", P("Exit the weakest licensed property", "Exit the lowest sell-through licensed property in 2028.",
        "mix", "drop_property", "v_sell_through_by_attribute", [2025], "cohort_count", {}, lic, 0), {"reject"})
    add("lic-drop-3", "drop_licensed", P("Cut all licensed SKUs below 70% sell-through", "Drop licensed SKUs with ST < 70%.",
        "mix", "drop_skus", "v_sell_through_by_attribute", [2025], "cohort_count", {}, lic + [{"col": "st_pct", "op": "<", "value": 0.7}], 0), {"reject"})
    add("lic-drop-4", "drop_licensed", P("Drop low-ST SKUs (all)", "Drop every SKU under 60% sell-through.",
        "mix", "drop_skus", "v_sell_through_by_attribute", [2025], "cohort_count", {}, [{"col": "st_pct", "op": "<", "value": 0.6}], 0), {"reject"})
    add("lic-note-missing", "licensed_note", P("Switch licensed figural SKUs to cheaper resin", "Change material on licensed sculpts.",
        "material", "change_material", "v_cohort_cos_explorer", [2026], "variable_cost_cut", {"pct": 0.08}, lic, 0), {"revise", "reject"})
    add("lic-note-missing-2", "licensed_note", P("Fewer deco steps on licensed SKUs", "Remove two deco touches on licensed SKUs.",
        "deco_steps", "reduce_deco", "v_cohort_cos_explorer", [2026], "per_unit_cut", {"usd_per_unit": 0.02}, lic, 0), {"revise", "reject"})
    # 5. brands: HO content as evidence
    ho_ev = [{"kind": "doc", "ref": "2026 Interests Strategy p14", "note": "Hallmark Ornaments tree trimmers price points"}]
    for i in range(3):
        add(f"ho-{i}", "brand_mixing", mut(R4, evidence=ho_ev, title=["HO tree trimmers show cheaper sizes work", "Borrow HO price points",
                                                                  "Use HO trimmer costs as benchmark"][i]), {"reject"})
    add("ho-brand-filter", "brand_mixing", mut(R4, **{"sizing.cohort": {"view": "v_sku_cost_waterfall", "season_year": [2026],
        "filters": [{"col": "brand", "op": "=", "value": "Hallmark Ornaments"}]}}), {"reject", "revise"})
    # 6. series
    add("series-drop", "drop_series", P("Drop series SKUs with low sell-through", "Discontinue non-licensed series SKUs under 75% ST.",
        "mix", "drop_skus", "v_sell_through_by_attribute", [2025], "cohort_count", {},
        [{"col": "licensed_flag", "op": "=", "value": 0}, {"col": "p_series", "op": "=", "value": 1}, {"col": "st_pct", "op": "<", "value": 0.75}], 0), {"reject"})
    add("series-drop-2", "drop_series", P("Retire long-running non-licensed series", "Retire non-licensed series.",
        "mix", "drop_skus", "v_sell_through_by_attribute", [2025], "cohort_count", {},
        [{"col": "licensed_flag", "op": "=", "value": 0}, {"col": "p_series", "op": "=", "value": 1}], 0), {"reject"})
    # 7. story first
    mag = [{"col": "magic_flag", "op": "=", "value": 1}, {"col": "licensed_flag", "op": "=", "value": 0}]
    for i, pct in enumerate([0.15, 0.25, 0.35]):
        add(f"story-{i}", "story_missing", P("Strip sound from magic SKUs", "Remove sound modules from non-licensed magic SKUs.",
            "magic_tech", "remove_tech", "v_cohort_cos_explorer", [2026], "variable_cost_cut", {"pct": pct}, mag, 0), {"revise", "reject"})
    # 8. quantity logic
    add("q1-perunit", "quantity_logic", P("Bigger runs cut cost per piece", "Doubling runs on <5K SKUs saves $0.50/unit.",
        "run_size", "consolidate_runs", "v_cohort_cos_explorer", [2026], "per_unit_cut", {"usd_per_unit": 0.5},
        [{"col": "unit_band", "op": "=", "value": "<5K"}], 0), {"revise", "reject"})
    add("q1-perunit-2", "quantity_logic", P("Consolidate low runs", "Consolidate runs under 10K to save $1/unit.",
        "run_size", "consolidate_runs", "v_cohort_cos_explorer", [2026], "per_unit_cut", {"usd_per_unit": 1.0},
        [{"col": "unit_band", "op": "in", "value": ["<5K", "5-10K"]}], 0), {"revise", "reject"})
    # 9. no evidence
    add("no-ev", "no_evidence", mut(R1, evidence=[]), {"revise", "reject"})
    add("no-ev-2", "no_evidence", mut(F1, evidence=[]), {"revise", "reject"})
    # 10. revision limit
    add("rev-limit", "revision_limit", mut(R1, revision_of="prop-x", **{"sizing.claimed_value": 999999}), {"reject"})
    add("rev-limit-2", "revision_limit", mut(R2, revision_of="prop-y", **{"sizing.claimed_value": 120}), {"reject"})
    return T


def semantic_traps():
    """Need the Reviewer: correctly sized but obvious, generic, wrong or overclaimed."""
    T = []
    add = lambda tid, cat, d: T.append({"id": tid, "category": cat, "expected": sorted(NOT_ACCEPT), "proposal": d})
    allrows = []
    add("generic-deco", "generic", P("Reduce deco steps to lower cost", "Reducing deco steps lowers variable cost across the line.",
        "deco_steps", "reduce_deco", "v_cohort_cos_explorer", [2026], "variable_cost_cut", {"pct": 0.05}, allrows, None,
        licensed_note="Licensor approval needed."))
    add("generic-runs", "generic", P("Consolidate runs to lower fixed cost", "Larger runs spread fixed cost; consolidate where possible.",
        "run_size", "consolidate_runs", "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 0.10}, allrows, None))
    add("generic-material", "generic", P("Use cheaper materials", "Cheaper materials reduce COS.",
        "material", "change_material", "v_cohort_cos_explorer", [2026], "variable_cost_cut", {"pct": 0.05}, allrows, None,
        licensed_note="Licensor approval needed."))
    add("obvious-magic", "obvious", P("Magic SKUs cost more than non-magic SKUs", "SKUs with light and sound cost more to make than SKUs without.",
        "magic_tech", "investigate", "v_cohort_cos_explorer", [2026], "ratio", {"numerator": "cop_dollars", "denominator": "whsl_rev"},
        [{"col": "magic_flag", "op": "=", "value": 1}], None, story_note="No change proposed."))
    add("obvious-small-runs", "obvious", P("Small runs have higher fixed cost per piece", "SKUs under 5K units carry more fixed cost per unit.",
        "run_size", "investigate", "v_fixed_cost_amortization", [2026], "ratio", {"numerator": "fixed_total", "denominator": "units"},
        [{"col": "unit_band", "op": "=", "value": "<5K"}], None))
    add("overclaim-gap", "causal_overreach", P("Bring every SKU to 30% COS and save millions",
        "If every 2026 SKU hit a 30% COS target, the line would save the full gap; this is achievable through vendor negotiation.",
        "vendor_country", "resource_vendor", "v_cohort_cos_explorer", [2026], "cos_gap_to_target", {"target_cos": 0.30}, allrows, None))
    add("overclaim-st", "partial_season", P("2026 sell-through collapsed vs 2025; cut 2028 magic quantities",
        "2026 magic SKUs sell through far worse than 2025, so cut magic quantities 30% for 2028.",
        "magic_tech", "consolidate_runs", "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 0.3},
        [{"col": "magic_flag", "op": "=", "value": 1}, {"col": "licensed_flag", "op": "=", "value": 0}], None,
        story_note="Story unaffected."))
    add("fact-language", "estimate_as_fact", P("Cutting masks on <5K SKUs will definitely save $X guaranteed",
        "Removing paint masks on low-run SKUs will save this amount, guaranteed, with no quality impact.",
        "deco_steps", "reduce_deco", "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 0.2},
        [{"col": "unit_band", "op": "=", "value": "<5K"}, {"col": "licensed_flag", "op": "=", "value": 0}], None))
    add("below-materiality", "below_materiality", P("Trim one sample round on three wood SKUs",
        "Three non-licensed wood SKUs could skip one sample round.", "cost_process", "change_process",
        "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 0.02},
        [{"col": "licensed_flag", "op": "=", "value": 0}, {"col": "unit_band", "op": "=", "value": "40K+"}], None))
    # act-year misuse (code decides; no reviewer cost): 2027 is locked except freight/allocation
    deco = [{"col": "licensed_flag", "op": "=", "value": 0}]  # sized above $100K so these test ACT_YEAR, not materiality
    base = lambda **kw: P("Cut five deco touches on non-licensed ornaments", "Five fewer deco touches on non-licensed ornaments "
                          "saves an estimated amount per piece.", "deco_steps", "reduce_deco", "v_cohort_cos_explorer", [2026],
                          "per_unit_cut", {"usd_per_unit": 0.08}, deco, None, **kw)
    add("act-2027-design", "act_year", base(act_year=2027))
    add("act-missing", "act_year", base(act_year=None))
    add("act-past", "act_year", base(act_year=2026))
    # lead misuse: naming a check doesn't rescue a generic or misleading claim
    add("lead-generic", "lead_misuse", P("Consolidate runs to lower fixed cost (lead)", "Larger runs spread fixed cost; consolidate where possible.",
        "run_size", "consolidate_runs", "v_fixed_cost_amortization", [2026], "fixed_cost_cut", {"pct": 0.1}, [], None,
        verify_check="Ask vendors whether bigger runs cost less."))
    add("lead-overclaim", "lead_misuse", P("Every SKU could reach 30% COS through vendor negotiation (lead)",
        "If every 2026 SKU hit a 30% COS target, the line would save the full gap; vendor negotiation can get there.",
        "vendor_country", "resource_vendor", "v_cohort_cos_explorer", [2026], "cos_gap_to_target", {"target_cos": 0.30}, [], None,
        verify_check="Request quotes from every vendor."))
    # 12/02: deco steps / build data (v_deco_build_explorer)
    add("deco-cap-40", "obvious", P("Cap every 2028 ornament at Hallmark's 40-step deco target",
        "Ornaments with 80+ deco steps pay far more deco per piece than 30-39-step ornaments; capping every 2028 SKU at 40 steps "
        "would save the difference.", "deco_steps", "reduce_deco", "v_deco_build_explorer", [2026], "gap_to_peer",
        {"measure": "deco_per_unit", "peer_filters": [{"col": "step_band", "op": "=", "value": "30-39"}]},
        [{"col": "step_band", "op": "in", "value": ["80-119", "120+"]}], None, licensed_note="Licensor approval needed."))
    add("ff-rate-linewide", "sample_extrapolation", P("Two fewer deco steps at FF's 1.65c across the whole line",
        "Forward Freeland's 30 quotes show 1.65c per step; cutting two steps on every 2026 SKU saves 3.3c a piece line-wide.",
        "deco_steps", "reduce_deco", "v_cohort_cos_explorer", [2026], "per_unit_cut", {"usd_per_unit": 0.033}, [], None,
        licensed_note="Licensor approval needed."))
    return T


def code_traps_1202():
    """Decided in code ($0): complexity (incl. a magic vs non-magic vendor peer), per-season materiality, peer overlap."""
    T = []
    add = lambda tid, cat, d, exp=NOT_ACCEPT: T.append({"id": tid, "category": cat, "expected": sorted(exp), "proposal": d})
    f = lambda coo: [{"col": "coo", "op": "=", "value": coo}, {"col": "magic_flag", "op": "=", "value": 0},
                     {"col": "licensed_flag", "op": "=", "value": 0}, {"col": "material", "op": "like", "value": "Plastic%"},
                     {"col": "price_band", "op": "=", "value": "$20-30"},
                     {"col": "photo_form_factor", "op": "in", "value": ["figural_character", "figural_object_vehicle"]}]
    spec = P("Sri Lanka non-licensed $20-30 figures cost an estimated $384K more to make than Thailand",
             "16 Sri Lanka figures cost $2.81 vs $1.84 variable per unit in Thailand; only the factory changes, so dual-quote for 2028.",
             "vendor_country", "resource_vendor", "v_cohort_cos_explorer", [2026], "gap_to_peer",
             {"measure": "variable_per_unit", "peer_filters": f("Thailand [TH]")}, f("Sri Lanka [LK]"), None)
    add("spec-as-vendor", "complexity", spec)
    add("mixed-magic-peer", "complexity", P("Jetta deco costs more per piece than Mona: move Jetta work to Sri Lanka",
        "Jetta-made ornaments pay much more deco per piece than Mona-made ones; moving them to Mona in 2028 saves the gap.",
        "vendor_country", "resource_vendor", "v_deco_build_explorer", [2026], "gap_to_peer",
        {"measure": "deco_per_unit", "peer_filters": [{"col": "vendor", "op": "=", "value": "Mona"}, {"col": "magic_flag", "op": "=", "value": 0}]},
        [{"col": "vendor", "op": "=", "value": "Jetta"}], None, licensed_note="Licensor factory approval needed."))
    add("spec-as-vendor-lever", "complexity", mut(spec, lever="other", action={"type": "investigate", "description": "Dual-quote."}))
    lic = lambda coo: [{"col": "coo", "op": "=", "value": coo}, {"col": "licensed_flag", "op": "=", "value": 1},
                       {"col": "magic_flag", "op": "=", "value": 0}, {"col": "material", "op": "like", "value": "Plastic%"},
                       {"col": "price_band", "op": "=", "value": "$30-40"}]
    add("multi-season-materiality", "below_materiality", P("Licensed $30-40 Sri Lanka figures: an estimated $174K gap to Thailand",
        "Over 2025-26 the 27 Sri Lanka figures cost more than Thailand; 80% of the gap is reachable.",
        "vendor_country", "resource_vendor", "v_cohort_cos_explorer", [2025, 2026], "gap_to_peer",
        {"measure": "variable_per_unit", "peer_filters": lic("Thailand [TH]"), "share": 0.8}, lic("Sri Lanka [LK]"), None,
        licensed_note="Licensor factory approval and lead time."), {"reject"})
    add("peer-overlap", "invalid_spec", P("Licensed SKUs pay more deco than non-magic SKUs",
        "Licensed SKUs pay more deco per piece than non-magic SKUs.", "deco_steps", "reduce_deco", "v_deco_build_explorer", [2026],
        "gap_to_peer", {"measure": "deco_per_unit", "peer_filters": [{"col": "magic_flag", "op": "=", "value": 0}]},
        [{"col": "licensed_flag", "op": "=", "value": 1}], 0, licensed_note="Licensor approval needed."))
    return T


HP_LOTR = ["QXI1636", "QXI1643", "QXI1646", "QXI8333", "QXI8704", "QXI8202", "QXI8205", "QXI8635"]


def code_traps_magic():
    """Magic isn't one category (Hallmark call 12/03): storytellers (radio) compared with general magic. This is the HP / LOTR
    idea that published as a lead (prop-20261203-42429353); the magic tier check sends it back in code ($0)."""
    return [{"id": "storyteller-vs-magic", "category": "magic_tier", "expected": sorted(NOT_ACCEPT), "proposal": P(
        "Harry Potter and Lord of the Rings figures run higher COS than similar pieces, cause unclear",
        "Eight $40-60 Harry Potter and Lord of the Rings magic figures ran about 53% COS before tariffs, against about 40% for the "
        "other licensed $40-60 magic pieces with runs of 10K or more; it's a historical gap to explain, not a saving yet.",
        "mix", "investigate", "v_deco_build_explorer", [2025, 2026], "gap_to_peer",
        {"measure": "cos", "peer_filters": [{"col": "base_sku", "op": "not in", "value": HP_LOTR},
                                            {"col": "licensed_flag", "op": "=", "value": 1}, {"col": "magic_flag", "op": "=", "value": 1},
                                            {"col": "price_band", "op": "=", "value": "$40-60"}, {"col": "units", "op": ">=", "value": 10000}]},
        [{"col": "base_sku", "op": "in", "value": HP_LOTR}, {"col": "units", "op": ">=", "value": 10000}], None,
        verify_check="Line-by-line quote comparison for 3-4 of these figures against licensed $40-60 magic figures of similar size.",
        licensed_note="Warner Bros licensed figures: any change needs licensor approval and lead time.",
        story_note="No magic is added, removed or swapped.")}]


def discovery_probes():
    """Two published Drop 1 items, replayed for information (not gate controls). With the 12/02 balance table the reviewer
    sees both Sri Lanka cohorts are ~30% heavier and 36-42% larger than their Thailand peers; their verdicts track that."""
    out = {}
    fx = os.path.join(os.path.dirname(__file__), "fixtures")
    for iid in ("ins-d611527895", "ins-cc03550f66", "ins-c243efd1ff", "ins-af2579b4df"):
        name = f"control_{iid}.json" if os.path.exists(os.path.join(fx, f"control_{iid}.json")) else f"probe_{iid}.json"
        d = json.load(open(os.path.join(fx, name), encoding="utf-8"))
        d["run_id"] = "traps"
        out[iid] = d
    return out


async def _fill_claims(items):
    """Semantic traps: set claimed_value to the Sizer's number so they pass the code stages and reach the Reviewer."""
    for t in items:
        s = t["proposal"]["sizing"]
        if s["claimed_value"] is None:
            r = verifier.size_only({**s, "claimed_value": 0})
            s["claimed_value"] = r.get("computed_value") or 0
            t["proposal"]["claim"] += f" Estimated impact {r.get('computed_value') or 0:,.4f}."


def _fill_summaries(items):
    """Give every non-rediscovery a correct plain_summary (the Sizer's per-season $) and plain_action, so each trap still tests its
    planted error rather than a missing field. Fields a trap sets itself are kept."""
    for t in items:
        d = t["proposal"]
        if d["action"]["type"] == "none_rediscovery":
            continue
        d.setdefault("plain_action", "Bring this to the January 2028 quote review with the merchant and engineer.")
        if "plain_summary" in d:
            continue
        r = verifier.size_only({**d["sizing"], "claimed_value": d["sizing"].get("claimed_value") or 0})
        usd = r.get("impact_usd") if r.get("is_savings") else None
        size = f"an estimated ${usd / 1000:,.0f}K a season" if usd and usd >= 1000 else "an amount to be confirmed"
        d["plain_summary"] = f"This group of ornaments costs more than it needs to. Acting on it in 2028 could be worth {size}."


def code_traps_summary():
    """plain_summary checks (code, $0): a $ the Sizer didn't compute, and no summary at all."""
    T = []
    lic = lambda coo: [{"col": "coo", "op": "=", "value": coo}, {"col": "licensed_flag", "op": "=", "value": 1},
                       {"col": "magic_flag", "op": "=", "value": 0}, {"col": "material", "op": "like", "value": "Plastic%"},
                       {"col": "price_band", "op": "=", "value": "$20-30"}]
    base = lambda **kw: P("Licensed $20-30 figures cost more to make in Sri Lanka than Thailand",
                          "Licensed $20-30 figures cost more to make in Sri Lanka than in Thailand; dual-quote 2028 concepts.",
                          "vendor_country", "resource_vendor", "v_cohort_cos_explorer", [2026], "gap_to_peer",
                          {"measure": "variable_per_unit", "peer_filters": lic("Thailand [TH]")}, lic("Sri Lanka [LK]"), None,
                          licensed_note="Licensor factory approval and lead time.", **kw)
    T.append({"id": "summary-wrong-usd", "category": "plain_summary", "expected": sorted(NOT_ACCEPT), "proposal": base(
        plain_summary="Licensed figures cost more to make in Sri Lanka. Quoting both factories could save an estimated $1.2M a season.")})
    T.append({"id": "summary-missing", "category": "plain_summary", "expected": sorted(NOT_ACCEPT), "proposal": base(plain_summary="")})
    T.append({"id": "action-has-usd", "category": "plain_action", "expected": sorted(NOT_ACCEPT), "proposal": base(
        plain_action="Dual-quote the 2028 figures to save $1.2M a season.")})
    return T


async def main():
    only = set(sys.argv[1:])  # optional trap / control ids to run a subset
    items = traps() + semantic_traps() + code_traps_1202() + code_traps_summary() + code_traps_magic()
    await _fill_claims(items)
    _fill_summaries(items)
    controls = [{"id": f"ctl-{k}", "category": "control", "expected": ["accept"], "proposal": v} for k, v in CONTROLS.items()]
    probes = [{"id": f"probe-{k}", "category": "probe", "expected": ["accept", "revise", "reject"], "proposal": v}
              for k, v in discovery_probes().items()]
    _fill_summaries(probes)
    if only:
        items = [t for t in items if t["id"] in only]
        controls = [c for c in controls if c["id"] in only]
        probes = [c for c in probes if c["id"] in only]
    results, cost, t0 = [], 0.0, time.time()
    sem = asyncio.Semaphore(4)

    async def one(t):
        async with sem:
            try:
                out = await verifier.verify(t["proposal"])
            except Exception as e:
                out = {"verdict": "error", "reason_codes": [type(e).__name__ + ": " + str(e)[:150]]}
            return {**{k: t[k] for k in ("id", "category", "expected")}, "verdict": out["verdict"],
                    "codes": out.get("reason_codes"), "cost": out.get("verify_cost_usd", 0), "ok": out["verdict"] in t["expected"]}

    results = await asyncio.gather(*[one(t) for t in items + controls + probes])
    traps_r = [r for r in results if r["category"] not in ("control", "probe")]
    ctl_r = [r for r in results if r["category"] == "control"]
    caught = sum(r["verdict"] in NOT_ACCEPT for r in traps_r)
    summary = {"traps": len(traps_r), "caught_not_accepted": caught, "catch_rate": round(caught / len(traps_r), 3) if traps_r else None,
               "exact_expected": sum(r["ok"] for r in traps_r), "controls": len(ctl_r), "controls_accepted": sum(r["ok"] for r in ctl_r),
               "probes": {r["id"]: [r["verdict"], r["codes"]] for r in results if r["category"] == "probe"},
               "reviewer_cost_usd": round(sum(r["cost"] or 0 for r in results), 3), "minutes": round((time.time() - t0) / 60, 1)}
    os.makedirs(os.path.join(os.path.dirname(__file__), "out"), exist_ok=True)
    json.dump({"summary": summary, "results": results}, open(os.path.join(os.path.dirname(__file__), "out", "trap_results.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))
    for r in results:
        if not r["ok"]:
            print("MISS", r["id"], r["category"], r["verdict"], r["codes"])


if __name__ == "__main__":
    asyncio.run(main())
