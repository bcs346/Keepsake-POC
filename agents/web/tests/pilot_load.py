"""Pilot-scale load test against the deployed app, as the test user (no real account touched).

    $env:KS_DEV_KEY = "<key>"; python agents/web/tests/pilot_load.py [--testers 10] [--asks 3] [--seconds 150] [--out out.json]

N simulated testers browse for the duration: app shell, feed, a discovery or lead, its SKU rows and run steps, static
files; every few pages one saves an "Outside my expertise" verdict (test-user verdicts are left out of counts). Alongside,
--asks questions run at once, twice (3 is the per-user cap; cheap questions, about $0.05 each). Reports p50/p95 per kind.
Afterwards: python agents/web/tests/cleanup_test_user.py --apply
"""
import concurrent.futures, http.cookiejar, json, os, random, statistics, sys, threading, time, urllib.error, urllib.request

ARGS = sys.argv[1:]


def arg(name, default):
    return next((ARGS[i + 1] for i, a in enumerate(ARGS) if a == name), default)


BASE = arg("--base", "https://ca-keepsakes-app.bluewater-6b1b1fa6.centralus.azurecontainerapps.io").rstrip("/")
TESTERS, ASKS, SECONDS = int(arg("--testers", "10")), int(arg("--asks", "3")), int(arg("--seconds", "150"))
OUT = arg("--out", None)
lat: dict = {}
errors: list = []
lock = threading.Lock()


class Client:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, method="GET", body=None, raw=None, ctype=None, kind=None, timeout=60):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        hd = {"Origin": BASE, "Accept-Encoding": "gzip"}
        if body is not None or ctype:
            hd["Content-Type"] = ctype or "application/json"
        t = time.time()
        try:
            r = self.op.open(urllib.request.Request(BASE + path, data=data, method=method, headers=hd), timeout=timeout)
            txt, status = r.read(), r.status
            enc = r.headers.get("Content-Encoding")
        except urllib.error.HTTPError as e:
            txt, status, enc = e.read(), e.code, None
        except Exception as e:  # noqa: BLE001
            txt, status, enc = str(e).encode(), 0, None
        dt = time.time() - t
        if kind:
            with lock:
                lat.setdefault(kind, []).append(dt)
                if status >= 500 or status == 0:
                    errors.append(f"{kind} {status} {path}")
        if enc == "gzip":
            import gzip
            txt = gzip.decompress(txt)
        try:
            return status, json.loads(txt or b"null")
        except ValueError:
            return status, None


def login():
    c = Client()
    s, _ = c.call("/_dev", "POST", raw=("key=" + os.environ["KS_DEV_KEY"] + "&as=test").encode(), ctype="application/x-www-form-urlencoded")
    assert s in (200, 303), s
    return c


def tester(i, stop, ids):
    c = login()
    rnd = random.Random(i)
    n = 0
    while time.time() < stop:
        c.call("/", kind="page: app shell")
        for f in ("/js/main.js", "/js/feed.js", "/app.css"):
            c.call(f, kind="static file")
        c.call("/api/feed", kind="api: feed")
        iid = rnd.choice(ids)
        s, d = c.call(f"/api/insights/{iid}", kind="api: detail")
        c.call(f"/api/insights/{iid}/rows", kind="api: SKU rows")
        run = ((d.get("run") or {}).get("run_id") or d.get("run_id")) if isinstance(d, dict) else None
        if run:
            c.call(f"/api/runs/{run}/steps", kind="api: run steps")
        n += 1
        if n % 3 == 0:
            c.call("/api/feedback", "POST", {"kind": "verdict", "insight_id": iid, "user_role": "other", "role_other": "Load test",
                                             "disposition": "outside", "comment": None, "issues": [], "route_to": None,
                                             "page": f"/insights/{iid}", "app_version": "load"}, kind="api: save verdict")
        time.sleep(rnd.uniform(1.0, 3.0))


QUESTIONS = ["How many discoveries are in the feed right now?", "Which lead has the biggest dollar figure?",
             "What does the kickoff deck say the cost goal is? Cite the page.", "In one sentence: what is a lead?",
             "Which vendor has the most SKUs in 2026?", "How many SKUs are in the 2026 season?"]


def one_ask(c, q):
    t = time.time()
    s, v = c.call("/api/ask", "POST", {"question": q, "user_role": "other"}, kind="api: ask submit")
    if s != 202:
        return {"q": q, "status": f"http {s}", "seconds": round(time.time() - t, 1)}
    while time.time() - t < 200:
        s, v = c.call(f"/api/ask/{v['turn_id']}?wait=20", timeout=40, kind=None)
        if s == 200 and v.get("final"):
            break
    return {"q": q, "status": v.get("status"), "seconds": round(time.time() - t, 1)}


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def main():
    c0 = login()
    _, feed = c0.call("/api/feed")
    ids = [it["insight_id"] for g in (feed.get("groups") or {}).values() for it in g]
    print(f"{len(ids)} findings; {TESTERS} testers for {SECONDS}s; {ASKS} asks at once, twice", flush=True)
    t0 = time.time()
    stop = t0 + SECONDS
    asks = []
    with concurrent.futures.ThreadPoolExecutor(TESTERS + ASKS) as ex:
        browsers = [ex.submit(tester, i, stop, ids) for i in range(TESTERS)]
        time.sleep(10)
        ca = login()
        for rnd in range(2):
            qs = QUESTIONS[rnd * ASKS:(rnd + 1) * ASKS] or QUESTIONS[:ASKS]
            asks += list(ex.map(lambda q: one_ask(ca, q), qs))
        for b in browsers:
            b.result()
    summary = {"testers": TESTERS, "seconds": round(time.time() - t0), "window_utc": [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
               time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())], "errors": errors[:20], "n_errors": len(errors), "kinds": {}, "asks": asks}
    for k, xs in sorted(lat.items()):
        summary["kinds"][k] = {"n": len(xs), "p50_s": round(statistics.median(xs), 2), "p95_s": round(pct(xs, 95), 2), "max_s": round(max(xs), 2)}
    print(json.dumps(summary, indent=1))
    if OUT:
        json.dump(summary, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
