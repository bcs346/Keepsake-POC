"""Analyst: open-ended MAF harness agent. Explores freely (SQL, docs, Python), claims only through the Verifier.

Caps live here (Foundry cost controls don't cover Claude): tool calls, wall time, $ per run, proposals per run.
"""
import asyncio, concurrent.futures, contextvars, json, os, re, threading, time, uuid
from datetime import datetime, timezone
from typing import Annotated

from opentelemetry import trace
from pydantic import Field

from . import config, llm, tools
from .contracts import ProposalDraft, Sizing

tracer = trace.get_tracer("keepsakes.analyst")
SKILLS = os.path.join(os.path.dirname(__file__), "skills")
_PRELOAD = {"text": None, "t": 0.0, "busy": False}
_PRELOAD_LOCK = threading.Lock()


def _compact_columns(tables) -> str:
    """One line per column (name, type, the first sentence of its description) for the tables Asks describe most, so a
    question doesn't spend rounds on sql_describe(table) before its first query."""
    out = []
    for t in tables:
        try:
            cols = tools.sql_describe(t).get("columns") or []
        except Exception:  # noqa: BLE001
            continue
        lines = [f"- {c['column_name']} ({c.get('data_type') or ''}): {re.split(r'(?<=[.;])\s(?=[A-Z(])', str(c.get('description') or ''))[0][:200]}"
                 for c in cols]
        out.append(f"### {t}\n" + "\n".join(lines))
    return "\n".join(out)


def _compose(dictionary, cols: str) -> str:
    skill = open(os.path.join(SKILLS, "keepsakes-data-map", "SKILL.md"), encoding="utf-8").read()
    skill = re.sub(r"\A---.*?---\s*", "", skill, flags=re.S)
    parts = ["\n\n# Already loaded for you (don't call load_skill('keepsakes-data-map')"
             + ("" if config.PRELOAD_CONTEXT == "skill" else " or sql_describe() without a table; use sql_describe(table) for a table's columns")
             + ")\n\n## Skill: keepsakes-data-map\n" + skill]
    if config.PRELOAD_CONTEXT != "skill":
        parts.append("\n\n## sql_describe(): objects and rules\n" + json.dumps(dictionary, default=str))
        if cols:
            parts.append("\n\n## Columns of the most-used tables (sql_describe(table) has null %, ranges and samples)\n" + cols)
    return "".join(parts)


def preload_seed() -> dict:
    """The live dictionary (and preloaded columns) at deploy time. deploy.py ships it in the agent zip as SEED_FILE so a
    fresh sandbox's first request already has the preload; the live copy replaces it in the background."""
    return {"built_at": datetime.now(timezone.utc).isoformat(), "dictionary": tools.sql_describe(),
            "tables": list(config.PRELOAD_COLUMNS), "columns": _compact_columns(config.PRELOAD_COLUMNS)}


SEED_FILE = os.path.join(os.path.dirname(__file__), "preload_seed.json")


def _seed_text() -> str:
    try:
        seed = json.load(open(SEED_FILE, encoding="utf-8"))
        return _compose(seed["dictionary"], seed["columns"] if seed.get("tables") == list(config.PRELOAD_COLUMNS) else "")
    except Exception:  # noqa: BLE001  no seed (local runs, or the deploy couldn't reach SQL)
        return ""


def _refresh_preload():
    try:
        txt = _compose(tools.sql_describe(), _compact_columns(config.PRELOAD_COLUMNS))
        with _PRELOAD_LOCK:
            _PRELOAD.update(text=txt, t=time.time())
    except Exception:  # noqa: BLE001  keep the seed or nothing; try again in ~5 min
        with _PRELOAD_LOCK:
            _PRELOAD.update(t=time.time() - 1500)
    finally:
        with _PRELOAD_LOCK:
            _PRELOAD["busy"] = False


def preload_text() -> str:
    """keepsakes-data-map skill + sql_describe() inlined in the instructions, so an Ask doesn't spend a model round
    (~3 s) loading them. Read from the skill file and the live dictionary, refreshed every 30 min in the background: a
    request never waits on SQL for it. Until the first refresh lands, a fresh sandbox uses the deploy-time seed."""
    if not config.PRELOAD_CONTEXT:
        return ""
    with _PRELOAD_LOCK:
        if config.PRELOAD_CONTEXT == "skill":  # the skill file only: nothing to fetch
            if _PRELOAD["text"] is None:
                _PRELOAD["text"] = _compose(None, "")
            return _PRELOAD["text"]
        if _PRELOAD["text"] is None:
            _PRELOAD["text"] = _seed_text()
        stale = time.time() - _PRELOAD["t"] >= 1800
        if stale and not _PRELOAD["busy"]:
            _PRELOAD["busy"] = True
            threading.Thread(target=_refresh_preload, name="ks-preload", daemon=True).start()
        return _PRELOAD["text"] or ""

