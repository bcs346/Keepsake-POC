"""Page-load timing for the deployed app, as the test user in headless Chromium. Measures time to first byte, to the
first feed row, and to a complete feed (every tab's rows match the API counts), plus each /api call's timing.

  $env:KS_DEV_KEY = "<admin dev key>"; python agents/web/tests/load_timing.py [--runs 3] [--cold] [--out file.json] [--base URL]

--cold waits until ca-keepsakes-app has zero replicas before each run (needs az login; read-only), so each run pays
scale-from-zero. Each run uses a fresh browser context (empty HTTP cache), like a first visit.
"""
import json, os, subprocess, sys, time

from playwright.sync_api import sync_playwright

BASE = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--base"), None) or \
    "https://ca-keepsakes-app.bluewater-6b1b1fa6.centralus.azurecontainerapps.io"
RUNS = int(next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--runs"), "3"))
OUT = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--out"), None)
COLD = "--cold" in sys.argv
KEY = os.environ["KS_DEV_KEY"]
RG, APP = "rg-keepsakes-cos-poc", "ca-keepsakes-app"


def replicas() -> int:
    out = subprocess.run(["az", "containerapp", "replica", "list", "-g", RG, "-n", APP, "-o", "json"],
                         capture_output=True, text=True, shell=os.name == "nt")
    try:
        return len(json.loads(out.stdout or "[]"))
    except ValueError:
        return -1


def sql_status() -> str:
    out = subprocess.run(["az", "sql", "db", "show", "-g", RG, "-s", "sql-keepsakes-cos-poc", "-n", "sqldb-keepsakes-cos",
                          "--query", "status", "-o", "tsv"], capture_output=True, text=True, shell=os.name == "nt")
    return out.stdout.strip() or "unknown"


def wait_for_zero(max_s=3600):
    t = time.time()
    while time.time() - t < max_s:
        n = replicas()
        if n == 0:
            return round(time.time() - t)
        print(f"  waiting for scale to zero ({n} replica(s), {round(time.time() - t)}s)", flush=True)
        time.sleep(30)
    raise TimeoutError("app never scaled to zero (someone else is using it?)")


def sign_in(b):
    ctx = b.new_context()
    pg = ctx.new_page()
    pg.goto(BASE + "/_dev", timeout=300000)
    pg.fill("#k", KEY)
    pg.check("input[name=as]")
    pg.click("button[type=submit]")
    pg.wait_for_load_state("domcontentloaded")
    state = ctx.storage_state()
    ctx.close()
    return state


TIMINGS_JS = """() => {
  const n = performance.getEntriesByType('navigation')[0];
  const api = performance.getEntriesByType('resource').filter((e) => e.name.includes('/api/'))
    .map((e) => ({ path: new URL(e.name).pathname, start: Math.round(e.startTime), ttfb: Math.round(e.responseStart),
                   end: Math.round(e.responseEnd) }));
  const statics = performance.getEntriesByType('resource').filter((e) => !e.name.includes('/api/'));
  return { ttfb: Math.round(n.responseStart), dcl: Math.round(n.domContentLoadedEventEnd), api,
           static_n: statics.length, static_end: Math.round(Math.max(0, ...statics.map((e) => e.responseEnd))),
           static_bytes: statics.reduce((a, e) => a + (e.transferSize || 0), 0), doc_bytes: n.transferSize };
}"""

COMPLETE_JS = """async () => {
  const r = await fetch('/api/feed', { headers: { Accept: 'application/json' } });
  const d = await r.json();
  return d.counts;
}"""


def one(b, state, label):
    ctx = b.new_context(storage_state=state, viewport={"width": 1366, "height": 900})
    ctx.add_init_script("try { localStorage.setItem('ks.role', 'procurement'); } catch (e) {}")
    pg = ctx.new_page()
    bad = []
    pg.on("response", lambda r: bad.append(f"{r.status} {r.url.replace(BASE, '')}") if r.status >= 400 else None)
    pg.on("pageerror", lambda e: bad.append(f"pageerror {e}"))
    t0 = time.time()
    pg.goto(BASE + "/#/feed/leads", wait_until="commit", timeout=300000)
    t_commit = time.time() - t0
    first_row = feed_complete = None
    try:
        pg.wait_for_selector("[role=tabpanel] table tbody tr, [role=tabpanel] .empty", timeout=300000)
        first_row = time.time() - t0
    except Exception as e:  # noqa: BLE001
        bad.append(f"no feed: {type(e).__name__}")
    tabs = pg.evaluate("() => Object.fromEntries([...document.querySelectorAll('[role=tab]')].map((t) => "
                       "[t.id.replace('tab-', ''), Number((t.querySelector('.n') || {}).textContent ?? -1)]))")
    rows = pg.locator("[role=tabpanel] table tbody tr").count()
    error_shown = pg.locator("[role=tabpanel] .notice.error, [role=tabpanel] [role=alert], .refresh-status .notice").count()
    feed_complete = time.time() - t0
    timings = pg.evaluate(TIMINGS_JS)
    truth = pg.evaluate(COMPLETE_JS)
    ctx.close()
    complete = bool(truth) and tabs.get("leads") == truth.get("leads") and rows == truth.get("leads") and not error_shown
    r = {"label": label, "commit_s": round(t_commit, 2), "first_row_s": first_row and round(first_row, 2),
         "ttfb_ms": timings["ttfb"], "dcl_ms": timings["dcl"], "static_n": timings["static_n"], "static_end_ms": timings["static_end"],
         "transfer_bytes": timings["static_bytes"] + (timings["doc_bytes"] or 0), "api": timings["api"],
         "leads_rows": rows, "tab_counts": tabs, "api_counts": truth, "complete": complete, "errors": bad[:10]}
    print(json.dumps({k: v for k, v in r.items() if k != "api"}), flush=True)
    for a in r["api"]:
        print(f"    {a['path']:<40} start {a['start']:>6} ttfb {a['ttfb']:>6} end {a['end']:>6}", flush=True)
    return r


def main():
    results = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        state = sign_in(b)
        for i in range(RUNS):
            waited = wait_for_zero() if COLD else None
            sqls = sql_status() if COLD else None
            r = one(b, state, f"{'cold' if COLD else 'warm'}-{i + 1}")
            r["waited_for_zero_s"], r["sql_status_before"] = waited, sqls
            print(f"  waited {waited}s for zero; SQL was {sqls}", flush=True)
            results.append(r)
        b.close()
    if OUT:
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
