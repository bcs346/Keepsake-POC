"""Ask latency bench: where does the time go for a representative question set?

  python agents/scripts/bench_ask.py local [--qs T,S,D,M] [--repeat 1] [--tag baseline]
      Runs the Analyst in-process (same code as the hosted agent) against the HOSTED Verifier and the same models, timing
      every phase: model calls, Verifier hops (run_start / run_end / what_if / verify), kb_retrieve, SQL, Python.
  python agents/scripts/bench_ask.py hosted --agent keepsakes-analyst [--session reuse|new]
      Calls a hosted Analyst (Responses, non-streaming) with Foundry's x-ms-debug-latency headers: session start type,
      platform preprocessing, micro-VM setup, container readiness, container response.
Writes tests/out/bench_<mode>_<tag>.json and prints one line per run.
"""
import argparse, asyncio, json, os, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.join(os.path.dirname(__file__), "..")

QUESTIONS = {
    "T": ("trivial", "test"),
    "S": ("simple lookup", "What was Keepsakes COS in 2025 and 2026, with and without tariffs?"),
    "D": ("document", "What were the COP reduction goals set at the 10/12/26 kick-off? Cite the source document and page."),
    "M": ("multi-step SQL", "In the 2027 line, how much fixed-cost exposure came from quantities cut more than 10% after the cost sheet?"),
    # the most-asked questions in the app, asked in a discovery's thread (the web sends the same context prefix)
    "I": ("insight: SKUs", "Which SKUs drive this number?"),
    "W": ("insight: risks", "What could make this estimate wrong?"),
}
_INSIGHT = {}
for _g in (json.loads(l) for l in open(os.path.join(ROOT, "keepsakes", "data", "golden_v1.jsonl"), encoding="utf-8")):
    if _g["id"] in ("R1", "R2", "R3", "R4", "R5", "F1", "F2", "D1", "D2", "D3", "D4"):  # golden multi-step SQL + document questions
        QUESTIONS[_g["id"]] = ("golden " + _g["id"], _g["prompt"])


def _prompt(key):
    """Exactly the text the web app sends (api.ask.build_prompt), with the top discovery's context for insight questions."""
    q = QUESTIONS[key][1]
    sys.path.insert(0, os.path.join(ROOT, "web"))
    from api.ask import build_prompt
    if key not in ("I", "W"):
        return build_prompt(q, None)
    if not _INSIGHT:
        from keepsakes import db
        cols, rows = db.fetch("admin", "SELECT TOP 1 insight_id, title, claim, tag, known_id, act_year, n_skus, impact_usd, kpi_basis, "
                                       "lineage_json FROM pilot.insights WHERE tag = 'discovery' AND status <> 'rejected' ORDER BY impact_usd DESC")
        _INSIGHT.update(dict(zip(cols, rows[0])))
    ins = dict(_INSIGHT)
    if os.environ.get("KS_BENCH_NO_SIZING") == "1":
        ins["lineage_json"] = None  # the prompt as it was before the Sizer context
    return build_prompt(q, ins)


def _hosted_verifier_url():
    from keepsakes import config
    return f"{config.PROJECT_ENDPOINT}/agents/{config.VERIFIER_AGENT}/endpoint/protocols/invocations?api-version=v1"


_SPANS = None


def _span_exporter():
    """Model-call timing from MAF's own 'chat <model>' spans (in-memory, nothing leaves the machine)."""
    global _SPANS
    if _SPANS is None:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
        _SPANS = InMemorySpanExporter()
        tp = TracerProvider()
        tp.add_span_processor(SimpleSpanProcessor(_SPANS))
        trace.set_tracer_provider(tp)
        from keepsakes import tracing
        tracing.setup("keepsakes-bench")
    return _SPANS


