"""Lead -> discovery (scripts/lead_checks.py): the check maths without SQL, the lead's historical gap from the live Sizer,
and a round trip against live Azure SQL inside one transaction that is rolled back (pilot_v9 applied inside it when the
schema hasn't been applied yet), so nothing reaches the real tables. The Verifier itself isn't called here (no model cost):
promote() with a check that confirms is exercised by `lead_checks.py promote ... --dry-run` (see agents/README.md).
"""
import csv, importlib.util, json, os, sys, tempfile
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENTS))
spec = importlib.util.spec_from_file_location("lead_checks", AGENTS / "scripts" / "lead_checks.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)


def Q(item, side, cost, line="total", qty=None):
    return {"item": item, "side": side, "line": line, "unit_cost": cost, "qty": qty}


def test_quotes_that_hold_the_gap_confirm_and_scale_the_estimate():
    rows = [Q(i, "cohort", 2.40) for i in "ABC"] + [Q(i, "peer", 2.00) for i in "ABC"]
    r = lc.evaluate_quotes(rows, ["total"], 0.50)
    assert r["verdict"] == "confirms" and r["n_items"] == 3 and r["ratio"] == 0.8 and r["scale"] == 0.8
    assert lc.evaluate_quotes(rows, ["total"], 0.30)["scale"] == 1.0  # never scaled up


@pytest.mark.parametrize("cohort,hist,n,verdict", [
    (2.05, 0.50, 3, "contradicts"),   # 10% of the gap
    (1.90, 0.50, 3, "contradicts"),   # cohort cheaper on the quotes
    (2.20, 0.50, 3, "inconclusive"),  # 40%: between the bars
    (2.40, 0.50, 2, "inconclusive"),  # too few items
    (2.40, None, 3, "inconclusive"),  # no per-piece basis
])
def test_quotes_that_dont_hold_never_confirm(cohort, hist, n, verdict):
    items = "ABC"[:n]
    rows = [Q(i, "cohort", cohort) for i in items] + [Q(i, "peer", 2.00) for i in items]
    assert lc.evaluate_quotes(rows, ["total"], hist)["verdict"] == verdict


def test_quotes_use_the_checks_cost_line_and_need_both_sides():
    rows = [Q("A", "cohort", 0.30, "ohp"), Q("A", "peer", 0.20, "ohp"), Q("A", "cohort", 5.0, "deco"), Q("A", "peer", 1.0, "deco"),
            Q("B", "cohort", 0.31, "ohp"), Q("B", "peer", 0.20, "ohp"), Q("C", "cohort", 0.29, "ohp"), Q("D", "peer", 0.20, "ohp")]
    r = lc.evaluate_quotes(rows, ["ohp"], 0.10)
    assert r["n_items"] == 2 and r["items"][0]["gap"] == 0.1 and r["verdict"] == "inconclusive"
    mixed = [Q("E", "cohort", 0.3, "ohp"), Q("E", "cohort", 0.2, "pkg"), Q("E", "peer", 0.2, "ohp")]
    assert lc.evaluate_quotes(mixed, ["ohp", "pkg"], 0.1)["items"][0]["gap"] == 0.1  # pkg quoted on one side only: left out
    two_out_of_three = rows + [Q("C", "peer", 0.35, "ohp")]
    assert lc.evaluate_quotes(two_out_of_three, ["ohp"], 0.10)["share_items_cohort_costlier"] == pytest.approx(2 / 3, abs=1e-3)


def test_refresh_needs_the_gap_to_hold_above_materiality():
    ok = lc.evaluate_refresh(200_000.0, {"status": "ok", "impact_usd": 150_000.0, "n_skus": 20}, [2027])
    assert ok["verdict"] == "confirms" and ok["scale"] == 0.75
    assert lc.evaluate_refresh(200_000.0, {"status": "ok", "impact_usd": 90_000.0}, [2027])["verdict"] == "inconclusive"
    assert lc.evaluate_refresh(200_000.0, {"status": "ok", "impact_usd": 30_000.0}, [2027])["verdict"] == "contradicts"
    assert lc.evaluate_refresh(200_000.0, {"status": "error", "error": "EMPTY_COHORT"}, [2027])["verdict"] == "inconclusive"


def test_restated_text_and_sizing():
    t = "Licensed $20-30 figures cost an estimated $261K more in Sri Lanka; $2.81 vs $1.84 a piece, $522K over two seasons."
    assert lc.restate_text(t, 260834.0, 208667.0) == t.replace("$261K", "$209K")
    assert lc.restate_text("About $261K (0.20 COS points) a season; 6.3 points of fixed cost.", 260834.0, 195652.0) == \
        "About $196K (0.15 COS points) a season; 6.3 points of fixed cost."
    s = {"method": "gap_to_peer_by_band", "params": {"measure": "variable_per_unit", "share": 0.9}, "cohort": {}}
    assert lc.promotion_sizing(s, 0.5)["params"]["share"] == 0.45 and s["params"]["share"] == 0.9
    assert lc.promotion_sizing({"method": "per_unit_cut", "params": {"usd_per_unit": 0.04}}, 2.0)["params"]["usd_per_unit"] == 0.04


def test_check_kind_from_the_leads_own_words():
    paired = "Paired Sri Lanka and Thailand mold and mask quotes on the same sculpt for 3-5 of the larger 2028 licensed concepts."
    assert lc.infer_check(paired, "gap_to_peer_by_band", {"measure": "fixed_per_unit"}) == {
        "kind": "paired_quote", "spec": {"lines": ["mold"], "min_items": 3, "sides": lc.infer_check("", "", {})["spec"]["sides"]}}
    st = "Full-season 2026 sell-through (through 12/24) for these 9 pieces, plus a price-response read."
    assert lc.infer_check(st, "gap_to_peer", {"measure": "cos"})["kind"] == "refresh"
    assert lc.infer_check("Mona's 2027 quotes in the H.K. deco log plus any rate-card letter", "per_unit_cut", {})["kind"] == "refresh"


# ------------------------------------------------------------------ live SQL
def _lead(iid):
    try:
        return (lc.leads(iid) or [None])[0]
    except Exception as e:  # no az login / SQL unreachable
        pytest.skip(f"live SQL not available: {e}")


def test_historical_gap_per_piece_follows_the_card_not_the_original_proposal():
    ld = _lead("ins-cc03550f66")
    if not ld:
        pytest.skip("ins-cc03550f66 not live")
    s = lc.lead_sizing(ld["payload"], ld["lineage"])
    assert s["method"] == "gap_to_peer_by_band" and "peer_by_band" not in s["params"]  # QA restated it by part-count band (12/03)
    res, s, z = lc.check_result(ld, seasons=None, csv_path=_csv([Q(i, "cohort", 3.0) for i in "ABC"] + [Q(i, "peer", 2.0) for i in "ABC"]))
    assert abs(z["computed_value"] - ld["lineage"]["restated"]["value"]) < 1 and res["historical_gap_per_unit"] > 0 and res["kind"] == "paired_quote"


def _csv(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=["item", "side", "vendor", "line", "unit_cost", "qty", "quote_date", "source_file"])
    w.writeheader()
    for r in rows:
        w.writerow({**r, "vendor": "Mona" if r["side"] == "cohort" else "Forward Freeland", "qty": r.get("qty") or ""})
    f.close()
    return f.name


def _v9_in_transaction(db):
    sql = open(AGENTS / "sql" / "pilot_v9.sql", encoding="utf-8").read()
    for stmt in sql.split("\nGO"):
        body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
        if body and "pilot.insights" not in body:  # no schema lock on the live feed table during the test
            db.execute("admin", body)


def test_record_load_promote_audit_round_trip():
    ld = _lead("ins-cc03550f66")
    if not ld:
        pytest.skip("ins-cc03550f66 not live")
    from keepsakes import db
    before = db.fetch("admin", "SELECT COUNT(*) FROM pilot.data_asks")[1][0][0]
    db.execute("admin", "BEGIN TRANSACTION")
    try:
        _v9_in_transaction(db)
        iid = "ins-lc-test01"
        db.execute("admin", "INSERT INTO pilot.proposals (proposal_id, run_id, verdict, tag, payload, sizer_json, reviewer_json) "
                            "SELECT 'p-lc-test01', 'r-lc-test', verdict, tag, payload, sizer_json, reviewer_json FROM pilot.proposals "
                            "WHERE proposal_id = ?", (ld["proposal_id"],))
        db.execute("admin", "INSERT INTO pilot.insights (insight_id, proposal_id, run_id, title, claim, lever, tag, kpi_basis, impact_usd, "
                            "verify_check, lineage_json) SELECT ?, 'p-lc-test01', 'r-lc-test', title, claim, lever, 'lead', kpi_basis, "
                            "impact_usd, verify_check, lineage_json FROM pilot.insights WHERE insight_id = ?", (iid, ld["insight_id"]))
        rec = {x[1]: x for x in lc.record("lc-test", owner="Sourcing", due=None)}
        assert rec[f"da-lead-{iid}"][0] == "insert" and rec[f"da-lead-{iid}"][2] == "paired_quote"
        assert all(x[0] == "keep" for x in lc.record("lc-test")), "re-running record changes nothing"
        t = lc.leads(iid)[0]
        res, s, z = lc.check_result(t)
        assert res["verdict"] == "inconclusive" and res["n_items"] == 0  # nothing loaded yet
        hist = res["historical_gap_per_unit"]
        path = _csv([Q(i, "cohort", 2.0 + 0.8 * hist) for i in "ABC"] + [Q(i, "peer", 2.0) for i in "ABC"])
        assert lc.load_quotes(path, iid, "lc-test") == 6
        res, s, z = lc.check_result(t)
        assert res["verdict"] == "confirms" and res["scale"] == pytest.approx(0.8, abs=1e-3)
        a = db.fetch("admin", "SELECT status, evidence_at, owner FROM pilot.data_asks WHERE ask_id = ?", (f"da-lead-{iid}",))[1][0]
        assert a[0] == "sent" and a[1] is not None and a[2] == "Sourcing"
        # a Verifier accept as discovery (stubbed: no model call) promotes the lead in place, with an audit row
        prop, nz = lc.build_proposal(t, s, z, res)
        share = prop["sizing"]["params"]["share"]
        assert share == pytest.approx(0.8, abs=2e-3) and abs(nz["impact_usd"] - share * z["impact_usd"]) < 1
        db.execute("admin", "INSERT INTO pilot.proposals (proposal_id, run_id, verdict, tag, payload, sizer_json) VALUES (?, ?, 'accept', "
                            "'discovery', ?, ?)", (prop["proposal_id"], prop["run_id"], json.dumps(prop), json.dumps(nz)))
        row = {"promotion_id": "lp-lc-test01", "insight_id": iid, "ask_id": f"da-lead-{iid}", "check_kind": res["kind"],
               "check_result": res, "old_tag": "lead", "old_impact_usd": t["impact_usd"], "outcome": "promoted",
               "proposal_id": prop["proposal_id"], "verdict": "accept", "new_tag": "discovery", "new_impact_usd": nz["impact_usd"],
               "_proposal": prop, "_verdict": {"impact_usd": nz["impact_usd"], "impact_pts": nz["impact_pts"], "n_skus": nz["n_skus"]}}
        lc.apply_promotion(t, row, "lc-test")
        lc.save_audit(row, "lc-test")
        ins = db.fetch("admin", "SELECT tag, proposal_id, impact_usd, lineage_json, title FROM pilot.insights WHERE insight_id = ?", (iid,))[1][0]
        assert ins[0] == "discovery" and ins[1] == prop["proposal_id"] and abs(ins[2] - nz["impact_usd"]) < 1
        lin = json.loads(ins[3])
        assert lin["method"] == "gap_to_peer_by_band" and lin["promotion"]["check"]["verdict"] == "confirms"
        assert lin["promoted_from"]["restated"]["value"] == pytest.approx(ld["lineage"]["restated"]["value"], abs=1)
        aud = db.fetch("admin", "SELECT outcome, old_tag, new_tag FROM pilot.lead_promotions WHERE insight_id = ?", (iid,))[1]
        assert [tuple(r) for r in aud] == [("promoted", "lead", "discovery")]
        assert db.fetch("admin", "SELECT last_result FROM pilot.data_asks WHERE ask_id = ?", (f"da-lead-{iid}",))[1][0][0] == "promoted"
    finally:
        db.execute("admin", "IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION")
    assert db.fetch("admin", "SELECT COUNT(*) FROM pilot.data_asks")[1][0][0] == before
    assert not db.fetch("admin", "SELECT 1 FROM pilot.insights WHERE insight_id = 'ins-lc-test01'")[1]
