"""Live E2E for the deployed app, as a simulated tester in headless Chromium (Playwright). Signs in with the admin dev key,
so run it with that key; it never saves a verdict or feedback for real (those POSTs are intercepted).

  $env:KS_DEV_KEY = "<admin dev key>"; python agents/web/tests/e2e_live.py <out_dir> [--ask] [--base URL]

--ask also sends one real question (about $0.05). Writes <out_dir>/e2e.json plus screenshots.
"""
import json, os, re, sys, time

from playwright.sync_api import sync_playwright

args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = args[0] if args else "e2e-out"
BASE = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--base"), None) or \
    "https://ca-keepsakes-app.bluewater-6b1b1fa6.centralus.azurecontainerapps.io"
ASK = "--ask" in sys.argv
KEY = os.environ["KS_DEV_KEY"]
os.makedirs(OUT, exist_ok=True)
results, errors = [], []


def rec(name, ok, detail="", t=None):
    results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300], "seconds": None if t is None else round(t, 2)})
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else "") + (f" {t:.2f}s" if t is not None else ""))


def shot(pg, name, full=False):
    pg.screenshot(path=os.path.join(OUT, f"{name}.png"), full_page=full)


def watch(pg, label):
    pg.on("console", lambda m: errors.append(f"[{label}] console.{m.type}: {m.text}") if m.type == "error" else None)
    pg.on("pageerror", lambda e: errors.append(f"[{label}] pageerror: {e}"))
    pg.on("response", lambda r: errors.append(f"[{label}] HTTP {r.status} {r.request.method} {r.url.replace(BASE, '')}")
          if r.status >= 500 else None)


def sign_in(pg):
    pg.goto(BASE + "/_dev")
    pg.fill("#k", KEY)
    pg.check("input[name=as]")  # test identity: keeps runs out of real accounts
    pg.click("button[type=submit]")
    pg.wait_for_load_state("networkidle")


def pick_role(pg):
    """The test user has no saved role, so every new browser context lands on the role pick."""
    pg.wait_for_selector("h1:has-text('Pick your role'), h2:has-text('Pick your role'), .chip-feas, ol.idea-list li", timeout=90000, state="attached")
    if pg.get_by_role("heading", name="Pick your role").count():
        pg.locator("label", has_text="Procurement").first.click()
        pg.get_by_role("button", name="Continue").click()


