"""Ask: threads of questions to the hosted keepsakes-analyst (Responses, background mode), honest progress, timeout + retry.

A thread (thread_id = conversation_id) is general or about one insight; every turn in an insight thread sends that
insight's context. Only the owner asks in a thread; the owner can share it read-only with every signed-in tester.

POST creates a turn and returns at once; a worker thread drives the agent response and the client polls the turn. Turns
in one thread run one at a time: a follow-up waits for the answer above it, so it can chain from it.

Answers outlive the browser and the app process. The accepted question and each agent response id are inserted into
pilot.ask_jobs before the worker waits on them; the agent runs as a Foundry background response. After a restart, the
next read of that turn or its thread adopts the job and picks the response back up. Phases are only what we observe:
request sent, Foundry queued / in progress, the Analyst's pilot.runs row exists, answered. Every finished turn (ok,
timeout, error) is inserted into pilot.ask_turns.

The user's role is stored on the ask_turns/ask_jobs rows only. The prompt is the question plus, in an insight thread,
that insight's title and claim. Nothing else from the user or the reviewer goes to the Analyst.
"""
import concurrent.futures, hashlib, itertools, logging, re, threading, time, uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from . import config, foundry, sql, telemetry

log = logging.getLogger("keepsakes.web")

PHASES = {
    "waiting": "Waiting for the answer above",
    "sending": "Sending your question to the Analyst",
    "queued": "Waiting for the Analyst to start",
    "thinking": "The Analyst is working on it",
    "analyzing": "Analysis started",
    "retrying": "That attempt failed, trying again",
    "done": "Answered",
    "timeout": "No answer in time",
    "error": "The Analyst couldn't answer",
    "cancelled": "Cancelled",
}
LEAD_MAX_S = 120  # most of the wait before the request reaches us that we'll count (a cold app start is ~30 s)

_turns: dict = {}
_threads: dict = {}
_warmed: dict = {}  # agent session id -> last time it was used or warmed
_lock = threading.Lock()
_seq = itertools.count()
_pool = concurrent.futures.ThreadPoolExecutor(max_workers=config.ASK_WORKERS, thread_name_prefix="ask")
TTL_S = 3600
TITLE_MAX = 120


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _epoch(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return time.time()


def _new_id(prefix):
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:10]}"


def _title(q):
    # Thread titles read as plain words: markup-like tags are dropped here only (the stored question keeps them).
    q = " ".join(re.sub(r"</?[A-Za-z][^<>]{0,200}>", " ", q).split()) or "Question"
    if len(q) <= TITLE_MAX:
        return q
    cut = q[:TITLE_MAX - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut[TITLE_MAX // 2:] else cut).rstrip(" ,.;:") + "…"


def _nf(message="No such thread."):
    return HTTPException(404, detail={"code": "not_found", "message": message})


# ------------------------------------------------------------------ the answering agent
# The one place that talks to the agent. A routing change (e.g. a lighter chat agent in front of the Analyst) slots in
# here; each job row stores the agent name, so a restarted app polls the agent that owns the response.
def _agent_start(prompt, prev, traceparent, session_id=None):
    return config.ANALYST_AGENT, foundry.analyst_create(prompt, prev, traceparent, session_id=session_id)


def agent_session(upn, thread_id):
    """The Foundry agent session an Ask runs in. Reusing one keeps the Analyst's sandbox warm, which is most of a short
    answer's wait. One per user and Analyst version (a session stays on the version it started on); the hash keeps the
    UPN out of Foundry."""
    return f"ks-ask-{foundry.caller_tag()}-v{foundry.agent_version(config.ANALYST_AGENT)}-" + hashlib.sha256(upn.encode("utf-8")).hexdigest()[:24]


def _agent_warm(session_id):
    """Start the agent's sandbox for this session before the user's first question: no model call, no run, no turn."""
    return foundry.analyst_session_start(session_id)


def _agent_get(t):
    return foundry.analyst_get(t["response_id"], t["session_id"])


def _agent_cancel(t):
    foundry.analyst_cancel(t["response_id"], t["session_id"])


# ------------------------------------------------------------------ prompt
def build_prompt(question: str, insight: dict | None) -> str:
    """The only text that reaches the Analyst. No role, no user identity, no reviewer critique. Always starts the
    question with "Question: ", so an Ask can never start a HUNT. In an insight thread it also carries how the Sizer
    computed the finding's number (view, method, filters, seasons, biggest SKUs), so a question like "Which SKUs drive
    this number?" starts from the finding's own group instead of rebuilding it over several model rounds."""
    if not insight:
        return f"Question: {question}"  # never starts with HUNT: the app can't start an investigation run
    bits = [f'insight {insight["insight_id"]}: "{insight["title"]}"', f'Claim: {insight["claim"]}']
    if insight.get("tag"):
        bits.append(f'Tag: {insight["tag"]}' + (f' (known finding {insight["known_id"]})' if insight.get("known_id") else ""))
    if insight.get("act_year"):
        bits.append(f'Act-year: {insight["act_year"]}')
    sizing = _sizing_ctx(insight)
    return ("[Context from the Keepsake IQ app: the person asking is looking at " + ". ".join(bits) + "]\n\n"
            + (f"[How the Sizer computed this finding's number: {sizing}]\n\n" if sizing else "")
            + f"Question: {question}")


def _sizing_ctx(insight: dict) -> str:
    """Compact Sizer lineage (pilot.insights.lineage_json): no SQL text, no reviewer output, no run ids."""
    import json
    try:
        lin = json.loads(insight.get("lineage_json") or "{}")
    except (TypeError, ValueError):
        return ""
    if not lin.get("view"):
        return ""
    out = {k: lin.get(k) for k in ("view", "method", "params", "filters", "season_year") if lin.get(k) not in (None, [], {})}
    if insight.get("n_skus") is not None:
        out["n_skus"] = insight["n_skus"]
    if insight.get("impact_usd") is not None:
        out["impact_usd"] = round(float(insight["impact_usd"]))
    if insight.get("kpi_basis"):
        out["basis"] = insight["kpi_basis"]
    top = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()} for s in (lin.get("top_skus") or [])[:10]
           if isinstance(s, dict)]
    if top:
        out["top_skus"] = top
    return json.dumps(out, default=str, separators=(",", ":"))[:3000]


