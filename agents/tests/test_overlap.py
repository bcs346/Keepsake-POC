"""Count-once notes and by-band pinning (keepsakes/overlap.py): note text without SQL; row terms that add back to the Sizer's
figure, the pin and the notes against live SQL (read-only); a refresh round trip inside a rolled-back transaction."""
import json, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from keepsakes import overlap, sizer, verifier  # noqa: E402


def test_note_text_names_ideas_and_fits_the_column():
    assert overlap.note_text(12, ["Mona markup"], 22000.0) == "Shares 12 pieces with the Mona markup idea (about $22K a season). Count once."
    assert overlap.note_text(3, ["a", "b", "c"], 0.0) == "Shares 3 pieces with the a, b and c ideas. Count once."
    long = overlap.note_text(35, [f"idea number {i} with a long name" for i in range(9)], 141148.0)
    assert len(long) <= overlap.NOTE_MAX and "other ideas (about $141K a season)" in long
    assert overlap.short_name({"title": "Mona's packaging costs more than Thailand's: up to $212K a season"}) == "Mona's packaging costs more than Thailand's"


def test_shared_dollars_is_what_would_be_counted_twice():
    own = {("A", 2026): 30_000.0, ("B", 2026): 20_000.0, ("C", 2026): 5_000.0}
    # partner 1 overlaps A and B: per piece the smaller side counts (30K vs 8K -> 8K; 20K vs 25K -> 20K)
    # partner 2 touches C only and is negative there: nothing would be counted twice, so it isn't named
    # partner 3 overlaps A by 2K: under the bar, not named
    partners = {"p1": {("A", 2026): 8_000.0, ("B", 2026): 25_000.0}, "p2": {("C", 2026): -7_000.0}, "p3": {("A", 2026): 2_000.0}}
    named, pieces, usd = overlap.shared_dollars(own, partners)
    assert named == ["p1"] and pieces == 2 and usd == 28_000.0
    # a below-benchmark piece of our own adds nothing; the total is capped at the idea's own net figure
    named, pieces, usd = overlap.shared_dollars({("A", 2025): 20_000.0, ("A", 2026): -2_500.0}, {"p": {("A", 2025): 25_000.0}})
    assert named == ["p"] and pieces == 1 and usd == 17_500.0
    assert overlap.shared_dollars(own, {}) == ([], 0, 0.0)
    assert overlap.shared_dollars({("A", 2026): -1.0}, {"p": {("A", 2026): 50_000.0}}) == ([], 0, 0.0)  # no net figure, no note


def test_family_total_and_its_line_on_one_piece_are_not_summed():
    own = {("Y", 2026): 30_000.0}
    named, pieces, usd = overlap.shared_dollars(own, {"total": {("Y", 2026): 12_000.0}, "deco": {("Y", 2026): 11_000.0}},
                                                {"total": "variable", "deco": "var:deco"})
    assert set(named) == {"total", "deco"} and pieces == 1 and usd == 12_000.0  # the larger, not 23K
    # different families add up; a COS partner holds every line
    assert overlap.shared_dollars(own, {"mold": {("Y", 2026): 12_000.0}, "deco": {("Y", 2026): 11_000.0}},
                                  {"mold": "fixed:mold", "deco": "var:deco"})[2] == 23_000.0
    assert overlap.shared_dollars(own, {"cos": {("Y", 2026): 25_000.0}, "deco": {("Y", 2026): 11_000.0}},
                                  {"cos": "cos", "deco": "var:deco"})[2] == 25_000.0