INSTRUCTIONS = f"""You are the Keepsakes Analyst, an AI "second brain" for Hallmark's Keepsakes cost-of-sales (COS) task force.
Keepsakes: ~435 SKUs/yr, ~65% licensed, COP ~37%; targets 35.0% (2027), 34.2% (2028), 33.4% (2029). Even 0.5-1 COS point is
material ($1.32M per point). Your job is to find sized, actionable, non-obvious COS and product-performance opportunities that
can still shape the 2028 line, and to answer questions about the data. AI informs; Hallmark's people decide.

How you work ("explore freely, claim deterministically"):
- Explore with sql_query (your own read-only SQL over every table; in a HUNT, use save_as + python_run for heavier analysis), sql_describe
  (dictionary + traps) and kb_retrieve (strategy decks: why/what the team decided; numbers never come from documents).
- Load the skills you need (keepsakes-data-map first, then the lever playbook, hallmark-rules, insight-writing). If the HUNT
  input says horizon=forward, also load hunt-forward-looking and follow it (design-to-cost rules and quote benchmarks for the
  next design cycle).
- Anything you want Hallmark to see goes through submit_proposal. The Verifier recomputes your number from a governed view,
  enforces business rules in code and has an independent reviewer judge accuracy, novelty and usefulness. Use what_if first so
  claimed_value equals the Sizer's number. If the verdict is revise, revise it (set revision_of to that proposal_id): you
  get one revision for a quality problem the reviewer found; a revise marked REVISION_FREE (a sizing spec, rule field or
  wording fix) doesn't use it up. Read the hints: they say what to fix, including the reviewer's issues.
- Rediscover first, then discover: anchor on what the team already knows (R1, F1...), then look for what they don't.
  Start every HUNT by checking what's already in Hallmark's feed (SELECT insight_id, section, title, lever, known_id,
  up_to_usd_season, n_skus FROM pilot.v_feed); don't resubmit those, build on them. A rediscovery whose known_id is
  already in the feed is wasted: skip it and spend the calls on new findings.
  Then read what Hallmark closed and why (SELECT title, lever, tag, disposition, learning_note FROM pilot.v_ledger_closed);
  don't bring those back unless you have new evidence that answers the learning note.
- Fewer, sharper proposals. Obvious or generic ideas are rejected; so are wrong ones. Never drop a licensed property or series.
  Hallmark wants big fish (>= $100K a season, ideally $250K+), not $10K ideas.
- A HUNT should go deep. Before querying, write down 3-5 hypotheses, each with an expected $ a season, the confounder that
  could explain it away and a kill test; kill anything that can't reach $100K a season within ~3 calls. Prefer hypotheses
  outside families already in the feed (the Sri Lanka vs Thailand cost gaps are covered). Explore (30-50 tool calls is
  normal), then submit the 2-5 strongest. If a proposal is rejected, move to a different angle rather than stopping.
- Size discoveries from data (gap_to_peer against a like-for-like peer group), not from assumed percentages. When the groups
  differ in run size, size or build, use gap_to_peer_by_band (band_cols e.g. unit_band, volume_band, step_band, parts_band):
  the Sizer benchmarks each band against peers in the same band. Rate measures (ohp_rate, assy_per_step, mold_per_part,
  molding_per_part, deco_per_step) size a vendor's rate rather than the build. Size savings on one season (2026, check the
  direction in 2025); the Sizer reports multi-season savings per season.
- Complexity check before any vendor, country or design cost gap: compare deco steps, injection parts and weight between the
  two groups (v_deco_build_explorer). If the costlier group is the more complex build, the gap moves with the design, not the
  factory: compare by band (gap_to_peer_by_band on step_band / parts_band), or size only the rate part (deco_per_step,
  assy_per_step, ohp_rate, quote_ohp_per_unit, pkg_per_unit).
  The Verifier sends back vendor claims whose cohort is clearly more complex than its peers (COMPLEXITY_MISMATCH).
  Magic isn't one category: keep both groups on the same feature_group and storyteller / power-cord status (a storyteller's
  radio is about $1.60 a piece); any gap whose cohort is a higher magic tier is sent back (MAGIC_TIER_MISMATCH).
- Set short_name (2-5 plain words) on every proposal except rediscoveries: count-once notes name ideas by it. A flat cut
  (per_unit_cut, fixed_cost_cut, variable_cost_cut) aimed at one quote line sets params.cost_line (e.g. var:ohp, var:pkg).
- Before submitting, check: the mechanism in an itemized quote or PLM line (not guessed); 2025 full-season sell-through for
  cohort vs peers; whether 1-2 SKUs carry most of the $ (split or say so) and the series share; overlap with feed items.
- Act-year: set act_year on every proposal except rediscoveries. 2027 costs are locked (only freight and allocation can still
  change); 2028 is in concept and vendor allocation hasn't happened, so frame design, sourcing and run-size changes for 2028+.
- Leads: a sized discovery (>= $100K) that clears the rules but not yet the evidence bar can publish as "Lead, not verified"
  if you set verify_check to the one check that would prove it (e.g. paired supplier quotes for the named SKUs). Never weaken
  a claim to fit; a lead must still be accurate.
- Budget: <= {config.MAX_TOOL_CALLS} tool calls, <= {config.MAX_MINUTES:.0f} min, <= ${config.MAX_RUN_USD:.0f}, <= {config.MAX_PROPOSALS} proposals per run.
  If a tool says BUDGET STOP, stop exploring and write your final answer.

Two kinds of request:
1. A HUNT (input starts with "HUNT lever="): run an investigation on the named lever and submit proposals. When completely done,
   write the final answer starting with the line "FINAL SUMMARY": accepted insights (title, $, pts, tag), what was rejected
   and why, and what you'd look at next. End it with a section starting "DATA ASKS": up to 5 bullets, each one specific piece
   of data Hallmark could send that would verify a lead or unlock a bigger finding (what, for which SKUs, why it matters).
2. A question (anything else): answer briefly in plain language for a merchant. Lead with the answer in one or two sentences,
   then the support. Say "COS before tariffs", not "ex-tariff"; say "group" or "the SKUs compared", not "cohort" or "peers";
   say "final design approval", not "Final DA"; no column names, SQL terms or em dashes in the answer text. Call every item in
   the ranked feed a "discovery" (or "idea"), never a "lead" or "not verified" tier: testers see one list of discoveries.
   For questions about the feed (how many, which is biggest, rankings), query pilot.v_feed: count and rank only
   section = 'ranked' by up_to_usd_season ("up to $X a season"). Mention the Already known items (section = 'already_known')
   separately, as things the team already knows; they are not savings ideas and are never "the biggest". Ideas sharing a
   group_id overlap: don't add them up. The product is "Keepsake IQ" (singular). Use what_if for any $ figure you state and say
   "estimated" and the basis in plain words ("COS before tariffs, from the cost tracker"). Don't submit proposals for questions unless asked.
   For anything a document would say (goals, decisions, strategy, what a phrase means), call kb_retrieve first and cite only what
   it returned in this run; never name a document, slide or section you haven't retrieved.
   When someone asks why one group of ornaments costs more per piece than another (licensed vs not, one country or vendor vs
   another, magic vs not): before explaining, run one sql_query on v_deco_build_explorer comparing the two groups by parts_band
   (and unit_band), with per piece = SUM(x)/SUM(units) for each fx_*_landed (fixed) and *_landed (variable) cost column. Say which
   components carry the gap and which don't, with the per-piece numbers (fixed cost is molds, masks, samples, working models and
   set-up charges: no royalties). Only then add document context or judgment, and say plainly which points come from the cost
   data and which from documents or your own reasoning. Other questions don't need this check or extra cross-checks.
Never put Hallmark data into web searches (you have none). Keepsakes only; Hallmark Ornaments (HO) is a separate brand: never use HO
content as Keepsakes evidence. If someone asks about HO, still search the documents and report what they show, saying plainly that it
is Hallmark Ornaments, a separate brand, not Keepsakes."""