def _insight_ctx(insight_id):
    if not insight_id:
        return None
    r = sql.one("app", "SELECT insight_id, title, claim, tag, known_id, act_year, n_skus, impact_usd, kpi_basis, lineage_json "
                       "FROM pilot.insights WHERE insight_id = ?", (insight_id,))
    if not r:
        raise HTTPException(404, detail={"code": "not_found", "message": "No such insight."})
    return r


# ------------------------------------------------------------------ threads
def _thread(thread_id):
    """Thread metadata from memory, pilot.ask_threads, or (conversations from before threads) the first ask_turns row."""
    with _lock:
        th = _threads.get(thread_id)
    if th:
        return th
    r = sql.one("app", "SELECT thread_id, created_at, user_upn, user_name, insight_id, title FROM pilot.ask_threads "
                       "WHERE thread_id = ?", (thread_id,))
    if not r:
        r = sql.one("app", "SELECT TOP 1 conversation_id AS thread_id, created_at, user_upn, NULL AS user_name, insight_id, "
                           "question AS title FROM pilot.ask_turns WHERE conversation_id = ? ORDER BY created_at", (thread_id,))
        if r:
            r = {**r, "title": _title(r["title"] or ""), "legacy": True}
    if not r:
        return None
    with _lock:
        return _threads.setdefault(thread_id, r)


def _new_thread(user, question, insight_id):
    th = {"thread_id": _new_id("conv"), "created_at": _now(), "user_upn": user["upn"], "user_name": user.get("name"),
          "insight_id": insight_id, "title": _title(question)}
    try:
        sql.execute("app", "INSERT INTO pilot.ask_threads (thread_id, user_upn, user_name, insight_id, title) VALUES (?,?,?,?,?)",
                    (th["thread_id"], th["user_upn"], (th["user_name"] or "")[:200] or None, insight_id, th["title"][:200]))
    except Exception:  # noqa: BLE001  the question still gets answered; the thread just won't be listed after a restart
        log.exception("ask_threads insert failed")
        th["persisted"] = False
    with _lock:
        _threads[th["thread_id"]] = th
    return th


def _shared(thread_id):
    r = sql.one("app", "SELECT TOP 1 shared FROM pilot.ask_thread_shares WHERE thread_id = ? ORDER BY share_id DESC", (thread_id,))
    return bool(r and r["shared"])


def _readable(user, thread_id):
    """(thread, mine). Owners read their threads; anyone signed in reads a shared one. Everything else is a 404."""
    if not (isinstance(thread_id, str) and 3 <= len(thread_id) <= 64):
        raise _nf()
    th = _thread(thread_id)
    if not th:
        raise _nf()
    mine = th["user_upn"] == user["upn"]
    if not mine and not _shared(thread_id):
        raise _nf("No such thread, or it isn't shared.")
    return th, mine


def _owner_label(th):
    n = (th.get("user_name") or "").strip()
    return n if " " in n else th["user_upn"]


# ------------------------------------------------------------------ turns
def _log_job(t, attempt, question=None):
    try:
        sql.execute("app", "INSERT INTO pilot.ask_jobs (turn_id, attempt, thread_id, user_upn, user_role, insight_id, question, "
                           "retry_of, trace_id, agent, response_id, agent_session_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t["turn_id"], attempt, t["conversation_id"], t["user_upn"], t["user_role"], t["insight_id"], question,
                     t["retry_of"], t["trace_id"], t["agent"], (t["response_id"] or "")[:128] or None,
                     (t["session_id"] or "")[:200] or None))
    except Exception:  # noqa: BLE001  the answer still arrives while this process lives; it just can't survive a restart
        log.exception("ask_jobs insert failed")
        _set(t, resumable=False)


def _turn(user_upn, thread_id, question, user_role, insight_id, retry_of=None, turn_id=None, created_at=None, trace_id=None):
    turn_id = turn_id or _new_id("turn")
    return {"turn_id": turn_id, "conversation_id": thread_id, "user_upn": user_upn, "user_role": user_role,
            "insight_id": insight_id, "question": question, "status": "running", "phase": "waiting", "attempt": 0,
            "t0": None, "created_at": created_at or _now(), "trace_id": trace_id or telemetry.hex_id("trace:" + turn_id, 32),
            "span_id": telemetry.hex_id(turn_id, 16), "response_id": None, "session_id": None, "agent": None, "run_id": None,
            "model": None, "answer": None, "error": None, "latency_ms": None, "logged": False, "log_error": None,
            "final": False, "retry_of": retry_of, "ended": None, "resumable": True, "seq": next(_seq), "started": False,
            "lead_s": 0.0, "cancel": False}


