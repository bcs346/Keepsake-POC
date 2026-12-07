"""Ask proxy behavior with a fake Analyst and an in-memory stand-in for SQL (no model spend, no SQL reads or writes):
timeout, retry, the role boundary, threads (order, scope, sharing) and picking answers back up after a restart."""
import time

import pytest

from api import ask, config, foundry

INSIGHTS = {"ins-a": {"insight_id": "ins-a", "title": "A", "claim": "Claim A", "tag": "lead", "known_id": None, "act_year": 2028},
            "ins-b": {"insight_id": "ins-b", "title": "B", "claim": "Claim B", "tag": None, "known_id": None, "act_year": None}}


@pytest.fixture
def fake(monkeypatch):
    calls = {"create": [], "cancel": [], "inserts": [], "jobs": [], "shares": {}, "job_rows": [], "run": None, "steps": []}

    def execute(tier, q, p=()):
        calls["inserts"].append(p)
        if "pilot.ask_jobs" in q:
            calls["jobs"].append(p)
        if "pilot.ask_thread_shares" in q:
            calls["shares"][p[0]] = p[2]

    def one(tier, q, p=()):
        if "FROM pilot.insights" in q:
            return INSIGHTS.get(p[0])
        if "FROM pilot.ask_thread_shares" in q:
            return {"shared": calls["shares"][p[0]]} if p[0] in calls["shares"] else None
        if "FROM pilot.ask_jobs" in q:
            return next(({"thread_id": r["thread_id"]} for r in calls["job_rows"] if r["turn_id"] == p[0]), None)
        if "FROM pilot.runs" in q:
            return calls["run"]
        return None

    def dicts(tier, q, p=(), **kw):
        if "FROM pilot.ask_jobs" in q:
            return [r for r in calls["job_rows"] if r["thread_id"] == p[0]]
        if "FROM pilot.run_steps" in q:
            return [r for r in calls["steps"] if r["seq"] > p[1]]
        return []

    monkeypatch.setattr(config, "ASK_POLL_S", 0.1)
    monkeypatch.setattr(ask.sql, "execute", execute)
    monkeypatch.setattr(ask.sql, "one", one)
    monkeypatch.setattr(ask.sql, "dicts", dicts)
    monkeypatch.setattr(foundry, "analyst_cancel", lambda rid, sid=None: calls["cancel"].append(rid))
    monkeypatch.setattr(foundry, "agent_version", lambda agent: "9")
    return calls


USER = {"upn": "contract-test@keepsakes.invalid", "name": "t"}
OTHER = {"upn": "other-test@keepsakes.invalid", "name": "o"}
DONE = {"id": "resp-2", "status": "completed",
        "output": [{"type": "function_call"}, {"type": "message", "content": [{"type": "output_text", "text": "42 rows."}]}]}


def _wait(turn_id, s=10):
    end = time.time() + s
    while time.time() < end:
        v = ask.get(USER, turn_id)
        if v["final"]:
            return v
        time.sleep(0.05)
    raise AssertionError("turn never finished")


def test_timeout_cancels_and_logs(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 1.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: fake["create"].append(a) or {"id": "resp-1", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "in_progress"})
    v = ask.submit(USER, "slow question", user_role="finance")
    v = _wait(v["turn_id"])
    assert v["status"] == "timeout" and v["retry"].endswith("/retry") and v["poll"] is None
    assert fake["cancel"] == ["resp-1"]
    row = fake["inserts"][-1]
    assert row[7] == "timeout" and row[3] == "finance" and row[0] == v["turn_id"]


def test_transient_error_retries_then_answers(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    seq = [foundry.FoundryError(503, "busy"), DONE]

    def create(*a, **k):
        fake["create"].append(a)
        x = seq.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    monkeypatch.setattr(foundry, "analyst_create", create)
    v = _wait(ask.submit(USER, "q")["turn_id"])
    assert v["status"] == "ok" and v["answer"] == "42 rows." and v["attempt"] == 2
    assert len(fake["create"]) == 2 and fake["inserts"][-1][7] == "ok"


def test_failed_run_is_an_error_not_a_hang(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "r", "status": "failed", "error": {"message": "boom"}})
    v = _wait(ask.submit(USER, "q")["turn_id"])
    assert v["status"] == "error" and "boom" in v["error_detail"] and v["attempt"] == config.ASK_MAX_ATTEMPTS
    assert "boom" not in v["error"] and "another way" in v["error"]
    assert fake["inserts"][-1][7] == "error"


