"""Keepsakes IQ BFF. FastAPI app serving /api/* and the static frontend (agents/web/static).

  local:  KS_DEV_USER=you@hallmark.com KS_API_DOCS=1 python -m uvicorn api.main:app --port 8000   (run from agents/web)
  azure:  see ../Dockerfile; Container Apps Easy Auth supplies the user, id-keepsakes-app supplies Azure access.
Contract: api/CONTRACT.md.
"""
import logging, os
from typing import Any, Optional, Union

from . import telemetry

telemetry.setup()  # before the app exists, so request spans are instrumented

from fastapi import Depends, FastAPI, Query, Request  # noqa: E402
from fastapi.exceptions import HTTPException  # noqa: E402
from fastapi.responses import JSONResponse, Response  # noqa: E402
from pydantic import BaseModel, ConfigDict  # noqa: E402

from . import access, ask, auth, config, feedback, insights, sql, thumbs  # noqa: E402

log = logging.getLogger("keepsakes.web")
STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")

app = FastAPI(title="Keepsake IQ API", version=config.APP_VERSION, redoc_url=None,
              docs_url="/api/docs" if config.API_DOCS else None,
              openapi_url="/api/openapi.json" if config.API_DOCS else None)


class _TextGZip:
    """gzip for text (HTML, JS, CSS, JSON, CSV); images are already compressed."""
    SKIP = (".png", ".webp", ".jpg", ".jpeg", ".gif", ".ico")

    def __init__(self, app):
        from starlette.middleware.gzip import GZipMiddleware
        self.app, self.gz = app, GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].lower().endswith(self.SKIP):
            return await self.gz(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(_TextGZip)  # innermost: sees whole responses, so minimum_size applies


@app.middleware("http")
async def _no_store(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/api/") and not request.url.path.startswith("/api/thumbs/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    elif not request.url.path.startswith("/api/"):
        page = request.url.path in ("/", "/index.html")
        # Static files: revalidate every time (cheap 304 via ETag), so a deploy never leaves a browser on old JS modules.
        # The page itself is never cached, so the Clear-Site-Data below always reaches the browser (a 304 would skip it).
        resp.headers.setdefault("Cache-Control", "no-store" if page else "no-cache")
        # Browsers that cached modules before no-cache existed (or across a deploy) drop them once per app version.
        if page and resp.status_code in (200, 304) and request.cookies.get("ks_v") != config.APP_VERSION:
            resp.headers["Clear-Site-Data"] = '"cache"'
            resp.set_cookie("ks_v", config.APP_VERSION, max_age=90 * 24 * 3600, path="/", secure=True, httponly=True, samesite="lax")
    return resp


# Registered after _no_store, so it runs before it: nothing (static files included) is served to someone who isn't let in.
app.middleware("http")(access.middleware)

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
SECURITY_HEADERS = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                    "Referrer-Policy": "same-origin", "Strict-Transport-Security": "max-age=31536000",
                    "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    """Outermost, so access refusals and sign-in redirects get the headers too."""
    resp = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    return resp


@app.exception_handler(sql.Unavailable)
async def _db_waking(request: Request, exc: sql.Unavailable):
    """The serverless DB is resuming (~30 s after an idle hour), or every connection is busy. The browser shows the
    message and retries reads."""
    if isinstance(exc, sql.Busy):
        detail = {"code": "db_busy", "message": "The server is busy. Try again in a moment."}
    else:
        detail = {"code": "db_waking", "message": "The database is waking up after a quiet spell. This can take up to a minute."}
    return JSONResponse({"detail": detail}, status_code=503, headers={"Retry-After": "3"})


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": {"code": "server_error", "message": f"{type(exc).__name__}"}}, status_code=500)


User = Depends(auth.require_user)
ME_WAIT_S = 5  # /api/me gives up on role hints this soon while the DB wakes (the wake keeps going for the feed)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str
    conversation_id: Optional[str] = None
    thread_id: Optional[str] = None  # same thing as conversation_id
    insight_id: Optional[str] = None
    user_role: Optional[str] = None
    sent_at: Optional[float] = None  # browser clock (epoch ms) when the person pressed send; see ask.lead_of


class ShareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shared: bool


class WhatIfIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    share: Optional[float] = None
    measure: Optional[str] = None
    season_year: Optional[list[int] | int] = None
    filters: Optional[list[dict[str, Any]]] = None
    peer_filters: Optional[list[dict[str, Any]]] = None


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="ignore")  # run_id / trace_id / proposal_id from the client are ignored: resolved server-side
    kind: str
    user_role: Optional[str] = None
    role_other: Optional[str] = None
    insight_id: Optional[str] = None
    turn_id: Optional[str] = None
    disposition: Optional[str] = None
    reasons: list[str] = []
    comment: Optional[str] = None
    rating: Optional[int] = None
    issues: list[str] = []
    confidence: Optional[str] = None
    change_mind: Optional[str] = None
    route_to: Union[str, list[str], None] = None  # one role id or several (pilot_v15); stored comma-joined
    feasibility_view: Optional[str] = None
    feasibility_note: Optional[str] = None
    feasibility_shown: Optional[int] = None
    page: Optional[str] = None
    app_version: Optional[str] = None


# ------------------------------------------------------------------ health
@app.get("/healthz", include_in_schema=False)
async def healthz():
    """Container Apps liveness/readiness probe: no dependencies, always fast. async, so it never waits for a worker
    thread when SQL waits hold the threadpool."""
    return {"status": "ok", "version": config.APP_VERSION}


@app.get("/api/health")
def health(deep: bool = False):
    out = {"status": "ok", "version": config.APP_VERSION, "in_azure": config.IN_AZURE}
    if deep:
        try:
            sql.fetch("app", "SELECT 1")
            out["sql"] = "ok"
        except Exception as e:  # noqa: BLE001
            out["sql"], out["status"] = f"error: {type(e).__name__}", "degraded"
        out["telemetry"] = telemetry.status()
    return out


# ------------------------------------------------------------------ me / config
@app.get("/api/me")
def me(hints: bool = True, user=User):
    """hints=0 (the browser already has a role) skips SQL, so the app shell never waits for the DB to wake. The role
    hints are only a preselect on the role page, so a waking DB returns them empty after a few seconds."""
    hint = other = None
    if hints:
        try:
            hint = sql.one("app", "SELECT TOP 1 user_role FROM (SELECT user_role, created_at FROM pilot.feedback WHERE user_upn = ? AND user_role IS NOT NULL "
                                  "UNION ALL SELECT user_role, created_at FROM pilot.ask_turns WHERE user_upn = ? AND user_role IS NOT NULL) x "
                                  "ORDER BY created_at DESC", (user["upn"], user["upn"]), wait_s=ME_WAIT_S)
            other = sql.one("app", "SELECT TOP 1 role_other FROM pilot.feedback WHERE user_upn = ? AND role_other IS NOT NULL "
                                   "ORDER BY created_at DESC", (user["upn"],), wait_s=ME_WAIT_S)
        except sql.Unavailable:
            pass
    role, role_other = (hint or {}).get("user_role"), (other or {}).get("role_other")
    if role in config.LEGACY_ROLES:  # a pre-12/2 pick: preselect its closest current option
        role, role_other = ("procurement", None) if role == "sourcing" else ("other", role_other or config.LEGACY_ROLES[role])
    return {**user, "role_hint": role, "role_other_hint": role_other if role == "other" else None,
            "roles": config.ROLES,
            "role_storage": "client: keep the picked role (localStorage) and send it as user_role on every write"}


@app.get("/api/config")
def app_config(user=User):
    return {"app_version": config.APP_VERSION, "roles": config.ROLES, "role_other_max": config.ROLE_OTHER_MAX,
            "dispositions": config.DISPOSITIONS,
            "reasons": config.REASONS, "issues": config.ISSUES, "issue_exclusive": [sorted(p) for p in config.ISSUE_EXCLUSIVE],
            "route_roles": config.ROUTE_ROLES,
            "missed_prompt": config.MISSED_PROMPT, "known_question": config.KNOWN_QUESTION,
            "feasibility_note_max": config.FEASIBILITY_NOTE_MAX, "feedback_kinds": list(config.FEEDBACK_KINDS),
            "ask": {"timeout_s": config.ASK_TIMEOUT_S, "max_attempts": config.ASK_MAX_ATTEMPTS, "poll_ms": config.ASK_POLL_MS,
                    "max_chars": config.ASK_MAX_CHARS},
            "rows": {"max": config.ROWS_MAX, "csv_max": config.CSV_MAX}, "support": config.SUPPORT,
            "data_catalog": config.DATA_CATALOG}


# ------------------------------------------------------------------ feed / insight
@app.get("/api/feed")
def get_feed(include_rejected: bool = False, include_test: bool = False, user=User):
    return insights.feed(user["upn"], include_rejected, include_test)


@app.get("/api/insights/{insight_id}")
def get_insight(insight_id: str, include_test: bool = False, user=User):
    return insights.detail(insight_id, user["upn"], include_test)


@app.get("/api/insights/{insight_id}/rows")
def get_rows(insight_id: str, limit: int = Query(None, ge=1, le=20000),
             side: str = Query("finding", pattern="^(finding|peer)$"), user=User):
    return insights.rows(insight_id, limit, side)


@app.get("/api/insights/{insight_id}/rows.csv")
def get_rows_csv(insight_id: str, side: str = Query("finding", pattern="^(finding|peer|both)$"), user=User):
    body = insights.rows_csv(insight_id, side)
    suffix = "" if side == "finding" else f"-{side}"
    return Response(body.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{insight_id}-rows{suffix}.csv"'})


@app.post("/api/insights/{insight_id}/whatif")
def post_whatif(insight_id: str, body: WhatIfIn, user=User):
    return insights.whatif(insight_id, body.model_dump(exclude_none=True))


@app.get("/api/runs/{run_id}/steps")
def get_steps(run_id: str, insight_id: str | None = Query(None, max_length=64), user=User):
    return insights.steps(run_id, insight_id, user["upn"])


@app.get("/api/thumbs/{size}/{year}/{name}")
def get_thumb(size: str, year: str, name: str, user=User):
    if not name.lower().endswith(".webp"):
        raise HTTPException(404, detail={"code": "not_found", "message": "No such thumbnail."})
    data = thumbs.get(size, year, name[:-5])
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


# ------------------------------------------------------------------ ask
@app.post("/api/ask", status_code=202)
def post_ask(body: AskIn, user=User):
    role = auth.clean_role(body.user_role)
    if body.thread_id and body.conversation_id and body.thread_id != body.conversation_id:
        raise HTTPException(422, detail={"code": "bad_conversation", "message": "thread_id and conversation_id differ."})
    return ask.submit(user, body.question, body.thread_id or body.conversation_id, body.insight_id, role, sent_at=body.sent_at)


@app.post("/api/ask/warm", status_code=202)
def post_warm(user=User):
    return ask.warm(user)


@app.get("/api/ask/{turn_id}")
def get_ask(turn_id: str, wait: float = Query(0, ge=0, le=25), user=User):
    return ask.wait(user, turn_id, wait) if wait else ask.get(user, turn_id)


@app.post("/api/ask/{turn_id}/cancel")
def post_cancel(turn_id: str, user=User):
    return ask.cancel(user, turn_id)


@app.post("/api/ask/{turn_id}/retry", status_code=202)
def post_retry(turn_id: str, user=User):
    return ask.retry(user, turn_id)


@app.get("/api/threads")
def get_threads(user=User):
    return ask.threads(user)


@app.get("/api/threads/{thread_id}")
def get_thread(thread_id: str, user=User):
    return ask.thread(user, thread_id)


@app.post("/api/threads/{thread_id}/share")
def post_share(thread_id: str, body: ShareIn, user=User):
    return ask.share(user, thread_id, body.shared)


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user=User):
    return ask.conversation(user, conversation_id)


# ------------------------------------------------------------------ feedback
@app.post("/api/feedback", status_code=201)
def post_feedback(body: FeedbackIn, user=User):
    role = auth.clean_role(body.user_role)
    return feedback.create(user, body.model_dump(), role, auth.clean_role_other(role, body.role_other))


# ------------------------------------------------------------------ frontend (files in ../static)
if os.path.isfile(os.path.join(STATIC, "index.html")):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
else:
    @app.get("/", include_in_schema=False)
    def root():
        return {"app": "Keepsake IQ", "api": "/api", "note": "Frontend not deployed yet (agents/web/static)."}
