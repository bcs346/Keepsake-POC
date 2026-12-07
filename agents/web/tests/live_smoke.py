"""Live access smoke for the deployed app (no model spend). Run after every deploy:

  $env:KS_DEV_KEY = "<admin dev key>"; python agents/web/tests/live_smoke.py [base_url]

Checks the sign-in rules (api/access.py) from the outside: open /healthz, Entra redirect, 401 for the API, forged Easy Auth
headers ignored, the admin dev key form, the security headers, and a signed-in read of each main API.
"""
import base64, http.cookiejar, json, os, sys, time, urllib.error, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://ca-keepsakes-app.bluewater-6b1b1fa6.centralus.azurecontainerapps.io").rstrip("/")
KEY = os.environ.get("KS_DEV_KEY", "")
FORGED = {"X-MS-CLIENT-PRINCIPAL-NAME": "forged@example.invalid", "X-MS-CLIENT-PRINCIPAL-ID": "x", "X-MS-CLIENT-PRINCIPAL-IDP": "aad",
          "X-MS-CLIENT-PRINCIPAL": base64.b64encode(json.dumps({"auth_typ": "aad", "claims": [
              {"typ": "preferred_username", "val": "forged@example.invalid"},
              {"typ": "groups", "val": "60f4a2ba-6c69-4298-b041-e12ec64f473f"}]}).encode()).decode()}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def opener(jar=None):
    hs = [_NoRedirect()] + ([urllib.request.HTTPCookieProcessor(jar)] if jar is not None else [])
    return urllib.request.build_opener(*hs)


def call(op, path, method="GET", data=None, headers=None, timeout=60):
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    t = time.time()
    try:
        r = op.open(req, timeout=timeout)
        return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(), time.time() - t
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(), time.time() - t


results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def main():
    anon = opener()
    s, h, b, dt = call(anon, "/healthz", timeout=120)  # may cold-start (min replicas 0)
    check("healthz open", s == 200, f"{s} {dt:.1f}s")
    s, h, b, _ = call(anon, "/")
    check("signed-out page -> Entra (sign-in page keeps the #/ route)", s == 200 and b"/.auth/login/aad" in (b or b"")
          and b"ks_route" in (b or b""), f"{s}")
    s, h, b, _ = call(anon, "/app.css")
    check("signed-out file -> Entra", s == 302 and h.get("location", "").startswith("/.auth/login/aad"), f"{s} {h.get('location', '')[:60]}")
    s, h, b, _ = call(anon, "/api/feed")
    j = json.loads(b or b"{}").get("detail", {})
    check("signed-out API -> 401 not_signed_in", s == 401 and j.get("code") == "not_signed_in", f"{s} {j.get('code')}")
    s, h, b, _ = call(anon, "/api/me", headers=FORGED)
    check("forged Easy Auth headers ignored", s == 401, str(s))
    s, h, b, _ = call(anon, "/api/ask", "POST", b'{"question":"hi"}', {"Content-Type": "application/json", **FORGED})
    check("forged headers can't Ask", s == 401, str(s))
    s, h, b, _ = call(anon, "/.auth/login/aad")
    loc = h.get("location", "")
    check("Entra login is keyless (id_token flow)", s == 302 and "response_type=id_token" in loc and "5d0df0c1" in loc, loc[:80])
    if KEY:
        s, h, b, _ = call(anon, "/?preview=" + KEY)
        check("key in URL not accepted", b'id="go"' in (b or b"") and b'id="app"' not in (b or b"")
              and "ks_preview" not in h.get("set-cookie", ""), str(s))  # the sign-in page, not the app, and no cookie
    s, h, b, _ = call(anon, "/_dev")
    check("dev form served", s == 200 and b'type="password"' in b, str(s))
    for name in ("Content-Security-Policy", "Strict-Transport-Security", "X-Frame-Options", "Referrer-Policy"):
        s, h, b, _ = call(anon, "/_dev")
        check(f"header {name}", name.lower() in h, "")
    if not KEY:
        print("KS_DEV_KEY not set: skipping signed-in checks")
        return
    jar = http.cookiejar.CookieJar()
    me_op = opener(jar)
    s, h, b, _ = call(me_op, "/_dev", "POST", ("key=" + KEY + "&as=test").encode(), {"Content-Type": "application/x-www-form-urlencoded"})
    check("dev key -> cookie", s == 303 and any(c.name == "ks_preview" for c in jar), str(s))
    s, h, b, _ = call(me_op, "/api/me")
    me = json.loads(b or b"{}")
    check("signed in via dev key", s == 200 and me.get("source") == "dev_key_test", f"{s} {me.get('source')}")
    s, h, b, dt = call(me_op, "/api/feed", timeout=90)
    feed = json.loads(b or b"{}") if s == 200 else {}
    n = sum(len(v) for v in (feed.get("groups") or {}).values())
    check("feed", s == 200 and n > 0, f"{s} {n} cards {dt:.1f}s")
    s, h, b, dt = call(me_op, "/", timeout=30)
    check("app shell", s == 200 and b"<html" in b.lower(), f"{s} {dt:.1f}s")
    if n:
        iid = next(iter(c for v in feed["groups"].values() for c in v))["insight_id"]
        s, h, b, dt = call(me_op, f"/api/insights/{iid}", timeout=90)
        check("insight detail", s == 200, f"{s} {dt:.1f}s")
        s, h, b, dt = call(me_op, f"/api/insights/{iid}/rows?limit=50", timeout=90)
        check("SKU rows", s in (200, 404, 409), f"{s} {dt:.1f}s")
    s, h, b, _ = call(me_op, "/api/ask", "POST", json.dumps({"question": ""}).encode(), {"Content-Type": "application/json"})
    check("empty question refused", s == 422, str(s))


if __name__ == "__main__":
    main()
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(bad)}/{len(results)} passed")
    sys.exit(1 if bad else 0)