def test_retry_endpoint_reuses_question(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "r", "status": "failed", "error": {"message": "x"}})
    first = _wait(ask.submit(USER, "same question")["turn_id"])
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: DONE)
    second = _wait(ask.retry(USER, first["turn_id"])["turn_id"])
    assert second["status"] == "ok" and second["question"] == "same question"
    assert second["thread_id"] == first["thread_id"] and second["retry_of"] == first["turn_id"]


def test_ask_limits_per_user_and_hour(fake, monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 1.0)
    monkeypatch.setattr(config, "ASK_MAX_RUNNING_PER_USER", 1)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "r", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "in_progress"})
    other = {"upn": "limit-other@keepsakes.invalid", "name": "o"}
    first = ask.submit(other, "slow one")
    with pytest.raises(HTTPException) as e:
        ask.submit(other, "second while the first runs")
    assert e.value.status_code == 429 and e.value.detail["code"] == "too_many_running"
    _wait_for = time.time() + 10
    while not ask.get(other, first["turn_id"])["final"] and time.time() < _wait_for:
        time.sleep(0.05)
    monkeypatch.setattr(config, "ASK_MAX_PER_HOUR", 1)
    with pytest.raises(HTTPException) as e:
        ask.submit(other, "over the hourly cap")
    assert e.value.detail["code"] == "hourly_limit"


def test_insert_failure_is_reported_not_hidden(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: DONE)

    def boom(*a, **k):
        raise RuntimeError("sql down")

    monkeypatch.setattr(ask.sql, "execute", boom)
    v = _wait(ask.submit(USER, "q")["turn_id"])
    assert v["status"] == "ok" and v["final"] is True
    assert v["logged"] is False and "insert failed" in v["log_error"]


def test_execute_retries_once_on_dropped_connection(monkeypatch):
    from api import sql
    calls = []

    class Cur:
        def execute(self, *a):
            calls.append(a)
            if len(calls) == 1:
                raise RuntimeError("[08S01] Communication link failure")

        def close(self):
            pass

    class Con:
        timeout = 0

        def cursor(self):
            return Cur()

        def close(self):
            pass

    monkeypatch.setattr(sql, "_connect", lambda: Con())
    monkeypatch.setattr(sql, "_pools", {})
    sql.execute("app", "INSERT INTO x VALUES (?)", (1,))
    assert len(calls) == 2
    calls.clear()

    class Bad(Cur):
        def execute(self, *a):
            calls.append(a)
            raise RuntimeError("permission denied")

    monkeypatch.setattr(Con, "cursor", lambda self: Bad())
    with pytest.raises(RuntimeError, match="permission"):
        sql.execute("app", "INSERT INTO x VALUES (?)", (1,))
    assert len(calls) == 1  # non-transient errors are not retried


def test_answer_is_the_final_message_only(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    resp = {"id": "resp-m", "status": "completed", "output": [
        {"type": "message", "content": [{"type": "output_text", "text": "I'll verify the calculation."}]},
        {"type": "function_call"}, {"type": "function_call_output"},
        {"type": "message", "content": [{"type": "output_text", "text": "I'll check the kickoff deck."}]},
        {"type": "function_call"}, {"type": "function_call_output"},
        {"type": "message", "content": [{"type": "output_text", "text": "Estimated $1.2M across 40 SKUs."}]}]}
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: resp)
    v = _wait(ask.submit(USER, "q")["turn_id"])
    assert v["answer"] == "Estimated $1.2M across 40 SKUs."
    assert v["interim"] == "I'll verify the calculation.\n\nI'll check the kickoff deck."
    assert fake["inserts"][-1][6] == "Estimated $1.2M across 40 SKUs."  # pilot.ask_turns.answer
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: DONE)
    single = _wait(ask.submit(USER, "q2")["turn_id"])
    assert single["answer"] == "42 rows." and single["interim"] is None


