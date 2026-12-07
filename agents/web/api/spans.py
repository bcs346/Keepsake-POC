"""Find the span a trace annotation should attach to (the run's root `analyst.run` span).

1. pilot.run_steps: a step with tool='run' whose detail JSON carries span_id (written by backfill_run_steps.py).
2. App Insights read-back, if this identity can query it (local dev with an App Insights reader; the app identity has no read role, so a
   403 switches this off for the life of the process).
3. None: the caller records its own `keepsakes.feedback` span inside the run's trace and annotates that.
"""
import json, re, threading, urllib.error, urllib.request

from . import config, identity, sql

_cache: dict = {}
_lock = threading.Lock()
_read = {"ok": config.APPI_READ}


def _from_steps(run_id):
    if not run_id:
        return None
    r = sql.one("app", "SELECT TOP 1 detail FROM pilot.run_steps WHERE run_id = ? AND tool = 'run' ORDER BY seq", (run_id,))
    if r and r.get("detail"):
        try:
            sid = json.loads(r["detail"]).get("span_id")
        except (TypeError, ValueError):
            sid = None
        if sid and re.fullmatch(r"[0-9a-f]{16}", sid):
            return sid
    return None


def _from_appi(trace_id):
    if not _read["ok"]:
        return None
    q = (f"union dependencies, requests | where timestamp > ago(90d) and operation_Id == '{trace_id}' "
         "| extend root = iff(name == 'analyst.run', 0, iff(operation_ParentId == operation_Id or isempty(operation_ParentId), 1, 2)) "
         "| where root < 2 | order by root asc, timestamp asc | take 1 | project id")
    try:
        tok = identity.token("https://api.applicationinsights.io/.default")
        req = urllib.request.Request(f"https://api.applicationinsights.io/v1/apps/{config.APPI_APP_ID}/query",
                                     data=json.dumps({"query": q}).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        rows = json.load(urllib.request.urlopen(req, timeout=10))["tables"][0]["rows"]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            _read["ok"] = False
        return None
    except Exception:  # noqa: BLE001
        return None
    sid = rows[0][0] if rows else None
    return sid if sid and re.fullmatch(r"[0-9a-f]{16}", sid) else None


def run_root_span(run_id, trace_id):
    if not trace_id or not re.fullmatch(r"[0-9a-f]{32}", trace_id):
        return None, None
    with _lock:
        if trace_id in _cache:
            return _cache[trace_id]
    got = None
    sid = _from_steps(run_id)
    if sid:
        got = (sid, "run_steps")
    else:
        sid = _from_appi(trace_id)
        if sid:
            got = (sid, "app_insights")
    if got:
        with _lock:
            _cache[trace_id] = got
        return got
    return None, None
