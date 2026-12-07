"""Who may use the app and how they get in. Runs before every route, static files included. Only /healthz and the tab icons are open.

Behind Easy Auth (KS_EASYAUTH=1, infra/app-auth.json): Easy Auth signs people in with Entra (keyless ID-token flow), strips
client-sent X-MS-CLIENT-PRINCIPAL* headers and passes every request on (AllowAnonymous). Then:
  - signed in and in a pilot group (KS_ALLOWED_GROUPS, via the token's groups claim) or an admin (KS_ADMIN_OIDS) -> in
  - signed in but neither -> 403 page saying who to ask
  - a valid admin dev-key cookie (KS_PREVIEW_KEY) -> in as KS_PREVIEW_USER
  - anyone else -> pages redirect to Entra sign-in; /api/* gets 401 with the sign-in URL
Without Easy Auth but with KS_PREVIEW_KEY (preview mode): identity headers are ignored and only the dev-key cookie gets in.
Locally (not in Azure, no key): open; identity comes from the headers (tests) or KS_DEV_USER.

Dev key (admin dev sign-in): GET /_dev shows a form; POST the key (constant-time compare) to get a 14-day HttpOnly cookie
"<issued_unix>.<HMAC-SHA256(key, issued)>". The key never goes in a URL. Rotating or removing the key ends every dev session.
"""
import base64, hashlib, hmac, html, logging, threading, time
from urllib.parse import parse_qs, quote, unquote, urlsplit

from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.requests import Request

from . import auth, config

log = logging.getLogger("keepsakes.web")

COOKIE = "ks_preview"
MAX_AGE_S = 14 * 24 * 3600
# Browsers fetch the tab icon without the app's cookie (and before sign-in), so the crown icons skip the gate (12/4).
OPEN_PATHS = {"/healthz", "/favicon.ico", "/favicon.svg", "/favicon-32.png", "/favicon-48.png", "/apple-touch-icon.png"}
DEV_PATH = "/_dev"
LOGIN = "/.auth/login/aad"
LOGOUT = "/.auth/logout?post_logout_redirect_uri=/"
DEV_FAIL_MAX, DEV_FAIL_WINDOW_S = 20, 900

_fails: dict[str, list[float]] = {}
_fails_lock = threading.Lock()


# ------------------------------------------------------------------ dev key
def dev_enabled() -> bool:
    return bool(config.PREVIEW_KEY)


def _sig(issued: str) -> str:
    return hmac.new(config.PREVIEW_KEY.encode(), f"keepsakes-preview:v1:{issued}".encode(), hashlib.sha256).hexdigest()


def make_cookie(now: float | None = None, test: bool = False) -> str:
    # "<issued>" signs in as KS_PREVIEW_USER; "<issued>t" as the test identity (automated runs). Both are HMAC-signed.
    issued = str(int(now if now is not None else time.time())) + ("t" if test else "")
    return f"{issued}.{_sig(issued)}"


def _cookie(request: Request) -> str | None:
    """'admin' or 'test' for a valid dev-key cookie, else None."""
    if not dev_enabled() or not config.PREVIEW_USER:
        return None
    raw = request.cookies.get(COOKIE) or ""
    issued, _, sig = raw.partition(".")
    test = issued.endswith("t")
    ts = issued[:-1] if test else issued
    if not ts.isdigit() or not sig:
        return None
    if not 0 <= time.time() - int(ts) <= MAX_AGE_S:
        return None
    return ("test" if test else "admin") if hmac.compare_digest(sig, _sig(issued)) else None


def cookie_valid(request: Request) -> bool:
    return _cookie(request) is not None


def _dev_user(kind: str = "admin") -> dict:
    """Test runs sign in as a clearly marked test identity, so their threads and ratings never land in a real account
    (feed verdict counts already leave out @keepsakes.invalid)."""
    upn = config.DEV_TEST_USER if kind == "test" else config.PREVIEW_USER.lower()
    return {"upn": upn, "name": upn.split("@")[0], "oid": None, "source": "dev_key_test" if kind == "test" else "dev_key", "idp": None}


def _too_many_fails(add: bool = False) -> bool:
    """One global counter: X-Forwarded-For is client-controlled, so a per-address count could be dodged."""
    now = time.time()
    with _fails_lock:
        recent = [t for t in _fails.get("all", []) if now - t < DEV_FAIL_WINDOW_S]
        if add:
            recent.append(now)
        _fails["all"] = recent
        return len(recent) >= DEV_FAIL_MAX