def test_follow_up_waits_for_the_answer_above_and_chains(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    gate = {"open": False}
    seen = []

    def create(prompt, prev=None, tp=None, session_id=None):
        seen.append((prompt, prev, session_id))
        return {"id": f"resp-{len(seen)}", "status": "in_progress"}

    def get(rid, sid=None):
        if rid == "resp-1" and not gate["open"]:
            return {"id": rid, "status": "in_progress"}
        return {**DONE, "id": rid}

    monkeypatch.setattr(foundry, "analyst_create", create)
    monkeypatch.setattr(foundry, "analyst_get", get)
    first = ask.submit(USER, "first", insight_id="ins-a")
    second = ask.submit(USER, "second", conversation_id=first["thread_id"], insight_id="ins-b")
    time.sleep(0.4)
    assert ask.get(USER, second["turn_id"])["phase"] == "waiting" and len(seen) == 1
    gate["open"] = True
    second = _wait(second["turn_id"])
    assert second["status"] == "ok" and seen[1][1] == "resp-1"  # chained from the answer above
    assert "ins-a" in seen[1][0] and "ins-b" not in seen[1][0] and second["insight_id"] == "ins-a"  # the thread's scope wins
    assert sorted(j[1] for j in fake["jobs"]) == [0, 0, 1, 1]  # each question accepted, then each agent response
    assert seen[0][2] == seen[1][2] == ask.agent_session(USER["upn"], first["thread_id"])  # one warm session per user
    assert seen[0][2].startswith("ks-ask-") and USER["upn"] not in seen[0][2]


def _two_turns(monkeypatch, create, between=lambda: None):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", create)
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {**DONE, "id": rid})
    first = _wait(ask.submit(USER, "Which SKUs drive this?")["turn_id"])
    assert first["status"] == "ok"
    between()
    return _wait(ask.submit(USER, "And in 2025?", conversation_id=first["thread_id"])["turn_id"])


def test_follow_up_after_a_redeploy_carries_the_thread_instead_of_a_dead_previous_response(fake, monkeypatch):
    """Foundry only chains previous_response_id inside the session that made it; the session id carries the Analyst
    version, so after a redeploy the follow-up must not send it (it failed with 'Cannot find an existing agent session')."""
    seen = []

    def create(prompt, prev=None, tp=None, session_id=None):
        seen.append((prompt, prev, session_id))
        return {"id": f"resp-{len(seen)}", "status": "in_progress"}

    second = _two_turns(monkeypatch, create, lambda: monkeypatch.setattr(foundry, "agent_version", lambda agent: "10"))
    assert second["status"] == "ok" and len(seen) == 2
    prompt, prev, sid = seen[1]
    assert prev is None and "-v10-" in sid and "-v9-" in seen[0][2]
    assert prompt.startswith("[Earlier in this conversation") and "Which SKUs drive this?" in prompt and "42 rows." in prompt
    assert prompt.endswith("Question: And in 2025?")


def test_follow_up_whose_previous_response_fails_in_foundry_is_asked_again_with_a_recap(fake, monkeypatch):
    """Same session id, but Foundry still can't find the session for previous_response_id: the response is created, then
    fails. One more attempt without it (on top of the normal attempts), with the thread as a recap, and unique job rows."""
    monkeypatch.setattr(config, "ASK_MAX_ATTEMPTS", 1)
    seen = []

    def create(prompt, prev=None, tp=None, session_id=None):
        seen.append((prompt, prev))
        rid = f"resp-{len(seen)}"
        if prev:
            return {"id": rid, "status": "failed",
                    "error": {"message": f"Cannot find an existing agent session for previous_response_id={prev}."}}
        return {"id": rid, "status": "in_progress"}

    second = _two_turns(monkeypatch, create)
    assert second["status"] == "ok" and second["answer"] == "42 rows."
    assert [p for _, p in seen] == [None, "resp-1", None]
    assert "Which SKUs drive this?" in seen[2][0] and seen[2][0].endswith("Question: And in 2025?")
    attempts = [j[1] for j in fake["jobs"] if j[0] == second["turn_id"]]
    assert attempts == sorted(set(attempts)) == [0, 1, 2]


def test_only_the_owner_asks_and_shared_threads_are_readable(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: DONE)
    v = _wait(ask.submit(USER, "mine")["turn_id"])
    tid = v["thread_id"]
    with pytest.raises(ask.HTTPException) as e:
        ask.submit(OTHER, "theirs", conversation_id=tid)
    assert e.value.status_code == 404
    with pytest.raises(ask.HTTPException):
        ask.thread(OTHER, tid)
    with pytest.raises(ask.HTTPException) as e:
        ask.share(OTHER, tid, True)
    assert e.value.status_code == 404
    assert ask.share(USER, tid, True)["share_url"] == f"/#/threads/{tid}"
    seen = ask.thread(OTHER, tid)
    assert seen["mine"] is False and seen["owner"] == USER["upn"] and seen["shared"] is True
    assert ask.get(OTHER, v["turn_id"])["answer"] == "42 rows."
    with pytest.raises(ask.HTTPException):
        ask.retry(OTHER, v["turn_id"])
    ask.share(USER, tid, False)
    with pytest.raises(ask.HTTPException):
        ask.thread(OTHER, tid)


