"""Insight Ledger round trip against live Azure SQL, inside one transaction that is rolled back at the end, so test edits
never reach the real Ledger. Files go to data/ledger/test/ (outside agents/) and are deleted afterwards.

export -> edit every editable column (unicode, a long note, text that starts with '=') -> import -> export again:
nothing lost or altered; a row deleted from the sheet leaves SQL alone; re-import is a no-op; unknown IDs, stale rows and
dry runs write nothing.
"""
import importlib.util, os, shutil, sys
from pathlib import Path

import pytest

AGENTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENTS))
spec = importlib.util.spec_from_file_location("sync_ledger", AGENTS / "scripts" / "sync_ledger.py")
sl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sl)
db = sl.db
TEST_DIR = sl.ROOT / "data" / "ledger" / "test"
LONG = ("Sam's note: there's a reason we go to Sri Lanka, hand-paint skill on licensed sculpts. Zoë's team re-checked "
        "the 2026 quotes line by line — deco $/step, labor $/step, OH&P. 中文 ✓ ") * 60 + "END"


def test_parse_data_asks():
    s = ("FINAL SUMMARY\nAccepted: ...\n\n**DATA ASKS**\n- Paired MN vs FF quotes for QXI1413,\n  QXI1793 and QXI1653.\n"
         "2. 2028 concept list with planned run sizes\n* None\n")
    assert sl.parse_data_asks(s) == ["Paired MN vs FF quotes for QXI1413, QXI1793 and QXI1653.",
                                     "2028 concept list with planned run sizes"]
    assert sl.parse_data_asks("FINAL SUMMARY\nno asks here") == []
    assert sl.parse_data_asks("DATA ASKS\n- Quotes for QXI1413\n- The reason behind each KC (t")[-1].endswith("ends here]")
    assert sl._same_ask("Paired MN vs FF quotes with per-step paint and labor rates, for the 2028 licensed concepts.",
                        "Paired MN vs FF quotes with per-step paint/labor rates for the 2028 licensed concepts")
    assert not sl._same_ask("FF re-quotes for 2028 licensed figures", "FF re-quotes for 2028 non-licensed vehicles")


def test_dispositions_match_web_app():
    # The Ledger's Decision column takes the web app's real calls; "Outside my expertise" (no Ledger tab) is a tester answer only.
    assert set(sl.DISPOSITIONS) == {d["id"] for d in sl.APP.DISPOSITIONS if d.get("ledger_tab")}
    assert "outside" not in sl.DISPOSITIONS and "outside" in sl.VERDICT_LABELS
    assert all(sl._parse_disposition(lbl) == k for k, lbl in sl.DISPOSITIONS.items())


