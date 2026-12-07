"""Triage export against live Azure SQL, read only: nothing is seeded or written to SQL.

export --include-test runs on the contract-test rows already in pilot.feedback / pilot.ask_turns. Checks: the workbook
opens with every tab, row counts and ids match SQL, test rows are left out by default, and append on a programmatically
marked copy writes valid JSONL in the golden_v1 / traps.py shapes, once (a second append adds nothing). All files go to
data/triage/test/ (outside agents/) and are deleted afterwards.
"""
import datetime as dt, importlib.util, json, os, shutil, sys
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENTS))
spec = importlib.util.spec_from_file_location("triage_export", AGENTS / "scripts" / "triage_export.py")
te = importlib.util.module_from_spec(spec)
spec.loader.exec_module(te)
db = te.db
TEST_DIR = te.ROOT / "data" / "triage" / "test"
SUFFIX = "%" + te.APP.TEST_UPN_SUFFIX
GOLDEN_V1 = [json.loads(l) for l in open(AGENTS / "keepsakes" / "data" / "golden_v1.jsonl", encoding="utf-8")]


@pytest.fixture(scope="module")
def tdir():
    d = TEST_DIR / f"run-{os.getpid()}-{dt.datetime.now():%H%M%S%f}"  # fresh dir: synced folders can lag on a just-deleted one
    d.mkdir(parents=True)
    yield d
    shutil.rmtree(TEST_DIR, ignore_errors=True)


def _ids(sql, params=()):
    return {r[0] for r in db.fetch("admin", sql, params)[1]}


def _sql_ids(include_test):
    w = "" if include_test else " AND user_upn NOT LIKE ?"
    p = () if include_test else (SUFFIX,)
    return {"Verdicts": _ids("SELECT feedback_id FROM pilot.feedback WHERE kind = 'verdict'" + w, p),
            "Ask answers": _ids("SELECT turn_id FROM pilot.ask_turns WHERE 1 = 1" + w, p),
            "App feedback": _ids("SELECT feedback_id FROM pilot.feedback WHERE kind IN ('app', 'missed')" + w, p)}