def test_restart_picks_the_answer_back_up(fake, monkeypatch):
    """A turn the process forgot (restart) is adopted from pilot.ask_jobs on the next read; no new agent call."""
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    created = []
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: created.append(a) or DONE)
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {**DONE, "id": rid} if sid == "sess-9" else {"status": "failed"})
    now = ask._now()
    base = {"thread_id": "conv-restart-1", "user_role": "finance", "insight_id": None, "retry_of": None,
            "trace_id": "a" * 32, "agent": "keepsakes-analyst", "created_at": now}
    fake["job_rows"] += [{**base, "turn_id": "turn-r1", "attempt": 0, "question": "q?", "response_id": None, "agent_session_id": None},
                         {**base, "turn_id": "turn-r1", "attempt": 1, "question": None, "response_id": "resp-9", "agent_session_id": "sess-9"}]
    v = _wait("turn-r1")
    assert v["status"] == "ok" and v["answer"] == "42 rows." and v["response_id"] == "resp-9" and not created
    assert fake["inserts"][-1][0] == "turn-r1" and fake["inserts"][-1][3] == "finance"  # ask_turns row
    old = "2020-01-01T00:00:00Z"
    fake["job_rows"] += [{**base, "thread_id": "conv-restart-2", "created_at": old, "turn_id": "turn-r2", "attempt": 0,
                          "question": "lost?", "response_id": None, "agent_session_id": None}]
    lost = _wait("turn-r2")
    assert lost["status"] == "error" and lost["retry"] and not created


def test_live_steps_are_only_what_the_run_reported(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    gate = {"open": False}
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "resp-s", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: DONE if gate["open"] else {"id": rid, "status": "in_progress"})
    v = ask.submit(USER, "q")
    time.sleep(0.5)
    assert ask.get(USER, v["turn_id"])["steps_live"] == []  # nothing reported yet: no steps shown
    fake["run"] = {"run_id": "run-s", "analyst_model": "m"}
    fake["steps"] += [{"seq": 1, "tool": "kb_retrieve", "summary": "Searched the strategy documents: x", "n_rows": None, "ms": 900},
                      {"seq": 2, "tool": "sql_query", "summary": "Queried the data: y", "n_rows": 12, "ms": 300}]
    end = time.time() + 5
    while time.time() < end and len(ask.get(USER, v["turn_id"])["steps_live"]) < 2:
        time.sleep(0.1)
    live = ask.get(USER, v["turn_id"])
    assert [s["tool"] for s in live["steps_live"]] == ["kb_retrieve", "sql_query"] and live["run_id"] == "run-s"
    assert all("detail" not in s for s in live["steps_live"])  # no SQL text leaves the server here
    gate["open"] = True
    assert _wait(v["turn_id"])["steps_live"] is None  # finished: "How it got this answer" reads steps_url instead


def test_prewarm_is_throttled_and_never_a_turn(fake, monkeypatch):
    warmed = []
    monkeypatch.setattr(ask, "_agent_warm", lambda sid: warmed.append(sid) or True)
    u = {"upn": "warm-test@keepsakes.invalid", "name": "w"}
    assert ask.warm(u) == {"warm": "started"}
    assert ask.warm(u) == {"warm": "recent"}
    time.sleep(0.2)
    assert warmed == [ask.agent_session(u["upn"], None)] and not fake["inserts"]
    with ask._lock:
        ask._warmed.clear()
    monkeypatch.setattr(ask, "_agent_warm", lambda sid: False)  # no warm call available: don't hold the throttle
    assert ask.warm(u) == {"warm": "started"}
    time.sleep(0.2)
    assert ask.warm(u) == {"warm": "started"}


