"""Calls to the two Foundry hosted agents (same URLs as agents/scripts/invoke_hosted.py)."""
import json, threading, time, urllib.error, urllib.request

from . import config, identity


class FoundryError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(f"{status}: {message}")
        self.status = status
        self.message = message

    @property
    def transient(self):
        return self.status in (None, 408, 409, 429) or (self.status or 0) >= 500


def _url(agent, proto, suffix=""):
    return f"{config.PROJECT_ENDPOINT}/agents/{agent}/endpoint/protocols/{proto}{suffix}?api-version=v1"


def _call(method, url, body=None, headers=None, timeout=60):
    h = {"Authorization": "Bearer " + identity.token(config.FOUNDRY_SCOPE), "Content-Type": "application/json"}
    h.update(headers or {})
    data = None if body is None else json.dumps(body, default=str).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode() or "{}"
            return json.loads(txt)
    except urllib.error.HTTPError as e:
        raise FoundryError(e.code, e.read().decode(errors="replace")[:600]) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise FoundryError(None, f"{type(e).__name__}: {str(e)[:300]}") from None


# ------------------------------------------------------------------ agent sessions
def _not_mine(e) -> bool:
    """Foundry refuses a session created by another identity (e.g. a local test run reused the same id)."""
    return e.status in (400, 403, 404) and "session_not_accessible" in (e.message or "")


def caller_tag() -> str:
    """Short tag for the calling identity, so session ids never collide between the app and local runs."""
    return "app" if config.IN_AZURE else "local"


_versions: dict = {}
_vlock = threading.Lock()


def agent_version(agent: str) -> str:
    """The agent's latest version, cached 5 min. Session ids carry it: a running session stays on the version it started
    on, so after a redeploy new asks get fresh sessions within 5 min (old ones idle out after 30)."""
    with _vlock:
        v, at = _versions.get(agent, (None, 0.0))
    if time.time() - at < 300 and v:
        return v
    try:
        r = _call("GET", f"{config.PROJECT_ENDPOINT}/agents/{agent}?api-version=v1", timeout=15)
        v = str(((r.get("versions") or {}).get("latest") or {}).get("version") or v or "0")
    except FoundryError:
        v = v or "0"
    with _vlock:
        _versions[agent] = (v, time.time())
    return v


def analyst_session_start(session_id: str) -> bool:
    """Start (or wake) the Analyst sandbox for a session, with no model call and no run (preview API). True when it is
    running; False on anything unexpected, in which case the next Ask just starts cold."""
    base = f"{config.PROJECT_ENDPOINT}/agents/{config.ANALYST_AGENT}/endpoint/sessions"
    try:
        _call("POST", base + "?api-version=v1", {"agent_session_id": session_id}, timeout=60)
        return True
    except FoundryError as e:
        if not (e.status == 409 and "session_already_exists" in e.message):
            return False
    try:
        _call("POST", f"{base}/{session_id}/computes/default:start?api-version=v1", None,
              {"Foundry-Features": "SessionCompute=V1Preview"}, timeout=60)
        return True
    except FoundryError as e:
        return e.status == 409 and "compute_not_ready" in e.message  # already running


# ------------------------------------------------------------------ Analyst (Responses protocol)
def analyst_create(text: str, previous_response_id=None, traceparent=None, session_id=None) -> dict:
    """session_id: a client-chosen agent session; reusing one keeps the Foundry sandbox warm (cold start is most of a short
    answer's wait). Ids are scoped to the calling identity. Sessions idle out after 30 min."""
    body = {"input": text, "background": True, "store": True}
    if session_id:
        body["agent_session_id"] = session_id
    if previous_response_id:
        body["previous_response_id"] = previous_response_id
    hdr = {"traceparent": traceparent} if traceparent else None
    try:
        return _call("POST", _url(config.ANALYST_AGENT, "openai/responses"), body, hdr, timeout=60)
    except FoundryError as e:
        if not (session_id and _not_mine(e)):
            raise
        body.pop("agent_session_id")  # someone else's session id: ask cold rather than fail
        return _call("POST", _url(config.ANALYST_AGENT, "openai/responses"), body, hdr, timeout=60)


def analyst_get(response_id: str, session_id=None) -> dict:
    url = _url(config.ANALYST_AGENT, "openai/responses", f"/{response_id}")
    if session_id:
        url += f"&agent_session_id={session_id}"
    return _call("GET", url, timeout=30)


def analyst_cancel(response_id: str, session_id=None):
    url = _url(config.ANALYST_AGENT, "openai/responses", f"/{response_id}/cancel")
    if session_id:
        url += f"&agent_session_id={session_id}"
    try:
        _call("POST", url, {}, timeout=15)
    except FoundryError:
        pass


def _msg_text(o: dict) -> str:
    return "\n".join(c.get("text", "") for c in o.get("content", []) or []
                     if c.get("type") in ("output_text", "text", None)).strip()


def text_of(resp: dict) -> str:
    """The final answer: the text of the last assistant message. Earlier messages are interim narration from tool loops."""
    msgs = [m for m in (_msg_text(o) for o in resp.get("output", []) or [] if o.get("type") == "message") if m]
    return msgs[-1] if msgs else ""


def interim_of(resp: dict) -> str:
    """Text of every assistant message before the last one ('I'll check the kickoff deck…'); empty if none."""
    msgs = [m for m in (_msg_text(o) for o in resp.get("output", []) or [] if o.get("type") == "message") if m]
    return "\n\n".join(msgs[:-1])


# ------------------------------------------------------------------ Verifier (Invocations protocol)
def verifier(op: str, payload: dict, traceparent=None, timeout=None) -> dict:
    headers = {"traceparent": traceparent} if traceparent else None
    last = None
    # One shared session keeps the Verifier's sandbox warm between what-ifs (~3 s saved per call). Sessions belong to the
    # identity that created them, so the id names the caller (the app's managed identity vs. a local az login).
    sid = config.VERIFIER_SESSION or f"ks-web-verifier-{caller_tag()}-v{agent_version(config.VERIFIER_AGENT)}"
    for attempt in range(3):  # cold starts and 5xx get one retry; a session we can't use gets one try without it
        try:
            url = _url(config.VERIFIER_AGENT, "invocations") + (f"&agent_session_id={sid}" if sid else "")
            data = _call("POST", url, {"op": op, **payload}, headers, timeout=timeout or config.VERIFIER_TIMEOUT_S)
            return data.get("response", data) if isinstance(data.get("response"), dict) else data
        except FoundryError as e:
            last = e
            if sid and _not_mine(e):
                sid = None
                continue
            if not e.transient or attempt >= 1:
                break
    raise last
