"""Sizer + rules against the golden answer keys (live SQL, no model calls).

  cd agents && python -m pytest tests -q
"""
import os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from keepsakes import sizer, rules  # noqa: E402
from keepsakes.contracts import Proposal, Sizing  # noqa: E402


def S(view, years, method, params=None, filters=None, claimed=0.0):
    return Sizing(method=method, cohort={"view": view, "season_year": years, "filters": filters or []},
                  params=params or {}, claimed_value=claimed)


def test_r1_qty_cut_exposure():
    r = sizer.size(S("v_qty_change_exposure", 2027, "cohort_sum", {"column": "exposure_landed_diff_total"},
                     [{"col": "qty_drop_gt10_flag", "op": "=", "value": 1}], claimed=863691))
    assert r["n_skus"] == 165
    assert abs(r["computed_value"] - 863691.01) < 1 and r["match"]


def test_r2_pre_cost_over_target():
    r = sizer.size(S("v_qty_change_exposure", 2027, "cohort_count", filters=[{"col": "pre_cost_over_target_flag", "op": "=", "value": 1}], claimed=94))
    assert r["computed_value"] == 94 and r["match"]


def test_r3_variance_positive_and_net():
    pos = sizer.size(S("v_qty_change_exposure", 2027, "cohort_sum", {"column": "ml_cost_impact"},
                       [{"col": "ml_cost_impact", "op": ">", "value": 0}], claimed=1842604))
    net = sizer.size(S("v_qty_change_exposure", 2027, "cohort_sum", {"column": "ml_cost_impact"}, claimed=-1311869))
    top80 = sizer.size(S("v_qty_change_exposure", 2027, "cohort_count", filters=[{"col": "up_to_80_flag", "op": "=", "value": 1}], claimed=82))
    assert pos["match"], pos["computed_value"]
    assert net["match"], net["computed_value"]
    assert top80["match"], top80["computed_value"]


@pytest.mark.parametrize("year,cos", [(2025, 0.3175), (2026, 0.3235)])
def test_r4_cos_ex_tariff(year, cos):
    r = sizer.size(S("v_cohort_cos_explorer", year, "ratio", {"numerator": "cop_dollars", "denominator": "whsl_rev"}, claimed=cos))
    assert r["match"], r["computed_value"]


@pytest.mark.parametrize("year,pts", [(2025, 0.0614), (2026, 0.0630)])
def test_f1_fixed_cost_points(year, pts):
    r = sizer.size(S("v_cohort_cos_explorer", year, "ratio", {"numerator": "fixed_landed", "denominator": "whsl_rev"}, claimed=pts))
    assert r["match"], r["computed_value"]


def test_f1_fixed_per_unit_lt5k_2026():
    r = sizer.size(S("v_fixed_cost_amortization", 2026, "ratio", {"numerator": "fixed_total", "denominator": "units"},
                     [{"col": "unit_band", "op": "=", "value": "<5K"}], claimed=4.37))
    assert abs(r["computed_value"] - 4.373) < 0.01


def test_savings_method_and_points():
    r = sizer.size(S("v_fixed_cost_amortization", 2026, "fixed_cost_cut", {"pct": 0.1},
                     [{"col": "unit_band", "op": "=", "value": "<5K"}], claimed=1))
    assert r["impact_usd"] > 0 and abs(r["impact_pts"] - r["impact_usd"] / 1_322_800) < 1e-9
    assert not r["match"]