def test_prompt_has_context_but_no_role():
    ins = {"insight_id": "ins-x", "title": "T", "claim": "C", "tag": "lead", "known_id": None, "act_year": 2028}
    p = ask.build_prompt("What next?", ins)
    assert "ins-x" in p and "Claim: C" in p and "Act-year: 2028" in p and p.endswith("Question: What next?")
    assert ask.build_prompt("plain", None) == "Question: plain"
    assert not ask.build_prompt("HUNT fixed cost", None).upper().startswith("HUNT")  # the app can't start an investigation
    assert ask.build_prompt("HUNT lever=x", None).startswith("Question: ")
    import inspect
    assert "role" not in inspect.signature(ask.build_prompt).parameters


def test_insight_prompt_carries_sizer_lineage_without_sql():
    import json
    lin = {"view": "v_cohort_cos_explorer", "method": "gap_to_peer", "filters": {"licensed": 1}, "season_year": [2026],
           "sql": "SELECT secret FROM x", "run_id": "run-9", "top_skus": [{"sku": f"QX{i}", "usd": 1.234} for i in range(12)]}
    ins = {"insight_id": "ins-x", "title": "T", "claim": "C", "n_skus": 89, "impact_usd": 1234.6, "kpi_basis": "wholesale",
           "lineage_json": json.dumps(lin)}
    p = ask.build_prompt("Which SKUs drive this number?", ins)
    assert "v_cohort_cos_explorer" in p and '"n_skus":89' in p and '"impact_usd":1235' in p and "QX9" in p
    assert "QX10" not in p and "SELECT" not in p and "run-9" not in p and p.endswith("Question: Which SKUs drive this number?")
    assert "Sizer" not in ask.build_prompt("q", {**ins, "lineage_json": "not json"})


def test_lineage_guard():
    from api import guard
    v, w = guard.split_lineage("SELECT COUNT(*) AS n FROM dbo.[v_cohort_cos_explorer] WHERE [season_year] IN (?) AND [x] = ?")
    assert v == "v_cohort_cos_explorer" and w.count("?") == 2
    for bad in ("DELETE FROM dbo.[v_cohort_cos_explorer]",
                "SELECT 1 FROM dbo.[v_cohort_cos_explorer] WHERE 1=1; DROP TABLE x",
                "SELECT 1 FROM dbo.[dim_sku_year] WHERE 1=1",
                "SELECT 1 FROM dbo.[v_cohort_cos_explorer] WHERE 1=1 UNION SELECT name FROM sys.tables",
                "SELECT 1 FROM dbo.[v_cohort_cos_explorer] WHERE EXEC('x') = 1"):
        with pytest.raises(guard.Rejected):
            guard.split_lineage(bad)


def test_lead_counts_the_wait_before_the_server_accepted(fake, monkeypatch):
    now = 1_800_000_000.0
    assert ask.lead_of(now * 1000 - 31_500, now) == 31.5   # a cold app start held the request ~30 s
    assert ask.lead_of(now * 1000 + 5_000, now) == 0.0     # browser clock ahead: ignored
    assert ask.lead_of(now * 1000 - 600_000, now) == 0.0   # implausible: ignored
    assert ask.lead_of(None, now) == 0.0
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "resp-1", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "in_progress"})
    v = ask.submit(USER, "cold start", sent_at=(time.time() - 30) * 1000)
    time.sleep(0.3)
    v = ask.get(USER, v["turn_id"])
    assert 30 <= v["elapsed_s"] < 33  # the clock includes the 30 s before the server got it, so a refresh shows it
    ask.cancel(USER, v["turn_id"])
    v = _wait(v["turn_id"])
    assert fake["inserts"][-1][8] >= 30_000  # latency_ms is what the person waited


def test_cancel_running_turn_cancels_the_agent_response(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: {"id": "resp-9", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "in_progress"})
    v = ask.submit(USER, "long question")
    time.sleep(0.2)
    c = ask.cancel(USER, v["turn_id"])
    assert c["phase"] == "cancelled" and c["cancel"] is None
    v = _wait(v["turn_id"])
    assert v["status"] == "cancelled" and v["error"] == "You cancelled this question." and v["retry"].endswith("/retry")
    assert fake["cancel"] == ["resp-9"]
    assert fake["inserts"][-1][7] == "cancelled"
    with pytest.raises(Exception):
        ask.cancel(OTHER, v["turn_id"])