def test_compute_notes_agrees_from_both_sides_across_season_counts(monkeypatch):
    # a two-season idea's row terms are a two-season sum per season-year row; a one-season partner's are one season.
    # compute_notes puts both in $ a season, so both cards show the same overlap.
    class _S:
        def __init__(self, years):
            self.cohort = type("C", (), {"season_year": years})()
    items = [{"insight_id": "two", "title": "Two-season idea", "lineage": {"years": [2025, 2026]}},
             {"insight_id": "one", "title": "One-season idea", "lineage": {"years": [2026]}}]
    rows = {"two": {("X", 2025): 30_000.0, ("X", 2026): 30_000.0}, "one": {("X", 2026): 20_000.0}}
    monkeypatch.setattr(overlap, "lineage_sizing", lambda lin: _S(lin["years"]))
    monkeypatch.setattr(overlap, "contributions", lambda s: rows["two" if len(s.cohort.season_year) == 2 else "one"])
    monkeypatch.setattr(overlap, "cost_line", lambda lin: "variable" if len(lin["years"]) == 2 else "var:pkg")
    n = overlap.compute_notes(items)
    # on the shared 2026 piece: two-season idea $30K / 2 = $15K a season vs the partner's $20K -> $15K counted twice
    # (without the per-season step both cards would say $20K)
    assert n["two"]["usd_season"] == n["one"]["usd_season"] == 15_000.0
    assert n["two"]["pieces"] == n["one"]["pieces"] == 1 and n["two"]["with"] == ["one"] and n["one"]["with"] == ["two"]

def test_flat_cuts_take_a_cost_line_and_bad_ones_are_rejected():
    assert verifier._bucket("per_unit_cut", {"usd_per_unit": 0.04, "cost_line": "var:ohp"}) == "var:ohp"
    assert verifier._bucket("per_unit_cut", {"usd_per_unit": 0.04}) == "var:other"
    assert not verifier.same_cost_line("var:ohp", "var:other") and verifier.same_cost_line("var:ohp", "variable")
    from keepsakes.contracts import Sizing
    bad = Sizing.model_validate({"method": "fixed_cost_cut", "claimed_value": 0, "params": {"pct": 0.1, "cost_line": "var:ohp"},
                                 "cohort": {"view": "v_fixed_cost_amortization", "season_year": [2026], "filters": []}})
    with pytest.raises(sizer.SizingError):
        sizer.size(bad)
    for m, cl, ok in (("per_unit_cut", "cos", False), ("variable_cost_cut", "cos", False), ("per_unit_cut", "fixed:mold", False),
                      ("fixed_cost_cut", "fixed:mask", True), ("per_unit_cut", "var:pkg", True), ("variable_cost_cut", "variable", True),
                      ("gap_to_peer", "var:pkg", False)):
        assert verifier.flat_cut_line_ok(m, cl) == ok, (m, cl)
    assert verifier._bucket("per_unit_cut", {"usd_per_unit": 0.04, "cost_line": "cos"}) == "var:other"


def _live():
    try:
        return overlap.live_items("verifier")
    except Exception as e:  # no az login / SQL unreachable
        pytest.skip(f"live SQL not available: {e}")


def test_row_terms_add_back_to_each_live_items_figure():
    for it in _live():
        s = overlap.lineage_sizing(it["lineage"])
        if s is None:
            continue
        z = sizer.size(s)
        c = overlap.contributions(s)
        total = sum(c.values())
        assert abs(max(0.0, total) - z["computed_value"]) <= max(1.0, 1e-6 * abs(z["computed_value"])), it["insight_id"]
        assert len(c) == z["n_skus"], it["insight_id"]  # by-band: only the rows with a benchmark


def test_pin_keeps_the_dollars_and_rows_equal_the_count():
    items = {it["insight_id"]: it for it in _live() if it["lineage"].get("method") == "gap_to_peer_by_band"}
    if not items:
        pytest.skip("no live by-band item")
    for iid, it in items.items():
        s = overlap.lineage_sizing(it["lineage"])
        p = overlap.pin_by_band(s)
        z = sizer.size(s)
        assert abs(p["sizer"]["computed_value"] - z["computed_value"]) < 1e-6 and p["sizer"]["n_skus"] == z["n_skus"]
        assert p["peer_rows"] == p["sizer"]["peer_n"] and p["exact"], iid  # comparison rows = benchmarked peers
        lin = overlap.pinned_lineage(it["lineage"], p)
        from keepsakes import db
        row = db.fetch("verifier", lin["sql"], lin["sql_params"])[1][0]
        assert abs(row[0] - z["computed_value"]) < 1e-6 and row[1] == z["n_skus"]


