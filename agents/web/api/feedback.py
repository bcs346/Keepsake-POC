"""Feedback: Ledger verdicts on insights, ratings on Ask answers, and app feedback.

Order (pilot.feedback is insert-only for the app): resolve the run/trace keys from SQL (never trusted from the client),
write the Foundry end-user trace annotation, then insert the row with the annotation outcome. If the annotation fails
the row still lands, with annotation = 'failed:<reason>'.
"""
import json, uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from . import config, sql, spans, telemetry


def _bad(code, msg):
    raise HTTPException(422, detail={"code": code, "message": msg})


def _resolve(kind, body, user):
    links = {"insight_id": None, "proposal_id": None, "run_id": None, "trace_id": None, "turn_id": None}
    ann = {"passed": None, "response_id": None, "conversation_id": None, "span_id": None, "span_source": None, "tags": {}}
    if kind == "verdict":
        iid = body.get("insight_id")
        if not iid:
            _bad("missing_insight", "A verdict needs insight_id.")
        r = sql.one("app", "SELECT insight_id, proposal_id, run_id, trace_id, tag, feasibility_score FROM pilot.insights "
                           "WHERE insight_id = ?", (iid,))
        if not r:
            raise HTTPException(404, detail={"code": "not_found", "message": "No such insight."})
        disp = body.get("disposition")
        if disp not in config.DISPOSITION_IDS:
            _bad("bad_disposition", f"disposition must be one of {list(config.DISPOSITION_IDS)}.")
        d = config.DISPOSITION_IDS[disp]
        if d["known_check"] and r["tag"] != config.KNOWN_TAG:
            _bad("bad_disposition", f"'{disp}' answers \"{config.KNOWN_QUESTION}\" and only goes on already-known items.")
        if d["abstain"] and body.get("reasons"):
            _bad("bad_reasons", f"'{d['label']}' doesn't take reasons.")
        if d["why_required"] and not (body.get("comment") or "").strip():
            _bad("missing_comment", "Every verdict needs a few words in the main box.")
        issues = body.get("issues") or []
        known = config.ISSUE_IDS | set(config.LEGACY_ISSUES)  # 12/2 ids: a tab opened before the deploy can still save
        if not isinstance(issues, list) or any(x not in known for x in issues) or len(set(issues)) != len(issues):
            _bad("bad_issues", f"issues must be distinct ids from {sorted(config.ISSUE_IDS)}.")
        if issues and not d.get("ask_issues"):
            _bad("bad_issues", f"'{d['label']}' doesn't take tags.")
        if any(len(set(issues) & pair) > 1 for pair in config.ISSUE_EXCLUSIVE) or ("holds_up" in issues and len(issues) > 1):
            _bad("bad_issues", "Those tags contradict each other; pick one.")
        view, note, shown = body.get("feasibility_view"), (body.get("feasibility_note") or "").strip(), body.get("feasibility_shown")
        if view and shown is None and r.get("feasibility_score") is not None:
            shown = body["feasibility_shown"] = int(r["feasibility_score"])  # the client didn't say: use the stored score
        if view not in (None, *config.FEASIBILITY_VIEWS, *config.LEGACY_FEASIBILITY_VIEWS):
            _bad("bad_feasibility", f"feasibility_view must be one of {list(config.FEASIBILITY_VIEWS)} or null.")
        if (view or note or shown is not None) and d["abstain"]:
            _bad("bad_feasibility", f"'{d['label']}' doesn't take a feasibility view.")
        if view and not (isinstance(shown, int) and not isinstance(shown, bool) and 1 <= shown <= 10):
            _bad("bad_feasibility", "feasibility_view needs feasibility_shown, the 1-10 score the tester saw.")
        if note and view not in config.FEASIBILITY_NOTE_VIEWS:
            _bad("bad_feasibility", "feasibility_note goes only with feasibility_view 'disagree'.")
        if len(note) > config.FEASIBILITY_NOTE_MAX:
            _bad("feasibility_note_too_long", f"Keep it under {config.FEASIBILITY_NOTE_MAX:,} characters.")
        route = body.get("route_to")
        routes = config.route_list(route)
        if route is not None and not isinstance(route, (str, list)):
            _bad("bad_route", "route_to must be a role id, a list of role ids, or null.")
        if routes and (not d["abstain"] or any(x not in config.ROUTE_IDS for x in routes) or len(set(routes)) != len(routes)):
            _bad("bad_route", f"route_to goes only with 'outside' and must be distinct ids from {sorted(config.ROUTE_IDS)}.")
        if body.get("confidence") not in (None, *config.CONFIDENCE_IDS):
            _bad("bad_confidence", f"confidence must be one of {sorted(config.CONFIDENCE_IDS)} or null.")
        if len((body.get("change_mind") or "").strip()) > config.CHANGE_MIND_MAX:
            _bad("change_mind_too_long", f"Keep it under {config.CHANGE_MIND_MAX:,} characters.")
        links.update(insight_id=r["insight_id"], proposal_id=r["proposal_id"], run_id=r["run_id"], trace_id=r["trace_id"])
        ann["passed"] = None if d["score"] is None else bool(d["score"])  # an abstention is never a pass or a fail
        ann["tags"] = {"kind": "verdict", "disposition": disp, "insight_id": r["insight_id"], "proposal_id": r["proposal_id"],
                       "run_id": r["run_id"], "insight_tag": r["tag"], "issues": ",".join(issues),
                       "feasibility_view": view or "", "feasibility_shown": "" if shown is None or not view else str(shown),
                       "tester_confidence": body.get("confidence") or ""}
    elif kind == "answer":
        tid = body.get("turn_id")
        if not tid:
            _bad("missing_turn", "An answer rating needs turn_id.")
        if body.get("rating") not in (1, -1):
            _bad("bad_rating", "rating must be 1 (helpful) or -1 (not helpful).")
        # run_id: a fast answer can be logged before the Analyst's run row lands, so resolve it by trace id like the readers do
        r = sql.one("app", "SELECT a.turn_id, a.conversation_id, a.user_upn, a.insight_id, "
                           "COALESCE(a.run_id, (SELECT TOP 1 r.run_id FROM pilot.runs r WHERE r.trace_id = a.trace_id "
                           "ORDER BY r.started_at DESC)) AS run_id, a.trace_id, a.response_id, a.status "
                           "FROM pilot.ask_turns a WHERE a.turn_id = ?", (tid,))
        if not r or r["user_upn"] != user["upn"]:
            raise HTTPException(404, detail={"code": "not_found", "message": "No such answer for this user."})
        run = sql.one("app", "SELECT proposal_id FROM pilot.insights WHERE insight_id = ?", (r["insight_id"],)) if r["insight_id"] else None
        links.update(turn_id=r["turn_id"], insight_id=r["insight_id"], run_id=r["run_id"], trace_id=r["trace_id"],
                     proposal_id=(run or {}).get("proposal_id"))
        ann.update(passed=body["rating"] == 1, response_id=r["response_id"], conversation_id=r["conversation_id"],
                   span_id=telemetry.hex_id(r["turn_id"], 16), span_source="ask_span")
        ann["tags"] = {"kind": "answer", "turn_id": r["turn_id"], "run_id": r["run_id"], "insight_id": r["insight_id"]}
    else:  # app feedback, or "What did we miss?" (missed)
        if not (body.get("comment") or "").strip():
            _bad("missing_comment", "This needs a comment.")
    return links, ann


