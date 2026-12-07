"""Persistence for pilot.runs / pilot.proposals / pilot.insights. Only the Verifier calls this."""
import json, os, threading
from datetime import datetime, timezone

from . import db

DRY = os.environ.get("KS_STORE_DRY") == "1"  # trap-set and unit runs don't write


def _j(o):
    return json.dumps(o, default=str)


def run_start(run_id, kind, model, trace_id=None):
    if DRY:
        return
    db.execute("verifier", "IF NOT EXISTS (SELECT 1 FROM pilot.runs WHERE run_id = ?) "
                           "INSERT INTO pilot.runs (run_id, kind, analyst_model, status, trace_id) VALUES (?, ?, ?, 'running', ?)",
               (run_id, run_id, kind, model, trace_id))


def run_end(run_id, status, tool_calls, tokens_in, tokens_out, cost_usd, stop_reason, summary, steps=None):
    if DRY:
        return
    db.execute("verifier", "UPDATE pilot.runs SET ended_at = SYSUTCDATETIME(), status = ?, tool_calls = ?, tokens_in = ?, "
                           "tokens_out = ?, cost_usd = ?, stop_reason = ?, summary = ? WHERE run_id = ?",
               (status, tool_calls, tokens_in, tokens_out, cost_usd, (stop_reason or "")[:200], summary, run_id))
    if steps:
        save_steps(run_id, steps)


def save_steps(run_id, steps):
    """'How the agent got here': one row per tool call (tool, one-line summary, SQL/skill/proposal detail)."""
    if DRY or not steps:
        return
    for i, st in enumerate(steps[:200], 1):
        seq = int(st.get("seq") or i)
        db.execute("verifier", "IF NOT EXISTS (SELECT 1 FROM pilot.run_steps WHERE run_id = ? AND seq = ?) "
                               "INSERT INTO pilot.run_steps (run_id, seq, tool, summary, detail, n_rows, ms) VALUES (?,?,?,?,?,?,?)",
                   (run_id, seq, run_id, seq, str(st.get("tool") or "")[:64], (st.get("summary") or "")[:1000] or None,
                    (str(st["detail"])[:20000] if st.get("detail") else None), st.get("n_rows"), st.get("ms")))


def save_proposal(p, v, sizer, rules, review, reviewer_model, verify_cost, trace_id):
    if DRY:
        return
    db.execute("verifier", "INSERT INTO pilot.proposals (proposal_id, run_id, revision_of, title, lever, verdict, reason_codes, tag, "
                           "impact_usd, impact_pts, analyst_model, reviewer_model, verify_cost_usd, payload, sizer_json, rules_json, "
                           "reviewer_json, trace_id, act_year) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (p.proposal_id, p.run_id, p.revision_of, p.title[:300], p.lever, v.verdict, ",".join(v.reason_codes), v.tag,
                v.impact_usd, v.impact_pts, p.analyst_model, reviewer_model, verify_cost, p.model_dump_json(),
                _j(sizer), _j([r.model_dump() for r in rules]), _j(review), trace_id, p.act_year))


_insight_cols: set = set()
_insight_cols_lock = threading.Lock()


def _has_insight_col(name: str) -> bool:
    """pilot.insights columns; lets a new column (e.g. plain_summary, pilot_v6.sql) roll out without breaking writes. A miss
    re-reads the schema, so a column added while the hosted Verifier stays warm is picked up on the next insight."""
    n = name.lower()
    with _insight_cols_lock:
        if n in _insight_cols:
            return True
        _, rows = db.fetch("verifier", "SELECT LOWER(COLUMN_NAME) FROM INFORMATION_SCHEMA.COLUMNS "
                                       "WHERE TABLE_SCHEMA = 'pilot' AND TABLE_NAME = 'insights'")
        _insight_cols.update(r[0] for r in rows)
        return n in _insight_cols