def overflow(pg):
    return pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def desktop(b):
    ctx = b.new_context(viewport={"width": 1366, "height": 900})
    ctx.route("**/api/feedback", lambda r: r.abort())  # never write feedback for real; the page routes below override this
    pg = ctx.new_page()
    watch(pg, "desktop")
    t = time.time()
    sign_in(pg)
    rec("dev key sign-in lands on role pick", pg.get_by_role("heading", name="Pick your role").is_visible(), pg.url, time.time() - t)
    shot(pg, "01-role-pick")
    pg.locator("label", has_text="Procurement").first.click()
    pg.get_by_role("button", name="Continue").click()
    pg.wait_for_selector(".chip-feas, ol.idea-list li", state="attached")
    rec("role saved, feed shown", "Procurement" in pg.locator("#who").inner_text(), pg.locator("#who").inner_text())
    shot(pg, "02-feed")

    feed = pg.request.get(BASE + "/api/feed").json()
    groups = feed["groups"]
    cards = [c for g in groups.values() for c in g]
    # One ranked list (12/3 redesign): every new idea is on the page; Already known folds at the bottom; no tabs.
    known = [c for k, v in groups.items() if k.startswith("already") or k.startswith("known") for c in v]
    pg.wait_for_timeout(800)
    main_txt = pg.locator("main").inner_text()
    n_known = len(known)
    rec("one list, no tabs, Already known folded", pg.locator("[role=tab]").count() == 0 and f"Already known ({n_known})" in main_txt,
        f"known={n_known}")
    first = pg.locator("main a[href*='insights/']:visible").first
    href = first.get_attribute("href")
    first.click()
    pg.wait_for_selector("article h1", timeout=30000)
    pg.go_back()
    pg.wait_for_selector("ol.idea-list li", state="attached", timeout=30000)
    rec("back button returns to the list", "/feed" in pg.url, pg.url.split("#")[-1])
    pg.goto(BASE + "/#/feed")

    # Every finding opens, shows its title, and has no client errors.
    before = len(errors)
    slow = []
    for c in cards:
        t = time.time()
        pg.goto(BASE + f"/#/insights/{c['insight_id']}")
        pg.wait_for_selector("article h1", timeout=30000)
        dt = time.time() - t
        title = pg.locator("article h1").inner_text()
        if c["title"].strip()[:40] not in title:
            rec(f"detail {c['insight_id']} title", False, title[:80])
        if dt > 4:
            slow.append((c["insight_id"], round(dt, 1)))
    rec(f"all {len(cards)} findings open with their title", len(errors) == before, f"new errors={len(errors) - before} slow={slow}")

    gp = next((c for c in cards if c.get("method") == "gap_to_peer" and c.get("whatif_available", True)), None) or next(
        c for c in cards if pg.request.get(BASE + f"/api/insights/{c['insight_id']}").json().get("whatif", {}).get("available"))
    pg.goto(BASE + f"/#/insights/{gp['insight_id']}")
    pg.wait_for_selector("article h1")
    shot(pg, "03-detail", full=True)
    # SKU rows
    t = time.time()
    rows_box = pg.locator("details", has=pg.locator("summary", has_text=re.compile(r"^\s*SKUs\s*\d"))).first
    rows_box.locator("summary").click()
    rows_box.locator("table tbody tr").first.wait_for(timeout=45000)
    n = rows_box.locator("table tbody tr").count()
    rec("SKU rows load", n > 0, f"{n} rows", time.time() - t)
    shot(pg, "04-sku-rows")
    csv = pg.request.get(BASE + f"/api/insights/{gp['insight_id']}/rows.csv")
    body = csv.text()
    rec("CSV download", csv.ok and "text/csv" in csv.headers.get("content-type", "") and body.count("\n") > 2,
        f"{csv.status} {body.count(chr(10))} lines")
    rec("CSV has no formula injection", not any(line[:1] in "=+-@" and not line[:2].strip("-").replace(".", "").isdigit()
                                                for line in body.splitlines()[1:] if line), "")
    # The query + steps
    pg.locator("#d-sql > summary").click()
    rec("query section shows SQL", "SELECT" in pg.locator("#d-sql[open]").inner_text().upper())
    t = time.time()
    pg.locator("#d-steps > summary").click()
    pg.wait_for_timeout(2500)
    rec("steps section opens", pg.locator("#d-steps[open] li").count() > 0, "", time.time() - t)

    # What-If (deterministic Sizer through the Verifier, no model)
    wi = pg.locator("details", has_text="Try other numbers").first
    wi.locator("summary").click()
    pg.locator("form.whatif input[type=range]").fill("50")
    t = time.time()
    pg.locator("form.whatif button[type=submit]").click()
    try:
        pg.wait_for_function("() => document.querySelector('.wi-result') && document.querySelector('.wi-result').innerText.trim().length > 10",
                             timeout=60000)
        txt = pg.locator(".wi-result").inner_text()
        rec("What-If recalculates", "$" in txt, txt[:120].replace("\n", " "), time.time() - t)
    except Exception as e:  # noqa: BLE001
        rec("What-If recalculates", False, f"{type(e).__name__}: {pg.locator('form.whatif [role=alert]').inner_text()[:150]}", time.time() - t)
    shot(pg, "05-whatif")
    boxes = pg.locator("form.whatif fieldset:has(legend:text('Compared with')) input[type=checkbox]")
    if boxes.count():
        for i in range(boxes.count()):
            boxes.nth(i).uncheck()
        pg.locator("form.whatif button[type=submit]").click()
        pg.wait_for_timeout(500)
        rec("What-If refuses no comparison filters", "ticked" in pg.locator("form.whatif [role=alert]").inner_text(), "")
        pg.locator("form.whatif button", has_text="Reset").click()

    # Verdict: required "why" for Drop, then a save with the POST intercepted (nothing written)
    pg.goto(BASE + f"/#/insights/{gp['insight_id']}/verdict")
    pg.wait_for_selector("text=Your verdict")
    posted = []
    pg.route("**/api/feedback", lambda r: (posted.append(r.request.post_data), r.fulfill(status=201, content_type="application/json",
             body=json.dumps({"feedback_id": "fb-e2e", "created_at": "2026-12-02T00:00:00Z", "ledger_tab": "Closed & Archive"}))))
    pg.locator("#verdict label.tile", has_text="Drop it").click()
    pg.locator("#verdict button[type=submit]").click()
    pg.wait_for_timeout(400)
    rec("Drop needs a reason", not posted and pg.locator("[aria-invalid=true]").count() > 0, "")
    pg.locator("textarea[id$='-why']").fill("E2E test, not a real verdict")
    pg.locator("#verdict button[type=submit]").click()
    pg.wait_for_timeout(800)
    body = json.loads(posted[-1]) if posted else {}
    rec("verdict save sends disposition + role", body.get("disposition") == "drop" and body.get("user_role") == "procurement",
        {k: body.get(k) for k in ("kind", "disposition", "user_role")})
    shot(pg, "06-verdict")
    pg.unroute("**/api/feedback")
    pg.route("**/api/feedback", lambda r: r.fulfill(status=500, content_type="application/json",
                                                     body='{"detail":{"code":"server_error","message":"RuntimeError"}}'))
    pg.reload()
    pg.wait_for_selector("text=Your verdict")
    pg.locator("#verdict label.tile", has_text="Pursue it").click()
    pg.locator("textarea[id$='-why']").fill("E2E test, not a real verdict")
    pg.locator("#verdict button[type=submit]").click()
    pg.wait_for_timeout(800)
    rec("verdict save error is shown", pg.locator("text=/couldn|didn|failed|try again/i").count() > 0, "")
    pg.unroute("**/api/feedback")

    # Refresh + bad links
    pg.goto(BASE + f"/#/insights/{gp['insight_id']}")
    pg.wait_for_selector("article h1")
    pg.reload()
    pg.wait_for_selector("article h1")
    rec("refresh keeps the finding", gp["title"][:30] in pg.locator("article h1").inner_text())
    pg.goto(BASE + "/#/insights/ins-doesnotexist")
    pg.wait_for_timeout(1500)
    rec("unknown finding: friendly message", pg.locator("text=/No such finding|Not found/").count() > 0)
    shot(pg, "07-not-found")

    # Failures: API 500 on the feed, then offline
    pg.route("**/api/feed*", lambda r: r.fulfill(status=500, body="oops"))
    pg.goto(BASE + "/#/feed")
    pg.reload()  # the feed is cached in memory; a reload refetches it
    pg.wait_for_timeout(3000)
    rec("feed error shows a retry", pg.get_by_role("button", name="Try again").count() > 0 or pg.locator("text=/try again/i").count() > 0,
        pg.locator("main").inner_text()[:120])
    shot(pg, "08-feed-error")
    pg.unroute("**/api/feed*")
    ctx.set_offline(True)
    pg.evaluate("() => window.dispatchEvent(new Event('offline'))")
    pg.wait_for_timeout(300)
    rec("offline banner", pg.locator("#offline").is_visible())
    ctx.set_offline(False)

    if ASK:
        ask_real(pg, gp)
    ctx.close()