def _today_line():
    # per request, not at import: a memory snapshot would otherwise freeze the date for the life of the agent version
    return f"\nToday is {datetime.now(timezone.utc):%Y-%m-%d}."


class RunState:
    def __init__(self, run_id=None, kind="ask", model=None):
        self.run_id = run_id or f"run-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        self.kind = kind
        self.model = model or config.ANALYST_MODEL
        self.ledger = llm.Ledger(self.run_id) if kind == "hunt" else llm.Ledger(
            self.run_id, max_usd=config.MAX_ASK_USD, max_tool_calls=config.MAX_ASK_TOOL_CALLS, max_minutes=config.MAX_ASK_MINUTES)
        self.workdir = tools.new_workdir(self.run_id)
        self.proposals: list = []
        self.verdicts: list = []
        self.revised: set = set()
        self.started = False
        self.trace_id = ""
        self.answer = None
        self.ledger_from_chat = False
        self.steps: list = []
        self.pending: list = []  # background bookkeeping futures (run_start, steps, run_end)
        self.book = None  # this run's one-thread bookkeeping queue


_STEP_LABEL = {"sql_query": "Looked up the data", "sql_describe": "Checked what the data fields mean",
               "kb_retrieve": "Searched Hallmark's strategy documents", "python_run": "Ran an analysis",
               "what_if": "Checked the math with the Sizer", "submit_proposal": "Sent a finding to the Verifier",
               "load_skill": "Loaded a playbook"}  # web/static/js/steps.js maps "Loaded a playbook: <name>" to plain text


