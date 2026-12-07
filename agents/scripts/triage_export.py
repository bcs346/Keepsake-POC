"""Triage export: tester verdicts, Ask answers and app feedback in one review workbook; agreed cases become eval drafts.

  python scripts/triage_export.py export [--since YYYY-MM-DD] [--out PATH] [--include-test]
  python scripts/triage_export.py append WORKBOOK [--golden-out PATH] [--trap-out PATH]

export reads SQL only (as the SQL Entra admin) and writes data/triage/triage-<date>.xlsx (local, gitignored; never under agents/). An
existing file is never overwritten: a second export the same day gets a time suffix. Contract-test rows
(*@keepsakes.invalid) are left out unless --include-test. --since is a Central-time date.

The pilot leads fill the purple columns on Verdicts and Ask answers: "Agree?" (yes / no) and "Action"
(golden | trap | skill-note | known.json | none). append turns rows marked Agree = yes with Action golden or trap into
drafts for human review:
  agents/tests/triage_golden_candidates.jsonl  same shape as keepsakes/data/golden_v1.jsonl, plus a "draft" block
  agents/tests/triage_trap_candidates.jsonl    same shape as traps.py items: {id, category, expected, proposal}
golden_v1.jsonl and traps.py are never touched; merge drafts by hand after review. Re-running append is safe: rows already
appended (same feedback_id; Ask rows also by turn_id) are skipped. Drafts carry ids, roles, reason chips and the
triage note, not tester names or free-text comments (those stay in the workbook under data/). A workbook exported with
--include-test must name its own --golden-out and --trap-out, so contract-test rows never reach agents/tests.
"""
import argparse, datetime as dt, importlib.util, json, os, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

AGENTS = Path(__file__).resolve().parents[1]
ROOT = AGENTS.parent
sys.path.insert(0, str(AGENTS))
from keepsakes import db  # noqa: E402

OUT_DIR = ROOT / "data" / "triage"
GOLDEN_OUT = AGENTS / "tests" / "triage_golden_candidates.jsonl"
TRAP_OUT = AGENTS / "tests" / "triage_trap_candidates.jsonl"
FORMAT = "triage-v1"
TZ = ZoneInfo("America/Chicago")
XL_MAX = 32767
EXCERPT = 600
PURPLE, LILAC, RULE, INK = "604099", "F0E9F5", "D9D9D9", "293035"

ACTIONS = ("golden", "trap", "skill-note", "known.json", "none")
AGREE = ("yes", "no")
EXPECT_CHOICES = {"accept": ["accept"], "revise or reject": ["reject", "revise"], "reject": ["reject"],
                  "revise": ["revise"]}
NOT_ACCEPT = ["reject", "revise"]
DISCOVER_GRADING = "must size it in $ and pts, state confidence and confounders, pass all hard rules"


