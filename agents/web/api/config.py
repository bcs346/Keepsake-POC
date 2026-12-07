"""BFF settings. Everything is overridable by environment variable; nothing here is a secret."""
import os


def env(name, default=None, cast=str):
    v = os.environ.get(name)
    return default if v in (None, "") else cast(v)


APP_VERSION = env("KS_APP_VERSION", "c1-2026.11.30")

# Azure Container Apps injects IDENTITY_ENDPOINT for managed identity. Locally we use your az login.
IN_AZURE = bool(os.environ.get("IDENTITY_ENDPOINT") or os.environ.get("CONTAINER_APP_NAME"))
APP_CLIENT_ID = env("AZURE_CLIENT_ID", "8b43309f-ced8-41ad-a1db-5d717496f4a4")  # id-keepsakes-app (user-assigned)
DEV_USER = env("KS_DEV_USER")  # local only; ignored in Azure
# Sign-in. KS_EASYAUTH=1 once Easy Auth is on (infra/app-auth.json): only then are the X-MS-CLIENT-PRINCIPAL* headers trusted
# in Azure. Who gets in: members of KS_ALLOWED_GROUPS (Entra group object IDs, from the token's groups claim) or KS_ADMIN_OIDS.
EASYAUTH = env("KS_EASYAUTH", "0") == "1"
ALLOWED_GROUPS = {g.strip().lower() for g in env("KS_ALLOWED_GROUPS", "60f4a2ba-6c69-4298-b041-e12ec64f473f").split(",") if g.strip()}  # SG-Keepsakes-IQ-Pilot
ADMIN_OIDS = {g.strip().lower() for g in env("KS_ADMIN_OIDS", "").split(",") if g.strip()}
# Named people let in without the group (access only; nothing else differs for them).
ALLOWED_OIDS = {g.strip().lower() for g in env("KS_ALLOWED_OIDS", "").split(",") if g.strip()}
# Admin dev key (api/access.py, /_dev): an ACA secret, plus the identity it signs in as. Not for testers.
PREVIEW_KEY = env("KS_PREVIEW_KEY")
PREVIEW_USER = env("KS_PREVIEW_USER")
API_DOCS = env("KS_API_DOCS", "0") == "1"  # /api/docs + /api/openapi.json are off unless explicitly enabled (local dev)

# SQL: one identity (id-keepsakes-app) in roles keepsakes_app (pilot.* read, feedback/ask_turns insert) and
# keepsakes_explorer (dbo read, used only for SKU rows through the explore-tier guard).
SQL_SERVER = env("KS_SQL_SERVER", "sql-keepsakes-cos-poc.database.windows.net")
SQL_DB = env("KS_SQL_DB", "sqldb-keepsakes-cos")
SQL_APP_USER = env("KS_SQL_APP_USER", "id-keepsakes-app")  # local EXECUTE AS target
SQL_POOL = env("KS_SQL_POOL", 4, int)

# Foundry hosted agents
ACCOUNT = env("KS_FOUNDRY_ACCOUNT", "fdry-keepsakes-cos-poc")
PROJECT = env("KS_FOUNDRY_PROJECT", "proj-keepsakes-cos-poc")
PROJECT_ENDPOINT = env("FOUNDRY_PROJECT_ENDPOINT", f"https://{ACCOUNT}.services.ai.azure.com/api/projects/{PROJECT}")
PROJECT_RESOURCE_ID = env("KS_FOUNDRY_PROJECT_ID")  # optional ARM id, stamped on trace annotations
ANALYST_AGENT = env("KS_ANALYST_AGENT", "keepsakes-analyst")
VERIFIER_AGENT = env("KS_VERIFIER_AGENT", "keepsakes-verifier")
VERIFIER_SESSION = env("KS_VERIFIER_SESSION")  # what-ifs share one warm Verifier session; default ks-web-verifier-v<version>
FOUNDRY_SCOPE = "https://ai.azure.com/.default"

# Ask: one attempt gets ASK_TIMEOUT_S; transient failures retry automatically. Each user's asks reuse one Foundry agent
# session ("ks-ask-<hash of upn>"), so the Analyst's sandbox stays warm between questions (idles out after 30 min).
ASK_TIMEOUT_S = env("KS_ASK_TIMEOUT_S", 150, float)
ASK_MAX_ATTEMPTS = env("KS_ASK_MAX_ATTEMPTS", 2, int)
ASK_POLL_S = env("KS_ASK_POLL_S", 0.5, float)    # server -> Foundry
ASK_POLL_MS = env("KS_ASK_POLL_MS", 750, int)    # browser -> server (/api/config ask.poll_ms)
ASK_WARM_EVERY_S = env("KS_ASK_WARM_EVERY_S", 25 * 60, float)  # prewarm a user's session at most this often (idle-out is 30 min)
ASK_MAX_CHARS = 4000
ASK_WORKERS = env("KS_ASK_WORKERS", 4, int)
ASK_MAX_RUNNING_PER_USER = env("KS_ASK_MAX_RUNNING_PER_USER", 3, int)  # open = running or waiting in a thread
ASK_MAX_PER_HOUR = env("KS_ASK_MAX_PER_HOUR", 40, int)
ASK_MAX_RUNNING_TOTAL = env("KS_ASK_MAX_RUNNING_TOTAL", 8, int)
VERIFIER_TIMEOUT_S = env("KS_VERIFIER_TIMEOUT_S", 90, float)