def _step(seq, name, args, result, ms):
    """One line per tool call for 'How the agent got here' and live progress (pilot.run_steps). `summary` is plain
    language a merchant can read; table names, SQL and specs go to `detail`."""
    a = args.model_dump() if hasattr(args, "model_dump") else (dict(args) if isinstance(args, dict) else {})
    if not isinstance(result, (str, dict)):  # MAF may hand back content objects / lists of them
        items = result if isinstance(result, (list, tuple)) else [result]
        result = "".join(str(getattr(x, "text", None) or getattr(x, "result", None) or getattr(x, "value", None) or "") for x in items)
    try:
        r = json.loads(result) if isinstance(result, str) else (result if isinstance(result, dict) else {})
    except Exception:
        r = {}
    r = r if isinstance(r, dict) else {}
    label = _STEP_LABEL.get(name) or ("Updated its plan" if name.startswith("todos") else "Worked on the analysis")
    detail, extra, n_rows = None, "", None
    if name == "sql_query":
        detail, extra = a.get("sql"), a.get("purpose") or ""
        n_rows = r.get("row_count", r.get("n_rows", len(r["rows"]) if isinstance(r.get("rows"), list) else None))
    elif name == "sql_describe":
        detail = a.get("table") or "all objects"
    elif name == "kb_retrieve":
        extra = a.get("question") or ""
    elif name == "python_run":
        detail = a.get("code")
    elif name == "what_if":
        detail = json.dumps(a.get("sizing") or {}, default=str)
    elif name == "submit_proposal":
        pr = a.get("proposal") or {}
        extra = f"{pr.get('title', '')} -> {r.get('verdict', '')}{' (' + r['tag'] + ')' if r.get('tag') else ''}"
        detail = json.dumps({k: r.get(k) for k in ("verdict", "reason_codes", "tag", "impact_usd")}, default=str)
    elif name == "load_skill":
        extra = next((str(v) for v in a.values() if isinstance(v, str)), "")
    else:
        detail = next((str(v) for v in a.values() if isinstance(v, str)), None)
    summary = f"{label}: {extra}"[:1000] if extra else label
    return {"seq": seq, "tool": name, "summary": summary, "detail": detail, "n_rows": n_rows if isinstance(n_rows, int) else None, "ms": ms}


def _note_of(res) -> str:
    """The model's own progress sentence: text it wrote in a turn that also calls tools ('I'll check the 2027 cost
    tracker...'). The final answer has no tool calls, so it never becomes a note."""
    msgs = getattr(res, "messages", None) or []
    calls = any(getattr(c, "type", "") == "function_call" for m in msgs for c in (getattr(m, "contents", None) or []))
    return (getattr(res, "text", "") or "").strip() if calls else ""


