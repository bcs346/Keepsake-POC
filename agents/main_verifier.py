"""Hosted agent 2: keepsakes-verifier (Invocations protocol, typed JSON).

POST /invocations  {"op": "verify", "proposal": {...}}      -> verdict + reason codes (reviewer reasoning stays inside)
                   {"op": "size", "sizing": {...}}          -> deterministic what-if (Ask, widgets)
                   {"op": "run_start" | "run_end", ...}     -> pilot.runs bookkeeping for the Analyst
                   {"op": "insights", "limit": 20}          -> latest accepted insights
"""
import asyncio, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from keepsakes import tracing  # noqa: E402

tracing.setup("keepsakes-verifier")

from opentelemetry import context as otel_context, propagate, trace  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from azure.ai.agentserver.invocations import InvocationAgentServerHost  # noqa: E402

from keepsakes import db, store, verifier  # noqa: E402

tracer = trace.get_tracer("keepsakes.verifier")
app = InvocationAgentServerHost()


@app.invoke_handler
async def handle(request: Request):
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    op = data.get("op") or ("verify" if "proposal" in data else None)
    token = otel_context.attach(propagate.extract(dict(request.headers)))  # continue the Analyst's trace
    try:
        with tracer.start_as_current_span(f"verifier.op.{op}") as sp:
            sp.set_attribute("op", op or "")
            if op == "verify":
                return JSONResponse(await verifier.verify(data["proposal"], data.get("reviewer_model")))
            if op == "size":
                return JSONResponse(await asyncio.to_thread(verifier.size_only, data["sizing"]))
            if op == "run_start":
                await asyncio.to_thread(store.run_start, data["run_id"], data.get("kind", "ask"), data.get("model"), data.get("trace_id"))
                return JSONResponse({"status": "ok"})
            if op == "run_end":
                keys = ("run_id", "status", "tool_calls", "tokens_in", "tokens_out", "cost_usd", "stop_reason", "summary", "steps")
                await asyncio.to_thread(store.run_end, **{k: data.get(k) for k in keys})
                return JSONResponse({"status": "ok"})
            if op == "step":  # one live progress row while the Analyst works
                await asyncio.to_thread(store.save_steps, data["run_id"], [data["step"]])
                return JSONResponse({"status": "ok"})
            if op == "insights":
                cols, rows = await asyncio.to_thread(db.fetch, "verifier",
                    f"SELECT TOP {min(int(data.get('limit', 20)), 100)} insight_id, title, claim, lever, tag, impact_usd, impact_pts, "
                    "kpi_basis, confidence, n_skus, created_at, status FROM pilot.insights ORDER BY created_at DESC")
                return JSONResponse({"insights": [dict(zip(cols, [str(v) if v is not None and not isinstance(v, (int, float, str)) else v for v in r])) for r in rows]})
            if op == "ping":
                return JSONResponse({"status": "ok", "agent": os.environ.get("FOUNDRY_AGENT_NAME", "local")})
            return JSONResponse({"error": f"unknown op {op}"}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "error": f"{type(e).__name__}: {str(e)[:400]}"}, status_code=500)
    finally:
        otel_context.detach(token)


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "8088")))