def _sheet_ids(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    assert wb.sheetnames == ["Summary", "Verdicts", "Ask answers", "App feedback", "_triage"]
    out = {}
    for name, cols in te.TABS.items():
        ws = wb[name]
        assert [c.value for c in ws[1]] == [c.header for c in cols]
        out[name] = [r[0] for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
    return out


def _export_and_compare(tdir, name, include_test):
    before = _sql_ids(include_test)
    path = te.export(out=str(tdir / name), include_test=include_test)
    after = _sql_ids(include_test)  # contract tests may insert rows while we export
    got = _sheet_ids(path)
    for tab, ids in got.items():
        assert len(ids) == len(set(ids)), f"{tab}: duplicate rows"
        assert before[tab] <= set(ids) <= after[tab], f"{tab}: workbook rows don't match SQL"
    return path, got


@pytest.fixture(scope="module")
def exported(tdir):
    path, got = _export_and_compare(tdir, "with-test.xlsx", include_test=True)
    if not got["Verdicts"] or not got["Ask answers"]:
        pytest.skip("No contract-test verdicts / Ask turns in SQL; run the web contract tests first.")
    return path, got


def test_export_with_test_rows_matches_sql(exported):
    path, got = exported
    from openpyxl import load_workbook
    wb = load_workbook(path)
    summary = [c for row in wb["Summary"].iter_rows(values_only=True) for c in row if c is not None]
    assert ["Tester verdicts (every row, including changed minds)", len(got["Verdicts"])] == \
        summary[summary.index("Tester verdicts (every row, including changed minds)"):][:2]
    meta = dict(wb["_triage"].iter_rows(values_only=True))
    assert meta["format"] == te.FORMAT and int(meta["include_test"]) == 1
    formulas = [c for row in wb["Summary"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=COUNT")]
    assert len(formulas) == 2 * (2 + len(te.ACTIONS)), "Triage progress counts missing"
    assert all(c.data_type == "f" for c in formulas), "Summary counts must be live formulas, not text"


def test_export_leaves_test_rows_out_by_default(tdir):
    _, got = _export_and_compare(tdir, "no-test.xlsx", include_test=False)
    test_ids = _sql_ids(True)["Verdicts"] - _sql_ids(False)["Verdicts"]
    assert not test_ids & set(got["Verdicts"])


def test_since_tomorrow_is_empty(tdir):
    tomorrow = (dt.datetime.now(te.TZ) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    path = te.export(since=tomorrow, out=str(tdir / "since.xlsx"), include_test=True)
    assert all(not ids for ids in _sheet_ids(path).values())


def test_refuses_to_write_under_agents():
    with pytest.raises(te.TriageError):
        te.export(out=str(AGENTS / "tests" / "out" / "never.xlsx"), include_test=True)


def _mark(src, dst):
    """Mark the copy the way a pilot lead would: verdict 1 golden, verdict 2 trap, Ask 1 golden, Ask 2 trap (not allowed), a
    skill-note, and one 'no' that must be ignored."""
    from openpyxl import load_workbook
    wb = load_workbook(src)
    marked = {"golden": [], "trap": [], "ask_golden": []}
    for name, cols, plan in (("Verdicts", te.VERDICT_COLS, [("yes", "golden"), ("yes", "trap"), ("yes", "skill-note"),
                                                            ("no", "golden")]),
                             ("Ask answers", te.ASK_COLS, [("yes", "golden"), ("yes", "trap")])):
        ws = wb[name]
        ja = next(j for j, c in enumerate(cols, 1) if c.key == "agree")
        jx = next(j for j, c in enumerate(cols, 1) if c.key == "action")
        jn = next(j for j, c in enumerate(cols, 1) if c.key == "note")
        jd = next((j for j, c in enumerate(cols, 1) if c.key == "disposition"), None)
        for i, (agree, action) in enumerate(plan, 2):
            if i > ws.max_row:
                break
            ws.cell(row=i, column=ja, value=agree)
            ws.cell(row=i, column=jx, value=action)
            ws.cell(row=i, column=jn, value="=test note, not a formula")
            if agree == "yes" and action in ("golden", "trap"):
                if action == "trap" and name == "Verdicts" and ws.cell(row=i, column=jd).value == "Outside my expertise":
                    continue  # live row: append skips it (no call to test against), so no trap draft is expected
                key = ("ask_" if name == "Ask answers" else "") + action
                if key in marked:
                    marked[key].append(ws.cell(row=i, column=1).value)
    wb.save(dst)
    return marked


def _golden_shape_ok(item):
    same = [g for g in GOLDEN_V1 if g["type"] == item["type"]]
    assert same, f"type {item['type']!r} is not a golden_v1 type"
    required = set.intersection(*(set(g) for g in same))
    assert required <= set(item), f"{item['id']}: missing {required - set(item)}"
    assert isinstance(item["prompt"], str) and item["prompt"]
    assert item["draft"]["status"] == "draft"
    assert "user_upn" not in json.dumps(item) and "contract-test@" not in json.dumps(item)


def test_append_writes_valid_jsonl_once(exported, tdir):
    from keepsakes.contracts import Proposal
    path, _ = exported
    marked_path = tdir / "marked.xlsx"
    marked = _mark(path, marked_path)
    g_out, t_out = tdir / "golden.jsonl", tdir / "traps.jsonl"
    before = [p.read_bytes() if p.exists() else None for p in (te.GOLDEN_OUT, te.TRAP_OUT)]
    for kw in ({}, {"golden_out": g_out}, {"trap_out": t_out}):  # test-row workbook: default targets refused
        with pytest.raises(te.TriageError, match="include-test"):
            te.append(str(marked_path), **kw)
    assert before == [p.read_bytes() if p.exists() else None for p in (te.GOLDEN_OUT, te.TRAP_OUT)]
    assert not g_out.exists() and not t_out.exists()
    res = te.append(str(marked_path), g_out, t_out)

    golden = [json.loads(l) for l in g_out.read_text(encoding="utf-8").splitlines()]
    assert len(golden) == len(marked["golden"]) + len(marked["ask_golden"]) == len(res["golden"])
    for g in golden:
        _golden_shape_ok(g)
        assert g["draft"]["triage_note"] == "=test note, not a formula"
    assert {g["draft"]["feedback_id"] for g in golden if g["id"].startswith("S-")} == set(marked["golden"])
    assert {g["draft"]["turn_id"] for g in golden if g["id"].startswith("A-")} == set(marked["ask_golden"])
    assert any("can't be a trap" in w for w in res["warnings"]) == (len(marked["ask_golden"]) > 0)

    if marked["trap"]:
        traps = [json.loads(l) for l in t_out.read_text(encoding="utf-8").splitlines()]
        assert len(traps) == len(marked["trap"])
        for t in traps:
            assert set(t) == {"id", "category", "expected", "proposal", "draft"}
            assert t["expected"] == sorted(t["expected"]) and set(t["expected"]) <= {"accept", "revise", "reject"}
            assert t["proposal"]["run_id"] == "traps" and "revision_of" not in t["proposal"]
            Proposal.model_validate(t["proposal"])  # the Verifier can take it as-is
        assert {t["draft"]["feedback_id"] for t in traps} == set(marked["trap"])

    lines = (g_out.read_text(encoding="utf-8"), t_out.read_text(encoding="utf-8") if t_out.exists() else "")
    again = te.append(str(marked_path), g_out, t_out)
    assert not again["golden"] and not again["traps"]
    assert again["skipped"] == len(golden) + len(marked["trap"])
    assert lines == (g_out.read_text(encoding="utf-8"), t_out.read_text(encoding="utf-8") if t_out.exists() else "")


def test_summary_lists_disagreements_without_sql():
    """Synthetic rows (no SQL): each disagreement kind lands in its own Summary list; a changed mind counts once."""
    t0 = dt.datetime(2026, 12, 8, 15, 0)

    def v(fid, upn, disp, tag, verdict="accept", at=t0):
        return {"feedback_id": fid, "created_at": at, "user_upn": upn, "user_name": upn.split("@")[0], "user_role": "merchant",
                "insight_id": "ins-" + tag, "disposition": disp, "reasons": '["math_off"]', "comment": "=why", "proposal_id": "p",
                "run_id": "r", "trace_id": "t", "title": f"Finding {tag}", "tag": tag, "act_year": 2028, "impact_usd": 1e5,
                "impact_pts": 0.1, "claim": "c", "known_id": None, "p_verdict": verdict, "p_tag": tag, "reason_codes": None,
                "reviewer_json": json.dumps({"dimensions": {"evidence_grounding": 3, "actionability": 4, "cos_impact": None},
                                             "novelty": "discovery", "issues": ["a", "b"]})}
    rows = [v("f1", "a@x", "pursue", "discovery", at=t0 - dt.timedelta(hours=1)), v("f2", "a@x", "drop", "discovery"),
            v("f3", "b@x", "pursue", "lead"), v("f4", "c@x", "already_known", "discovery"),
            v("f5", "d@x", "known_no", "rediscovery")]
    newest = {}
    for r in rows:
        newest[(r["insight_id"], r["user_upn"])] = r["feedback_id"]
    for r in rows:
        r["is_latest"] = newest[(r["insight_id"], r["user_upn"])] == r["feedback_id"]
    wb = te.build_workbook(rows, [], [], now=t0)
    cells = [c for row in wb["Summary"].iter_rows(values_only=True) for c in row if c is not None]
    for label in te.DISAGREE.values():
        assert f"{label}: 1" in cells
    ws = wb["Verdicts"]
    hdr = [c.value for c in ws[1]]
    first = dict(zip(hdr, [c.value for c in ws[2]]))
    assert first["Latest from this person?"] == "No, changed later" and first["Reviewer score (1-5)"] == 3.5
    assert ws.cell(row=2, column=hdr.index("Why (tester's words)") + 1).data_type == "s"

def test_verdict_detail_columns_without_sql():
    """12/2 fields: which part is off, the tester's certainty, what would change their mind, and "Other" in their words."""
    t0 = dt.datetime(2026, 12, 8, 15, 0)
    r = {"feedback_id": "f1", "created_at": t0, "user_upn": "a@x", "user_name": "a", "user_role": "other",
         "role_other": "Finance", "insight_id": "ins-1", "disposition": "drop", "reasons": '["too_small"]',
         "issues": '["data", "number"]', "confidence": "unsure", "change_mind": "A paired vendor quote",
         "comment": "why", "proposal_id": "p", "run_id": "r", "trace_id": "t", "title": "Finding", "tag": "discovery",
         "act_year": 2028, "impact_usd": 1e5, "impact_pts": 0.1, "claim": "c", "known_id": None, "p_verdict": "accept",
         "p_tag": "discovery", "reason_codes": None, "reviewer_json": None, "is_latest": True}
    rec = te.verdict_record(r)
    assert (rec["issues"], rec["confidence"], rec["change_mind"], rec["role"]) == (
        "The data used, The dollar estimate", "Not sure", "A paired vendor quote", "Other: Finance")
    assert te.verdict_record({**r, "user_role": "sourcing", "role_other": None})["role"] == "Sourcing"  # pre-12/2 id
    prov = te._provenance({"feedback_id": "f1", "note": None}, ins=r)
    assert prov["issues"] == ["data", "number"] and prov["tester_confidence"] == "unsure"
    assert "Finance" not in json.dumps(prov)  # drafts never carry the tester's free text
    item = te.golden_from_verdict({"feedback_id": "f1"}, r, None)
    assert "tagged: the data used" in item["expected_direction"] and "Too small to matter" in item["expected_direction"]


def test_append_reads_workbooks_from_before_12_2(tmp_path):
    """A workbook exported before the 12/2 columns existed still parses."""
    from openpyxl import Workbook
    old = [c for c in te.VERDICT_COLS if c.key not in te.ADDED_12_2]
    wb = Workbook()
    ws = wb.active
    ws.title = "Verdicts"
    ws.append([c.header for c in old])
    ws.append(["f1"] + [None] * (len(old) - 1))
    assert te._sheet_records(wb, "Verdicts", te.VERDICT_COLS)[0]["feedback_id"] == "f1"

def test_form_b_fields_without_sql():
    """12/3 Form B: tags with their labels, "Outside my expertise" with who should look, and "What did we miss?" notes."""
    t0 = dt.datetime(2026, 12, 8, 15, 0)
    base = {"feedback_id": "f2", "created_at": t0, "user_upn": "a@x", "user_name": "a", "user_role": "engineering",
            "role_other": None, "insight_id": "ins-1", "reasons": None, "confidence": None, "change_mind": None,
            "comment": None, "proposal_id": "p", "run_id": "r", "trace_id": "t", "title": "Finding", "tag": "discovery",
            "act_year": 2028, "impact_usd": 1e5, "impact_pts": 0.1, "claim": "c", "known_id": None, "p_verdict": "accept",
            "p_tag": "discovery", "reason_codes": None, "reviewer_json": None, "is_latest": True}
    feas = te.verdict_record({**base, "disposition": "pursue", "issues": None, "route_to": None, "feasibility_shown": 7,
                              "feasibility_view": "disagree", "feasibility_note": "Vendor is at capacity"})
    assert (feas["feasibility_shown"], feas["feasibility_view"], feas["feasibility_note"]) == (7, "Disagree", "Vendor is at capacity")
    known = te.verdict_record({**base, "tag": "rediscovery", "disposition": "known_no", "issues": None, "route_to": None})
    assert known["disposition"] == "No, it's off" and known["disagree"] == te.DISAGREE["number_off"]
    out = te.verdict_record({**base, "disposition": "outside", "issues": None, "route_to": "art_director"})
    assert (out["disposition"], out["route_to"], out["issues"]) == ("Outside my expertise", "Art director", None)
    several = te.verdict_record({**base, "disposition": "outside", "issues": None, "route_to": "merchant,art_director"})
    assert several["route_to"] == "Merchant, Art director"  # pilot_v15: several roles, stored comma-joined
    assert te.disagreement({**base, "disposition": "outside"}) is None
    tagged = te.verdict_record({**base, "disposition": "drop", "issues": '["hurts_design", "not_alike"]', "route_to": None})
    assert tagged["issues"] == "Hurts design or collector value, The compared SKUs aren't really alike"
    note = te.app_record({"feedback_id": "f3", "created_at": t0, "kind": "missed", "user_upn": "a@x", "user_name": "a",
                          "user_role": "merchant", "page": "Drop 1", "comment": "Packaging", "app_version": "d7"})
    assert note["type"] == "What did we miss?" and note["page"] == "Drop 1"
    wb = te.build_workbook([{**base, "disposition": "outside", "issues": None, "route_to": "merchant"}], [], [], now=t0)
    cells = [c for row in wb["Summary"].iter_rows(values_only=True) for c in row if c is not None]
    assert "Latest calls that were Outside my expertise" in cells