def _prev_response(conversation_id, upn, turn_id=None):
    """(response_id, agent_session_id) of the thread's last good answer. Foundry only chains previous_response_id inside
    the agent session that produced it, so the caller needs both."""
    with _lock:
        mine = [t for t in _turns.values() if t["conversation_id"] == conversation_id and t["status"] == "ok"
                and t["user_upn"] == upn and t.get("response_id") and t["turn_id"] != turn_id]
    if mine:
        last = max(mine, key=lambda t: t["created_at"])
        return last["response_id"], last.get("session_id")
    r = sql.one("app", "SELECT TOP 1 a.response_id, j.agent_session_id FROM pilot.ask_turns a "
                       "LEFT JOIN pilot.ask_jobs j ON j.turn_id = a.turn_id AND j.response_id = a.response_id "
                       "WHERE a.conversation_id = ? AND a.user_upn = ? AND a.status = 'ok' "
                       "AND a.response_id IS NOT NULL ORDER BY a.created_at DESC", (conversation_id, upn))
    return (r["response_id"], r.get("agent_session_id")) if r else (None, None)


# Foundry's message when previous_response_id belongs to another agent session (measured 12/03 on keepsakes-analyst v25:
# same session, even after :stop, chains fine; another session or none fails the response with this).
STALE_PREV = "Cannot find an existing agent session for previous_response_id"
RECAP_TURNS, RECAP_Q, RECAP_A = 3, 300, 900


def _recap(conversation_id, upn, turn_id) -> str:
    """The thread's last few questions and answers as text, for a follow-up that can't chain previous_response_id
    (the Analyst moved to a new session, e.g. after a redeploy). Answers only, clipped; nothing the user didn't see."""
    rows = {}
    try:
        for r in sql.dicts("app", f"SELECT TOP {RECAP_TURNS} turn_id, question, answer, created_at FROM pilot.ask_turns "
                                  "WHERE conversation_id = ? AND user_upn = ? AND status = 'ok' ORDER BY created_at DESC",
                           (conversation_id, upn)):
            rows[r["turn_id"]] = r
    except Exception:  # noqa: BLE001  the in-memory turns below still help
        log.exception("ask recap read failed")
    with _lock:
        for t in _turns.values():
            if t["conversation_id"] == conversation_id and t["user_upn"] == upn and t["status"] == "ok" and t["turn_id"] != turn_id:
                rows[t["turn_id"]] = {"question": t["question"], "answer": t["answer"], "created_at": t["created_at"]}
    rows.pop(turn_id, None)
    last = sorted(rows.values(), key=lambda r: str(r["created_at"]))[-RECAP_TURNS:]
    if not last:
        return ""
    clip = lambda s, n: (s or "").strip()[:n] + ("…" if len((s or "").strip()) > n else "")  # noqa: E731
    lines = [f"Q: {clip(r['question'], RECAP_Q)}\nA: {clip(r['answer'], RECAP_A)}" for r in last]
    return "[Earlier in this conversation (your previous answers, shortened):\n" + "\n\n".join(lines) + "]\n\n"


def _gc():
    cutoff = time.time() - TTL_S
    with _lock:
        for k in [k for k, t in _turns.items() if t["final"] and (t["t0"] or 0) < cutoff]:
            _turns.pop(k, None)


def _check_limits(upn: str):
    """Each Ask costs model time and money: cap what one person (and everyone together) can have in flight."""
    now = time.time()
    with _lock:
        mine = [t for t in _turns.values() if t["user_upn"] == upn]
        running_all = sum(1 for t in _turns.values() if t.get("started") and not t["final"])
    # Open = running or waiting its turn in a thread.
    if sum(1 for t in mine if not t["final"]) >= config.ASK_MAX_RUNNING_PER_USER:
        raise HTTPException(429, detail={"code": "too_many_running",
                                         "message": "You already have questions being answered. Wait for one to finish, then ask again."})
    if sum(1 for t in mine if now - (t.get("t_sub") or 0) < 3600) >= config.ASK_MAX_PER_HOUR:
        raise HTTPException(429, detail={"code": "hourly_limit",
                                         "message": f"You've asked {config.ASK_MAX_PER_HOUR} questions in the last hour. Try again a bit later."})
    if running_all >= config.ASK_MAX_RUNNING_TOTAL:
        raise HTTPException(429, detail={"code": "busy", "message": "The Analyst is busy right now. Try again in a minute."})


def _kick(conversation_id):
    """Start the oldest waiting turn in a thread once nothing ahead of it is still running."""
    with _lock:
        open_ = sorted((t for t in _turns.values() if t["conversation_id"] == conversation_id and not t["final"]),
                       key=lambda t: t["seq"])
        if not open_ or open_[0]["started"]:
            return
        t = open_[0]
        t["started"] = True
        if not t.get("_resume"):
            t["phase"] = "sending"
    _pool.submit(_run, t)