def _page(title: str, body: str, status: int) -> HTMLResponse:
    doc = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
           f"<title>{html.escape(title)} | Keepsake IQ</title><style>body{{font:15px/1.5 system-ui,sans-serif;color:#293035;background:#f3f4f3;"
           "margin:0;display:grid;place-items:center;min-height:100vh}main{max-width:30rem;padding:2rem}h1{font-size:1.25rem;margin:0 0 .5rem}"
           "input{font:inherit;width:100%;box-sizing:border-box;padding:.5rem;margin:.25rem 0 .75rem}button{font:inherit;padding:.5rem 1rem}"
           f"</style></head><body><main><h1>{html.escape(title)}</h1>{body}</main></body></html>")
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store"})


async def _dev(request: Request):
    if not dev_enabled() or not config.PREVIEW_USER:
        return JSONResponse({"detail": {"code": "not_found", "message": "Not found."}}, status_code=404)
    form = ('<form method="post" action="/_dev"><label for="k">Admin key</label>'
            '<input id="k" name="key" type="password" autocomplete="off" required>'
            '<label><input type="checkbox" name="as" value="test" style="width:auto;margin-right:.5rem">'
            f'Sign in as the test user ({html.escape(config.DEV_TEST_USER)}) for automated or throwaway testing</label><br><br>'
            '<button type="submit">Open the app</button></form>')
    if request.method == "GET":
        return _page("Admin access", "<p>For the Keepsake IQ team only. Pilot testers sign in with their Hallmark account.</p>" + form, 200)
    if request.method != "POST":
        return JSONResponse({"detail": {"code": "method_not_allowed", "message": "Use GET or POST."}}, status_code=405)
    if _too_many_fails():
        return _page("Too many tries", "<p>Wait 15 minutes and try again.</p>", 429)
    raw = (await request.body())[:2048].decode("utf-8", "replace")
    fields = parse_qs(raw)
    given = (fields.get("key") or [""])[0].strip()
    if not given or not hmac.compare_digest(given.encode(), config.PREVIEW_KEY.encode()):
        _too_many_fails(add=True)
        log.warning("dev key refused")
        return _page("Admin access", "<p>That key didn't work.</p>" + form, 401)
    test = (fields.get("as") or [""])[0] == "test"
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(COOKIE, make_cookie(test=test), max_age=MAX_AGE_S, path="/", httponly=True, secure=True, samesite="lax")
    resp.headers["Cache-Control"] = "no-store"
    log.info("dev key accepted (%s)", "test user" if test else "admin")
    return resp


# ------------------------------------------------------------------ Entra (Easy Auth)
def headers_trusted() -> bool:
    """X-MS-CLIENT-PRINCIPAL* can only be trusted behind Easy Auth, which strips client-sent copies (verified on ACA)."""
    return config.EASYAUTH or (not config.IN_AZURE and not dev_enabled())


def allowed(p: dict) -> bool:
    if not config.EASYAUTH:
        return True  # local: headers come from tests
    if (p.get("oid") or "").lower() in config.ADMIN_OIDS | config.ALLOWED_OIDS:
        return True
    return bool({g.lower() for g in p.get("groups") or []} & config.ALLOWED_GROUPS)


def _login_url(request: Request) -> str:
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if not target.startswith("/") or target[1:2] in ("/", "\\") or "\\" in target or "%5c" in target.lower():
        target = "/"
    return f"{LOGIN}?post_login_redirect_uri={quote(target, safe='/')}"


def _sign_in(request: Request):
    if request.url.path.startswith("/api/") or request.method not in ("GET", "HEAD"):
        return JSONResponse({"detail": {"code": "not_signed_in", "message": "Your sign-in has ended. Reload the page to sign in again.",
                                        "login": f"{LOGIN}?post_login_redirect_uri=/"}}, status_code=401)
    if request.method == "GET" and request.url.path in PAGE_PATHS:
        return _sign_in_page(request)
    return RedirectResponse(_login_url(request), status_code=302, headers={"Cache-Control": "no-store"})


# A shared link is /#/threads/<id>. The fragment never reaches the server, and Entra returns through a form POST that
# drops it, so a plain redirect lands a first-time visitor on the feed instead of the thread (seen 12/03 on a first open).
# The page itself therefore signs in from the browser: its script carries a "#/..." route through sign-in as ?ks_route=,
# and main.js puts it back.
PAGE_PATHS = ("/", "/index.html")
ROUTE_PARAM = "ks_route"
_SIGN_IN_JS = ("(function(){var m=document.getElementById('go'),t=m.getAttribute('data-target'),h=location.hash;"
               "if(/^#\\/[A-Za-z0-9\\-_\\/.~%]{0,300}$/.test(h)){t+=(t.indexOf('?')<0?'?':'&')+'" + ROUTE_PARAM + "='+encodeURIComponent(h);}"
               "location.replace('" + LOGIN + "?post_login_redirect_uri='+encodeURIComponent(t));})();")
