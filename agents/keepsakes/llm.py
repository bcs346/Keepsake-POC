"""Model access (OpenAI Responses v1 on the Foundry account, Entra auth) and the cost ledger."""
import json, os, threading, time

from . import config

_SCOPE = "https://cognitiveservices.azure.com/.default"
_cred = None
_clients: dict = {}
_lock = threading.Lock()


def credential():
    global _cred
    if _cred is None:
        from azure.identity import DefaultAzureCredential
        _cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    return _cred


def token_provider(scope=_SCOPE):
    from azure.identity import get_bearer_token_provider
    return get_bearer_token_provider(credential(), scope)


def _cid(it):
    return it.get("call_id") if isinstance(it, dict) else getattr(it, "call_id", None)


def _type(it):
    return it.get("type") if isinstance(it, dict) else getattr(it, "type", None)


def reorder_for_claude(items):
    """Claude needs each tool result directly after its tool call. The harness history can interleave the assistant's
    text between them (fine for GPT, a 400 for Claude), so move interleaved items ahead of the pending calls."""
    if not isinstance(items, list):
        return items
    out, block, deferred, pending = [], [], [], set()
    for it in items:
        t = _type(it)
        if t == "function_call":
            block.append(it); pending.add(_cid(it))
        elif t == "function_call_output" and pending:
            block.append(it); pending.discard(_cid(it))
            if not pending:
                out += deferred + block; block, deferred = [], []
        elif pending:
            deferred.append(it)
        else:
            out.append(it)
    return out + deferred + block


def cacheable_instructions(kwargs):
    """GPT 5.6+ on Azure doesn't prompt-cache the Responses `instructions` field (measured on gpt-6.2-sol 12/03: 0 of
    9,938 tokens cached, every call), and a cached prefix must start at the top, so nothing after it caches either. Send
    the same text as the first (developer) input message with an explicit cache breakpoint instead: 9,935 cached."""
    instr = kwargs.get("instructions")
    if (not config.CACHE_INSTRUCTIONS or not instr or str(kwargs.get("model", "")).startswith("claude")
            or kwargs.get("previous_response_id") or kwargs.get("conversation")):  # server-side history would repeat it
        return kwargs
    inp = kwargs.get("input")
    items = [{"role": "user", "content": inp}] if isinstance(inp, str) else list(inp or [])
    dev = {"role": "developer", "content": [{"type": "input_text", "text": instr, "prompt_cache_breakpoint": {"mode": "explicit"}}]}
    out = {k: v for k, v in kwargs.items() if k != "instructions"}
    out["input"] = [dev] + items
    return out


def _wrap_claude(client):
    res = client.responses
    orig = res.create

    async def create(*a, **k):
        if str(k.get("model", "")).startswith("claude") and "input" in k:
            k["input"] = reorder_for_claude(k["input"])
        return await orig(*a, **cacheable_instructions(k))

    res.create = create
    return client


def openai_client(async_=False):
    """One client for GPT and Claude deployments (both served on /openai/v1/ Responses)."""
    key = "async" if async_ else "sync"
    with _lock:
        if key not in _clients:
            import openai
            if async_:
                sync_tp = token_provider()

                async def atp():
                    import asyncio
                    return await asyncio.to_thread(sync_tp)

                _clients[key] = _wrap_claude(openai.AsyncOpenAI(base_url=config.OPENAI_V1, api_key=atp, max_retries=8, timeout=600))
            else:
                _clients[key] = openai.OpenAI(base_url=config.OPENAI_V1, api_key=token_provider(), max_retries=8, timeout=600)
        return _clients[key]


def cost_usd(model: str, tokens_in: int, tokens_out: int, cached: int = 0) -> float:
    pin, pcached, pout = config.PRICES.get(model, (8.0, 0.8, 40.0))  # unknown model: price as the most expensive
    return ((tokens_in - cached) * pin + cached * pcached + tokens_out * pout) / 1e6


def usage_of(resp):
    u = getattr(resp, "usage", None)
    if u is None:
        return 0, 0, 0
    cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
    return u.input_tokens or 0, u.output_tokens or 0, cached


class Ledger:
    """Per-run spend and call counters. Raises CapExceeded before work that would break a cap."""

    def __init__(self, run_id, max_usd=config.MAX_RUN_USD, max_tool_calls=config.MAX_TOOL_CALLS, max_minutes=config.MAX_MINUTES):
        self.run_id, self.max_usd, self.max_tool_calls, self.max_minutes = run_id, max_usd, max_tool_calls, max_minutes
        self.t0 = time.time()
        self.tokens_in = self.tokens_out = self.cached = 0
        self.usd = 0.0
        self.tool_calls = 0
        self.by_model: dict = {}
        self.stop_reason = None
        self._lock = threading.Lock()

    def add(self, model, tin, tout, cached=0):
        with self._lock:
            c = cost_usd(model, tin, tout, cached)
            self.tokens_in += tin; self.tokens_out += tout; self.cached += cached; self.usd += c
            m = self.by_model.setdefault(model, {"in": 0, "out": 0, "cached": 0, "usd": 0.0, "calls": 0})
            m["in"] += tin; m["out"] += tout; m["cached"] += cached; m["usd"] += c; m["calls"] += 1
        _append_local({"ts": time.time(), "run_id": self.run_id, "model": model, "in": tin, "out": tout, "cached": cached, "usd": round(c, 5)})
        return c

    def minutes(self):
        return (time.time() - self.t0) / 60

    def check(self):
        """Returns a stop reason string if any cap is hit, else None."""
        if self.usd >= self.max_usd:
            return f"cost cap ${self.max_usd:.0f} reached (${self.usd:.2f})"
        if self.tool_calls >= self.max_tool_calls:
            return f"tool-call cap {self.max_tool_calls} reached"
        if self.minutes() >= self.max_minutes:
            return f"time cap {self.max_minutes:.0f} min reached"
        return None

    def summary(self):
        return {"run_id": self.run_id, "usd": round(self.usd, 4), "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
                "cached": self.cached, "tool_calls": self.tool_calls, "minutes": round(self.minutes(), 2),
                "by_model": self.by_model, "stop_reason": self.stop_reason}


def _append_local(rec):
    if config.HOSTED:
        return
    p = os.path.join(os.path.dirname(__file__), "..", "..", "data", "curated", "agent_ledger.jsonl")
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