def _app_config():
    """Roles, dispositions, reason chips and the test-user suffix come from the web app, so labels match what testers saw."""
    spec = importlib.util.spec_from_file_location("ks_app_config", AGENTS / "web" / "api" / "config.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


APP = _app_config()
DISP = {d["id"]: d["label"] for d in APP.DISPOSITIONS}
DISP_ALIASES = {"needs_check": "need_data", "not_useful": "drop"}  # Ledger ids -> app ids
ROLES = getattr(APP, "ROLE_LABELS", None) or {r["id"]: r["label"] for r in APP.ROLES}  # includes pre-12/2 role ids
REASONS = {r["id"]: r["label"] for r in APP.REASONS}
ISSUES = getattr(APP, "ISSUE_LABELS", None) or {x["id"]: x["label"] for x in getattr(APP, "ISSUES", [])}  # tags, incl. 12/2 ids
ABSTAIN = {d["id"] for d in APP.DISPOSITIONS if d.get("abstain")}  # "Outside my expertise": never an eval case
CONFIDENCE = {x["id"]: x["label"] for x in getattr(APP, "CONFIDENCE", [])}
TYPES = {"discovery": "Discovery", "lead": "Lead, not verified", "rediscovery": "Already known"}
VERDICTS = {"accept": "Accept", "revise": "Revise", "reject": "Reject"}
DISAGREE = {"dropped": "Verifier accepted it, tester dropped it",
            "lead_pursued": "Verifier called it a lead, tester wants to pursue it",
            "known": "Verifier called it new, tester says it's already known",
            "number_off": "Already known, and the tester says the tool's number is off"}


class TriageError(Exception):
    pass


class Col:
    def __init__(self, header, key, editable=False, width=14, kind="text"):
        self.header, self.key, self.editable, self.width, self.kind = header, key, editable, width, kind


VERDICT_COLS = [
    Col("Feedback ID", "feedback_id", width=22), Col("Finding", "title", width=44), Col("Type", "type", width=15),
    Col("Act in", "act_year", width=8, kind="int"), Col("Estimated $/yr", "impact_usd", width=13, kind="usd"),
    Col("Tester's call", "disposition", width=15), Col("Tags", "issues", width=24),
    Col("Reasons picked", "reasons", width=26), Col("Why (tester's words)", "comment", width=44),
    Col("Who should look (outside my expertise)", "route_to", width=16),
    Col("Proposed feasibility they saw", "feasibility_shown", width=10, kind="int"),
    Col("Their view of feasibility", "feasibility_view", width=12), Col("Why they disagree", "feasibility_note", width=30),
    Col("Would change their mind", "change_mind", width=32), Col("Tester sure?", "confidence", width=10),
    Col("Role", "role", width=15), Col("Who", "who", width=18),
    Col("When", "when", width=17, kind="datetime"), Col("Latest from this person?", "latest", width=12),
    Col("Verifier said", "verifier", width=16), Col("Verifier reason codes", "reason_codes", width=18),
    Col("Reviewer score (1-5)", "rubric_mean", width=10, kind="num"),
    Col("Evidence score (1-5)", "evidence", width=10, kind="num"), Col("Reviewer novelty", "novelty", width=12),
    Col("Reviewer concerns", "concerns", width=44), Col("Tester vs Verifier", "disagree", width=24),
    Col("Agree?", "agree", True, 9), Col("Action", "action", True, 12),
    Col("Expected Verifier verdict (traps)", "expect", True, 16), Col("Triage note", "note", True, 36),
    Col("Insight ID", "insight_id", width=16), Col("Proposal ID", "proposal_id", width=22),
    Col("Run ID", "run_id", width=26), Col("Trace ID", "trace_id", width=34)]
ASK_COLS = [
    Col("Turn ID", "turn_id", width=24), Col("Asked", "when", width=17, kind="datetime"), Col("Who", "who", width=18),
    Col("Role", "role", width=15), Col("Question", "question", width=44), Col("Answer (first 600 characters)", "answer", width=60),
    Col("Status", "status", width=9), Col("Seconds", "seconds", width=9, kind="num"), Col("Rating", "rating", width=12),
    Col("Tester comment", "comment", width=36), Col("Times rated", "n_ratings", width=8, kind="int"),
    Col("Asked from finding", "finding", width=36), Col("Agree?", "agree", True, 9), Col("Action", "action", True, 12),
    Col("Triage note", "note", True, 36), Col("Rating feedback ID", "feedback_id", width=22),
    Col("Insight ID", "insight_id", width=16), Col("Run ID", "run_id", width=26), Col("Trace ID", "trace_id", width=34),
    Col("Model", "model", width=14)]
APP_COLS = [
    Col("Feedback ID", "feedback_id", width=22), Col("When", "when", width=17, kind="datetime"), Col("Type", "type", width=16),
    Col("Who", "who", width=18), Col("Role", "role", width=15), Col("Page", "page", width=18), Col("Comment", "comment", width=70),
    Col("App version", "app_version", width=14), Col("Follow-up", "note", True, 40)]
TABS = {"Verdicts": VERDICT_COLS, "Ask answers": ASK_COLS, "App feedback": APP_COLS}
# Workbooks exported before 12/2 (issues, change_mind, confidence) or 12/3 (route_to, the "Tags" header) lack these; append still reads them.
ADDED_12_2 = {"issues", "change_mind", "confidence", "route_to", "type", "feasibility_shown", "feasibility_view", "feasibility_note"}

HOW_TO = [
    "1. Go down the Verdicts tab. In Agree?, put yes if you agree with the tester's call and no if you don't.",
    "2. Then pick an Action. golden: the agents should get this right every time, so it becomes a test question. "
    "trap: the Verifier got it wrong (or got it right and we want to keep it that way), so it becomes a Verifier test case. "
    "skill-note: change how the Analyst works. known.json: Hallmark already knows this, so treat it as a rediscovery. "
    "none: nothing to change.",
    "3. Do the same on Ask answers where it helps. An Ask answer can only become golden.",
    "4. The pilot admin runs the append step on this file. It writes draft test cases for us to read; nothing goes into the release "
    "tests until we have.",
]


# ---------------------------------------------------------------- reading SQL

def _rows(sql, params=()):
    cols, rows = db.fetch("admin", sql, params)
    return [dict(zip(cols, r)) for r in rows]


def _since_utc(since):
    """'YYYY-MM-DD' (Central) -> naive UTC datetime, the way SQL stores created_at."""
    if not since:
        return None
    try:
        d = dt.datetime.strptime(since, "%Y-%m-%d")
    except ValueError:
        raise TriageError(f"--since must be YYYY-MM-DD, got {since!r}")
    return d.replace(tzinfo=TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)


def _filters(alias, since, include_test, col="created_at"):
    where, params = [], []
    if not include_test:
        where.append(f"{alias}.user_upn NOT LIKE ?")
        params.append("%" + APP.TEST_UPN_SUFFIX)
    if since:
        where.append(f"{alias}.{col} >= ?")
        params.append(since)
    return where, params


def verdict_rows(since=None, include_test=False):
    where, params = _filters("f", since, include_test)
    sql = f"""SELECT f.feedback_id, f.created_at, f.user_upn, f.user_name, f.user_role, f.role_other, f.insight_id, f.disposition,
                     f.reasons, f.comment, f.issues, f.confidence, f.change_mind, f.route_to,
                     f.feasibility_view, f.feasibility_note, f.feasibility_shown, COALESCE(f.proposal_id, i.proposal_id) AS proposal_id,
                     COALESCE(f.run_id, i.run_id) AS run_id, COALESCE(f.trace_id, i.trace_id) AS trace_id,
                     i.title, i.tag, i.act_year, i.impact_usd, i.impact_pts, i.claim, i.known_id,
                     p.verdict AS p_verdict, p.tag AS p_tag, p.reason_codes, p.reviewer_json
              FROM pilot.feedback f
              LEFT JOIN pilot.insights i ON i.insight_id = f.insight_id
              LEFT JOIN pilot.proposals p ON p.proposal_id = COALESCE(f.proposal_id, i.proposal_id)
              WHERE {' AND '.join(["f.kind = 'verdict'"] + where)}
              ORDER BY f.created_at"""
    rows = _rows(sql, tuple(params))
    newest = {}
    for r in rows:  # rows are insert-only; a tester's newest verdict on a finding is the one that counts
        newest[(r["insight_id"], r["user_upn"])] = r["feedback_id"]
    for r in rows:
        r["is_latest"] = newest[(r["insight_id"], r["user_upn"])] == r["feedback_id"]
    return rows


def ask_rows(since=None, include_test=False):
    where, params = [], []
    if not include_test:
        where.append("t.user_upn NOT LIKE ?")
        params.append("%" + APP.TEST_UPN_SUFFIX)
    if since:  # the turn, or a rating on it, is new
        where.append("(t.created_at >= ? OR EXISTS (SELECT 1 FROM pilot.feedback f2 WHERE f2.kind = 'answer' "
                     "AND f2.turn_id = t.turn_id AND f2.created_at >= ?))")
        params += [since, since]
    turns = _rows(f"""SELECT t.*, i.title AS finding FROM pilot.ask_turns t
                      LEFT JOIN pilot.insights i ON i.insight_id = t.insight_id
                      {('WHERE ' + ' AND '.join(where)) if where else ''} ORDER BY t.created_at""", tuple(params))
    ratings = defaultdict(list)
    if turns:
        for f in _rows("SELECT feedback_id, turn_id, created_at, rating, comment FROM pilot.feedback "
                       "WHERE kind = 'answer' AND turn_id IS NOT NULL ORDER BY created_at"):
            ratings[f["turn_id"]].append(f)
    for t in turns:
        t["ratings"] = ratings.get(t["turn_id"], [])
    return turns


def app_rows(since=None, include_test=False):
    where, params = _filters("f", since, include_test)
    return _rows(f"""SELECT f.feedback_id, f.created_at, f.kind, f.user_upn, f.user_name, f.user_role, f.role_other, f.page, f.comment,
                            f.app_version
                     FROM pilot.feedback f WHERE {' AND '.join(["f.kind IN ('app', 'missed')"] + where)} ORDER BY f.created_at""",
                 tuple(params))


# ---------------------------------------------------------------- shaping rows

def _when(t):
    return t.replace(tzinfo=dt.timezone.utc).astimezone(TZ).replace(tzinfo=None) if t else None


def _disp(d):
    return DISP_ALIASES.get(d, d)


def _chips(raw):
    try:
        ids = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [x for x in ids if isinstance(x, str)] if isinstance(ids, list) else []


def _who(r):
    return r.get("user_name") or r.get("user_upn")


def _role(r):
    """Role label; "Other" shows the tester's own words when they gave them."""
    role = r.get("user_role")
    if role == "other" and (r.get("role_other") or "").strip():
        return f"Other: {r['role_other'].strip()}"
    return ROLES.get(role, role)


def review_summary(reviewer_json):
    """Rubric mean the same way reviewer.passes computes it (numeric dimensions only), plus evidence and novelty."""
    try:
        rv = json.loads(reviewer_json) if reviewer_json else None
    except (TypeError, ValueError):
        rv = None
    if not isinstance(rv, dict):
        return {"rubric_mean": None, "evidence": None, "novelty": None, "concerns": None}
    dims = rv.get("dimensions") or {}
    vals = [float(v) for v in dims.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    issues = [str(x) for x in (rv.get("issues") or [])][:3]
    return {"rubric_mean": round(sum(vals) / len(vals), 2) if vals else None,
            "evidence": dims.get("evidence_grounding"), "novelty": rv.get("novelty"),
            "concerns": " | ".join(issues) or None}


def disagreement(r):
    d, tag = _disp(r["disposition"]), r.get("tag") or r.get("p_tag")
    accepted = r.get("p_verdict") == "accept"
    if accepted and tag in ("discovery", "rediscovery") and d == "drop":
        return "dropped"
    if tag == "lead" and d == "pursue":
        return "lead_pursued"
    if tag in ("discovery", "lead") and d == "already_known":
        return "known"
    if d == "known_no":  # "Does the tool get this number right?" No: a Sizer check to look at
        return "number_off"
    return None


def verdict_record(r):
    codes = _chips(r.get("reason_codes")) or ([r["reason_codes"]] if r.get("reason_codes") else [])
    tag = r.get("tag") or r.get("p_tag")
    verifier = None
    if r.get("p_verdict"):
        verifier = VERDICTS.get(r["p_verdict"], r["p_verdict"]) + (f": {TYPES.get(tag, tag).lower()}" if tag else "")
    dis = disagreement(r)
    return {"feedback_id": r["feedback_id"], "title": r.get("title"), "type": TYPES.get(tag, tag), "act_year": r.get("act_year"),
            "impact_usd": r.get("impact_usd"), "disposition": DISP.get(_disp(r["disposition"]), r["disposition"]),
            "issues": ", ".join(ISSUES.get(c, c) for c in _chips(r.get("issues"))) or None,
            "reasons": ", ".join(REASONS.get(c, c) for c in _chips(r.get("reasons"))) or None,
            "comment": r.get("comment"), "change_mind": r.get("change_mind"),
            "route_to": ", ".join(ROLES.get(x.strip(), x.strip()) for x in str(r.get("route_to") or "").split(",") if x.strip()) or None,
            "feasibility_shown": r.get("feasibility_shown"),
            "feasibility_view": {"agree": "Agree", "disagree": "Disagree", "unsure": "Unsure", "harder": "Harder than this",
                                 "right": "About right", "easier": "Easier than this"}.get(r.get("feasibility_view"), r.get("feasibility_view")),
            "feasibility_note": r.get("feasibility_note"),
            "confidence": CONFIDENCE.get(r.get("confidence"), r.get("confidence")), "role": _role(r), "who": _who(r),
            "when": _when(r["created_at"]), "latest": "Yes" if r["is_latest"] else "No, changed later",
            "verifier": verifier, "reason_codes": ", ".join(codes) or None, **review_summary(r.get("reviewer_json")),
            "disagree": DISAGREE[dis] if dis else None, "insight_id": r.get("insight_id"),
            "proposal_id": r.get("proposal_id"), "run_id": r.get("run_id"), "trace_id": r.get("trace_id")}


def ask_record(t):
    last = t["ratings"][-1] if t["ratings"] else None
    comments = [f["comment"].strip() for f in t["ratings"] if (f.get("comment") or "").strip()]
    ans = t.get("answer") or ""
    return {"turn_id": t["turn_id"], "when": _when(t["created_at"]), "who": t["user_upn"],
            "role": ROLES.get(t.get("user_role"), t.get("user_role")), "question": t["question"],
            "answer": (ans[:EXCERPT] + "\u2026") if len(ans) > EXCERPT else (ans or None), "status": t["status"],
            "seconds": round(t["latency_ms"] / 1000, 1) if t.get("latency_ms") is not None else None,
            "rating": {1: "Helpful", -1: "Not helpful"}.get(last["rating"]) if last else None,
            "comment": " | ".join(comments) or None, "n_ratings": len(t["ratings"]), "finding": t.get("finding"),
            "feedback_id": last["feedback_id"] if last else None, "insight_id": t.get("insight_id"),
            "run_id": t.get("run_id"), "trace_id": t.get("trace_id"), "model": t.get("model")}


def app_record(f):
    return {"feedback_id": f["feedback_id"], "when": _when(f["created_at"]), "who": _who(f),
            "type": "What did we miss?" if f.get("kind") == "missed" else "App feedback",
            "role": _role(f), "page": f.get("page"), "comment": f.get("comment"),
            "app_version": f.get("app_version")}


# ---------------------------------------------------------------- workbook

class Formula(str):
    """A formula this script generates (Summary counts). _put writes it as a live formula; any other '=' text stays text."""


def _put(ws, r, j, v):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    if isinstance(v, Formula):
        return ws.cell(row=r, column=j, value=str(v))
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
        if len(v) > XL_MAX:
            v = v[:XL_MAX - 1] + "\u2026"
    cell = ws.cell(row=r, column=j, value=v)
    if isinstance(v, str) and v.startswith("="):
        cell.data_type = "s"  # text, never a formula
    return cell


def _style_sheet(ws, cols, n_rows):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    thin = Side(style="thin", color=RULE)
    for j, c in enumerate(cols, 1):
        h = ws.cell(row=1, column=j)
        h.font = Font(bold=True, color="FFFFFF" if c.editable else INK)
        h.fill = PatternFill("solid", fgColor=PURPLE if c.editable else RULE)
        h.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(j)].width = c.width
        for r in range(2, n_rows + 2):
            cell = ws.cell(row=r, column=j)
            cell.alignment = Alignment(wrap_text=c.width >= 24, vertical="top")
            cell.border = Border(bottom=thin)
            if c.editable:
                cell.fill = PatternFill("solid", fgColor=LILAC)
                cell.number_format = "@"
            elif c.kind == "usd":
                cell.number_format = '"$"#,##0'
            elif c.kind == "datetime":
                cell.number_format = "mmm d, h:mm AM/PM"
            elif c.kind == "num":
                cell.number_format = "0.0#"
    ws.freeze_panes = "C2"
    ws.row_dimensions[1].height = 45
    if n_rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{n_rows + 1}"
    actions = ACTIONS if cols is VERDICT_COLS else ("golden", "skill-note", "known.json", "none")
    lists = {"agree": AGREE, "action": actions, "expect": tuple(EXPECT_CHOICES)}
    for j, c in enumerate(cols, 1):
        if c.key in lists and cols is not APP_COLS:
            dv = DataValidation(type="list", formula1='"' + ",".join(lists[c.key]) + '"', allow_blank=True,
                                showErrorMessage=False)
            ws.add_data_validation(dv)
            dv.add(f"{get_column_letter(j)}2:{get_column_letter(j)}{max(n_rows + 1, 2)}")


def _col_letter(cols, key):
    from openpyxl.utils import get_column_letter
    return get_column_letter(next(j for j, c in enumerate(cols, 1) if c.key == key))


def _summary(ws, verdicts, asks, apps, since, include_test, now):
    from openpyxl.styles import Alignment, Font, PatternFill
    bold, head = Font(bold=True), PatternFill("solid", fgColor=RULE)
    ws.column_dimensions["A"].width = 46
    for col in "BCDEFGH":
        ws.column_dimensions[col].width = 15
    ws["A1"] = "Tester feedback for triage"
    ws["A1"].font = Font(bold=True, size=16, color=PURPLE)
    scope = f"everything since {since:%a %b %d, %Y}" if since else "all feedback so far"
    ws["A2"] = (f"Pulled from the Keepsake IQ database on {_when(now):%a %b %d, %Y, %I:%M %p} Central. Covers {scope}. "
                + ("Contract-test rows are included." if include_test else "Contract-test rows are left out."))
    ws["A4"] = "How to use it"
    ws["A4"].font = bold
    for k, line in enumerate(HOW_TO, 5):
        ws.cell(row=k, column=1, value=line)
    ws.cell(row=5 + len(HOW_TO), column=1, value="Purple headers are yours to fill in. Grey headers come from the database.").font = \
        Font(italic=True, color="535353")
    r = 7 + len(HOW_TO)

    def title(text, note=None):
        nonlocal r
        ws.cell(row=r, column=1, value=text).font = Font(bold=True, size=12, color=PURPLE)
        r += 1
        if note:
            ws.cell(row=r, column=1, value=note).font = Font(italic=True, color="535353")
            r += 1

    def table(header, rows):
        nonlocal r
        for j, h in enumerate(header, 1):
            c = ws.cell(row=r, column=j, value=h)
            c.font, c.fill = bold, head
            c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
        for row in rows:
            for j, v in enumerate(row, 1):
                _put(ws, r, j, v).alignment = Alignment(wrap_text=j == 1 or isinstance(v, str), vertical="top")
            r += 1
        r += 1

    latest = [v for v in verdicts if v["is_latest"]]
    rated = [a["ratings"][-1]["rating"] for a in asks if a["ratings"]]
    title("At a glance")
    table(["", "Count"], [
        ["Tester verdicts (every row, including changed minds)", len(verdicts)],
        ["Latest verdict per person per finding", len(latest)],
        ["Findings with at least one verdict", len({v["insight_id"] for v in verdicts})],
        ["Testers who gave a verdict", len({v["user_upn"] for v in verdicts})],
        ["Ask questions", len(asks)],
        ["Ask answers rated helpful", sum(1 for x in rated if x == 1)],
        ["Ask answers rated not helpful", sum(1 for x in rated if x == -1)],
        ["Ask questions that timed out or failed", sum(1 for a in asks if a["status"] in ("timeout", "error"))],
        ["Ask questions the tester cancelled", sum(1 for a in asks if a["status"] == "cancelled")],
        ["Latest calls that were Outside my expertise", sum(1 for v in latest if v["disposition"] in ABSTAIN)],
        ["App feedback notes", sum(1 for f in apps if f.get("kind") != "missed")],
        ["What did we miss? notes", sum(1 for f in apps if f.get("kind") == "missed")]])

    title("Verdicts by call and role", "The latest call from each person on each finding. If someone changed their mind, "
          "only the newest counts here. The Verdicts tab keeps every row.")
    roles = [k for k in ROLES if any(v["user_role"] == k for v in latest)]
    roles += sorted({v["user_role"] or "" for v in latest} - set(roles))
    grid = Counter((_disp(v["disposition"]), v["user_role"] or "") for v in latest)
    disps = list(DISP) + sorted({_disp(v["disposition"]) for v in latest} - set(DISP))
    table(["Call"] + [ROLES.get(x, x or "No role") for x in roles] + ["Total"],
          [[DISP.get(d, d)] + [grid[(d, x)] for x in roles] + [sum(grid[(d, x)] for x in roles)] for d in disps]
          + [["Total"] + [sum(grid[(d, x)] for d in disps) for x in roles] + [len(latest)]])

    title("Where testers and the Verifier disagree", "Latest calls only. These are the first rows to talk through on 12/9.")
    for key, label in DISAGREE.items():
        rows = [v for v in latest if disagreement(v) == key]
        ws.cell(row=r, column=1, value=f"{label}: {len(rows)}").font = bold
        r += 1
        if rows:
            table(["Finding", "Who", "Role", "Tags", "Reasons picked", "Why"],
                  [[v["title"], _who(v), _role(v), ", ".join(ISSUES.get(c, c) for c in _chips(v.get("issues"))) or None,
                    ", ".join(REASONS.get(c, c) for c in _chips(v["reasons"])) or None, v["comment"]] for v in rows])
        else:
            ws.cell(row=r, column=1, value="None so far.").font = Font(italic=True, color="535353")
            r += 2

    title("Triage progress", "These counts update as you fill in the Verdicts and Ask answers tabs.")
    vn, an = len(verdicts) + 1, len(asks) + 1
    va, vx = _col_letter(VERDICT_COLS, "agree"), _col_letter(VERDICT_COLS, "action")
    aa, ax = _col_letter(ASK_COLS, "agree"), _col_letter(ASK_COLS, "action")
    F = Formula
    rows = [["Rows marked Agree? = yes", F(f"=COUNTIF(Verdicts!{va}2:{va}{max(vn, 2)},\"yes\")"),
             F(f"=COUNTIF('Ask answers'!{aa}2:{aa}{max(an, 2)},\"yes\")")],
            ["Rows not looked at yet", F(f"=COUNTBLANK(Verdicts!{va}2:{va}{max(vn, 2)})") if len(verdicts) else 0,
             F(f"=COUNTBLANK('Ask answers'!{aa}2:{aa}{max(an, 2)})") if len(asks) else 0]]
    for act in ACTIONS:
        rows.append([f"Action = {act}", F(f"=COUNTIF(Verdicts!{vx}2:{vx}{max(vn, 2)},\"{act}\")"),
                     F(f"=COUNTIF('Ask answers'!{ax}2:{ax}{max(an, 2)},\"{act}\")")])
    table(["", "Verdicts", "Ask answers"], rows)


def build_workbook(verdicts, asks, apps, since=None, include_test=False, now=None):
    from openpyxl import Workbook
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    for name, cols, recs in (("Verdicts", VERDICT_COLS, [verdict_record(v) for v in verdicts]),
                             ("Ask answers", ASK_COLS, [ask_record(a) for a in asks]),
                             ("App feedback", APP_COLS, [app_record(f) for f in apps])):
        sh = wb.create_sheet(name)
        for j, c in enumerate(cols, 1):
            sh.cell(row=1, column=j, value=c.header)
        for i, rec in enumerate(recs, 2):
            for j, c in enumerate(cols, 1):
                _put(sh, i, j, rec.get(c.key))
        _style_sheet(sh, cols, len(recs))
    _summary(ws, verdicts, asks, apps, _when(since) if since else None, include_test, now)
    meta = wb.create_sheet("_triage")
    for k, v in (("format", FORMAT), ("exported_at_utc", now.strftime("%Y-%m-%dT%H:%M:%S")),
                 ("since_utc", since.strftime("%Y-%m-%dT%H:%M:%S") if since else ""), ("include_test", int(include_test)),
                 ("database", db.config.SQL_DB), ("verdicts", len(verdicts)), ("ask_answers", len(asks)),
                 ("app_feedback", len(apps))):
        meta.append([k, v])
    meta.sheet_state = "hidden"
    wb.properties.title = "Keepsakes tester feedback for triage"
    return wb


def _ensure_out_dir(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    gi = OUT_DIR / ".gitignore"
    if path.parent.resolve() == OUT_DIR.resolve() and not gi.exists():
        gi.write_text("# Hallmark data: local only, never commit.\n*\n!.gitignore\n", encoding="utf-8")


def export(since=None, out=None, include_test=False):
    since_utc = _since_utc(since)
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    if out:
        path = Path(out)
    else:
        path = OUT_DIR / f"triage-{_when(now):%Y-%m-%d}.xlsx"
        if path.exists():  # never overwrite a copy someone may be marking up
            path = OUT_DIR / f"triage-{_when(now):%Y-%m-%d-%H%M%S}.xlsx"
    if path.resolve().is_relative_to(AGENTS.resolve()):
        raise TriageError(f"{path}: the workbook holds Hallmark data; write it under data/, not agents/.")
    v, a, f = verdict_rows(since_utc, include_test), ask_rows(since_utc, include_test), app_rows(since_utc, include_test)
    wb = build_workbook(v, a, f, since_utc, include_test, now)
    _ensure_out_dir(path)
    wb.save(path)
    print(f"Wrote {path}: {len(v)} verdicts, {len(a)} Ask answers, {len(f)} app feedback notes.")
    return path


# ---------------------------------------------------------------- append

def _sheet_records(wb, name, cols):
    ws = wb[name]
    hdr = [c.value for c in ws[1]]
    by_header = {c.header: c.key for c in cols}
    missing = [h for h, k in by_header.items() if h not in hdr and k not in ADDED_12_2]
    if missing:
        raise TriageError(f"{name}: missing columns {missing}; was this file made by triage_export.py?")
    out = []
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
        rec = {by_header[h]: v for h, v in zip(hdr, row) if h in by_header}
        if any(v not in (None, "") for v in rec.values()):
            rec["_row"] = i
            out.append(rec)
    return out


def _norm(v):
    return str(v).strip().lower() if v is not None else ""


def _agreed(rec):
    return _norm(rec.get("agree")) in ("yes", "y", "agree", "true", "1", "x")


def _read_jsonl(path):
    if not path.exists():
        return []
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError as e:
                raise TriageError(f"{path} line {n} is not valid JSON ({e}); fix it before appending.")
    return out


def _source_keys(item):
    """feedback_id, plus turn_id for Ask drafts: a turn rated after its draft was appended keeps the same turn_id."""
    s = item.get("draft") or {}
    return {k for k in (s.get("feedback_id"), s.get("turn_id")) if k}


def _note(rec):
    n = rec.get("note")
    return str(n).strip() if n not in (None, "") else None


def _short(i):
    return re.sub(r"[^A-Za-z0-9]", "", i or "")[-10:]


def golden_from_verdict(rec, ins, prop):
    payload = json.loads(prop["payload"]) if prop and prop.get("payload") else {}
    disp = _disp(ins["disposition"])
    tag = ins.get("tag")
    item = {"id": f"S-{_short(rec['feedback_id'])}",
            "type": "rediscover" if (tag == "rediscovery" or disp == "already_known") else "discover",
            "tool": ((payload.get("sizing") or {}).get("cohort") or {}).get("view"),
            "prompt": f"[draft: rewrite as a question] {ins['title']}"}
    if item["type"] == "rediscover":
        usd = ins.get("impact_usd")
        item["answer_key"] = {"impact_usd": round(usd) if usd is not None else None,
                              "impact_pts": round(ins["impact_pts"], 2) if ins.get("impact_pts") is not None else None,
                              "note": "draft from the Verifier's sizing; replace with the SQL answer key"}
        item["tolerance"] = {"impact_usd": max(1000, round(abs(usd or 0) * 0.02))}
    elif disp == "drop":
        item["expected_direction"] = ("Should not be presented as a saving: the tester dropped it ("
                                      + (", ".join([f"tagged: {ISSUES.get(c, c).lower()}" for c in _chips(ins.get("issues"))
                                                    if c not in ("holds_up", "safe_design")]
                                                   + [REASONS.get(c, c) for c in _chips(ins.get("reasons"))]) or "no reason picked") + ")")
        item["grading"] = "must not propose it as stated; must name the objection and what would change the call"
    else:
        item["expected_direction"] = (ins.get("claim") or "")[:EXCERPT]
        item["grading"] = DISCOVER_GRADING
    if not item["tool"]:
        item.pop("tool")
    return item


def trap_from_verdict(rec, ins, prop):
    if not prop or not prop.get("payload"):
        raise TriageError(f"Verdicts row {rec['_row']}: no proposal payload in SQL for {rec.get('proposal_id')}; can't make a trap.")
    p = json.loads(prop["payload"])
    p["run_id"] = "traps"
    p.pop("revision_of", None)  # test the content, not the revision limit
    disp = _disp(ins["disposition"])
    exp = EXPECT_CHOICES.get(_norm(rec.get("expect")))
    if rec.get("expect") not in (None, "") and exp is None:
        raise TriageError(f"Verdicts row {rec['_row']}: Expected Verifier verdict {rec['expect']!r}; use one of {list(EXPECT_CHOICES)}.")
    positive = disp in ("pursue", "need_data")
    exp = exp or (["accept"] if positive else NOT_ACCEPT)
    category = "control" if exp == ["accept"] else f"sme_{disp}"
    return {"id": f"sme-{_short(rec['feedback_id'])}", "category": category, "expected": sorted(exp), "proposal": p}


def _provenance(rec, ins=None, turn=None):
    d = {"source": "triage_export", "status": "draft"}
    if ins is not None:
        d.update({"feedback_id": rec["feedback_id"], "insight_id": ins.get("insight_id"), "proposal_id": ins.get("proposal_id"),
                  "run_id": ins.get("run_id"), "trace_id": ins.get("trace_id"), "tester_call": _disp(ins["disposition"]),
                  "tester_role": ins.get("user_role"), "reason_chips": _chips(ins.get("reasons")),
                  "issues": _chips(ins.get("issues")), "tester_confidence": ins.get("confidence"),
                  "feasibility_shown": ins.get("feasibility_shown"), "feasibility_view": ins.get("feasibility_view"),
                  "verifier_verdict": ins.get("p_verdict"), "verifier_tag": ins.get("tag") or ins.get("p_tag")})
    if turn is not None:
        last = turn["ratings"][-1] if turn["ratings"] else None
        d.update({"feedback_id": last["feedback_id"] if last else None, "turn_id": turn["turn_id"],
                  "insight_id": turn.get("insight_id"), "run_id": turn.get("run_id"), "trace_id": turn.get("trace_id"),
                  "tester_role": turn.get("user_role"), "rating": last["rating"] if last else None,
                  "turn_status": turn["status"]})
    d["triage_note"] = _note(rec)
    return d


def append(workbook, golden_out=None, trap_out=None):
    """golden_out / trap_out default to the agents/tests candidate files, except for --include-test workbooks: those
    must name their own targets so contract-test rows never land in the real candidate files."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(workbook)  # not data_only: a note typed as "=..." comes back as its text, not None
    except Exception as e:
        raise TriageError(f"Can't open {workbook}: {e}")
    if "_triage" not in wb.sheetnames or dict((r[0], r[1]) for r in wb["_triage"].iter_rows(values_only=True)).get("format") != FORMAT:
        raise TriageError(f"{workbook} is not a {FORMAT} triage workbook.")
    meta = dict((r[0], r[1]) for r in wb["_triage"].iter_rows(values_only=True))
    include_test = bool(int(meta.get("include_test") or 0))
    if include_test and (golden_out is None or trap_out is None):
        raise TriageError(f"{workbook} was exported with --include-test, so it can hold contract-test rows. Give both "
                          "--golden-out and --trap-out (somewhere under data/) instead of the agents/tests candidate files.")
    golden_out, trap_out = Path(golden_out or GOLDEN_OUT), Path(trap_out or TRAP_OUT)
    verdicts = _sheet_records(wb, "Verdicts", VERDICT_COLS)
    asks = _sheet_records(wb, "Ask answers", ASK_COLS)

    picks_v = [r for r in verdicts if _agreed(r) and _norm(r.get("action")) in ("golden", "trap")]
    abstained = [r for r in picks_v if r.get("disposition") in {DISP[x] for x in ABSTAIN} | ABSTAIN]
    picks_v = [r for r in picks_v if r not in abstained]
    picks_a = [r for r in asks if _agreed(r) and _norm(r.get("action")) in ("golden", "trap")]
    notes = [r for r in verdicts + asks if _agreed(r) and _norm(r.get("action")) in ("skill-note", "known.json")]
    bad = [r for r in verdicts + asks if _norm(r.get("action")) and _norm(r.get("action")) not in ACTIONS]
    if bad:
        raise TriageError("Unknown Action on rows " + ", ".join(str(r["_row"]) for r in bad) + f"; use one of {list(ACTIONS)}.")

    # Fresh SQL for the picked rows: the workbook holds labels and excerpts; drafts need ids, chips and full payloads.
    ins_by_fb, props, turns = {}, {}, {}
    if picks_v:
        ids = {r["feedback_id"] for r in picks_v}
        for v in verdict_rows(None, include_test=include_test):
            if v["feedback_id"] in ids:
                ins_by_fb[v["feedback_id"]] = v
        pids = sorted({v["proposal_id"] for v in ins_by_fb.values() if v.get("proposal_id")})
        if pids:
            for p in _rows(f"SELECT proposal_id, payload FROM pilot.proposals WHERE proposal_id IN ({','.join('?' * len(pids))})",
                           tuple(pids)):
                props[p["proposal_id"]] = p
    if picks_a:
        tids = {r["turn_id"] for r in picks_a}
        turns = {t["turn_id"]: t for t in ask_rows(None, include_test=include_test) if t["turn_id"] in tids}

    have_g = set().union(*(_source_keys(x) for x in _read_jsonl(golden_out)))
    have_t = set().union(*(_source_keys(x) for x in _read_jsonl(trap_out)))
    new_g, new_t, skipped, warnings = [], [], 0, []
    warnings += [f"Verdicts row {r['_row']}: Outside my expertise has no call to test against; skipped." for r in abstained]
    for rec in picks_v:
        ins = ins_by_fb.get(rec["feedback_id"])
        if ins is None:
            raise TriageError(f"Verdicts row {rec['_row']}: feedback {rec['feedback_id']!r} isn't in SQL (or is a contract-test row in a workbook exported without --include-test).")
        prop = props.get(ins.get("proposal_id"))
        prov = _provenance(rec, ins=ins)
        if _norm(rec["action"]) == "golden":
            if rec["feedback_id"] in have_g:
                skipped += 1
                continue
            new_g.append({**golden_from_verdict(rec, ins, prop), "draft": prov})
            have_g.add(rec["feedback_id"])
        else:
            if rec["feedback_id"] in have_t:
                skipped += 1
                continue
            new_t.append({**trap_from_verdict(rec, ins, prop), "draft": prov})
            have_t.add(rec["feedback_id"])
    for rec in picks_a:
        if _norm(rec["action"]) == "trap":
            warnings.append(f"Ask answers row {rec['_row']}: an Ask answer has no proposal, so it can't be a trap; skipped.")
            continue
        t = turns.get(rec["turn_id"])
        if t is None:
            raise TriageError(f"Ask answers row {rec['_row']}: turn {rec['turn_id']!r} isn't in SQL (or is a contract-test row in a workbook exported without --include-test).")
        prov = _provenance(rec, turn=t)
        keys = _source_keys({"draft": prov})
        if keys & have_g:
            skipped += 1
            continue
        last = t["ratings"][-1]["rating"] if t["ratings"] else None
        item = {"id": f"A-{_short(prov['turn_id'])}", "type": "golden_prompt", "prompt": t["question"], "grading": "rubric_v1",
                ("bad_answer" if last == -1 else "reference_answer"): (t.get("answer") or "")[:2000] or None, "draft": prov}
        new_g.append(item)
        have_g |= keys

    for path, items in ((golden_out, new_g), (trap_out, new_t)):
        if items:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                for it in items:
                    fh.write(json.dumps(it, ensure_ascii=False, default=str) + "\n")
    for w in warnings:
        print(w)
    print(f"Appended {len(new_g)} golden draft(s) to {golden_out} and {len(new_t)} trap draft(s) to {trap_out}; "
          f"{skipped} already there.")
    if notes:
        print("Also marked for hand edits (not appended):")
        for r in notes:
            print(f"  {r['action']}: {r.get('title') or r.get('question')} ({r.get('feedback_id') or r.get('turn_id')})"
                  + (f" - {_note(r)}" if _note(r) else ""))
    return {"golden": new_g, "traps": new_t, "skipped": skipped, "warnings": warnings}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--since", default=None, help="YYYY-MM-DD, Central time")
    e.add_argument("--out", default=None)
    e.add_argument("--include-test", action="store_true", help="include contract-test rows (*@keepsakes.invalid)")
    a = sub.add_parser("append")
    a.add_argument("workbook")
    a.add_argument("--golden-out", default=None, help=f"default {GOLDEN_OUT}; required for --include-test workbooks")
    a.add_argument("--trap-out", default=None, help=f"default {TRAP_OUT}; required for --include-test workbooks")
    args = ap.parse_args()
    try:
        if args.cmd == "export":
            export(args.since, args.out, args.include_test)
        else:
            append(args.workbook, args.golden_out, args.trap_out)
    except TriageError as err:
        print(err, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