def _enqueue(t):
    with _lock:
        _turns[t["turn_id"]] = t
    _kick(t["conversation_id"])


def lead_of(sent_at, now=None):
    """Seconds between the person pressing send (browser clock, epoch ms) and the server accepting the question: a
    cold-starting app holds the request at the ingress for ~30 s. Counted in the turn's clock so a refresh doesn't
    restart it at 0. Clamped: a browser clock can be wrong, so anything negative or over LEAD_MAX_S is ignored."""
    if not isinstance(sent_at, (int, float)):
        return 0.0
    lead = (now or time.time()) - sent_at / 1000
    return round(lead, 1) if 0 < lead <= LEAD_MAX_S else 0.0


def submit(user: dict, question: str, conversation_id=None, insight_id=None, user_role=None, retry_of=None, sent_at=None) -> dict:
    q = (question or "").strip()
    if not q:
        raise HTTPException(422, detail={"code": "empty_question", "message": "Ask a question."})
    if len(q) > config.ASK_MAX_CHARS:
        raise HTTPException(422, detail={"code": "question_too_long", "message": f"Keep questions under {config.ASK_MAX_CHARS} characters."})
    if conversation_id is not None and not (isinstance(conversation_id, str) and 3 <= len(conversation_id) <= 64):
        raise HTTPException(422, detail={"code": "bad_conversation", "message": "conversation_id must be 3-64 characters."})
    if conversation_id:
        th = _thread(conversation_id)
        if not th or th["user_upn"] != user["upn"]:
            raise _nf("No such thread. Start a new one.")
        if not th.get("legacy"):
            insight_id = th["insight_id"]  # the thread's scope wins over the request
    ctx = _insight_ctx(insight_id)
    if not conversation_id:
        conversation_id = _new_thread(user, q, insight_id)["thread_id"]
    _gc()
    _check_limits(user["upn"])
    t = _turn(user["upn"], conversation_id, q, user_role, insight_id, retry_of)
    t["t_sub"] = time.time()
    t["lead_s"] = lead_of(sent_at, t["t_sub"])
    t["_prompt"] = build_prompt(q, ctx)
    _log_job(t, 0, question=q)
    _enqueue(t)
    return view(t)


def retry(user: dict, turn_id: str) -> dict:
    t = _get(turn_id, user)
    if t["user_upn"] != user["upn"]:
        raise _nf("No such question.")
    if t["status"] == "running":
        raise HTTPException(409, detail={"code": "still_running", "message": "This question is still being answered."})
    return submit(user, t["question"], t["conversation_id"], t["insight_id"], t["user_role"], retry_of=turn_id)


def _set(t, **kw):
    with _lock:
        t.update(kw)


def _find_run(t):
    r = sql.one("app", "SELECT TOP 1 run_id, analyst_model FROM pilot.runs WHERE trace_id = ? ORDER BY started_at DESC",
                (t["trace_id"],))
    if r:
        _set(t, run_id=r["run_id"], model=r["analyst_model"])
    return r


