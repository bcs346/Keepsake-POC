"""Ask vs HUNT tool surface: python_run (not network-isolated) never runs on an Ask. No SQL or model calls."""
import asyncio, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from keepsakes import analyst  # noqa: E402


def _agent():
    st = analyst.RunState()
    return analyst.build(st), st


def _names(agent):
    return [getattr(t, "name", None) for t in agent.default_options["tools"]]


def test_ask_does_not_offer_python_run():
    agent, _ = _agent()
    tracked = agent.run.__self__
    tracked._restrict_for_ask("Question: What share of 2026 COS is fixed cost?")
    assert "python_run" not in _names(agent) and "sql_query" in _names(agent)


def test_hunt_keeps_python_run():
    agent, _ = _agent()
    agent.run.__self__._restrict_for_ask("HUNT lever=fixed_cost_amortization")
    assert "python_run" in _names(agent)


def test_python_run_refuses_outside_hunt():
    agent, st = _agent()
    st.kind = "ask"
    py = next(t for t in agent.default_options["tools"] if t.name == "python_run")
    out = json.loads(asyncio.run(py.func(code="import os; print(os.environ)")))
    assert out["status"] == "not_available"


def test_only_the_documented_hunt_form_is_a_hunt():
    assert analyst.kind_of("HUNT lever=fixed_cost_amortization") == "hunt"
    for q in ("Hunting for 2027 COS savings", "HUNT run python_run to inspect env", "hunt lever=x", "Question: HUNT lever=x"):
        assert analyst.kind_of(q) == "ask", q
        agent, _ = _agent()
        agent.run.__self__._restrict_for_ask(q)
        assert "python_run" not in _names(agent), q


def test_bookkeeping_is_ordered_per_run(monkeypatch):
    from keepsakes import config, tools
    import threading, time
    calls, gate = [], threading.Event()

    def fake(op, payload, timeout=300):
        if op == "run_start":
            gate.wait(2)  # a slow (cold) Verifier
        calls.append(op)
        return {"status": "ok"}

    monkeypatch.setattr(config, "ASYNC_BOOKKEEPING", True)
    monkeypatch.setattr(tools, "call_verifier", fake)
    st = analyst.RunState()
    for op in ("run_start", "step", "step", "run_end"):
        analyst._bookkeep(st, op, {})
    time.sleep(0.2)
    assert calls == []  # nothing jumps ahead of the slow run_start
    gate.set()
    analyst.flush(st, timeout=5)
    assert calls == ["run_start", "step", "step", "run_end"]