def ask_real(pg, gp):
    pg.goto(BASE + f"/#/insights/{gp['insight_id']}")
    pg.wait_for_selector("article h1")
    box = pg.locator("#ask-input")
    if not box.is_visible():
        pg.locator("#ask-toggle").click()
    q = "<b>bold?</b> In one sentence: what drives this number?"
    box.fill(q)
    t = time.time()
    pg.keyboard.press("Enter")
    try:
        pg.wait_for_function("() => document.querySelector('#ask-log .answer')", timeout=170000)
        ans = pg.locator("#ask-log .answer").last.inner_text()
        rec("Ask answers", len(ans) > 20, ans[:150].replace("\n", " "), time.time() - t)
    except Exception as e:  # noqa: BLE001
        rec("Ask answers", False, f"{type(e).__name__}: {pg.locator('#ask-log').inner_text()[-200:]}", time.time() - t)
    rec("question shown as text, not HTML", pg.locator("#ask-log b").count() == 0 and "<b>bold?</b>" in pg.locator("#ask-log").inner_text())
    shot(pg, "09-ask-answer")
    pg.reload()
    pg.wait_for_selector("article h1")
    pg.wait_for_timeout(2500)
    rec("conversation survives refresh", "what drives this number" in pg.locator("#ask-log").inner_text().lower() if pg.locator("#ask-log").count() else False)