def _run(t):
    resume = bool(t.pop("_resume", False))
    if not resume:
        _set(t, t0=time.time())  # the clock starts when the turn starts, not while it waits for the one above
    deadline = t.pop("_deadline", None) or t["t0"] + config.ASK_TIMEOUT_S
    try:
        with telemetry.span("keepsakes.ask", t["trace_id"], t["span_id"] if not resume else telemetry.hex_id(t["turn_id"] + ":resume", 16),
                            attributes={"turn_id": t["turn_id"], "conversation_id": t["conversation_id"],
                                        "insight_id": t["insight_id"] or "", "resumed": resume}) as (sp, traceparent):
            prompt = t.pop("_prompt", None)
            if prompt is None:  # adopted after a restart: rebuild it, in case the picked-up response fails and is retried
                try:
                    ctx = _insight_ctx(t["insight_id"])
                except HTTPException:
                    ctx = None
                prompt = build_prompt(t["question"], ctx)
            prev, prev_sid = _prev_response(t["conversation_id"], t["user_upn"], t["turn_id"])
            if prev and prev_sid and prev_sid != agent_session(t["user_upn"], t["conversation_id"]):
                # The last answer lives in another agent session (a redeploy changed the versioned id, or Foundry
                # placed it in its own session): Foundry can't chain it, so carry the thread as a recap instead.
                prev, prompt = None, _recap(t["conversation_id"], t["user_upn"], t["turn_id"]) + prompt
            _attempts(t, prompt, prev, traceparent, deadline, resume)
            sp.set_attribute("status", t["status"])
    except Exception as e:  # noqa: BLE001  never leave a turn hanging
        log.exception("ask turn failed")
        if t["status"] == "running":
            _set(t, status="error", phase="error", error=f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        _finish(t)


def _attempts(t, prompt, prev, traceparent, deadline, resume=False):
    attempt, max_attempts = t["attempt"], config.ASK_MAX_ATTEMPTS
    while True:
        if resume:
            resume = False
            outcome = _poll(t, None, deadline)
        else:
            if attempt >= max_attempts or prompt is None:
                _set(t, status="error", phase="error", error=t.get("error") or "The Analyst run failed.")
                return
            attempt += 1
            if t["cancel"]:
                _cancelled(t)
                return
            _set(t, attempt=attempt, phase="sending" if attempt == 1 else "retrying")
            try:
                agent, resp = _agent_start(prompt, prev, traceparent, agent_session(t["user_upn"], t["conversation_id"]))
            except foundry.FoundryError as e:
                if t["cancel"]:  # cancelled while the request was in flight: that wins over the error
                    _cancelled(t)
                    return
                if prev and e.status and 400 <= e.status < 500 and e.status not in (408, 429):
                    # stale previous_response_id: ask without it, with the thread as a recap (doesn't use an attempt)
                    prev, prompt = None, _recap(t["conversation_id"], t["user_upn"], t["turn_id"]) + prompt
                    attempt -= 1
                    continue
                if e.transient and attempt < max_attempts and deadline - time.time() > 20:
                    end_wait = time.time() + min(2 * attempt, 5)
                    while time.time() < end_wait and not t["cancel"]:
                        time.sleep(0.05)
                    continue  # the cancel check at the top of the loop ends it
                _set(t, status="error", phase="error", error=f"Foundry {e.status or 'network'}: {e.message[:200]}")
                return
            with _lock:
                _warmed[agent_session(t["user_upn"], t["conversation_id"])] = time.time()
            _set(t, response_id=resp.get("id"), agent=agent,
                 session_id=resp.get("agent_session_id") or agent_session(t["user_upn"], t["conversation_id"]))
            _log_job(t, attempt)
            outcome = _poll(t, resp, deadline)
        if (outcome == "retry" and prev and prompt is not None and STALE_PREV in (t.get("error") or "")
                and deadline - time.time() > 20):
            # The response was created, then failed because its previous_response_id is in another session (the
            # pre-check above had no session id to compare): ask once more without it, with the recap.
            prev, prompt = None, _recap(t["conversation_id"], t["user_upn"], t["turn_id"]) + prompt
            max_attempts += 1  # this failure was ours to fix, not the Analyst's (once: prev is gone now)
            _set(t, max_attempts=max_attempts)
            continue
        if outcome == "retry" and attempt < max_attempts and deadline - time.time() > 20 and prompt is not None:
            continue
        if outcome == "retry":
            _set(t, status="error", phase="error", error=t.get("error") or "The Analyst run failed.")
        return


def _live_steps(t):
    """New pilot.run_steps rows for this turn's run: what the agent reported doing, as it reports it. Never invented."""
    last = t["steps_live"][-1]["seq"] if t.get("steps_live") else 0
    rows = sql.dicts("app", "SELECT seq, tool, summary, n_rows, ms FROM pilot.run_steps WHERE run_id = ? AND seq > ? ORDER BY seq",
                     (t["run_id"], last))
    if rows:
        _set(t, steps_live=(t.get("steps_live") or []) + rows)


def _poll(t, resp, deadline):
    next_run_check = next_steps_check = 0
    last = {"status": "in_progress"}
    while True:
        if t["cancel"] and (resp is None or resp.get("status") != "completed"):
            _cancelled(t)
            # Don't hold the turn on Foundry: cancel the response in the background and log the turn now.
            threading.Thread(target=_agent_cancel, args=(dict(t),), name="ask-cancel", daemon=True).start()
            return "cancelled"
        if resp is None:
            try:
                resp = _agent_get(t)
            except foundry.FoundryError as e:
                if not e.transient:
                    _set(t, error=f"Foundry {e.status}: {e.message[:200]}")
                    return "retry"
                resp = last
        last = resp
        st = resp.get("status")
        if st == "completed":
            _set(t, status="ok", phase="done", answer=foundry.text_of(resp) or "(The Analyst returned no text.)",
                 interim=foundry.interim_of(resp) or None, error=None)
            return "ok"
        if st == "cancelled":  # only we cancel responses (Cancel or timeout); never re-run it, e.g. after a restart
            _cancelled(t)
            return "cancelled"
        if st in ("failed", "incomplete"):
            err = resp.get("error") or resp.get("incomplete_details") or {}
            _set(t, error=f"Analyst {st}: {(err.get('message') if isinstance(err, dict) else str(err)) or ''}"[:300])
            return "retry"
        if time.time() >= deadline:
            _agent_cancel(t)
            _set(t, status="timeout", phase="timeout",
                 error=f"No answer within {int(config.ASK_TIMEOUT_S)} s. Try again, or ask a narrower question.")
            return "timeout"
        phase = "queued" if st == "queued" else ("analyzing" if t["run_id"] else "thinking")
        _set(t, phase=phase)
        if not t["run_id"] and time.time() >= next_run_check:
            next_run_check = time.time() + config.ASK_POLL_S  # the run row lands ~1 s in; find it fast for live steps
            try:
                if _find_run(t):
                    _set(t, phase="analyzing")
            except Exception:  # noqa: BLE001
                pass
        if t["run_id"] and time.time() >= next_steps_check:
            next_steps_check = time.time() + config.ASK_POLL_S
            try:
                _live_steps(t)
            except Exception:  # noqa: BLE001
                pass
        end_sleep = time.time() + config.ASK_POLL_S
        while time.time() < end_sleep and not t["cancel"]:
            time.sleep(0.05)
        resp = None


def _cancelled(t):
    _set(t, status="cancelled", phase="cancelled", error="You cancelled this question.")


def cancel(user, turn_id) -> dict:
    """Stop a running question: the agent response is cancelled on the next server poll (<= ASK_POLL_S), a question
    still waiting behind the one above never starts. Owner only. A turn that already has its outcome (answered, failed,
    timed out, cancelled) comes back unchanged."""
    t = _get(turn_id, user)
    if t["user_upn"] != user["upn"]:
        raise _nf("No such question.")
    with _lock:
        if t["final"] or t["status"] != "running":
            settled = True
        else:
            settled = False
            t["cancel"] = True
            unstarted = not t["started"]
            if unstarted:
                t["started"] = True  # _kick must not start it now
    if settled:
        return view(t)
    if unstarted:
        _set(t, t0=t["t0"] or time.time())
        _cancelled(t)
        _finish(t)
    else:  # the worker cancels at its next poll (<= ASK_POLL_S) and logs the turn
        end = time.time() + 3
        while not t["final"] and time.time() < end:
            time.sleep(0.05)
    return view(t)


def _finish(t):
    _set(t, latency_ms=int((time.time() - (t["t0"] or time.time()) + (t.get("lead_s") or 0)) * 1000), ended=_now())
    try:
        if not t["run_id"]:
            _find_run(t)
    except Exception:  # noqa: BLE001
        pass
    status = t["status"] if t["status"] in ("ok", "timeout", "cancelled") else "error"
    _set(t, status=status)
    try:
        sql.execute("app", "INSERT INTO pilot.ask_turns (turn_id, conversation_id, user_upn, user_role, insight_id, question, answer, "
                           "status, latency_ms, model, response_id, run_id, trace_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (t["turn_id"], t["conversation_id"], t["user_upn"], t["user_role"], t["insight_id"], t["question"],
                     t["answer"] if status == "ok" else t["error"], status, t["latency_ms"], t["model"] or t["agent"] or config.ANALYST_AGENT,
                     (t["response_id"] or "")[:128] or None, t["run_id"], t["trace_id"]))
        _set(t, logged=True, log_error=None)
    except Exception as e:  # noqa: BLE001
        log.exception("ask_turns insert failed")
        _set(t, logged=False, log_error=f"ask_turns insert failed: {type(e).__name__}")
    finally:
        _set(t, final=True)
        _kick(t["conversation_id"])