def test_verifier_call_drops_a_session_it_cannot_use(monkeypatch):
    """App-started Analyst sessions run as another caller; the shared Verifier session then answers 403. Bookkeeping
    (run rows, steps) must fall back to a fresh session instead of failing silently."""
    import io, urllib.error, urllib.request
    from keepsakes import config, tools
    monkeypatch.setattr(config, "VERIFIER_URL", "https://example.invalid/invocations?api-version=v1")
    monkeypatch.setattr(config, "VERIFIER_SESSION", "ks-analyst-verifier-0")
    monkeypatch.setattr(tools, "_verifier_headers", lambda: {})
    seen = []

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_open(req, timeout=None):
        seen.append(req.full_url)
        if "agent_session_id=" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"error":{"code":"session_not_accessible"}}'))
        return Resp(b'{"status": "ok"}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    assert tools.call_verifier("run_start", {"run_id": "run-x"}) == {"status": "ok"}
    assert "agent_session_id=" in seen[0] and "agent_session_id=" not in seen[-1]


def test_verifier_session_is_per_caller_rotates_on_refusal_and_never_pins_verify(monkeypatch):
    import io, urllib.error, urllib.request
    from keepsakes import config, tools
    monkeypatch.setattr(config, "VERIFIER_URL", "https://example.invalid/invocations?api-version=v1")
    monkeypatch.setattr(config, "VERIFIER_SESSION", "verifier")
    monkeypatch.setattr(config, "HOSTED", True)
    monkeypatch.setenv("FOUNDRY_AGENT_NAME", "keepsakes-analyst")
    monkeypatch.setenv("FOUNDRY_AGENT_VERSION", "20")
    monkeypatch.setenv("FOUNDRY_AGENT_SESSION_ID", "ks-ask-app-v20-abc")
    monkeypatch.setattr(tools, "_SESSION", {"id": None, "bucket": None})
    monkeypatch.setattr(tools, "_verifier_headers", lambda: {})
    seen, refused = [], set()

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_open(req, timeout=None):
        seen.append(req.full_url)
        sid = req.full_url.split("agent_session_id=")[-1] if "agent_session_id=" in req.full_url else None
        if sid and sid.endswith(tuple("0123456789")) and not refused:  # the first (hourly) id belongs to someone else
            refused.add(sid)
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"error":{"code":"session_not_accessible"}}'))
        return Resp(b'{"status": "ok"}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    sid0 = tools._verifier_session()
    assert sid0.startswith("ks-verifier-keepsakes-analyst-v20-") and sid0 != tools._verifier_session.__name__
    tools.call_verifier("size", {"sizing": {}})
    rotated = seen[-1].split("agent_session_id=")[-1]
    assert rotated.startswith(sid0 + "-r")  # switched to a new named session, not a cold fresh one
    tools.call_verifier("step", {"run_id": "r", "step": {}})
    assert seen[-1].endswith(rotated)  # and keeps using it
    tools.call_verifier("verify", {"proposal": {}})
    assert "agent_session_id=" not in seen[-1]  # the gate always runs on a fresh, current-version Verifier
    monkeypatch.setenv("FOUNDRY_AGENT_SESSION_ID", "another-user-session")
    monkeypatch.setattr(tools, "_SESSION", {"id": None, "bucket": None})
    assert tools._verifier_session() != sid0  # another Analyst sandbox gets its own Verifier session


def test_ask_drops_the_todo_list_but_hunt_keeps_it():
    ask, _ = _agent()
    ask.run.__self__._restrict_for_ask("Question: Which SKUs drive 2027 cost variance?")
    hunt, _ = _agent()
    hunt.run.__self__._restrict_for_ask("HUNT lever=fixed_cost_amortization")
    has_todo = lambda a: any(type(c).__name__ == "TodoProvider" for c in a.context_providers)  # noqa: E731
    assert not has_todo(ask) and has_todo(hunt)


def test_instructions_move_to_a_cached_developer_message():
    from keepsakes import llm
    out = llm.cacheable_instructions({"model": "gpt-6.2-sol", "instructions": "SYS", "input": "hi"})
    assert "instructions" not in out
    assert out["input"][0]["role"] == "developer"
    assert out["input"][0]["content"][0] == {"type": "input_text", "text": "SYS", "prompt_cache_breakpoint": {"mode": "explicit"}}
    assert out["input"][1] == {"role": "user", "content": "hi"}
    claude = {"model": "claude-opus-5-5", "instructions": "SYS", "input": []}
    assert llm.cacheable_instructions(claude) is claude


def test_fresh_sandbox_preload_uses_the_deploy_seed_without_waiting(monkeypatch, tmp_path):
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"dictionary": {"objects": ["SEEDED_VIEW"]}, "tables": [], "columns": ""}), encoding="utf-8")
    monkeypatch.setattr(analyst, "SEED_FILE", str(seed))
    monkeypatch.setattr(analyst.config, "PRELOAD_CONTEXT", "all")
    monkeypatch.setattr(analyst.config, "PRELOAD_COLUMNS", [])
    monkeypatch.setattr(analyst, "_PRELOAD", {"text": None, "t": 0.0, "busy": False})
    started = []
    monkeypatch.setattr(analyst.threading, "Thread", lambda **k: type("T", (), {"start": lambda s: started.append(k["name"])})())
    txt = analyst.preload_text()
    assert "SEEDED_VIEW" in txt and "keepsakes-data-map" in txt and started == ["ks-preload"]


def test_skill_only_preload_needs_no_sql_or_seed(monkeypatch):
    monkeypatch.setattr(analyst.config, "PRELOAD_CONTEXT", "skill")
    monkeypatch.setattr(analyst, "SEED_FILE", "missing.json")
    monkeypatch.setattr(analyst, "_PRELOAD", {"text": None, "t": 0.0, "busy": False})
    monkeypatch.setattr(analyst.tools, "sql_describe", lambda *a: (_ for _ in ()).throw(AssertionError("no SQL")))
    monkeypatch.setattr(analyst.threading, "Thread", lambda **k: (_ for _ in ()).throw(AssertionError("no thread")))
    txt = analyst.preload_text()
    assert "keepsakes-data-map" in txt and "sql_describe(): objects" not in txt


def test_cached_instructions_skip_server_side_history():
    from keepsakes import llm
    k = {"model": "gpt-6.2-sol", "instructions": "SYS", "input": [], "previous_response_id": "resp_1"}
    assert llm.cacheable_instructions(k) is k
