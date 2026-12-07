"""Settings shared by both hosted agents. Everything overridable by environment variable."""
import os


def env(name, default=None, cast=str):
    v = os.environ.get(name)
    return default if v in (None, "") else cast(v)


HOSTED = bool(os.environ.get("FOUNDRY_AGENT_NAME"))  # injected by the hosted-agent platform

# Foundry
ACCOUNT = env("KS_FOUNDRY_ACCOUNT", "fdry-keepsakes-cos-poc")
PROJECT = env("KS_FOUNDRY_PROJECT", "proj-keepsakes-cos-poc")
PROJECT_ENDPOINT = env("FOUNDRY_PROJECT_ENDPOINT", f"https://{ACCOUNT}.services.ai.azure.com/api/projects/{PROJECT}")
OPENAI_V1 = env("KS_OPENAI_V1", f"https://{ACCOUNT}.openai.azure.com/openai/v1/")

# Models: Sol drives, Opus challenges; the reviewer is always the other model family
ANALYST_MODEL = env("KS_ANALYST_MODEL", "gpt-6.2-sol")
ANALYST_EFFORT = env("KS_ANALYST_EFFORT", "high")
ASK_EFFORT = env("KS_ASK_EFFORT", "medium")  # questions (not HUNTs): golden eval 22/22 at medium, 20/22 at low (12/02)
ASK_TODOS = env("KS_ASK_TODOS", "0") == "1"  # the harness todo list on Asks (HUNTs always have it); off saves a round
ASK_REASONING_SUMMARY = env("KS_ASK_REASONING_SUMMARY", "0") == "1"  # reasoning summaries on Asks (nothing shows them)
PROMPT_CACHE_KEY = env("KS_PROMPT_CACHE_KEY", "")  # e.g. "ks-analyst": prompt_cache_key on model calls ("" = none)
CACHE_INSTRUCTIONS = env("KS_CACHE_INSTRUCTIONS", "1") == "1"  # instructions as a cached developer message (llm.py)
OPUS = "claude-opus-5-5"
REVIEWER_FOR = {"gpt": OPUS, "claude": "gpt-6.2-astra"}


def reviewer_model(analyst_model: str) -> str:
    return REVIEWER_FOR["claude" if analyst_model.startswith("claude") else "gpt"]


# $ per 1M tokens: input, cached input, output (Foundry Global Standard catalog, 11/19)
PRICES = {
    "gpt-6.2-sol": (2.0, 0.20, 10.0),
    "gpt-6.2-astra": (8.0, 0.80, 40.0),
    "gpt-6.1-sol": (1.25, 0.125, 10.0),
    "claude-opus-5-5": (4.0, 0.40, 20.0),
}

# SQL
SQL_SERVER = env("KS_SQL_SERVER", "sql-keepsakes-cos-poc.database.windows.net")
SQL_DB = env("KS_SQL_DB", "sqldb-keepsakes-cos")
EXPLORER_USER = env("KS_SQL_EXPLORER_USER", "id-keepsakes-agents")  # local EXECUTE AS target (keepsakes_explorer)

# Foundry IQ
SEARCH_ENDPOINT = env("KS_SEARCH_ENDPOINT", "https://srch-keepsakes-cos-poc.search.windows.net")
SEARCH_API = env("KS_SEARCH_API", "2026-11-01-preview")
KB_NAME = env("KS_KB_NAME", "kb-keepsakes")
KB_MODE = env("KS_KB_MODE", "fast")  # fast: minimal-effort extractive passages; synthesis: the KB writes a cited answer

# Business constants (dataprep ref_metric; default KPI = tracker COS ex-tariff)
USD_PER_COP_POINT = 1_322_800.0          # 2026 Aug LE gross revenue / 100
KPI_BASIS = "tracker COS ex-tariff (2026: 32.35%)"
FREIGHT = 1.0515

# Caps (in code; Foundry cost controls don't cover Claude)
MAX_TOOL_CALLS = env("KS_MAX_TOOL_CALLS", 60, int)
MAX_MINUTES = env("KS_MAX_MINUTES", 45, float)
MAX_RUN_USD = env("KS_MAX_RUN_USD", 40.0, float)
MAX_PROPOSALS = env("KS_MAX_PROPOSALS", 12, int)
# Asks from the app get a much smaller budget: the app stops waiting at 150 s, and a cancel may not stop the run, so the
# run has to stop itself (BUDGET STOP -> the model writes its answer) before then.
MAX_ASK_TOOL_CALLS = env("KS_MAX_ASK_TOOL_CALLS", 25, int)
MAX_ASK_MINUTES = env("KS_MAX_ASK_MINUTES", 2.0, float)
MAX_ASK_USD = env("KS_MAX_ASK_USD", 2.0, float)
MAX_REVISIONS = 1
OVERLAP_NOTES = env("KS_OVERLAP_NOTES", "1") == "1"  # refresh count-once notes when the Verifier publishes (keepsakes/overlap.py)
OPUS_PILOT_CAP_USD = env("KS_OPUS_CAP_USD", 30.0, float)

# Gate
SIZE_TOLERANCE = 0.02
MIN_DISCOVERY_USD = env("KS_MIN_DISCOVERY_USD", 100_000.0, float)
REVIEW_PASS_MEAN = 3.5
REVIEW_PASS_EVIDENCE = 4
# Lead tier ("Lead, not verified"): >= MIN_DISCOVERY_USD, passes Sizer + rules, misses only the evidence bar, names its check
LEAD_MIN_MEAN = 3.0
LEAD_MIN_EVIDENCE = 3
# Act-year: 2027 costs are locked except freight/allocation; 2028 is the year with room to act
ACT_YEARS = (2027, 2028, 2029)

# Verifier endpoint the Analyst calls (local: http://localhost:8089/invocations; hosted: agent endpoint)
VERIFIER_URL = env("KS_VERIFIER_URL", "http://localhost:8089/invocations")
VERIFIER_AGENT = env("KS_VERIFIER_AGENT", "keepsakes-verifier")
# Every hosted call without agent_session_id gets a brand-new sandbox (~3-5 s cold start for ~0.3 s of work). Reusing one
# named session keeps the Verifier warm across Analyst runs. Sessions are scoped to the caller's identity. "off" = no pinning.
VERIFIER_SESSION = env("KS_VERIFIER_SESSION", "verifier")  # prefix of the named session (tools._verifier_session); "off" = none
VERIFIER_SESSION = "" if VERIFIER_SESSION.lower() in ("off", "none", "0") else VERIFIER_SESSION
# pilot.runs bookkeeping (run_start / run_end) runs in the background instead of blocking the answer
ASYNC_BOOKKEEPING = env("KS_ASYNC_BOOKKEEPING", "1") == "1"
RUN_ROW_WAIT_S = env("KS_RUN_ROW_WAIT_S", 1.5, float)  # most a finished answer waits for its pilot.runs row
# Write each step to pilot.run_steps as it happens (live progress in the web app), in the background
LIVE_STEPS = env("KS_LIVE_STEPS", "1") == "1"
# Inline the data-map skill + data dictionary in the instructions (saves the load_skill / sql_describe model round)
PRELOAD_CONTEXT = {"1": "all", "0": ""}.get(env("KS_PRELOAD_CONTEXT", "1"), env("KS_PRELOAD_CONTEXT", "1"))  # all | skill | "" (off)
# Tables whose columns are preloaded too (the ones Asks sql_describe most, 11/30-12/03); "" = none
PRELOAD_COLUMNS = [t for t in env("KS_PRELOAD_COLUMNS", "").split(",") if t.strip()]