def save_insight(insight_id, p, v, sizer, review, reviewer_model, trace_id, known_id=None, pin=None):
    lineage = {"view": sizer.get("view"), "method": p.sizing.method, "params": p.sizing.params,
               "filters": [f.model_dump() for f in p.sizing.cohort.filters], "season_year": p.sizing.cohort.season_year,
               "sql": sizer.get("sql"), "sql_params": sizer.get("params"), "top_skus": sizer.get("top_skus"),
               "analyst_model": p.analyst_model, "reviewer_model": reviewer_model, "run_id": p.run_id,
               "verified_at": datetime.now(timezone.utc).isoformat(), "trace_id": trace_id}
    if pin:  # by-band: rows on both sides = the pieces the Sizer uses (keepsakes/overlap.py)
        from .overlap import pinned_lineage
        lineage = pinned_lineage(lineage, pin)
    roles = (review or {}).get("roles", {})
    if DRY:
        return
    cols = ["insight_id", "proposal_id", "run_id", "title", "claim", "lever", "tag", "impact_usd", "impact_pts", "kpi_basis",
            "confidence", "n_skus", "why_non_obvious", "role_reviews", "flags", "evidence_json", "lineage_json", "trace_id",
            "known_id", "act_year", "verify_check"]
    vals = [insight_id, p.proposal_id, p.run_id, p.title[:300], p.claim, p.lever, v.tag, v.impact_usd, v.impact_pts,
            (p.kpi_basis or "tracker COS ex-tariff")[:400], p.confidence, v.n_skus, p.why_non_obvious, _j(roles), _j(v.flags),
            _j([e.model_dump() for e in p.evidence]), _j(lineage), trace_id, (known_id or None) and str(known_id)[:16],
            p.act_year, (p.verify_check or "").strip()[:600] or None]
    if (p.plain_summary or "").strip() and _has_insight_col("plain_summary"):
        cols.append("plain_summary"); vals.append(p.plain_summary.strip()[:400])
    if (p.plain_action or "").strip() and _has_insight_col("plain_action"):
        cols.append("plain_action"); vals.append(p.plain_action.strip()[:200])
    if (p.next_step or "").strip() and _has_insight_col("next_step"):
        cols.append("next_step"); vals.append(p.next_step.strip()[:300])
    if (p.short_name or "").strip() and _has_insight_col("short_name"):
        cols.append("short_name"); vals.append(p.short_name.strip()[:60])
    if p.feasibility_score is not None and _has_insight_col("feasibility_score"):
        cols.append("feasibility_score"); vals.append(max(1, min(10, int(p.feasibility_score))))
        if (p.feasibility_reason or "").strip() and _has_insight_col("feasibility_reason"):
            cols.append("feasibility_reason"); vals.append(p.feasibility_reason.strip()[:300])
    db.execute("verifier", f"INSERT INTO pilot.insights ({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(vals))


def published(limit=40):
    """Insights already in the feed: the Reviewer judges novelty against these too."""
    if DRY:
        return []
    cols, rows = db.fetch("verifier", f"SELECT TOP {int(limit)} insight_id, title, lever, tag, known_id, impact_usd, n_skus, lineage_json "
                                      "FROM pilot.insights WHERE status <> 'rejected' ORDER BY created_at DESC")
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        try:
            d["lineage"] = json.loads(d.pop("lineage_json") or "{}")
        except Exception:
            d["lineage"] = {}
        out.append(d)
    return out


def published_known(known_id):
    if DRY or not known_id:
        return None
    _, rows = db.fetch("verifier", "SELECT TOP 1 insight_id FROM pilot.insights WHERE known_id = ? AND status <> 'rejected' "
                                   "ORDER BY created_at", (str(known_id)[:16],))
    return rows[0][0] if rows else None


def proposal_meta(proposal_id):
    """{verdict, reason_codes, revision_of} of a stored proposal (revision chains), or None."""
    if DRY or not proposal_id:
        return None
    cols, rows = db.fetch("verifier", "SELECT verdict, reason_codes, revision_of FROM pilot.proposals WHERE proposal_id = ?",
                          (str(proposal_id)[:64],))
    return dict(zip(cols, rows[0])) if rows else None


def proposal_review(proposal_id):
    """What the reviewer said about a stored proposal (issues, hard rule breaks, the misleading passage) for its revision."""
    if DRY or not proposal_id:
        return None
    rv, pid = None, proposal_id
    for _ in range(6):  # nearest ancestor a reviewer saw (a free deterministic send-back has no review)
        _, rows = db.fetch("verifier", "SELECT reason_codes, reviewer_json, revision_of FROM pilot.proposals WHERE proposal_id = ?",
                           (str(pid)[:64],))
        if not rows:
            return None
        try:
            rv = json.loads(rows[0][1] or "null")
        except Exception:
            rv = None
        if isinstance(rv, dict):
            break
        pid = rows[0][2]
        if not pid:
            return None
    if not isinstance(rv, dict):
        return None
    return {"reason_codes": [c for c in (rows[0][0] or "").split(",") if c], "issues": (rv.get("issues") or [])[:8],
            "hard_rule_breaks": rv.get("hard_rule_breaks") or [], "wrong_or_misleading": bool(rv.get("wrong_or_misleading")),
            "misleading": rv.get("misleading")}


def sizing_key(sizing: dict) -> str:
    """Canonical form of a sizing spec (view, years, filters, method, params) to spot resubmissions of the same claim."""
    c = sizing.get("cohort") or {}
    filt = sorted(json.dumps(f, sort_keys=True, default=str) for f in (c.get("filters") or []))
    return json.dumps({"view": c.get("view"), "years": sorted(c.get("season_year") or []), "filters": filt,
                       "method": sizing.get("method"), "params": sizing.get("params") or {}}, sort_keys=True, default=str)


def prior_revision_limit(p):
    """proposal_id of an earlier proposal with the same sizing spec that hit REVISION_LIMIT, or None."""
    if DRY:
        return None
    key = sizing_key(p.sizing.model_dump())
    _, rows = db.fetch("verifier", "SELECT proposal_id, payload FROM pilot.proposals WHERE lever = ? AND verdict = 'reject' "
                                   "AND reason_codes LIKE '%REVISION_LIMIT%'", (p.lever,))
    for pid, payload in rows:
        try:
            if sizing_key(json.loads(payload).get("sizing") or {}) == key:
                return pid
        except Exception:
            continue
    return None