def test_gap_to_peer_matches_manual_sql():
    from keepsakes import db
    filt = [{"col": "licensed_flag", "op": "=", "value": 1}, {"col": "unit_band", "op": "=", "value": "10-20K"}]
    peer = [{"col": "licensed_flag", "op": "=", "value": 0}, {"col": "unit_band", "op": "=", "value": "10-20K"}]
    r = sizer.size(S("v_cohort_cos_explorer", 2026, "gap_to_peer", {"measure": "fixed_per_unit", "peer_filters": peer}, filt, claimed=0))
    _, rows = db.fetch("verifier", """SELECT SUM(CASE WHEN licensed_flag=1 THEN fixed_landed END)
        - SUM(CASE WHEN licensed_flag=0 THEN fixed_landed END) / SUM(CASE WHEN licensed_flag=0 THEN CAST(units AS FLOAT) END)
          * SUM(CASE WHEN licensed_flag=1 THEN CAST(units AS FLOAT) END)
        FROM dbo.v_cohort_cos_explorer WHERE season_year = 2026 AND unit_band = '10-20K'""")
    assert r["peer_n"] >= 5 and abs(r["computed_value"] - max(0, rows[0][0])) < 1
    assert r["impact_usd"] > 0


def test_rejects_unknown_column_and_injection():
    with pytest.raises(sizer.SizingError):
        sizer.size(S("v_cohort_cos_explorer", 2026, "cohort_sum", {"column": "units; DROP TABLE x"}))
    with pytest.raises(sizer.SizingError):
        sizer.size(S("v_cohort_cos_explorer", 2026, "cohort_count", filters=[{"col": "nope", "op": "=", "value": 1}]))


def _prop(action, filters, lever="mix", evidence=None, **kw):
    return Proposal(run_id="test", title="t", claim="c", lever=lever, action={"type": action, "description": "d"},
                    sizing=S("v_cohort_cos_explorer", 2026, "cohort_count", filters=filters),
                    evidence=evidence or [{"kind": "sql", "ref": "q1"}], **kw)


def test_rule_never_drop_licensed():
    res = {r.rule: r.status for r in rules.check(_prop("drop_skus", [{"col": "licensed_flag", "op": "=", "value": 1}]))}
    assert res["L1_LICENSED"] == "fail"


def test_rule_ho_evidence_fails():
    p = _prop("investigate", [], evidence=[{"kind": "doc", "ref": "2026 Interests Strategy p12", "note": "Hallmark Ornaments tree trimmers"}])
    assert {r.rule: r.status for r in rules.check(p)}["B1_BRANDS"] == "fail"


def test_rule_story_first():
    res = {r.rule: r.status for r in rules.check(_prop("remove_tech", [{"col": "magic_flag", "op": "=", "value": 1}], lever="magic_tech"))}
    assert res["STORY_FIRST"] == "fail"

# --- 12/03: like-for-like by band + rate measures ---
AF25_PEER = [{"col": "licensed_flag", "op": "=", "value": 1}, {"col": "magic_flag", "op": "=", "value": 0},
             {"col": "material", "op": "like", "value": "Plastic%"}, {"col": "price_band", "op": "=", "value": "$20-30"},
             {"col": "step_band", "op": "in", "value": ["<30", "30-39", "40-49", "50-64"]},
             {"col": "volume_band", "op": "in", "value": ["<8", "8-15"]}]


def _af25(**params):
    from keepsakes import db
    import json
    _, rows = db.fetch("verifier", "SELECT lineage_json FROM pilot.insights WHERE insight_id = 'ins-af2579b4df'")
    lin = json.loads(rows[0][0])
    return S("v_deco_build_explorer", lin["season_year"], "gap_to_peer_by_band",
             {"measure": "mold_per_unit", "peer_filters": lin["params"]["peer_filters"], **params}, lin["filters"])


