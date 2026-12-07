"""One-off: fill pilot.run_steps for the runs behind the current pilot.insights, from their App Insights traces.

Runs as an admin (az login; Entra admin on SQL and reader on appi-keepsakes-cos-poc), because the app identity can't insert
into pilot.run_steps. Runs that already have steps (the Analyst writes them itself from 11/30) are skipped.

  python agents\\web\\backfill_run_steps.py --dry-run      # print what would be written
  python agents\\web\\backfill_run_steps.py                # write
  python agents\\web\\backfill_run_steps.py --run run-...  # one run (add --force to replace its backfilled steps)

Older traces don't record tool arguments (sensitive-data capture is off), so backfilled steps say what kind of step ran,
how long it took, and, for submissions, the proposal title and the Verifier's verdict from pilot.proposals. Step 0
(tool 'run') carries the trace id and root span id; the BFF uses that span for trace annotations.
"""
import argparse, json, os, struct, sys, urllib.error, urllib.request
from datetime import datetime, timezone

from azure.identity import AzureCliCredential

SQL_SERVER = "sql-keepsakes-cos-poc.database.windows.net"
SQL_DB = "sqldb-keepsakes-cos"
APPI_APP_ID = os.environ.get("KS_APPI_APP_ID", "4c902af1-43d9-4fcd-844f-453679e6620b")

cred = AzureCliCredential(process_timeout=30)

SUMMARY = {
    "load_skill": "Loaded a playbook (skill)",
    "sql_describe": "Read the data dictionary",
    "sql_query": "Queried the data (read-only SQL)",
    "python_run": "Ran a Python analysis in the sandbox",
    "kb_retrieve": "Searched the strategy documents (Foundry IQ)",
    "what_if": "Sized a cohort with the Verifier's Sizer (what-if)",
    "todos_add": "Updated its work plan",
    "todos_complete": "Ticked off a step in its work plan",
}


def connect():
    import mssql_python
    tok = cred.get_token("https://database.windows.net/.default").token.encode("utf-16-le")
    con = mssql_python.connect(f"Server=tcp:{SQL_SERVER},1433;Database={SQL_DB};Encrypt=yes;TrustServerCertificate=no;",
                               attrs_before={1256: struct.pack(f"<I{len(tok)}s", len(tok), tok)}, timeout=60)
    con.autocommit = True
    return con