_SIGN_IN_CSP = ("default-src 'none'; script-src 'sha256-" + base64.b64encode(hashlib.sha256(_SIGN_IN_JS.encode()).digest()).decode()
                + "'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


def _sign_in_page(request: Request) -> HTMLResponse:
    url = _login_url(request)
    target = unquote(url.split("post_login_redirect_uri=", 1)[1])  # the same checked same-site path as the redirect
    body = (f"<p id=\"go\" data-target=\"{html.escape(target)}\">Signing you in…</p>"
            f"<noscript><p><a href=\"{html.escape(url)}\">Sign in</a></p></noscript><script>{_SIGN_IN_JS}</script>")
    resp = _page("Signing in", body, 200)
    resp.headers["Content-Security-Policy"] = _SIGN_IN_CSP
    return resp


def _no_access(request: Request, p: dict):
    who = p.get("upn") or "your account"
    msg = ("Your account isn't in the Keepsake IQ pilot group yet." if not p.get("groups_overage") else
           "We couldn't check your pilot group membership.")
    contact = f"{config.SUPPORT['name']} ({config.SUPPORT['email']})"
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": {"code": "no_access", "message": f"{msg} Ask {contact} to add you."}}, status_code=403)
    body = (f"<p>You're signed in as <strong>{html.escape(who)}</strong>. {html.escape(msg)}</p>"
            f"<p>Ask {html.escape(contact)} to add you, then try again. If this is the wrong account, "
            f"<a href=\"{LOGOUT}\">sign out</a>.</p>")
    return _page("You don't have access yet", body, 403)


def _locked(request: Request):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": {"code": "preview_required", "message": "Sign-in isn't set up yet."}}, status_code=401)
    return _page("Sign-in isn't set up yet", "<p>This preview is open to invited people only. Ask the Keepsake IQ team for access.</p>", 401)


def resolve(request: Request):
    """(user, None) to let the request in, or (None, response) to refuse it."""
    ea = auth.easyauth_principal(request) if headers_trusted() else None
    if ea and ea["upn"]:
        if allowed(ea):
            return {k: ea[k] for k in ("upn", "name", "oid", "source", "idp")}, None
        if (kind := _cookie(request)):
            return _dev_user(kind), None
        log.warning("access refused for oid=%s (not in an allowed group)", ea.get("oid"))
        return None, _no_access(request, ea)
    if (kind := _cookie(request)):
        return _dev_user(kind), None
    if config.EASYAUTH:
        return None, _sign_in(request)
    if dev_enabled():
        return None, _locked(request)
    if config.DEV_USER and not config.IN_AZURE:
        upn = config.DEV_USER.lower()
        return {"upn": upn, "name": upn.split("@")[0], "oid": None, "source": "dev", "idp": None}, None
    # In Azure with neither Easy Auth nor a dev key nothing gets in: identity headers aren't trustworthy there.
    return None, JSONResponse({"detail": {"code": "not_signed_in", "message": "Sign in to use Keepsake IQ."}}, status_code=401)


def _cross_site(request: Request):
    """CSRF guard for anything that isn't a read: browsers send Sec-Fetch-Site and Origin on cross-site POSTs."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    hosts = {(request.headers.get(h) or "").lower() for h in ("host", "x-forwarded-host")} - {""}
    bad = (site is not None and site not in ("same-origin", "none")) or \
          (origin is not None and urlsplit(origin).netloc.lower() not in hosts)
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not bad and request.url.path.startswith("/api/") and int(request.headers.get("content-length") or 0) > 0 \
            and ctype != "application/json":
        return JSONResponse({"detail": {"code": "bad_content_type", "message": "Send JSON."}}, status_code=415)
    if bad:
        log.warning("cross-site %s %s refused", request.method, request.url.path)
        return JSONResponse({"detail": {"code": "cross_site", "message": "Requests from other sites aren't allowed."}}, status_code=403)
    return None


async def middleware(request: Request, call_next):
    path = request.url.path
    if path in OPEN_PATHS:
        return await call_next(request)
    refusal = _cross_site(request)
    if refusal is not None:
        return refusal
    if path == DEV_PATH:
        return await _dev(request)
    user, refusal = resolve(request)
    if refusal is not None:
        return refusal
    request.state.user = user
    return await call_next(request)