def test_by_band_reproduces_qa_restatement():
    """QA hand-restates ins-af2579b4df by run size within each season (lineage.restated); the Sizer reproduces whatever the card
    currently shows: value, SKU-years and the per-band peer counts (only bands the cohort occupies)."""
    from keepsakes import db
    import json
    lin = json.loads(db.fetch("verifier", "SELECT lineage_json FROM pilot.insights WHERE insight_id = 'ins-af2579b4df'")[1][0][0])
    rs = lin["restated"]
    r = sizer.size(_af25(band_cols=["unit_band"]))
    assert abs(r["computed_value"] - rs["value"]) < 1 and r["n_skus"] == rs["n_skus"]
    assert r["peer_n"] == sum(rs["peer_n_by_band"].values())
    n_years = len(set(lin["season_year"]))
    assert abs(r["impact_usd"] - r["computed_value"] / n_years) < 1e-6
    assert r["bands"]["band_coverage"] == 1.0 and r["peer_overlap"] == 0 and "CASE WHEN [season_year] = " in r["sql"]
    assert sizer.size(_af25(band_col="season_year + unit_band"))["computed_value"] == r["computed_value"]  # QA's lineage spelling
    _, rows = db.fetch("verifier", r["sql"], r["params"])  # the stored lineage SQL reruns as-is
    assert abs(rows[0][0] - r["computed_value"]) < 1e-6 and rows[0][1] == rs["n_skus"]


def test_by_band_signed_cells_and_peer_minimum():
    r = sizer.size(_af25(band_cols=["unit_band"], min_peer=10))  # 2026 5-10K has 5 peers: dropped, coverage < 1
    assert r["bands"]["band_coverage"] < 1 and r["bands"]["bands_unmatched"] >= 1
    with pytest.raises(sizer.SizingError):
        sizer.size(_af25(band_cols=["unit_band"], min_peer=2))
    with pytest.raises(sizer.SizingError):
        sizer.size(_af25(band_cols=["base_sku"]))
    with pytest.raises(sizer.SizingError):
        sizer.size(_af25())


def test_by_band_balance_reweights_peer_to_cohort_mix():
    bal = sizer.size(_af25(band_cols=["unit_band"]))["balance"]
    assert bal["method"].startswith("benchmarked bands only") and bal["cohort"]["units_per_sku"] > 0
    pooled = sizer.size(S("v_deco_build_explorer", [2025, 2026], "gap_to_peer",
                          {"measure": "mold_per_unit", "peer_filters": _af25().params["peer_filters"]}, _af25().cohort.filters))
    assert pooled["balance"]["peer"]["units_per_sku"] != bal["peer"]["units_per_sku"]


def test_rate_measure_mold_per_part_covers_both_sources():
    r = sizer.size(S("v_deco_build_explorer", 2026, "gap_to_peer",
                     {"measure": "mold_per_part", "peer_filters": [{"col": "vendor", "op": "=", "value": "Forward Freeland"}]},
                     [{"col": "vendor", "op": "=", "value": "Mona"}]))
    assert "[has_plm_line] = ?" in r["sql"] and "[has_deco_quote] = ?" in r["sql"] and r["peer_n"] >= 5


def test_by_band_total_peer_bar_counts_only_bands_the_cohort_occupies():
    f = lambda coo: [{"col": "coo", "op": "=", "value": coo}, {"col": "licensed_flag", "op": "=", "value": 1},
                     {"col": "magic_flag", "op": "=", "value": 0}, {"col": "price_band", "op": "=", "value": "$20-30"}]
    s = S("v_deco_build_explorer", 2026, "gap_to_peer_by_band", {"measure": "variable_per_unit", "peer_filters": f("Thailand [TH]"),
          "band_cols": ["volume_band"]}, f("Sri Lanka [LK]") + [{"col": "volume_band", "op": "=", "value": "30-60"}])
    with pytest.raises(sizer.SizingError) as e:  # one occupied band with < 5 peers; other Thailand bands don't count
        sizer.size(s)
    assert e.value.code == "SMALL_PEER"


# --- 12/03: magic tier (storytellers, power cord, feature mix) in the balance table and the like-for-like check ---
HP = ["QXI1636", "QXI1643", "QXI1646", "QXI8333", "QXI8704", "QXI8202", "QXI8205", "QXI8635"]


