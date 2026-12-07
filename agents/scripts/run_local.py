"""Run the Analyst locally (Verifier in-process or over HTTP) and save the transcript.

  python agents/scripts/run_local.py "What share of 2026 COS is fixed cost?"
  python agents/scripts/run_local.py --model claude-opus-5-5 "HUNT lever=fixed_cost_amortization ..."
  set KS_VERIFIER_URL=http://localhost:8089/invocations to go through a local Verifier server instead of in-process.
"""
import argparse, asyncio, json, os, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("KS_VERIFIER_URL", "inproc")
if os.environ.get("KS_APPI_CS") and not os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
    os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = os.environ["KS_APPI_CS"]

from keepsakes import tracing  # noqa: E402

tracing.setup("keepsakes-analyst-local")
from keepsakes import analyst  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    t0 = time.time()
    res = asyncio.run(analyst.run(a.text, model=a.model))
    out = a.out or os.path.join(os.path.dirname(__file__), "..", "tests", "out", f"{res['run_id']}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(res, open(out, "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: res[k] for k in ("run_id", "trace_id", "status", "seconds")}, default=str))
    print("LEDGER", json.dumps({k: res["ledger"][k] for k in ("usd", "tool_calls", "tokens_in", "tokens_out", "cached", "stop_reason")}))
    print("VERDICTS", json.dumps([{k: v.get(k) for k in ("verdict", "reason_codes", "impact_usd", "tag")} for v in res["verdicts"]], default=str))
    print("ANSWER\n" + (res["answer"] or "")[:5000])
    try:
        from opentelemetry import trace
        trace.get_tracer_provider().force_flush(10000)
    except Exception:
        pass


if __name__ == "__main__":
    main()