def test_notes_pair_only_matching_cost_lines():
    items = _live()
    notes = overlap.compute_notes(items)
    by = {it["insight_id"]: it for it in items}
    for a, n in notes.items():
        for b in n["with"]:
            assert verifier.same_cost_line(n["line"], notes[b]["line"]), (a, b)
        if n["note"]:
            assert n["pieces"] > 0 and n["note"].endswith("Count once.") and len(n["note"]) <= overlap.NOTE_MAX
            s = overlap.lineage_sizing(by[a]["lineage"])
            assert n["usd_season"] <= sizer.size(s)["impact_usd"] + 0.5, a  # never more than the card's own figure
    assert set(notes) <= set(by)


def test_refresh_writes_changed_notes_with_a_log_row_and_rolls_back():
    from keepsakes import db
    items = _live()
    if not items:
        pytest.skip("no live items")
    before = db.fetch("admin", "SELECT insight_id, overlap_note FROM pilot.insights WHERE status <> 'rejected'")[1]
    db.execute("admin", "BEGIN TRANSACTION")
    try:
        sql = open(os.path.join(os.path.dirname(__file__), "..", "sql", "pilot_v13.sql"), encoding="utf-8").read()
        for stmt in sql.split("\nGO"):
            body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
            if body and "ALTER TABLE pilot.insights" not in body and "GRANT" not in body and "DENY" not in body:
                db.execute("admin", body)
        target = items[0]["insight_id"]
        db.execute("admin", "UPDATE pilot.insights SET overlap_note = 'stale' WHERE insight_id = ?", (target,))
        ch = overlap.refresh_notes("test", trigger=target, role="admin")
        assert any(c["insight_id"] == target and c["old"] == "stale" for c in ch)
        log = db.fetch("admin", "SELECT COUNT(*) FROM pilot.overlap_note_changes WHERE by_upn = 'test'")[1][0][0]
        assert log == len(ch)
        assert overlap.refresh_notes("test", role="admin") == []  # a second refresh changes nothing
    finally:
        db.execute("admin", "IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION")
    assert db.fetch("admin", "SELECT insight_id, overlap_note FROM pilot.insights WHERE status <> 'rejected'")[1] == before


def test_verifier_publish_pins_by_band_and_refreshes_notes(monkeypatch):
    from keepsakes import config, store
    from keepsakes.contracts import Proposal, Verdict
    items = [it for it in _live() if it["lineage"].get("method") == "gap_to_peer_by_band"]
    if not items:
        pytest.skip("no live by-band item")
    s = overlap.lineage_sizing(items[0]["lineage"])
    p = Proposal.model_validate({"run_id": "t", "title": "t", "claim": "t", "lever": "other", "act_year": 2028,
                                 "action": {"type": "investigate", "description": "x"}, "evidence": [{"kind": "sql", "ref": "q"}],
                                 "sizing": s.model_dump()})
    got = {}
    monkeypatch.setattr(verifier, "_gate", lambda st: Verdict(proposal_id=p.proposal_id, verdict="accept", tag="lead", insight_id="ins-t"))
    monkeypatch.setattr(store, "save_proposal", lambda *a, **k: got.setdefault("sizer", a[2]))
    monkeypatch.setattr(store, "save_insight", lambda *a, **k: got.setdefault("pin", k.get("pin")))
    monkeypatch.setattr(store, "DRY", False)
    monkeypatch.setattr(config, "OVERLAP_NOTES", True)
    monkeypatch.setattr(overlap, "refresh_notes", lambda by, trigger="", **k: got.setdefault("refresh", (by, trigger)) and [])
    st = verifier.VState(proposal=p, reviewer_model="m")
    st.sizer = sizer.size(s)
    out = verifier._finish(st)
    assert got["pin"]["peer_rows"] == got["sizer"]["peer_n"] and got["sizer"]["peer_value"] == got["pin"]["peer_value"]
    assert "peer_rows" not in got["sizer"]
    assert got["refresh"] == ("verifier", "ins-t") and "store_error" not in out