def mobile(b, p):
    ctx = b.new_context(**p.devices["iPhone 13"])
    pg = ctx.new_page()
    watch(pg, "mobile")
    sign_in(pg)
    pick_role(pg)
    pg.wait_for_selector(".chip-feas, ol.idea-list li", state="attached", timeout=90000)
    rec("mobile feed: no sideways scroll", overflow(pg) <= 1, f"overflow={overflow(pg)}px")
    shot(pg, "10-mobile-feed", full=True)
    feed = pg.request.get(BASE + "/api/feed").json()
    c = next(c for g in feed["groups"].values() for c in g if c.get("method") == "gap_to_peer")
    pg.goto(BASE + f"/#/insights/{c['insight_id']}")
    pg.wait_for_selector("article h1")
    rec("mobile detail: no sideways scroll", overflow(pg) <= 1, f"overflow={overflow(pg)}px")
    shot(pg, "11-mobile-detail", full=True)
    if pg.locator("#ask-toggle").is_visible():
        pg.locator("#ask-toggle").click()
        pg.wait_for_timeout(500)
        rec("mobile Ask opens", pg.locator("#ask-input").is_visible())
        shot(pg, "12-mobile-ask")
    ctx.close()


def slow_network(b):
    ctx = b.new_context(viewport={"width": 1366, "height": 900})
    pg = ctx.new_page()
    watch(pg, "slow")
    sign_in(pg)
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 400, "downloadThroughput": 50000, "uploadThroughput": 20000})
    ctx.route("**/*", lambda r: (time.sleep(0.4), r.continue_()))  # +400 ms per request on top of the throttle
    t = time.time()
    pg.goto(BASE + "/#/feed", timeout=90000)
    pick_role(pg)
    pg.wait_for_selector(".chip-feas, ol.idea-list li", state="attached", timeout=90000)
    rec("slow 3G: feed usable", True, "", time.time() - t)
    shot(pg, "13-slow-feed")
    ctx.close()


with sync_playwright() as p:
    b = p.chromium.launch()
    for fn in (lambda: desktop(b), lambda: mobile(b, p), lambda: slow_network(b)):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            rec(f"suite crashed: {type(e).__name__}", False, str(e)[:300])
    b.close()

json.dump({"base": BASE, "when": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results, "client_errors": errors},
          open(os.path.join(OUT, "e2e.json"), "w"), indent=1)
bad = [r for r in results if not r["ok"]]
print(f"\n{len(results) - len(bad)}/{len(results)} passed; {len(errors)} client errors")
for e in errors[:20]:
    print("  " + e)
sys.exit(1 if bad else 0)