def test_cancel_waiting_turn_never_starts_and_frees_the_thread(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    state = {"first": "in_progress"}
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: fake["create"].append(a) or {"id": f"resp-{len(fake['create'])}", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: DONE if (rid == "resp-1" and state["first"] == "done") else {"id": rid, "status": "in_progress"})
    a = ask.submit(USER, "first")
    b = ask.submit(USER, "second", conversation_id=a["thread_id"])
    assert ask.get(USER, b["turn_id"])["phase"] == "waiting"
    v = ask.cancel(USER, b["turn_id"])
    assert v["final"] and v["status"] == "cancelled"
    state["first"] = "done"
    assert _wait(a["turn_id"])["status"] == "ok"
    assert len(fake["create"]) == 1  # the cancelled follow-up never reached the Analyst


def test_cancel_after_the_answer_arrived_changes_nothing(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: DONE)
    gate = __import__("threading").Event()
    real_finish = ask._finish
    monkeypatch.setattr(ask, "_finish", lambda t: (gate.wait(2), real_finish(t)))  # hold the window before final
    v = ask.submit(USER, "quick")
    time.sleep(0.3)
    c = ask.cancel(USER, v["turn_id"])  # answered (status ok) but not yet logged
    assert c["status"] == "ok" and c["phase"] == "done"
    gate.set()
    v = _wait(v["turn_id"])
    assert v["status"] == "ok" and v["phase"] == "done" and not fake["cancel"]


def test_submit_response_already_shows_the_lead(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    started = __import__("threading").Event()
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: (started.wait(2), {"id": "resp-1", "status": "in_progress"})[1])
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "in_progress"})
    monkeypatch.setattr(ask._pool, "submit", lambda fn, *a: None)  # the worker hasn't picked it up yet
    v = ask.submit(USER, "cold app", sent_at=(time.time() - 25) * 1000)
    assert 25 <= v["elapsed_s"] < 27


def test_cancel_while_the_agent_request_is_in_flight_wins_over_its_error(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    go = __import__("threading").Event()

    def create(*a, **k):
        go.wait(2)
        raise foundry.FoundryError(400, "bad request")

    monkeypatch.setattr(foundry, "analyst_create", create)
    v = ask.submit(USER, "in flight")
    time.sleep(0.2)
    with ask._lock:
        ask._turns[v["turn_id"]]["cancel"] = True  # cancel() arrives during the POST
    go.set()
    v = _wait(v["turn_id"])
    assert v["status"] == "cancelled"


def test_a_cancelled_response_is_not_rerun_after_a_restart(fake, monkeypatch):
    monkeypatch.setattr(config, "ASK_TIMEOUT_S", 30.0)
    monkeypatch.setattr(foundry, "analyst_create", lambda *a, **k: fake["create"].append(a) or {"id": "resp-2", "status": "in_progress"})
    monkeypatch.setattr(foundry, "analyst_get", lambda rid, sid=None: {"id": rid, "status": "cancelled"})
    v = ask.submit(USER, "cancelled elsewhere")
    v = _wait(v["turn_id"])
    assert v["status"] == "cancelled" and len(fake["create"]) == 1


def test_steps_of_a_run_that_landed_after_the_answer_are_still_the_askers(fake, monkeypatch):
    from api import insights
    run = {"run_id": "run-late-1", "kind": "ask", "analyst_model": "m", "started_at": None, "ended_at": None, "status": "completed",
           "tool_calls": 0, "cost_usd": 0, "stop_reason": None, "trace_id": "t" * 32}
    turns = [{"turn_id": "turn-x", "user_upn": USER["upn"], "run_id": None, "trace_id": "t" * 32}]  # logged before the run row

    def one(tier, q, p=()):
        if "FROM pilot.runs WHERE run_id" in q:
            return run if p[0] == run["run_id"] else None
        if "FROM pilot.ask_turns WHERE (run_id" in q:
            return {"ok": 1} if any((r["run_id"] == p[0] or (r["run_id"] is None and r["trace_id"] == p[1])) and r["user_upn"] == p[2]
                                    for r in turns) else None
        return None

    monkeypatch.setattr(insights.sql, "one", one)
    monkeypatch.setattr(insights.sql, "dicts", lambda *a, **k: [])
    assert insights.steps("run-late-1", None, USER["upn"])["run"]["run_id"] == "run-late-1"
    with pytest.raises(Exception):
        insights.steps("run-late-1", None, OTHER["upn"])  # still nobody else's