def create(user: dict, body: dict, user_role, role_other=None) -> dict:
    kind = body.get("kind")
    if kind not in config.FEEDBACK_KINDS:
        _bad("bad_kind", f"kind must be one of {list(config.FEEDBACK_KINDS)}.")
    reasons = body.get("reasons") or []
    if not isinstance(reasons, list) or len(reasons) > 12 or any(x not in config.REASON_IDS for x in reasons):
        _bad("bad_reasons", f"reasons must be a list of chip ids from {sorted(config.REASON_IDS)}.")
    comment = (body.get("comment") or "").strip() or None
    if comment and len(comment) > 8000:
        _bad("comment_too_long", "Keep the comment under 8,000 characters.")
    page = (body.get("page") or None) and str(body["page"])[:200]
    app_version = (body.get("app_version") or config.APP_VERSION)[:32]
    links, ann = _resolve(kind, body, user)
    verdict = kind == "verdict"
    issues = (body.get("issues") or []) if verdict else []
    confidence = body.get("confidence") if verdict else None
    change_mind = ((body.get("change_mind") or "").strip() or None) if verdict else None
    route_to = (",".join(config.route_list(body.get("route_to"))) or None) if verdict else None
    feas_view = body.get("feasibility_view") if verdict else None
    feas_shown = body.get("feasibility_shown") if feas_view else None
    feas_note = ((body.get("feasibility_note") or "").strip() or None) if feas_view in config.FEASIBILITY_NOTE_VIEWS else None
    fid = f"fb-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:10]}"

    annotation = "skipped"
    span_source = None
    if ann["passed"] is not None and links["trace_id"]:
        sid, span_source = ann["span_id"], ann["span_source"]
        if not sid:
            sid, span_source = spans.run_root_span(links["run_id"], links["trace_id"])
        explanation = comment
        if reasons:
            explanation = (f"[{', '.join(reasons)}] " + (comment or "")).strip()
        if issues:
            explanation = (f"[tags: {', '.join(issues)}] " + (explanation or "")).strip()
        if change_mind:
            explanation = ((explanation or "") + f" | Would change my mind: {change_mind}").strip(" |")
        tags = {**ann["tags"], "reasons": ",".join(reasons), "feedback_id": fid, "app": "keepsakes-iq"}
        if user["upn"].endswith(config.TEST_UPN_SUFFIX):
            tags["test"] = "contract-test"
        kw = dict(evaluation_id=fid, passed=ann["passed"], trace_id=links["trace_id"], explanation=explanation,
                  response_id=ann["response_id"], conversation_id=ann["conversation_id"], enduser=user["upn"], tags=tags)
        if sid:
            annotation = telemetry.annotate(span_id=sid, **kw)
        else:
            # No readable root span id: annotate a span of our own recorded inside the run's trace.
            span_source = "feedback_span"
            own = telemetry.hex_id(fid, 16)
            with telemetry.span("keepsakes.feedback", links["trace_id"], own, attributes={"feedback_id": fid, "kind": kind}):
                pass
            annotation = telemetry.annotate(span_id=own, **kw)

    sql.execute("app", "INSERT INTO pilot.feedback (feedback_id, kind, user_upn, user_name, user_role, role_other, insight_id, proposal_id, "
                       "run_id, trace_id, turn_id, disposition, reasons, comment, issues, confidence, change_mind, route_to, feasibility_view, "
                       "feasibility_note, feasibility_shown, rating, page, app_version, annotation) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid, kind, user["upn"], (user.get("name") or "")[:200] or None, user_role, role_other, links["insight_id"],
                 links["proposal_id"], links["run_id"], links["trace_id"], links["turn_id"],
                 body.get("disposition") if verdict else None, json.dumps(reasons) if reasons else None, comment,
                 json.dumps(issues) if issues else None, confidence, change_mind, route_to, feas_view, feas_note, feas_shown,
                 body.get("rating") if kind == "answer" else None, page, app_version, annotation[:32]))
    row = sql.one("app", "SELECT created_at FROM pilot.feedback WHERE feedback_id = ?", (fid,))
    return {"feedback_id": fid, "kind": kind, "annotation": annotation, "annotation_span": span_source,
            "created_at": (row or {}).get("created_at"), "links": links}