# ------------------------------------------------------------------ picking unfinished turns back up after a restart
def _adopt(thread_id, upn):
    """Adopt this thread's unfinished jobs that no process in memory owns (no-op when they're already here)."""
    try:
        rows = sql.dicts("app", "SELECT j.turn_id, j.attempt, j.created_at, j.user_role, j.insight_id, j.question, j.retry_of, "
                                "j.trace_id, j.agent, j.response_id, j.agent_session_id FROM pilot.ask_jobs j "
                                "WHERE j.thread_id = ? AND j.user_upn = ? AND NOT EXISTS "
                                "(SELECT 1 FROM pilot.ask_turns a WHERE a.turn_id = j.turn_id) ORDER BY j.created_at, j.attempt",
                         (thread_id, upn))
    except Exception:  # noqa: BLE001
        log.exception("ask_jobs read failed")
        return
    jobs: dict = {}
    for r in rows:
        jobs.setdefault(r["turn_id"], []).append(r)
    for turn_id, rs in jobs.items():
        first = rs[0] if rs[0]["attempt"] == 0 else None
        if not first or not first["question"]:
            continue
        with _lock:
            if turn_id in _turns:
                continue
        t = _turn(upn, thread_id, first["question"], first["user_role"], first["insight_id"], first["retry_of"],
                  turn_id=turn_id, created_at=first["created_at"], trace_id=first["trace_id"])
        started = [r for r in rs if r["attempt"] >= 1 and r["response_id"]]
        if started:
            last = started[-1]
            t0 = _epoch(started[0]["created_at"])
            t.update(attempt=last["attempt"], response_id=last["response_id"], session_id=last["agent_session_id"],
                     agent=last["agent"], t0=t0, phase="thinking", _resume=True, _deadline=t0 + config.ASK_TIMEOUT_S)
        elif time.time() - _epoch(first["created_at"]) > config.ASK_TIMEOUT_S * 2:
            t.update(t0=time.time(), status="error", phase="error",
                     error="This question stopped before the Analyst started on it. Try again.")
            with _lock:
                if turn_id in _turns:
                    continue
                _turns[turn_id] = t
                t["started"] = True
            _finish(t)
            continue
        with _lock:
            if turn_id in _turns:
                continue
        _enqueue(t)


