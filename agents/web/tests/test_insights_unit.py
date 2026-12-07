"""insights helpers that don't need SQL."""
from api import insights


def test_total_usd_converts_per_season_sizer_output():
    basis = "per season, average of 2 seasons"
    assert insights.total_usd(219519.5, basis, [2025, 2026]) == 439039.0
    assert insights.total_usd(434285.0, None, [2025, 2026]) == 434285.0  # pre-12/2 insights store the total
    assert insights.total_usd(100.0, "per season, average of 1 seasons", [2026]) == 100.0
    assert insights.total_usd(None, basis, [2025, 2026]) is None


def test_plain_check_matches_sizer_dollars_as_shown():
    # $439,039 over two seasons: the page shows "$220K a season" and "$439K" total.
    ok = insights.plain_check("Bigger $20-30 sculpts could save an estimated $220K a season.", 439039.0, 219519.5)
    assert ok["ok"] and ok["figures"] == ["$220K"]  # the $20-30 price band isn't a size
    assert insights.plain_check("That's $439K over two seasons.", 439039.0, 219519.5)["ok"]
    bad = insights.plain_check("It could save $306K in 2026.", 439039.0, 219519.5)
    assert not bad["ok"] and bad["mismatched"] == ["$306K"]
    assert insights.plain_check("About $0.22M a season.", 439039.0, 219519.5)["ok"]  # within 3% of the per-season figure
    assert not insights.plain_check("About $230K a season.", 439039.0, 219519.5)["ok"]  # 4.8% off
    assert insights.plain_check(None, 1.0, 1.0) is None
    assert insights.money3(1_224_000) == "$1.22M" and insights.money3(177148.66) == "$177K" and insights.money3(108902) == "$109K"


def test_linked_findings_are_symmetric_and_only_present_ones():
    rows = [{"insight_id": "ins-aaaaaaaaaa", "claim": "Partial overlap with ins-bbbbbbbbbb and ins-0000000000.", "why_non_obvious": None,
             "confounders": None},
            {"insight_id": "ins-bbbbbbbbbb", "claim": "", "why_non_obvious": "", "confounders": '["about ins-bbbbbbbbbb itself"]'},
            {"insight_id": "ins-cccccccccc", "claim": "x", "why_non_obvious": "", "confounders": None}]
    assert insights.linked_findings(rows) == {"ins-aaaaaaaaaa": ["ins-bbbbbbbbbb"], "ins-bbbbbbbbbb": ["ins-aaaaaaaaaa"], "ins-cccccccccc": []}


def test_by_band_savings_over_two_seasons_get_a_per_season_figure():
    p = insights.impact_period([2025, 2026], "gap_to_peer_by_band", 301508.25)
    assert p["impact_period"]["summed"] and p["impact_per_season_usd"] == 150754.125
    assert insights.plain_check("could save an estimated $151K a season.", 301508.25, p["impact_per_season_usd"])["ok"]


def test_web_measures_match_sizer_measures():
    import os, re
    src = open(os.path.join(os.path.dirname(__file__), "..", "..", "keepsakes", "sizer.py"), encoding="utf-8").read()
    block = src[src.index("MEASURES = {"):src.index("}", src.index("MEASURES = {")) + 1]
    sizer = {m: (a.strip("[]"), b.strip("[]")) for m, a, b in re.findall(r'"(\w+)": \("(\[\w+\])", "(\[\w+\])"\)', block)}
    assert sizer and sizer == insights.MEASURES
    assert set(insights.RATE) == set(insights.MEASURES)
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "js", "sizer.js"), encoding="utf-8").read()
    js_block = js[js.index("export const MEASURES = {"):js.index("};", js.index("export const MEASURES = {"))]
    assert set(re.findall(r"^\s+(\w+): \{ num", js_block, re.M)) == set(insights.MEASURES)