def q(con, sql, params=()):
    cur = con.cursor()
    cur.execute(sql, params) if params else cur.execute(sql)
    cols = [c[0] for c in cur.description] if cur.description else []
    rows = [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []
    cur.close()
    return rows


def kql(query):
    tok = cred.get_token("https://api.applicationinsights.io/.default").token
    req = urllib.request.Request(f"https://api.applicationinsights.io/v1/apps/{APPI_APP_ID}/query",
                                 data=json.dumps({"query": query}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        t = json.load(urllib.request.urlopen(req, timeout=120))["tables"][0]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"App Insights {e.code}: {e.read().decode(errors='replace')[:400]}")
    cols = [c["name"] for c in t["columns"]]
    return [dict(zip(cols, r)) for r in t["rows"]]


def spans(trace_id):
    return kql(f"""union dependencies, requests | where timestamp > ago(90d) and operation_Id == '{trace_id}'
        | project timestamp, name, id, parent=operation_ParentId, duration, dims=tostring(customDimensions)
        | order by timestamp asc""")


def _usd(v):
    return f"${v:,.0f}" if isinstance(v, (int, float)) else "n/a"


def build_steps(run, sp, proposals):
    by_id = {s["id"]: s for s in sp}
    for s in sp:
        try:
            s["attrs"] = json.loads(s["dims"] or "{}")
        except ValueError:
            s["attrs"] = {}

    def tool_ancestor(s):
        seen = 0
        while s and seen < 30:
            if s["name"].startswith("analyst.tool."):
                return s["id"]
            s, seen = by_id.get(s["parent"]), seen + 1
        return None

    verdicts: dict = {}
    for s in sp:
        if s["name"] in ("verifier.verify", "verifier.sizer", "verifier.gate", "verifier.reviewer", "verifier.op.verify"):
            anc = tool_ancestor(s)
            if anc:
                verdicts.setdefault(anc, {}).update({f"{s['name']}.{k}": v for k, v in s["attrs"].items()})

    root = next((s for s in sp if s["name"] == "analyst.run"), sp[0] if sp else None)
    kind = (run["kind"] or "run").capitalize()
    steps = [{"tool": "run", "at": root["timestamp"] if root else run["started_at"],
              "summary": f"{kind} started with {run['analyst_model'] or 'the Analyst'}",
              "detail": json.dumps({"trace_id": run["trace_id"], "span_id": root["id"] if root else None,
                                    "source": "backfill_run_steps.py from App Insights",
                                    "note": "Tool arguments were not captured in traces for this run."}),
              "n_rows": None, "ms": None}]
    props = list(proposals)
    for s in sp:
        if not s["name"].startswith("analyst.tool."):
            continue
        tool = s["name"][len("analyst.tool."):]
        summary, detail = SUMMARY.get(tool, f"Used the {tool} tool"), None
        if tool == "submit_proposal":
            v = verdicts.get(s["id"], {})
            pid = v.get("verifier.verify.proposal_id")
            p = next((x for x in props if x["proposal_id"] == pid), None) or (props.pop(0) if props and not pid else None)
            if p and p in props:
                props.remove(p)
            if p:
                summary = f"Submitted to the Verifier: {p['title']}"[:1000]
                codes = (p["reason_codes"] or "").replace(",", ", ")
                detail = (f"Verdict: {p['verdict']}" + (f" ({codes})" if codes else "") + f". Sizer: {_usd(p['impact_usd'])}"
                          + (f", tag {p['tag']}" if p["tag"] else "") + f". Proposal {p['proposal_id']}.")
            else:
                summary = "Submitted a finding to the Verifier"
                gate = v.get("verifier.gate.verdict")
                detail = f"Verdict: {gate}" if gate else None
        steps.append({"tool": tool, "at": s["timestamp"], "summary": summary, "detail": detail, "n_rows": None,
                      "ms": int(round(s["duration"] or 0))})
    steps.append({"tool": "run_end", "at": run["ended_at"] or (sp[-1]["timestamp"] if sp else None),
                  "summary": f"Finished ({run['status'] or 'unknown'}): {run['tool_calls'] or len(steps) - 1} tool calls"
                             + (f", stopped: {run['stop_reason']}" if run["stop_reason"] else ""),
                  "detail": None, "n_rows": None,
                  "ms": int((run["ended_at"] - run["started_at"]).total_seconds() * 1000) if run["ended_at"] and run["started_at"] else None})
    return steps


def _dt(v):
    if isinstance(v, datetime) or v is None:
        return v
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--run")
    ap.add_argument("--force", action="store_true", help="replace existing steps for --run (backfilled runs only)")
    a = ap.parse_args()
    con = connect()
    runs = q(con, "SELECT DISTINCT r.run_id, r.kind, r.analyst_model, r.started_at, r.ended_at, r.status, r.tool_calls, "
                  "r.stop_reason, r.trace_id FROM pilot.runs r JOIN pilot.insights i ON i.run_id = r.run_id"
                  + (" WHERE r.run_id = ?" if a.run else ""), (a.run,) if a.run else ())
    for run in runs:
        have = q(con, "SELECT COUNT(*) AS n FROM pilot.run_steps WHERE run_id = ?", (run["run_id"],))[0]["n"]
        if have and not (a.force and a.run):
            print(f"{run['run_id']}: {have} steps already, skipped")
            continue
        if not run["trace_id"]:
            print(f"{run['run_id']}: no trace id, skipped")
            continue
        sp = spans(run["trace_id"])
        if not sp:
            print(f"{run['run_id']}: trace {run['trace_id']} not found in App Insights, skipped")
            continue
        props = q(con, "SELECT proposal_id, title, verdict, reason_codes, tag, impact_usd, received_at FROM pilot.proposals "
                       "WHERE run_id = ? ORDER BY received_at", (run["run_id"],))
        steps = build_steps(run, sp, props)
        print(f"{run['run_id']}: {len(steps)} steps from {len(sp)} spans, {len(props)} proposals")
        if a.dry_run:
            for i, s in enumerate(steps):
                print(f"  {i:>3} {s['tool']:<16} {(s['ms'] or 0):>7} ms  {s['summary'][:90]}  | {(s['detail'] or '')[:80]}")
            continue
        con.autocommit = False  # all steps of a run land together, or none
        try:
            cur = con.cursor()
            if have:
                cur.execute("DELETE FROM pilot.run_steps WHERE run_id = ?", (run["run_id"],))
            for i, s in enumerate(steps):
                cur.execute("INSERT INTO pilot.run_steps (run_id, seq, at, tool, summary, detail, n_rows, ms) VALUES (?,?,?,?,?,?,?,?)",
                            (run["run_id"], i, _dt(s["at"]), s["tool"][:64], s["summary"][:1000], s["detail"], s["n_rows"], s["ms"]))
            cur.close()
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.autocommit = True
    con.close()


if __name__ == "__main__":
    sys.exit(main())