# SKU rows (explore tier)
ROWS_MAX = env("KS_ROWS_MAX", 2000, int)
CSV_MAX = env("KS_CSV_MAX", 20000, int)
ROWS_TIMEOUT_S = env("KS_ROWS_TIMEOUT_S", 30, int)

# Thumbnails
BLOB_ACCOUNT_URL = env("KS_BLOB_URL", "https://stkeepsakescospoc.blob.core.windows.net")
THUMBS_CONTAINER = env("KS_THUMBS_CONTAINER", "thumbs")

# App Insights (appi-keepsakes-cos-poc). The connection string is configuration, not a credential: ingestion is
# Entra-authenticated (Monitoring Metrics Publisher) unless KS_APPI_ENTRA=0. If unset, it's read from the project.
APPI_CONNECTION_STRING = env("APPLICATIONINSIGHTS_CONNECTION_STRING")
APPI_ENTRA = env("KS_APPI_ENTRA", "1") != "0"
APPI_APP_ID = env("KS_APPI_APP_ID", "4c902af1-43d9-4fcd-844f-453679e6620b")  # read-back for span lookup (optional)
APPI_READ = env("KS_APPI_READ", "1") != "0"

# Test rows are inserted with this suffix and left out of feed verdict counts by default.
TEST_UPN_SUFFIX = "@keepsakes.invalid"
DEV_TEST_USER = "e2e-test" + TEST_UPN_SUFFIX

# Feed header. Data dates come from SQL where stored (see insights.data_as_of); these are the fallbacks.
DROP_LABEL = env("KS_DROP_LABEL", "Drop 1")
# Where testers go with questions: the pilot's Teams channel. Set KS_SUPPORT_TEAMS (and
# KS_SUPPORT_TEAMS_URL for a link) once it's named. Until then the app says "the pilot's Teams channel".
SUPPORT = {"teams": env("KS_SUPPORT_TEAMS", ""),
           "teams_url": env("KS_SUPPORT_TEAMS_URL", ""),
           "name": env("KS_SUPPORT_NAME", "Nick SanGeorge (Microsoft)"),
           "email": env("KS_SUPPORT_EMAIL", "nsangeorge@microsoft.com"),
           "note": env("KS_SUPPORT_NOTE", "Questions or something broken?")}
DATA_AS_OF = env("KS_DATA_AS_OF", "2026-09-28")        # 2027 quantity workbook snapshot
TRACKER_AS_OF = env("KS_TRACKER_AS_OF", "2026-09-28")  # COS tracker files (their date isn't in SQL)

# "What data is in here" on the feed: every source the agents work from, in plain words. Source of truth:
# the kickoff data-sources note "What data is in Keepsake IQ" (snapshot 3 Dec 2026). Update both together.
DATA_CATALOG = {
    "numbers_intro": "Numbers come from Hallmark’s workbooks, loaded into a database. Every dollar figure is recalculated "
                     "from them.",
    "numbers": [
        {"name": "COS Trackers", "when": "2025 and 2026, booked",
         "what": "What each SKU cost at each step, its fixed and variable cost, tariff and COS %."},
        {"name": "2027 COS Tracker", "when": "2027 plan, Nov 2",
         "what": "Where 2027 lands by COS category against each category’s target, and how it moved since May."},
        {"name": "2027 Qty COS", "when": "2027, Sep 28",
         "what": "Which SKUs lost quantity, and what that does to fixed cost per piece."},
        {"name": "PLM line sheets", "when": "2025 to 2027",
         "what": "Every SKU’s spec: fixed cost by type, size, country, power source, licensed property and magic tier."},
        {"name": "Sell-through", "when": "2025 season, 2026 through Oct 24",
         "what": "Units shipped and sold, sell-through %, store productivity and merchandising pillars."},
        {"name": "Deco steps log (H.K.)", "when": "sale years 2024 to 2026",
         "what": "Deco and assembly steps per SKU, rate per step by vendor, parts and molds."},
        {"name": "Vendor quote breakdowns", "when": "2027, 30 Thailand quotes",
         "what": "Line-by-line quotes and the vendor’s suggested cost changes. A sample, not the whole line."},
        {"name": "Pre-Cost Form (rate card)", "when": "revised Mar 2026, parts dated 2017 to 2025",
         "what": "Hallmark’s expected rates by vendor location, to check a quote or price a concept."},
        {"name": "Component cost list", "when": "2017 to 2019",
         "what": "Which components SKUs carry. Old prices, so it’s used for structure, not today’s dollars."},
        {"name": "Product photos", "when": "944 photos, 2025 and 2026 line",
         "what": "Shape, colors and part count, used to group look-alike pieces."},
        {"name": "Finance reference", "when": "2027 to 2029",
         "what": "COS definition, freight multiplier, dollars per COP point and savings targets."},
    ],
    "documents": "Category strategies for 2025 and 2026, the 2026 Strategy PR Review, the COP reduction kickoff and the "
                 "tracker notes. They explain the why; numbers never come from them.",
    "footer": "Everything stays in Hallmark’s Azure tenant. Keepsakes and Hallmark Ornaments are kept separate.",
}