def _sheet_values(path):
    """{id: {key: parsed editable value}} plus {id: {header: read-only value}} across all tabs."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    ed, ro = {}, {}
    for name, cols in sl.TABS.items():
        ws = wb[name]
        hdr = [c.value for c in ws[1]]
        for row in ws.iter_rows(min_row=2, values_only=True):
            rec = dict(zip(hdr, row))
            rid = rec.get(cols[0].header)
            if not rid:
                continue
            parse = sl.ASK_PARSE if cols is sl.ASKS else sl.PARSE
            ed[rid] = {c.key: parse.get(c.key, sl._clean)(rec.get(c.header)) for c in cols if c.editable}
            ro[rid] = {c.header: rec.get(c.header) for c in cols
                       if not c.editable and c.header not in ("Last changed", "Closed on")}
    return ed, ro


def _counts():
    return db.fetch("admin", "SELECT (SELECT COUNT(*) FROM pilot.ledger), (SELECT COUNT(*) FROM pilot.data_asks), "
                             "(SELECT COUNT(*) FROM pilot.ledger_changes)")[1][0]


@pytest.fixture()
def rolled_back():
    try:
        before = _counts()
    except Exception as e:  # no az login / SQL unreachable
        pytest.skip(f"live SQL not available: {e}")
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    db.execute("admin", "BEGIN TRANSACTION")
    try:
        yield before
    finally:
        db.execute("admin", "IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION")
        shutil.rmtree(TEST_DIR, ignore_errors=True)
        assert db.fetch("admin", "SELECT @@TRANCOUNT")[1][0][0] == 0
        assert _counts() == before, "test edits leaked into the real Ledger"


RT = "[roundtrip-test]"
SEED = [  # (insight_id, tag, act_year, impact_usd, verify_check, status): only these rows are edited and asserted on
    ("ins-rt-a", "discovery", 2028, 500000.0, None, "new"),
    ("ins-rt-b", "lead", 2028, 400000.0, None, "new"),
    ("ins-rt-d", "discovery", 2029, 300000.0, None, "new"),
    ("ins-rt-c", "rediscovery", None, None, None, "new"),
    ("ins-rt-e", "lead", 2028, 987000.0, f"{RT} zeta kappa re-quotes for QXZ0001 and QXZ0002 from vendor omega", "new"),
    ("ins-rt-x", "lead", 2028, 876000.0, f"{RT} retired check", "rejected")]
OURS = {s[0] for s in SEED[:4]}


def _seed():
    for iid, tag, year, usd, check, status in SEED:
        db.execute("admin", "INSERT INTO pilot.insights (insight_id, proposal_id, run_id, title, claim, lever, tag, known_id, "
                            "kpi_basis, act_year, impact_usd, verify_check, status) VALUES (?, ?, ?, ?, 'x', "
                            "'vendor_country', ?, ?, 'x', ?, ?, ?, ?)",
                   (iid, "p-" + iid, "r-rt-retired" if status == "rejected" else "r-roundtrip", f"{RT} {iid}", tag,
                    "R9" if tag == "rediscovery" else None, year, usd, check, status))
    return "da-lead-ins-rt-e"


def _row(ws, rid):
    return next(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value == rid)


def _col(ws, header):
    return [c.value for c in ws[1]].index(header) + 1


def _set(ws, rid, header, value):
    cell = ws.cell(_row(ws, rid), _col(ws, header))
    cell.value = value
    return cell


def test_roundtrip(rolled_back):
    from openpyxl import load_workbook
    e_id = _seed()
    f1, f_edit, f2 = TEST_DIR / "export-1.xlsx", TEST_DIR / "edited.xlsx", TEST_DIR / "export-2.xlsx"
    sl.export(f1, keep_history=False)
    ed1, ro1 = _sheet_values(f1)
    assert OURS | {e_id} <= ed1.keys()

    wb = load_workbook(f1)
    act, clo, asks = wb["Active"], wb["Closed & Archive"], wb["Data Asks"]
    for h, v in {"Team decision": "Pursue it", "Owner": "Zoë Brontë-Ng", "Savings booked $/yr": "$120K",
                 "Next step": "Ask FF for re-quotes on 3 SKUs by 12/15\nthen compare line by line", "Learning note": LONG}.items():
        _set(act, "ins-rt-a", h, v)
    for h, v in {"Status": "Closed", "Team decision": "Drop it", "Owner": "Sam", "Savings booked $/yr": 0,
                 "Learning note": "There's a reason we go to Sri Lanka: licensor-approved factories only."}.items():
        _set(act, "ins-rt-b", h, v)
    _set(clo, "ins-rt-c", "Team decision", None)              # clear a default ("Already known") on purpose
    _set(clo, "ins-rt-c", "Owner", "Alex")
    _set(clo, "ins-rt-c", "Savings booked $/yr", 250000)
    _set(clo, "ins-rt-c", "Learning note", "=Already in the 2027 plan (typed as text, not a formula)").data_type = "s"
    _set(asks, e_id, "Status", "In progress")
    _set(asks, e_id, "Owner", "Sourcing: Renée")
    _set(asks, e_id, "Notes", "Asked FF on 12/1; due back 12/10 ✓")
    _set(asks, e_id, "Data ask", asks.cell(_row(asks, e_id), _col(asks, "Data ask")).value + " (2028 concepts only)")
    new_text = f"{RT} Landed freight by port for 2027, air vs ocean — 中文 ✓"
    new_id = "da-h-" + sl._sha(sl._norm(new_text), 10)
    new_row = max(r for r in range(1, asks.max_row + 1) if asks.cell(r, 1).value or asks.cell(r, 2).value) + 1
    asks.cell(new_row, _col(asks, "Data ask"), new_text)
    asks.cell(new_row, _col(asks, "Owner"), "Sam")
    act.cell(1, act.max_column + 1, "Sam's column")
    act.delete_rows(_row(act, "ins-rt-d"))                    # deleted rows must not delete SQL rows
    wb.save(f_edit)
    ed_edit, _ = _sheet_values(f_edit)
    assert "ins-rt-d" not in ed_edit

    plan, n = sl.import_(f_edit, by="roundtrip-test", keep_copy=False)
    changed = {k for kind in ("insights", "asks") for k in plan[kind] if not k.startswith("_")}
    assert changed == {"ins-rt-a", "ins-rt-b", "ins-rt-c", e_id, new_id}, "only the test's own rows may change"
    assert n == 5 + 5 + 4 + 4 + 3
    assert any("Sam's column" in w for w in plan["warnings"])
    assert sl.import_(f_edit, by="roundtrip-test", keep_copy=False)[1] == 0, "re-import must be a no-op"

    raw = {r[0]: r for r in db.fetch("admin", "SELECT insight_id, disposition, status, updated_by, closed_at "
                                              "FROM pilot.ledger WHERE insight_id LIKE 'ins-rt-%'")[1]}
    assert raw["ins-rt-c"][1] == "" and raw["ins-rt-b"][2] == "closed" and raw["ins-rt-b"][4] is not None
    assert raw["ins-rt-a"][3] == "roundtrip-test" and "ins-rt-d" not in raw
    n_hist = db.fetch("admin", "SELECT COUNT(*) FROM pilot.ledger_changes WHERE changed_by = 'roundtrip-test'")[1][0][0]
    assert n_hist == n

    sl.export(f2, keep_history=False)
    ed2, ro2 = _sheet_values(f2)
    for rid in OURS - {"ins-rt-d"} | {e_id}:  # rows that moved tab are compared on the columns both tabs share
        vals, got = ed_edit[rid], ed2[rid]
        assert {k: v for k, v in vals.items() if k in got} == {k: got[k] for k in vals if k in got}, f"{rid} changed"
        same = ro1[rid].keys() & ro2[rid].keys()
        assert {k: ro1[rid][k] for k in same} == {k: ro2[rid][k] for k in same}, f"read-only columns changed for {rid}"
    assert ed2["ins-rt-a"]["learning_note"] == LONG and ed2["ins-rt-a"]["savings_usd"] == 120000
    assert ed2["ins-rt-a"]["owner"] == "Zoë Brontë-Ng" and ed2["ins-rt-c"]["disposition"] is None
    assert ed2["ins-rt-c"]["learning_note"].startswith("=Already")
    assert ed2["ins-rt-d"] == ed1["ins-rt-d"], "the deleted row came back unchanged"
    assert "ins-rt-b" in [r[0].value for r in load_workbook(f2)["Closed & Archive"]]
    assert ed2[new_id] == {"ask_text": new_text, "status": "open", "owner": "Sam", "note": None}
    assert ed2[e_id]["ask_text"].endswith("(2028 concepts only)") and ed2[e_id]["status"] == "in_progress"

    before = _counts()
    # unknown ID: rejected with a clear message, nothing written
    wb = load_workbook(f2)
    r = _row(wb["Active"], "ins-rt-a")
    wb["Active"].cell(r, 1, "ins-doesnotexist")
    wb["Active"].cell(r, _col(wb["Active"], "Owner"), "Someone")
    bad = TEST_DIR / "bad-id.xlsx"
    wb.save(bad)
    with pytest.raises(sl.LedgerError, match="ins-doesnotexist' isn't in the Ledger database"):
        sl.import_(bad, by="roundtrip-test", keep_copy=False, quiet=True)
    # a stale copy (exported before the import above) can't overwrite newer SQL edits
    wb = load_workbook(f1)
    _set(wb["Active"], "ins-rt-a", "Owner", "Stale editor")
    stale = TEST_DIR / "stale.xlsx"
    wb.save(stale)
    with pytest.raises(sl.LedgerError, match="after this file was exported"):
        sl.import_(stale, by="roundtrip-test", keep_copy=False, quiet=True)
    # dry run lists the change and writes nothing
    wb = load_workbook(f2)
    _set(wb["Active"], "ins-rt-a", "Owner", "Dry run")
    dry = TEST_DIR / "dry.xlsx"
    wb.save(dry)
    plan, n = sl.import_(dry, by="roundtrip-test", dry_run=True, keep_copy=False, quiet=True)
    assert n == 0 and set(plan["insights"]) == {"ins-rt-a"} and _counts() == before
    # import -> immediate export -> edit -> import: no false "changed after export" (both stamps are SQL's clock)
    wb = load_workbook(f2)
    _set(wb["Active"], "ins-rt-a", "Owner", "Right after export")
    quick = TEST_DIR / "quick.xlsx"
    wb.save(quick)
    assert sl.import_(quick, by="roundtrip-test", keep_copy=False, quiet=True)[1] == 1

def _summary_cells(path):
    from openpyxl import load_workbook
    ws = load_workbook(path)["Summary"]
    rows = {}
    for row in ws.iter_rows():
        if row[0].value is not None:
            rows.setdefault(str(row[0].value), [c.coordinate for c in row])
    return ws, rows


def test_summary_formulas_are_live(rolled_back):
    from openpyxl import load_workbook
    from pycel import ExcelCompiler
    f1, f_edit = TEST_DIR / "summary-1.xlsx", TEST_DIR / "summary-edit.xlsx"
    sl.export(f1, keep_history=False)
    ws, rows = _summary_cells(f1)
    formulas = [c for r in ws.iter_rows(min_row=11) for c in r[1:]
                if c.value is not None and r[0].value not in ("Type", "Act in", "Decision", "Status")]
    assert formulas and all(c.data_type == "f" and str(c.value).startswith("=") for c in formulas)
    ed, _ = _sheet_values(f1)
    xl = ExcelCompiler(filename=str(f1))
    val = lambda xl, label, k: xl.evaluate(f"Summary!{rows[label][k]}")  # noqa: E731
    n_act = sum(1 for v in ed.values() if v.get("status") == "active" and "learning_note" in v)
    n_clo = sum(1 for v in ed.values() if v.get("status") == "closed")
    n_open = sum(1 for v in ed.values() if v.get("status") == "open")
    assert (val(xl, "All", 1), val(xl, "All", 2), val(xl, "Open", 1)) == (n_act, n_clo, n_open)

    wb = load_workbook(f1)  # in-meeting edits, before any sync
    act, asks = wb["Active"], wb["Data Asks"]
    hdr = [c.value for c in act[1]]
    est = act.cell(2, hdr.index("Estimated $/yr") + 1).value or 0
    act.cell(2, hdr.index("Status") + 1, "Closed")
    asks.cell(asks.max_row + 1, 2, "Sam's own ask, typed in the meeting")
    wb.save(f_edit)
    xl2 = ExcelCompiler(filename=str(f_edit))
    assert (val(xl2, "All", 1), val(xl2, "All", 2), val(xl2, "Open", 1)) == (n_act - 1, n_clo + 1, n_open + 1)
    assert abs(val(xl, "All", 3) - val(xl2, "All", 3) - est) < 0.01


def test_need_more_data_chips_without_comment(rolled_back):
    _seed()
    iid, title = "ins-rt-b", f"{RT} ins-rt-b"
    db.execute("admin", "INSERT INTO pilot.feedback (feedback_id, kind, user_upn, user_name, user_role, insight_id, "
                        "disposition, reasons, comment) VALUES ('fb-ledger-test', 'verdict', 'ledger-test@hallmark.test', "
                        "'Ledger Test', 'sourcing', ?, 'need_data', '[\"vendor_quotes\", \"current_volumes\"]', NULL)", (iid,))
    asks = [a for a in sl.load_state()["asks"].values() if a["source_kind"] == "verdict" and a["insight_id"] == iid]
    assert len(asks) == 1 and asks[0]["asked_by"] == "SME: Ledger Test (Sourcing)"
    assert asks[0]["source_text"] == f'More data for "{title}": Vendor quotes, Current-year volumes'


def test_explorer_reads_closed_items():
    try:
        cols, _ = db.fetch("explorer", "SELECT title, lever, tag, disposition, learning_note FROM pilot.v_ledger_closed")
    except Exception as e:
        if "permission" in str(e).lower():
            raise
        pytest.skip(f"live SQL not available: {e}")
    assert cols == ["title", "lever", "tag", "disposition", "learning_note"]


def test_refuses_to_write_inside_agents():
    with pytest.raises(sl.LedgerError, match="not inside agents"):
        sl._safe_path(AGENTS / "Keepsakes-Insight-Ledger.xlsx")


def test_qa_retired_insights_stay_out(rolled_back):
    from openpyxl import load_workbook
    db.execute("admin", "INSERT INTO pilot.insights (insight_id, proposal_id, run_id, title, claim, lever, tag, kpi_basis, "
                        "status, flags) VALUES ('ins-ledger-qa', 'p-ledger-qa', 'r-ledger-qa', 'QA-retired test lead', 'x', "
                        "'vendor_country', 'lead', 'x', 'rejected', 'QA 11/30 retired')")
    f1, bad = TEST_DIR / "qa-1.xlsx", TEST_DIR / "qa-row.xlsx"
    sl.export(f1, keep_history=False)
    ed, _ = _sheet_values(f1)
    assert "ins-ledger-qa" not in ed
    assert "ins-ledger-qa" in sl.load_state()["hidden"]
    wb = load_workbook(f1)  # an old copy that still lists it: skipped with a warning, not an error
    wb["Active"].cell(2, 1, "ins-ledger-qa")
    wb.save(bad)
    plan, _ = sl.import_(bad, by="roundtrip-test", dry_run=True, keep_copy=False, quiet=True)
    assert any("retired in QA" in w for w in plan["warnings"]) and not plan["errors"]
    # once an SME has a verdict on it, it shows (closed) with no decision filled in for Hallmark
    db.execute("admin", "INSERT INTO pilot.feedback (feedback_id, kind, user_upn, insight_id, disposition) "
                        "VALUES ('fb-ledger-qa', 'verdict', 'ledger-test@hallmark.test', 'ins-ledger-qa', 'pursue')")
    row = sl.load_state()["insights"]["ins-ledger-qa"]
    assert row["ledger_status"] == "closed" and row["disposition"] is None

def test_data_asks_are_grouped(rolled_back):
    """Hunt asks fold into one row per topic, asks citing a lead's $ fold into the lead's row, asks from a hunt that
    only produced retired findings are skipped, and every individual ask is kept in pilot.data_asks_raw."""
    _seed()
    hunt = ("FINAL SUMMARY\n...\nDATA ASKS\n- [rt] Landed freight by origin for the zeta omega lines.\n"
            "- [rt] Supplier codes for zeta omega vendors.\n- [rt] Approved factory list behind the $987K lead.\n")
    retired = "FINAL SUMMARY\nDATA ASKS\n- [rt] Supplier codes for the retired zeta lead.\n"
    for run_id, summary in (("r-rt-hunt", hunt), ("r-rt-retired", retired)):
        db.execute("admin", "INSERT INTO pilot.runs (run_id, kind, status, ended_at, summary) "
                            "VALUES (?, 'hunt', 'completed', SYSUTCDATETIME(), ?)", (run_id, summary))
    st = sl.load_state()
    asks, raw = st["asks"], {r["raw_text"]: r for r in st["raw_asks"]}
    assert raw["[rt] Landed freight by origin for the zeta omega lines."]["ask_id"] == "da-t-supply"
    assert raw["[rt] Supplier codes for zeta omega vendors."]["ask_id"] == "da-t-supply"
    assert "r-rt-hunt" in asks["da-t-supply"]["hunts"]
    assert raw["[rt] Approved factory list behind the $987K lead."]["ask_id"] == "da-lead-ins-rt-e"
    assert asks["da-lead-ins-rt-e"]["asked_by"].startswith("Verifies a lead; raised by")
    skipped = raw["[rt] Supplier codes for the retired zeta lead."]
    assert skipped["ask_id"] is None and skipped["skipped_reason"]
    assert not any(a["insight_id"] == "ins-rt-x" for a in asks.values()), "a retired lead's check must not show"
    assert sl.save_raw(st["raw_asks"]) >= 4
    assert sl.save_raw(sl.load_state()["raw_asks"]) == 0, "saving the raw list again is a no-op"
    got = {r[0]: r[1] for r in db.fetch("admin", "SELECT raw_text, ask_id FROM pilot.data_asks_raw "
                                                 "WHERE raw_text LIKE '[[]rt]%'")[1]}
    assert len(got) == 4 and got["[rt] Supplier codes for the retired zeta lead."] is None