def _hp(peer_extra, view="v_deco_build_explorer", unit="units", cohort_extra=()):
    return S(view, [2025, 2026], "gap_to_peer",
             {"measure": "cos", "peer_filters": [{"col": "base_sku", "op": "not in", "value": HP}, {"col": "licensed_flag", "op": "=", "value": 1},
                                                 {"col": "magic_flag", "op": "=", "value": 1}, {"col": unit, "op": ">=", "value": 10000}] + peer_extra},
             [{"col": "base_sku", "op": "in", "value": HP}, {"col": unit, "op": ">=", "value": 10000}] + list(cohort_extra))


def test_storytellers_against_general_magic_trip_the_magic_tier_check():
    r = sizer.size(_hp([{"col": "price_band", "op": "=", "value": "$40-60"}]))
    c, p = r["balance"]["cohort"], r["balance"]["peer"]
    assert c["storyteller_share"] - p["storyteller_share"] >= 0.25 and c["magic_tier"] > p["magic_tier"] + 1
    assert c["magic_coverage"] == 1.0 and "storytellers" in r["magic_mismatch"] and "complexity_mismatch" not in r


def test_storytellers_against_storytellers_pass():
    """QA's restatement of the same idea (ins-6945587ab1): storytellers on both sides."""
    r = sizer.size(_hp([{"col": "price_band", "op": "=", "value": "$40-60"}, {"col": "p_storytellers", "op": "=", "value": 1}],
                       view="v_sell_through_by_attribute", unit="units_booked",
                       cohort_extra=[{"col": "p_storytellers", "op": "=", "value": 1}]))
    assert r["balance"]["cohort"]["storyteller_share"] == r["balance"]["peer"]["storyteller_share"] == 1.0
    assert r["balance"]["feature_mix_distance"] >= 0.5  # storyteller vs linked interactive: a different label, the same tier 5
    assert "magic_mismatch" not in r


def test_magic_tier_covers_2027_from_the_claim_view():
    r = sizer.size(S("v_fixed_cost_amortization", 2027, "gap_to_peer", {"measure": "fixed_per_unit",
                     "peer_filters": [{"col": "magic_flag", "op": "=", "value": 0}]}, [{"col": "magic_flag", "op": "=", "value": 1}]))
    assert r["balance"]["cohort"]["magic_coverage"] == 1.0 and "magic_mismatch" in r  # magic vs non-magic: tier gap


def test_magic_tier_check_is_quiet_for_non_magic_and_rate_measures():
    assert "magic_mismatch" not in sizer.size(_af25(band_cols=["unit_band"]))  # non-magic sculpts on both sides
    r = sizer.size(S("v_deco_build_explorer", [2025, 2026], "gap_to_peer",
                     {"measure": "deco_per_step", "peer_filters": [{"col": "base_sku", "op": "not in", "value": HP},
                                                                   {"col": "magic_flag", "op": "=", "value": 1}]},
                     [{"col": "base_sku", "op": "in", "value": HP}]))
    assert "magic_mismatch" not in r and r["balance"]["cohort"]["storyteller_share"] > 0.5  # per-step rate: tier doesn't drive it


def test_2027_cost_plan_view_sizes_like_the_other_claim_views():
    """v_sku_cost_2027 (12/03 claim tier): the Sizer reads it and ties to the 2027 tracker (430 SKUs, $129.74M, 32.73% COS)."""
    base = {"cohort": {"view": "v_sku_cost_2027", "season_year": [2027], "filters": []}, "claimed_value": 0}
    rev = sizer.size(Sizing.model_validate({**base, "method": "cohort_sum", "params": {"column": "whsl_rev"}}))
    assert abs(rev["computed_value"] - 129.74e6) < 0.01e6 and rev["n_skus"] == 430
    cos = sizer.size(Sizing.model_validate({**base, "method": "ratio", "params": {"numerator": "cop_dollars", "denominator": "whsl_rev"}}))
    assert abs(cos["computed_value"] - 0.3273) < 0.0001