async def run_local(key, text):
    spans = _span_exporter()
    spans.clear()
    from keepsakes import analyst, tools
    if not analyst._PRELOAD["text"]:
        analyst._refresh_preload()  # a warm container already has it; don't time the first fetch
    timings = {"model": [], "verifier": [], "kb_retrieve": [], "sql": [], "python": []}

    def timed(bucket, fn, label=None):
        def w(*a, **k):
            t0 = time.time()
            try:
                return fn(*a, **k)
            finally:
                timings[bucket].append((label(*a) if label else "", round((time.time() - t0) * 1000)))
        return w

    orig = {n: getattr(tools, n) for n in ("call_verifier", "kb_retrieve", "sql_query", "sql_describe", "python_run")}
    from keepsakes import llm
    per_call = []
    orig_add = llm.Ledger.add

    def add(self, model, tin, tout, cached=0):
        per_call.append((tin, cached, tout))
        return orig_add(self, model, tin, tout, cached)

    llm.Ledger.add = add
    tools.call_verifier = timed("verifier", orig["call_verifier"], lambda op, *a: op)
    tools.kb_retrieve = timed("kb_retrieve", orig["kb_retrieve"])
    tools.sql_query = timed("sql", orig["sql_query"])
    tools.sql_describe = timed("sql", orig["sql_describe"])
    tools.python_run = timed("python", orig["python_run"])
    try:
        t0 = time.time()
        res = await analyst.run(text)
        wall = round((time.time() - t0) * 1000)
    finally:
        for n, f in orig.items():
            setattr(tools, n, f)
        llm.Ledger.add = orig_add
    for sp in spans.get_finished_spans():
        if sp.name.startswith("chat "):
            timings["model"].append((sp.name[5:], round((sp.end_time - sp.start_time) / 1e6)))
    s = lambda b: sum(ms for _, ms in timings[b])  # noqa: E731
    ver_ops = {}
    for op, ms in timings["verifier"]:
        ver_ops.setdefault(op, []).append(ms)
    return {"q": key, "wall_ms": wall, "answer_s": res.get("seconds"), "model_n": len(timings["model"]), "model_ms": s("model"),
            "model_calls_ms": [ms for _, ms in timings["model"]], "calls_in_cached_out": per_call,
            "verifier_n": len(timings["verifier"]), "verifier_ms": s("verifier"), "verifier_ops": ver_ops,
            "kb_n": len(timings["kb_retrieve"]), "kb_ms": s("kb_retrieve"), "sql_n": len(timings["sql"]), "sql_ms": s("sql"),
            "py_ms": s("python"), "tool_calls": res["ledger"]["tool_calls"], "usd": res["ledger"]["usd"],
            "tokens_in": res["ledger"]["tokens_in"], "tokens_out": res["ledger"]["tokens_out"], "cached": res["ledger"]["cached"], "status": res["status"],
            "run_id": res["run_id"], "answer": (res["answer"] or "")[:1500]}


def run_hosted(agent, key, text, session_id=None):
    import urllib.error, urllib.request
    from azure.identity import AzureCliCredential
    from keepsakes import config
    url = f"{config.PROJECT_ENDPOINT}/agents/{agent}/endpoint/protocols/openai/responses?api-version=v1"
    body = {"input": text, "stream": False}
    if session_id:
        body["agent_session_id"] = session_id
    tok = AzureCliCredential().get_token("https://ai.azure.com/.default").token
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json",
                                          "x-ms-debug-latency-enabled": "true"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            data, hd, st = json.loads(r.read().decode()), dict(r.headers), r.status
    except urllib.error.HTTPError as e:
        data, hd, st = {"error": e.read().decode(errors="replace")[:500]}, dict(e.headers), e.code
    wall = round((time.time() - t0) * 1000)
    lat = {k.lower().replace("x-ms-debug-latency-", ""): v for k, v in hd.items() if k.lower().startswith("x-ms-debug-latency")}
    text_out = "\n".join(c.get("text", "") for o in data.get("output", []) or [] if o.get("type") == "message"
                         for c in o.get("content", []) or [])
    tools_used = [o.get("name") for o in data.get("output", []) or [] if o.get("type") == "function_call"]
    return {"q": key, "agent": agent, "http": st, "wall_ms": wall, **lat, "status": data.get("status"),
            "session": data.get("agent_session_id"), "tools": tools_used, "answer": text_out[:1500]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["local", "hosted"])
    ap.add_argument("--qs", default="T,S,D,M")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--agent", default="keepsakes-analyst")
    ap.add_argument("--session", choices=["new", "reuse"], default="new")
    ap.add_argument("--verifier", default="hosted", help="hosted | inproc | <url>")
    a = ap.parse_args()
    out = []
    if a.mode == "local":
        from keepsakes import config
        config.VERIFIER_URL = os.environ["KS_VERIFIER_URL"] = _hosted_verifier_url() if a.verifier == "hosted" else a.verifier

        async def go():
            for _ in range(a.repeat):
                for k in a.qs.split(","):
                    r = await run_local(k, _prompt(k))
                    out.append(r)
                    print(json.dumps({x: r[x] for x in r if x not in ("answer", "run_id")}), flush=True)
                    print("   ->", r["answer"][:200].replace("\n", " "), flush=True)
        asyncio.run(go())
    else:
        sid = None
        for _ in range(a.repeat):
            for k in a.qs.split(","):
                r = run_hosted(a.agent, k, _prompt(k), sid if a.session == "reuse" else None)
                sid = sid or r.get("session")
                out.append(r)
                print(json.dumps({x: r[x] for x in r if x != "answer"}), flush=True)
                print("   ->", r["answer"][:200].replace("\n", " "), flush=True)
    os.makedirs(os.path.join(ROOT, "tests", "out"), exist_ok=True)
    p = os.path.join(ROOT, "tests", "out", f"bench_{a.mode}_{a.tag}.json")
    json.dump(out, open(p, "w", encoding="utf-8"), indent=1, default=str)
    print("wrote", p)


if __name__ == "__main__":
    main()