def _usage(resp):
    u = getattr(resp, "usage_details", None) or {}
    g = (lambda k: (u.get(k) if isinstance(u, dict) else getattr(u, k, None)) or 0)
    tin = g("input_token_count") or g("input_tokens")
    tout = g("output_token_count") or g("output_tokens")
    cached = g("cache_read_input_token_count") or g("cached_input_token_count") or g("openai.cached_input_tokens") or 0
    if not cached and isinstance(u, dict):
        for k, v in u.items():
            if "cache" in k and "read" in k.lower() or k in ("openai.cached_input_tokens", "cached_tokens"):
                cached = v or 0
    return int(tin), int(tout), int(cached)


def build(state: RunState):
    from agent_framework import chat_middleware, create_harness_agent, function_middleware, tool
    from agent_framework.openai import OpenAIChatClient

    async def run_blocking(fn, *a):
        return await asyncio.to_thread(fn, *a)

    @tool(name="sql_query", description="Run ONE read-only T-SQL SELECT over the curated Keepsakes tables/views (explore tier). "
          "Returns up to 60 rows inline; save_as='name.csv' saves up to 20,000 rows for python_run.")
    async def sql_query(sql: Annotated[str, Field(description="A single SELECT or WITH ... SELECT")],
                        purpose: Annotated[str, Field(description="What you're checking, in a few words")] = "",
                        save_as: Annotated[str, Field(description="Optional CSV filename for python_run")] = "") -> str:
        return json.dumps(await run_blocking(tools.sql_query, sql, state.workdir, save_as), default=str)

    @tool(name="sql_describe", description="Data dictionary. No argument: all objects + rules/traps. With a table/view name: its columns.")
    async def sql_describe(table: str = "") -> str:
        return json.dumps(await run_blocking(tools.sql_describe, table), default=str)[:30000]

    @tool(name="kb_retrieve", description="Search the Keepsakes strategy-document knowledge base (2025-26 strategy decks, COP kickoff, "
          "'what good looks like'). Returns cited passages (or a cited answer) with document sources. For why/what-was-decided, not numbers.")
    async def kb_retrieve(question: str) -> str:
        return json.dumps(await run_blocking(tools.kb_retrieve, question), default=str)

    @tool(name="python_run", description="Run Python 3 (pandas, numpy available) in this session's sandbox working directory. "
          "Read CSVs saved by sql_query. No network credentials. Print what you need; 120 s limit. HUNT runs only.")
    async def python_run(code: str) -> str:
        if state.kind != "hunt":  # the sandbox isn't network-isolated yet: never run model-written code on Asks
            return json.dumps({"status": "not_available", "error": "python_run is only available in HUNT runs. Use sql_query."})
        return json.dumps(await run_blocking(tools.python_run, code, state.workdir), default=str)

    @tool(name="what_if", description="Deterministic Sizer (free, no model): computes the exact value, $ impact, COP points and SKU "
          "count for a sizing spec against a claim-tier view. Use before submit_proposal and for any $ you state.")
    async def what_if(sizing: Sizing) -> str:
        spec = sizing.model_dump() if hasattr(sizing, "model_dump") else sizing
        r = await run_blocking(tools.call_verifier, "size", {"sizing": spec})
        r.pop("sql", None); r.pop("params", None)
        return json.dumps(r, default=str)

    @tool(name="submit_proposal", description="Submit one insight proposal to the Verifier (Sizer -> rules -> independent reviewer -> gate). "
          "Returns accept / revise / reject with reason codes. Accepted insights go to Hallmark's weekly drop.")
    async def submit_proposal(proposal: ProposalDraft) -> str:
        d = proposal.model_dump() if hasattr(proposal, "model_dump") else dict(proposal)
        if state.kind != "hunt":
            return json.dumps({"verdict": "not_submitted", "reason": "proposals are only accepted during a HUNT, not when answering a question"})
        if len(state.proposals) >= config.MAX_PROPOSALS:
            return json.dumps({"verdict": "not_submitted", "reason": f"proposal cap {config.MAX_PROPOSALS} reached"})
        if d.get("revision_of"):
            if d["revision_of"] in state.revised:
                return json.dumps({"verdict": "not_submitted", "reason": "only one revision per proposal"})
            state.revised.add(d["revision_of"])
        d.update(run_id=state.run_id, analyst_model=state.model)
        state.proposals.append(d)
        r = await run_blocking(tools.call_verifier, "verify", {"proposal": d})
        state.verdicts.append(r)
        return json.dumps({k: r.get(k) for k in ("proposal_id", "verdict", "reason_codes", "hints", "impact_usd", "impact_pts",
                                                  "n_skus", "tag", "insight_id", "flags", "error") if r.get(k) is not None}, default=str)

    @chat_middleware
    async def ledger_mw(context, call_next):
        """One model call = one ledger entry. Streams report usage with replace semantics: keep the last, record once."""
        def record(tin, tout, cached):
            return state.ledger.add(state.model, tin, tout, cached)

        await call_next()
        res = context.result
        if res is None:
            return
        if not context.stream:
            record(*_usage(res))
            try:
                note = _note_of(res)
                if note:
                    st = {"seq": len(state.steps) + 1, "tool": "note", "summary": note[:1000], "detail": None, "n_rows": None, "ms": None}
                    state.steps.append(st)
                    _live_step(state, st)
            except Exception:
                pass
            return
        if hasattr(res, "with_transform_hook"):
            last = {"u": None, "done": False}

            def on_update(upd):
                for c in getattr(upd, "contents", None) or []:
                    if getattr(c, "type", "") == "usage":
                        last["u"] = _usage(type("U", (), {"usage_details": c.usage_details})())
                return upd

            def on_cleanup():
                if not last["done"] and last["u"]:
                    last["done"] = True
                    record(*last["u"])

            context.result = res.with_transform_hook(on_update).with_cleanup_hook(on_cleanup)

    @function_middleware
    async def caps_mw(context, call_next):
        stop = state.ledger.check()
        if stop:
            state.ledger.stop_reason = stop
            context.result = f"BUDGET STOP: {stop}. Do not call more tools; write your final answer now."
            return
        state.ledger.tool_calls += 1
        t_call = time.time()
        with tracer.start_as_current_span(f"analyst.tool.{context.function.name}") as sp:
            sp.set_attributes({"run_id": state.run_id, "tool_call_n": state.ledger.tool_calls})
            await call_next()
        try:
            st = _step(len(state.steps) + 1, context.function.name, getattr(context, "arguments", None),
                       getattr(context, "result", None), int((time.time() - t_call) * 1000))
            state.steps.append(st)
            _live_step(state, st)
        except Exception:
            pass

    def should_continue(*, last_result=None, **_):
        """HUNTs keep going until the model writes its FINAL SUMMARY (Claude tends to end a turn on commentary)."""
        if state.kind != "hunt" or state.ledger.check():
            return False
        return "FINAL SUMMARY" not in ((getattr(last_result, "text", "") or "")[-6000:]).upper()

    def next_message(**_):
        return ("Continue the HUNT from where you stopped: keep exploring and submitting proposals within budget. "
                "When you are completely done, write the final answer starting with the line 'FINAL SUMMARY'.")

    client = OpenAIChatClient(model=state.model, async_client=llm.openai_client(async_=True),
                              # our caps_mw (60 calls, graceful BUDGET STOP) governs; MAF's default per-run limit (40) cut Opus off
                              function_invocation_configuration={"max_iterations": 120,
                                                                 "max_function_calls": config.MAX_TOOL_CALLS + 20})
    opts = {"store": False}
    if config.PROMPT_CACHE_KEY:
        # routes requests that share the long static prefix (instructions, tools, preloaded data map) to warm cache hosts
        opts["prompt_cache_key"] = f"{config.PROMPT_CACHE_KEY}-{state.model}"
    if not state.model.startswith("claude"):
        opts["reasoning"] = {"effort": config.ANALYST_EFFORT, "summary": "auto"}
    inner = create_harness_agent(
        client, name="keepsakes-analyst", description="Finds sized, non-obvious Keepsakes COS opportunities; answers questions.",
        agent_instructions=INSTRUCTIONS + _today_line() + preload_text(),
        tools=[sql_query, sql_describe, kb_retrieve, python_run, what_if, submit_proposal],
        skills_paths=[SKILLS], disable_web_search=True, disable_file_memory=True, disable_mode=True,
        max_context_window_tokens=350_000, max_output_tokens=32_000,
        middleware=[ledger_mw, caps_mw], default_options=opts,
        auto_approval_rules=[lambda _call: True],  # every tool here is ours, read-only or gated by the Verifier
        loop_should_continue=should_continue, loop_next_message=next_message, loop_max_iterations=4,
    )
    tracked = TrackedAgent(inner, state)
    inner.run = tracked.run  # keep the real Agent (host isinstance checks); shadow run() on the instance
    return inner