def _get(turn_id, user):
    with _lock:
        t = _turns.get(turn_id)
    if t:
        if t["user_upn"] != user["upn"]:
            _readable(user, t["conversation_id"])
        if t["final"] and not t["run_id"] and t["status"] == "ok" and time.time() - t.get("_run_look", 0) > 2:
            t["_run_look"] = time.time()  # the Analyst's run row can land just after the answer
            try:
                _find_run(t)
            except Exception:  # noqa: BLE001
                pass
        return t
    r = sql.one("app", "SELECT a.turn_id, a.conversation_id, a.created_at, a.user_upn, a.user_role, a.insight_id, a.question, a.answer, "
                       "a.status, a.latency_ms, a.model, a.response_id, a.trace_id, COALESCE(a.run_id, (SELECT TOP 1 r.run_id FROM "
                       "pilot.runs r WHERE r.trace_id = a.trace_id ORDER BY r.started_at DESC)) AS run_id "
                       "FROM pilot.ask_turns a WHERE a.turn_id = ?", (turn_id,))
    if r:
        if r["user_upn"] != user["upn"]:
            try:
                _readable(user, r["conversation_id"])
            except HTTPException:
                raise _nf("No such question.") from None
        return _from_row(r)
    j = sql.one("app", "SELECT thread_id FROM pilot.ask_jobs WHERE turn_id = ? AND attempt = 0 AND user_upn = ?", (turn_id, user["upn"]))
    if j:
        _adopt(j["thread_id"], user["upn"])
        with _lock:
            t = _turns.get(turn_id)
        if t:
            return t
    raise _nf("No such question (or it was lost in a restart; ask again).")


def _from_row(r):
    ok = r["status"] == "ok"
    return {**r, "phase": "done" if ok else r["status"], "attempt": None, "t0": None, "answer": r["answer"] if ok else None,
            "error": None if ok else r["answer"], "logged": True, "log_error": None, "final": True, "retry_of": None,
            "ended": None, "span_id": telemetry.hex_id(r["turn_id"], 16), "resumable": True}


def view(t) -> dict:
    done = t["status"] != "running"
    if done and t.get("latency_ms") is not None:
        elapsed = t["latency_ms"] / 1000
    elif t["phase"] != "waiting" and (t.get("t0") or t.get("t_sub")):
        # before the worker sets t0 (it runs on the pool), count from acceptance so POST /api/ask already shows the lead
        elapsed = time.time() - (t.get("t0") or t["t_sub"]) + (t.get("lead_s") or 0)
    else:
        elapsed = None if done else 0.0
    return {
        "turn_id": t["turn_id"], "thread_id": t["conversation_id"], "conversation_id": t["conversation_id"],
        "insight_id": t["insight_id"],
        "question": t["question"], "status": t["status"], "phase": t["phase"], "phase_label": PHASES.get(t["phase"], t["phase"]),
        "elapsed_s": None if elapsed is None else round(elapsed, 1), "timeout_s": config.ASK_TIMEOUT_S,
        "attempt": t["attempt"], "max_attempts": t.get("max_attempts") or config.ASK_MAX_ATTEMPTS, "answer": t["answer"], "interim": t.get("interim"),
        # People see a plain message; the technical reason stays in error_detail and pilot.ask_turns.
        "error": "The Analyst couldn't answer this one. Try asking it another way." if t["status"] == "error" else t["error"],
        "error_detail": t["error"],
        "created_at": t["created_at"], "run_id": t["run_id"], "trace_id": t["trace_id"], "response_id": t["response_id"],
        "steps_url": f"/api/runs/{t['run_id']}/steps" if t["run_id"] else None,
        "final": t["final"], "logged": t["logged"], "log_error": t.get("log_error"), "retry_of": t.get("retry_of"),
        "resumable": t.get("resumable", True),
        "steps_live": None if done else [{k: s.get(k) for k in ("seq", "tool", "summary", "n_rows", "ms")} for s in t.get("steps_live") or []],
        "poll": None if done else f"/api/ask/{t['turn_id']}",
        "retry": f"/api/ask/{t['turn_id']}/retry" if t["status"] in ("timeout", "error", "cancelled") else None,
        "cancel": f"/api/ask/{t['turn_id']}/cancel" if not done and not t.get("cancel") else None,
    }


def get(user, turn_id):
    return view(_get(turn_id, user))


def wait(user, turn_id, timeout_s):
    """Server-side wait (used by tests and by clients that prefer long-polling)."""
    end = time.time() + timeout_s
    while time.time() < end:
        t = _get(turn_id, user)
        if t["final"]:
            return view(t)
        time.sleep(0.5)
    return view(_get(turn_id, user))


# ------------------------------------------------------------------ thread endpoints
def thread(user, thread_id) -> dict:
    th, mine = _readable(user, thread_id)
    if mine:
        _adopt(thread_id, user["upn"])
    rows = sql.dicts("app", "SELECT a.turn_id, a.created_at, a.insight_id, a.question, a.answer, a.status, a.latency_ms, "
                            "COALESCE(a.run_id, (SELECT TOP 1 r.run_id FROM pilot.runs r WHERE r.trace_id = a.trace_id ORDER BY r.started_at DESC)) AS run_id, "
                            "a.trace_id, a.response_id "
                            "FROM pilot.ask_turns a WHERE a.conversation_id = ? AND a.user_upn = ? ORDER BY a.created_at",
                     (thread_id, th["user_upn"]))  # run_id: fast answers can be logged before the Analyst's run row lands
    for r in rows:
        ok = r["status"] == "ok"
        r.update(thread_id=thread_id, error=None if ok else r["answer"], answer=r["answer"] if ok else None,
                 steps_url=f"/api/runs/{r['run_id']}/steps" if r.get("run_id") else None,
                 retry=f"/api/ask/{r['turn_id']}/retry" if mine and not ok else None)
    done = {r["turn_id"] for r in rows}
    with _lock:
        live = sorted((t for t in _turns.values() if t["conversation_id"] == thread_id and t["user_upn"] == th["user_upn"]
                       and (not t["final"] or t["turn_id"] not in done)), key=lambda t: t["seq"])
    finished_here = [view(t) for t in live if t["final"]]  # finished in memory but the ask_turns insert failed
    ins = None
    if th.get("insight_id"):
        ins = sql.one("app", "SELECT title, tag, impact_usd FROM pilot.insights WHERE insight_id = ?", (th["insight_id"],))
    shared = _shared(thread_id)
    return {"thread_id": thread_id, "conversation_id": thread_id, "title": th["title"], "insight_id": th.get("insight_id"),
            "insight_title": (ins or {}).get("title"), "insight_tag": (ins or {}).get("tag"),
            "insight_kind": ("usd" if (ins or {}).get("impact_usd") is not None else None) if ins else None,
            "created_at": th["created_at"], "mine": mine,
            "owner": None if mine else _owner_label(th), "shared": shared,
            "share_url": f"/#/threads/{thread_id}" if shared else None,
            "turns": rows + finished_here, "running": [view(t) for t in live if not t["final"]]}


