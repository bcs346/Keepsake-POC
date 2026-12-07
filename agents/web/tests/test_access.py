"""Access layer (api/access.py): Entra via Easy Auth + pilot group, the admin dev key, preview mode. Offline: SQL is stubbed."""
import base64, json, time

import pytest

KEY = "test-preview-key-0123456789abcdef"
GROUP = "60f4a2ba-6c69-4298-b041-e12ec64f473f"
ADMIN = "aaaaaaaa-0000-0000-0000-000000000001"


def principal(upn, groups=(), oid="oid-1"):
    claims = [{"typ": "preferred_username", "val": upn}, {"typ": "name", "val": "Test Person"},
              {"typ": "http://schemas.microsoft.com/identity/claims/objectidentifier", "val": oid}]
    claims += [{"typ": "groups", "val": g} for g in groups]
    p = {"auth_typ": "aad", "claims": claims}
    return {"X-MS-CLIENT-PRINCIPAL-NAME": upn, "X-MS-CLIENT-PRINCIPAL": base64.b64encode(json.dumps(p).encode()).decode()}


def _client(monkeypatch, **cfg):
    from api import access, config, identity, sql
    monkeypatch.setattr(identity, "_cred", identity._cred)  # IN_AZURE=True below must not leave a managed-identity credential cached
    defaults = {"PREVIEW_KEY": KEY, "PREVIEW_USER": "Admin.User@Example.invalid", "EASYAUTH": False, "IN_AZURE": True,
                "ALLOWED_GROUPS": {GROUP}, "ADMIN_OIDS": {ADMIN}, "ALLOWED_OIDS": set(), "DEV_USER": None}
    for k, v in {**defaults, **cfg}.items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(sql, "one", lambda *a, **k: None)
    access._fails.clear()
    from fastapi.testclient import TestClient
    from api.main import app
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def preview(monkeypatch):
    with _client(monkeypatch) as c:
        yield c


@pytest.fixture
def entra(monkeypatch):
    with _client(monkeypatch, EASYAUTH=True) as c:
        yield c


def login(c, key=KEY):
    return c.post("/_dev", content=f"key={key}", headers={"Content-Type": "application/x-www-form-urlencoded"})


# ---------------------------------------------------------------- preview mode (dev key only, headers ignored)
def test_preview_closes_everything_but_healthz(preview):
    assert preview.get("/healthz").status_code == 200
    # The tab icons load before sign-in (12/4); nothing else under the static root does.
    for icon in ("/favicon.ico", "/favicon.svg", "/favicon-32.png", "/favicon-48.png", "/apple-touch-icon.png"):
        assert preview.get(icon).status_code == 200, icon
    assert preview.get("/assets/hallmark-logo-96.png").status_code != 200
    r = preview.get("/api/feed")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "preview_required"
    page = preview.get("/")
    assert page.status_code == 401 and "text/html" in page.headers["content-type"] and "ins-" not in page.text
    assert preview.get("/api/me", headers=principal("forged@example.invalid", [GROUP])).status_code == 401


def test_dev_key_form_sets_cookie(preview):
    assert 'type="password"' in preview.get("/_dev").text
    bad = login(preview, "wrong")
    assert bad.status_code == 401 and "set-cookie" not in bad.headers
    r = login(preview)
    assert r.status_code == 303 and r.headers["location"] == "/"
    sc = r.headers["set-cookie"].lower()
    assert "ks_preview=" in sc and "httponly" in sc and "secure" in sc and "samesite=lax" in sc and KEY.lower() not in sc
    me = preview.get("/api/me").json()
    assert (me["upn"], me["source"]) == ("admin.user@example.invalid", "dev_key")