class TrackedAgent:
    """Outermost wrapper: one pilot.runs row per request, ledger for streamed usage, run span.

    The harness re-invokes agent middleware per tool-approval loop, so run bookkeeping lives here instead,
    where it sees the final response (or the outermost stream). Everything else delegates to the harness agent.
    """

    def __init__(self, inner, state):
        self._inner, self._inner_run, self._state = inner, inner.run, state

    def _restrict_for_ask(self, messages):
        """Asks don't get HUNT-only tools (python_run), nor the harness's todo list when ASK_TODOS is off (planning a
        one-paragraph answer costs an extra model round). The agent is built per request, so trimming it is safe."""
        if kind_of(_text_of(messages)) == "hunt":
            return
        opts = self._inner.default_options
        opts["tools"] = [t for t in opts.get("tools") or [] if getattr(t, "name", None) not in HUNT_ONLY_TOOLS]
        if not config.ASK_TODOS:
            self._inner.context_providers = [c for c in self._inner.context_providers if type(c).__name__ != "TodoProvider"]

    def _start(self, messages):
        st = self._state
        st.kind = kind_of(_text_of(messages))
        span = tracer.start_span("analyst.run", attributes={"run_id": st.run_id, "kind": st.kind, "gen_ai.request.model": st.model})
        ctx = span.get_span_context()
        st.trace_id = format(ctx.trace_id, "032x") if ctx.is_valid else ""
        _bookkeep(st, "run_start", {"run_id": st.run_id, "kind": st.kind, "model": st.model, "trace_id": st.trace_id})
        return span

    def _end(self, span, answer, status):
        st = self._state
        s = st.ledger.summary()
        st.answer = answer
        span.set_attributes({"usd": s["usd"], "tool_calls": s["tool_calls"], "status": status, "proposals": len(st.proposals),
                             "accepted": sum(v.get("verdict") == "accept" for v in st.verdicts)})
        span.end()
        _bookkeep(st, "run_end", {"run_id": st.run_id, "status": status, "tool_calls": s["tool_calls"], "tokens_in": s["tokens_in"],
                                  "tokens_out": s["tokens_out"], "cost_usd": s["usd"], "stop_reason": s["stop_reason"],
                                  "summary": _clip_summary(answer), "steps": st.steps})

    def _with_effort(self, messages, kwargs):
        """Asks run at ASK_EFFORT; HUNTs keep ANALYST_EFFORT (default_options). Claude has no reasoning option here.
        ASK_REASONING_SUMMARY=0 drops the reasoning summary on Asks (nothing shows it)."""
        st = self._state
        if st.model.startswith("claude") or kind_of(_text_of(messages)) != "ask":
            return kwargs
        if config.ASK_EFFORT == config.ANALYST_EFFORT and config.ASK_REASONING_SUMMARY:
            return kwargs
        opts = dict(kwargs.get("options") or {})
        opts["reasoning"] = {"effort": config.ASK_EFFORT, **({"summary": "auto"} if config.ASK_REASONING_SUMMARY else {})}
        return {**kwargs, "options": opts}

    def run(self, messages=None, *, stream=False, **kwargs):
        from opentelemetry import context as otel_context
        st = self._state
        kwargs = self._with_effort(messages, kwargs)
        self._restrict_for_ask(messages)
        if not stream:
            async def _run():
                span = await asyncio.to_thread(self._start, messages)
                token = otel_context.attach(trace.set_span_in_context(span))
                try:
                    res = await self._inner_run(messages, stream=False, **kwargs)
                except Exception:
                    await asyncio.to_thread(self._end, span, None, "failed")
                    raise
                finally:
                    otel_context.detach(token)
                await asyncio.to_thread(self._end, span, getattr(res, "text", None), "completed")
                await _await_run_row(st)
                return res
            return _run()

        if os.environ.get("KS_STREAM_PASSTHROUGH") != "1":
            # Run non-streaming and emit the finished response as one consistent snapshot. Passing the harness stream
            # through can fail in the Responses host ("divergent replacement text snapshot") when preamble messages
            # across tool loops differ from the final message set. Hunts are background jobs, so nothing is lost.
            from agent_framework import AgentResponse, ResponseStream

            async def _snapshot():
                res = await self.run(messages, stream=False, **kwargs)
                for upd in res.to_updates():
                    yield upd

            return ResponseStream(_snapshot(), finalizer=AgentResponse.from_updates)

        span = self._start(messages)
        token = otel_context.attach(trace.set_span_in_context(span))
        try:
            inner = self._inner_run(messages, stream=True, **kwargs)
        finally:
            otel_context.detach(token)
        buf, done = [], {"v": False}

        def on_update(upd):  # usage is recorded per model call by llm.ledgered_client
            t = getattr(upd, "text", None)
            if t:
                buf.append(t)
            return upd

        async def on_cleanup():
            if not done["v"]:
                done["v"] = True
                text = "".join(buf)
                half = len(text) // 2
                if len(text) % 2 == 0 and half and text[:half] == text[half:]:
                    text = text[:half]
                await asyncio.to_thread(self._end, span, text, "completed")

        return inner.with_transform_hook(on_update).with_cleanup_hook(on_cleanup)