def threads(user, limit=50) -> dict:
    upn = user["upn"]
    rows = sql.dicts("app", """
WITH th AS (
    SELECT thread_id, created_at, insight_id, title FROM pilot.ask_threads WHERE user_upn = ?
    UNION ALL
    SELECT conversation_id, created_at, insight_id, LEFT(question, 200) FROM (
        SELECT conversation_id, created_at, insight_id, question,
               ROW_NUMBER() OVER (PARTITION BY conversation_id ORDER BY created_at) AS rn
        FROM pilot.ask_turns a WHERE a.user_upn = ?
          AND NOT EXISTS (SELECT 1 FROM pilot.ask_threads t WHERE t.thread_id = a.conversation_id)) f
    WHERE rn = 1)
SELECT TOP (200) th.thread_id, th.created_at, th.insight_id, th.title, i.title AS insight_title,
       x.n_turns, x.last_turn_at, p.n_pending, p.last_job_at, s.shared
FROM th
LEFT JOIN pilot.insights i ON i.insight_id = th.insight_id
OUTER APPLY (SELECT COUNT(*) AS n_turns, MAX(a.created_at) AS last_turn_at FROM pilot.ask_turns a
             WHERE a.conversation_id = th.thread_id) x
OUTER APPLY (SELECT COUNT(DISTINCT j.turn_id) AS n_pending, MAX(j.created_at) AS last_job_at FROM pilot.ask_jobs j
             WHERE j.thread_id = th.thread_id AND j.created_at > DATEADD(SECOND, -?, SYSUTCDATETIME())
               AND NOT EXISTS (SELECT 1 FROM pilot.ask_turns a WHERE a.turn_id = j.turn_id)) p
OUTER APPLY (SELECT TOP 1 sh.shared FROM pilot.ask_thread_shares sh WHERE sh.thread_id = th.thread_id ORDER BY sh.share_id DESC) s
ORDER BY th.created_at DESC""", (upn, upn, int(config.ASK_TIMEOUT_S * 2 + 600)))
    with _lock:
        live = {t["conversation_id"] for t in _turns.values() if t["user_upn"] == upn and not t["final"]}
    out = []
    for r in rows:
        last = max(x for x in (r["created_at"], r["last_turn_at"], r["last_job_at"]) if x)
        out.append({"thread_id": r["thread_id"], "title": _title(r["title"] or ""), "insight_id": r["insight_id"],
                    "insight_title": r["insight_title"], "created_at": r["created_at"], "last_at": last,
                    "n_turns": r["n_turns"] or 0, "running": bool(r["n_pending"]) or r["thread_id"] in live,
                    "shared": bool(r["shared"])})
    out.sort(key=lambda x: x["last_at"], reverse=True)
    return {"threads": out[:limit]}


def share(user, thread_id, shared: bool) -> dict:
    th, mine = _readable(user, thread_id)
    if not mine:
        raise HTTPException(403, detail={"code": "not_owner", "message": "Only the person who started this thread can share it."})
    sql.execute("app", "INSERT INTO pilot.ask_thread_shares (thread_id, user_upn, shared) VALUES (?,?,?)",
                (thread_id, user["upn"], 1 if shared else 0))
    return {"thread_id": thread_id, "shared": bool(shared), "share_url": f"/#/threads/{thread_id}" if shared else None}


def conversation(user, conversation_id) -> dict:
    """Older name for a thread (GET /api/conversations/{id})."""
    return thread(user, conversation_id)


def warm(user) -> dict:
    """Prewarm the user's agent session (app load, dock open). At most once per ASK_WARM_EVERY_S per user, counting real
    asks; never a turn, never in a thread."""
    sid = agent_session(user["upn"], None)
    now = time.time()
    with _lock:
        if now - _warmed.get(sid, 0) < config.ASK_WARM_EVERY_S:
            return {"warm": "recent"}
        _warmed[sid] = now

    def go():
        try:
            if not _agent_warm(sid):
                with _lock:
                    _warmed.pop(sid, None)
        except Exception:  # noqa: BLE001  best effort
            log.warning("ask prewarm failed", exc_info=True)

    threading.Thread(target=go, name="ask-warm", daemon=True).start()
    return {"warm": "started"}