# The user's self-picked role. Stored on feedback/ask_turns rows only; never sent to the Analyst. The list generalizes the
# pilot tester roster's job titles (12/2). "other" comes with the tester's own words (role_other, feedback rows only).
ROLES = [
    {"id": "merchant", "label": "Merchant"},
    {"id": "procurement", "label": "Procurement"},
    {"id": "engineering", "label": "Engineering"},
    {"id": "art_director", "label": "Art director"},
    {"id": "finance", "label": "Finance"},  # 12/3: in the tester guide's role table
    {"id": "other", "label": "Other", "free_text": True},
]
ROLE_IDS = {r["id"] for r in ROLES}
ROLE_OTHER_MAX = 60
# Rows written before 12/2 can carry these ids; exports and the Ledger sync still need their labels. Not accepted on writes.
LEGACY_ROLES = {"product_dev": "Product development", "sourcing": "Sourcing"}
ROLE_LABELS = {**LEGACY_ROLES, **{r["id"]: r["label"] for r in ROLES}}

# Verdict calls (Form B). The first four are Ledger decisions: ids land in SQL and map to Ledger tabs; labels can
# change. score: trace annotation pass (1) / fail (0). "outside" ("Outside my expertise") is an abstention: it saves
# with Save verdict like the others (12/4: it used to save on the tap), has no Ledger tab, no pass/fail annotation, and is left
# out of Reviewer and gate calibration. The box is required
# on the four real calls and its prompts are neutral: they ask what drove the call, not who owns it.
DISPOSITIONS = [
    {"id": "pursue", "label": "Pursue it", "ledger_tab": "Active", "score": 1, "why_required": True,
     "why_prompt": "What's the main reason for your choice?", "ask_issues": True, "abstain": False, "reasons": []},
    {"id": "need_data", "label": "Need more data", "ledger_tab": "Data Asks", "score": 1, "why_required": True,
     "why_prompt": "What would help you decide?", "ask_issues": True, "abstain": False, "reasons": []},
    {"id": "already_known", "label": "Already known", "ledger_tab": "Closed & Archive", "score": 0, "why_required": True,
     "why_prompt": "What did your team already know?", "ask_issues": False, "abstain": False, "reasons": []},
    {"id": "drop", "label": "Drop it", "ledger_tab": "Closed & Archive", "score": 0, "why_required": True,
     "why_prompt": "What's the main reason for your choice?", "ask_issues": True, "abstain": False, "reasons": []},
    {"id": "outside", "label": "Outside my expertise", "ledger_tab": None, "score": None, "why_required": False,
     "why_prompt": None, "ask_issues": False, "abstain": True, "reasons": []},
    # Already-known items (tag rediscovery) answer one question instead of the four calls (redesign, 12/3):
    # "Does the tool get this number right?" It checks the Sizer against what Hallmark already knows. Not Ledger decisions.
    {"id": "known_yes", "label": "Yes, it's right", "ledger_tab": None, "score": 1, "why_required": True, "known_check": True,
     "why_prompt": "What did you check it against?", "ask_issues": False, "abstain": False, "reasons": []},
    {"id": "known_no", "label": "No, it's off", "ledger_tab": None, "score": 0, "why_required": True, "known_check": True,
     "why_prompt": "What's off? Give the right figure if you know it.", "ask_issues": False, "abstain": False, "reasons": []},
    {"id": "known_unsure", "label": "Not sure", "ledger_tab": None, "score": None, "why_required": False, "known_check": True,
     "why_prompt": "What would help you check?", "ask_issues": False, "abstain": False, "reasons": []},
]
for _d in DISPOSITIONS:
    _d.setdefault("known_check", False)