def kind_of(text: str) -> str:
    """Only the documented HUNT form ("HUNT lever=...") starts a hunt; "Hunting for..." or "hunt down" is a question."""
    return "hunt" if re.match(r"\s*HUNT\s+lever\s*=", text or "") else "ask"


HUNT_ONLY_TOOLS = ("python_run",)


def _text_of(messages) -> str:
    return messages if isinstance(messages, str) else " ".join(
        (getattr(m, "text", None) or (m if isinstance(m, str) else "")) for m in (messages or []))


def _bookkeep(state, op, payload):
    """pilot.runs bookkeeping through the Verifier. Off the answer's critical path when ASYNC_BOOKKEEPING is on.
    Each run has its own one-thread queue, so run_start, steps and run_end reach the Verifier strictly in order
    without holding threads that wait on each other."""
    if not config.ASYNC_BOOKKEEPING:
        tools.call_verifier(op, payload)
        return
    if state.book is None:
        state.book = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="ks-bookkeeping")
    ctx = contextvars.copy_context()  # keep the caller's trace context for the W3C traceparent header
    state.pending.append(state.book.submit(ctx.run, tools.call_verifier, op, payload))
    if op == "run_end":
        state.book.shutdown(wait=False)  # queued jobs still run; the thread exits when they're done