def test_dev_key_test_user(preview):
    r = preview.post("/_dev", content=f"key={KEY}&as=test", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 303
    me = preview.get("/api/me").json()
    assert (me["upn"], me["source"]) == ("e2e-test@keepsakes.invalid", "dev_key_test")
    # The "t" marker is inside the signature: dropping it (to become the admin user) breaks the cookie.
    raw = preview.cookies.get("ks_preview")
    issued, _, sig = raw.partition(".")
    preview.cookies.clear()
    preview.cookies.set("ks_preview", f"{issued[:-1]}.{sig}")
    assert preview.get("/api/me").status_code == 401


def test_thread_title_strips_markup():
    from api.ask import _title
    assert _title("  <b>bold?</b>   In one sentence:\n what drives this number? ") == "bold? In one sentence: what drives this number?"
    assert _title("<img src=x onerror=alert(1)>") == "Question"
    assert _title("is 3 < 5 and 7 > 2?") == "is 3 < 5 and 7 > 2?"


def test_key_in_url_is_not_accepted(preview):
    r = preview.get(f"/?preview={KEY}")
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_dev_key_rate_limited(preview):
    from api import access
    for _ in range(access.DEV_FAIL_MAX):
        login(preview, "wrong")
    assert login(preview).status_code == 429


def test_cross_site_writes_refused(entra):
    h = principal("tester@example.invalid", [GROUP])
    body = {"kind": "app", "comment": "x"}
    r = entra.post("/api/feedback", json=body, headers={**h, "Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "cross_site"
    assert entra.post("/api/feedback", json=body, headers={**h, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    r = entra.post("/api/feedback", content=b'{"kind":"app"}', headers={**h, "Content-Type": "text/plain"})
    assert r.status_code == 415
    assert entra.post("/_dev", content="key=x", headers={"Origin": "https://evil.example",
                                                         "Content-Type": "application/x-www-form-urlencoded"}).status_code == 403
    # Same-origin requests go through to the route (here: 422 for a bad role, not a CSRF refusal).
    r = entra.post("/api/feedback", json={**body, "user_role": "nope"}, headers={**h, "Origin": "https://testserver", "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 422


def test_tampered_or_expired_cookie_is_refused(preview):
    from api import access
    good = access.make_cookie()
    issued, sig = good.split(".")
    for bad in (f"{issued}.{'0' * len(sig)}", f"{int(issued) + 1}.{sig}", access.make_cookie(time.time() - access.MAX_AGE_S - 60), "x"):
        assert preview.get("/api/config", headers={"Cookie": f"{access.COOKIE}={bad}"}).status_code == 401, bad
    assert preview.get("/api/config", headers={"Cookie": f"{access.COOKIE}={good}"}).status_code == 200


def test_azure_without_easyauth_or_key_lets_nobody_in(monkeypatch):
    with _client(monkeypatch, PREVIEW_KEY=None) as c:
        assert c.get("/api/me", headers=principal("x@example.invalid", [GROUP])).status_code == 401
        assert c.get("/").status_code == 401
        assert c.get("/_dev").status_code == 404


# ---------------------------------------------------------------- Entra (Easy Auth) + pilot group
def test_signed_out_pages_redirect_to_entra_and_api_says_401(entra):
    r = entra.get("/app.css?x=1")
    assert r.status_code == 302 and r.headers["location"] == "/.auth/login/aad?post_login_redirect_uri=/app.css%3Fx%3D1"
    d = entra.get("/api/feed").json()["detail"]
    assert d["code"] == "not_signed_in" and d["login"].startswith("/.auth/login/aad")
    for name in ("Content-Security-Policy", "X-Frame-Options", "Referrer-Policy"):
        assert name.lower() in r.headers, name
    assert entra.post("/api/ask", json={"question": "hi"}).status_code == 401


def test_signed_out_app_page_carries_the_shared_link_route_through_sign_in(entra, tmp_path):
    """A shared thread is /#/threads/<id>. The fragment never reaches the server and Entra's form POST drops it, so a plain
    redirect landed first-time visitors on the feed (12/03). The page signs in from the browser and keeps the route."""
    import hashlib, re, shutil, subprocess
    from api import access
    r = entra.get("/?x=1")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    script = re.search(r"<script>(.*)</script>", r.text, re.S).group(1)
    want = "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"
    assert f"script-src {want}" in r.headers["content-security-policy"]  # the inline script runs under the page's own CSP
    assert 'data-target="/?x=1"' in r.text and 'href="/.auth/login/aad?post_login_redirect_uri=/%3Fx%3D1"' in r.text
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    went = {}
    for h in ("#/threads/conv-20261203-2a54f711bd", "", "#/x\"><script>", "#feed"):
        js = ("let out;const document={getElementById:()=>({getAttribute:()=>'/?x=1'})};"
              f"const location={{hash:{json.dumps(h)},replace:(u)=>{{out=u}}}};" + script + "console.log(out)")
        went[h] = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30).stdout.strip()
    assert went["#/threads/conv-20261203-2a54f711bd"] == \
        "/.auth/login/aad?post_login_redirect_uri=%2F%3Fx%3D1%26ks_route%3D%2523%252Fthreads%252Fconv-20261203-2a54f711bd"
    for h in ("", "#/x\"><script>", "#feed"):  # no route, or not a plain app route: sign in to the page as is
        assert went[h] == "/.auth/login/aad?post_login_redirect_uri=%2F%3Fx%3D1", h
    assert entra.head("/").status_code == 302  # link previews (HEAD) still just get the redirect


def test_login_return_path_stays_on_this_site():
    from starlette.requests import Request
    from api import access
    for raw, want in (("//evil.example/x", "/"), ("/\\evil.example", "/"), ("/insights/a", "/insights/a")):
        req = Request({"type": "http", "method": "GET", "path": raw, "query_string": b"", "headers": [], "scheme": "https",
                       "server": ("testserver", 443)})
        assert access._login_url(req) == f"/.auth/login/aad?post_login_redirect_uri={want}", raw


def test_pilot_group_member_gets_in(entra):
    me = entra.get("/api/me", headers=principal("Tester@Example.invalid", ["other-group", GROUP.upper()]))
    assert me.status_code == 200
    j = me.json()
    assert (j["upn"], j["name"], j["oid"], j["source"]) == ("tester@example.invalid", "Test Person", "oid-1", "easyauth")
    assert "groups" not in j
    assert entra.get("/", headers=principal("tester@example.invalid", [GROUP])).status_code == 200
    assert entra.get("/js/main.js", headers=principal("tester@example.invalid", [GROUP])).headers["cache-control"] == "no-cache"
    entra.cookies.clear()
    first = entra.get("/", headers=principal("tester@example.invalid", [GROUP]))
    assert first.headers.get("clear-site-data") == '"cache"' and "ks_v=" in first.headers.get("set-cookie", "")
    assert "clear-site-data" not in entra.get("/", headers=principal("tester@example.invalid", [GROUP])).headers  # once per version


def test_signed_in_but_not_in_group_is_refused(entra):
    h = principal("<b>outsider</b>@example.invalid", ["other-group"])
    r = entra.get("/api/feed", headers=h)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "no_access"
    page = entra.get("/", headers=h)
    assert page.status_code == 403 and "&lt;b&gt;outsider" in page.text and "<b>outsider" not in page.text
    assert "/.auth/logout" in page.text


def test_admin_oid_gets_in_without_group(entra):
    assert entra.get("/api/me", headers=principal("admin@example.invalid", [], oid=ADMIN.upper())).status_code == 200


def test_allowlisted_oid_gets_in_without_group(monkeypatch):
    from api import config
    with _client(monkeypatch, EASYAUTH=True, ALLOWED_OIDS={"bbbbbbbb-0000-0000-0000-000000000002"}) as c:
        assert c.get("/api/me", headers=principal("allowed@example.invalid", [], oid="BBBBBBBB-0000-0000-0000-000000000002")).status_code == 200
        assert c.get("/api/me", headers=principal("other@example.invalid", [], oid="cccccccc-0000-0000-0000-000000000003")).status_code == 403


def test_dev_key_still_works_behind_easyauth(entra):
    assert login(entra).status_code == 303
    assert entra.get("/api/me").json()["source"] == "dev_key"
    # Signed in as someone outside the group in the same browser: the admin cookie still gets in, as the admin.
    assert entra.get("/api/me", headers=principal("outsider@example.invalid", [])).json()["source"] == "dev_key"