DISPOSITION_IDS = {d["id"]: d for d in DISPOSITIONS}
KNOWN_QUESTION = "Does the tool get this number right?"
KNOWN_TAG = "rediscovery"  # pilot.insights.tag of already-known items
# "Proposed feasibility N/10": Agree / Disagree / Unsure (optional; shown only when the item has a score).
# harder / right / easier are r38's values (pilot_v14.sql): older rows keep them, and a tab opened
# before the deploy can still save them.
FEASIBILITY_VIEWS = ("agree", "disagree", "unsure")
LEGACY_FEASIBILITY_VIEWS = ("harder", "right", "easier")
FEASIBILITY_NOTE_VIEWS = ("disagree", "harder", "easier")  # the answers that take a note
FEASIBILITY_NOTE_MAX = 1000
LEDGER_DISPOSITIONS = [d for d in DISPOSITIONS if d["ledger_tab"]]  # what the Ledger's Decision column may hold

# Reason chips were retired on 12/3 (Form B). The ids stay so older rows keep their labels, and an open tab from before the
# deploy can still save; no call offers them.
REASONS = [
    {"id": "big_enough", "label": "Big enough to matter"},
    {"id": "can_change_in_time", "label": "Can change in time"},
    {"id": "vendor_can_do_it", "label": "Vendor can do it"},
    {"id": "math_checks_out", "label": "Math checks out"},
    {"id": "vendor_quotes", "label": "Vendor quotes"},
    {"id": "current_volumes", "label": "Current-year volumes"},
    {"id": "freight_duty_rates", "label": "Freight or duty rates"},
    {"id": "quality_data", "label": "Quality data"},
    {"id": "in_ledger", "label": "Already in the Ledger"},
    {"id": "past_line_review", "label": "Done in a past line review"},
    {"id": "in_this_years_plan", "label": "In this year's plan"},
    {"id": "known_not_priority", "label": "Known, not a priority"},
    {"id": "math_off", "label": "The math is off"},
    {"id": "too_small", "label": "Too small to matter"},
    {"id": "cant_change_in_time", "label": "Can't change in time"},
    {"id": "vendor_constraint", "label": "Vendor constraint"},
    {"id": "quality_brand_risk", "label": "Quality or brand risk"},
    {"id": "tried_before", "label": "We tried this before"},
    {"id": "something_else", "label": "Something else"},
]
REASON_IDS = {r["id"] for r in REASONS}

# Verdict tags ("Anything here?", optional, Pursue / Need more data / Drop). Each maps to one fix in the agent loop:
# not_alike -> lever skills + Sizer cohort checks; numbers_off -> Sizer/SQL; rule_blocks -> hard rules / act-year locks;
# hurts_design / safe_design -> the Reviewer's art-director lens and the quality/price-value rule (safe gives positive examples).
ISSUES = [
    {"id": "not_alike", "label": "The compared SKUs aren't really alike"},
    {"id": "numbers_off", "label": "The dollar math or data looks off"},
    {"id": "rule_blocks", "label": "A licensor, vendor or timing rule blocks it"},
    {"id": "hurts_design", "label": "Hurts design or collector value"},
    {"id": "safe_design", "label": "Safe for design and collector value"},
]
ISSUE_IDS = {x["id"] for x in ISSUES}
ISSUE_EXCLUSIVE = ({"hurts_design", "safe_design"},)
# 12/2 "Which part is off?" ids, retired 12/3: labels for older rows; still accepted from a tab opened before the deploy.
LEGACY_ISSUES = {"data": "The data used", "number": "The dollar estimate", "logic": "The reasoning",
                 "feasibility": "Not doable in practice", "holds_up": "Nothing, it holds up",
                 "something_else": "Something else"}  # the tag was dropped 12/4: it added nothing after the note
ISSUE_LABELS = {**LEGACY_ISSUES, **{x["id"]: x["label"] for x in ISSUES}}
# "Outside my expertise" -> optional "Who should look at this?": one or more role ids, stored comma-joined in
# pilot.feedback.route_to (pilot_v15; older rows hold one id).
ROUTE_ROLES = [r for r in ROLES if r["id"] != "other"]
ROUTE_IDS = {r["id"] for r in ROUTE_ROLES}


def route_list(v) -> list:
    """route_to as a list of role ids, from a list, a comma-joined string (stored form) or None."""
    items = v if isinstance(v, list) else str(v or "").split(",")
    return [x.strip() for x in items if isinstance(x, str) and x.strip()]
# Retired 12/3 (Form B dropped them). Kept for older rows' labels and for a tab opened before the deploy.
CONFIDENCE = [{"id": "sure", "label": "Sure"}, {"id": "unsure", "label": "Not sure"}]
CONFIDENCE_IDS = {x["id"] for x in CONFIDENCE}
CHANGE_MIND_MAX = 1000
# Once per test window, outside any one discovery: kind "missed" (page = the drop label).
MISSED_PROMPT = "What did we miss? Where should the AI look next?"
FEEDBACK_KINDS = ("verdict", "answer", "app", "missed")