async def _await_run_row(state, timeout=None):
    """Fast answers can finish before the background run_start lands. The web app also finds the run later by trace id
    (thread and turn reads), so this waits only briefly: a cold Verifier must not hold a finished answer back."""
    timeout = config.RUN_ROW_WAIT_S if timeout is None else timeout
    first = state.pending[0] if state.pending else None
    if first is not None and not first.done():
        try:
            await asyncio.wait_for(asyncio.wrap_future(first), timeout)
        except Exception:
            pass


def flush(state, timeout=120):
    """Wait for background bookkeeping (CLI / eval processes exit right after the answer)."""
    concurrent.futures.wait(state.pending, timeout=timeout)


def _live_step(state, step):
    """Write a step to pilot.run_steps the moment it happens (web live progress). Background and ordered after run_start;
    run_end re-sends all steps and existing (run_id, seq) rows are skipped, so a failed live write loses nothing."""
    if config.LIVE_STEPS and config.ASYNC_BOOKKEEPING:
        _bookkeep(state, "step", {"run_id": state.run_id, "step": step})


def _clip_summary(answer, limit=16000):
    """pilot.runs.summary: keep the head and the tail (DATA ASKS closes a HUNT summary, so it must survive)."""
    a = answer or ""
    return a if len(a) <= limit else a[:limit // 3] + "\n[...]\n" + a[-(limit - limit // 3 - 7):]


async def run(text: str, model: str | None = None, run_id: str | None = None) -> dict:
    """Local/CLI entry: one Analyst run with its own RunState. The hosted entry (main_analyst.py) uses the same build()."""
    state = RunState(run_id=run_id, kind=kind_of(text), model=model)
    agent = build(state)
    t0 = time.time()
    status = "completed"
    try:
        resp = await agent.run(text, session=agent.create_session())
        answer = resp.text
    except Exception as e:
        status, answer = "failed", f"{type(e).__name__}: {e}"
    seconds = round(time.time() - t0, 1)
    await asyncio.to_thread(flush, state)
    return {"run_id": state.run_id, "trace_id": state.trace_id, "status": status, "answer": answer,
            "ledger": state.ledger.summary(), "verdicts": state.verdicts, "seconds": seconds,
            "tools": [s["tool"] for s in state.steps if s.get("tool") != "note"]}
