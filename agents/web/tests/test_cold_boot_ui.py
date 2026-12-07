"""Browser regression test for the cold-start "needs a refresh" bug: the real app (uvicorn, real static files and
/api/config, /api/me?hints=0) in headless Chromium, with /api/feed answering 503 db_waking twice, as it does while the
serverless DB resumes. The full feed must appear on its own, with a waking note meanwhile and no reload.
Offline: the feed and Ask warm-up are faked. Needs Playwright with Chromium (python -m playwright install chromium)."""
import socket, threading, time

import pytest

pytest.importorskip("playwright.sync_api")


def card(i, tag, usd):
    return {"insight_id": f"ins-test{i}", "title": f"Finding {i}", "tag": tag, "group": tag, "known_id": None, "lever": "x",
            "act_year": 2027, "impact_usd": usd, "impact_period": {"seasons": [2026], "label": "2026 season", "summed": False},
            "impact_per_season_usd": None, "impact_pts": None, "n_skus": 3, "confidence": "medium", "status": "proposed",
            "created_at": "2026-12-02T00:00:00Z", "kpi_basis": "cost tracker", "verify_check": "Ask the vendor for a quote.",
            "method": "cohort_sum", "whatif_available": False, "run_id": "r", "proposal_id": "p", "trace_id": "t",
            "verdicts": {"total": 0, "by_disposition": {}, "last_at": None, "mine": None}, "ledger": None}


FEED = {"meta": {"drop_label": "Drop 1", "posted_at": "2026-12-02T00:00:00Z", "data_as_of": "2026-09-28", "data_sources": []},
        "groups": {"discoveries": [card(1, "discovery", 9000)],
                   "leads": [card(2, "lead", 5000), card(3, "lead", 4000)],
                   "already_known": [card(4, "rediscovery", 1000)]},
        "counts": {"discoveries": 1, "leads": 2, "already_known": 1}, "order": ["discoveries", "leads", "already_known"]}


@pytest.fixture
def server(monkeypatch):
    import uvicorn
    from api import ask, insights, sql
    from api.main import app
    calls = {"feed": 0, "mode": "waking"}

    def feed(*a, **k):
        calls["feed"] += 1
        if calls["mode"] == "slow":
            time.sleep(5)  # slow, but nothing is waking
            return FEED
        if calls["feed"] <= 2:
            raise sql.Unavailable("The database is waking up.")
        return FEED

    monkeypatch.setattr(insights, "feed", feed)
    monkeypatch.setattr(ask, "warm", lambda user: {"warm": "recent"})
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", calls
    srv.should_exit = True
    th.join(5)


def test_feed_rides_out_a_waking_database_without_a_refresh(server):
    from playwright.sync_api import sync_playwright
    base, calls = server
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.add_init_script("localStorage.setItem('ks.role', 'procurement')")
        loads = []
        pg.on("load", lambda: loads.append(1))
        pg.goto(base + "/#/feed")
        pg.wait_for_selector(".refresh-status .waking", timeout=10000)
        pg.wait_for_function("() => /database is waking up/.test(document.querySelector('.refresh-status .waking').textContent)",
                             timeout=10000)  # says so only because the server said db_waking
        # One ranked list since 12/3: discoveries and leads together, Already known folded at the bottom
        pg.wait_for_selector("ol.idea-list li", state="attached", timeout=20000)
        assert pg.locator("ol.idea-list li.idea:not(details li)").count() == 3  # the known one is folded away
        assert "Already known (1)" in pg.locator("main").inner_text()
        assert pg.locator("#view .notice.error").count() == 0
        assert pg.locator(".refresh-status .waking").count() == 0
        assert len(loads) == 1 and calls["feed"] == 3
        b.close()


def test_a_slow_load_never_claims_anything_is_waking(server):
    """12/4: the boot note said "Waking up" after any 4 s wait, though the container was always on."""
    from playwright.sync_api import sync_playwright
    base, calls = server
    calls["mode"] = "slow"
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.add_init_script("localStorage.setItem('ks.role', 'procurement')")
        pg.goto(base + "/#/feed")
        pg.wait_for_selector(".refresh-status .waking", timeout=10000)
        assert pg.locator(".refresh-status .waking").inner_text() == "Still loading…"
        pg.wait_for_selector("ol.idea-list li", state="attached", timeout=20000)
        assert "waking" not in pg.locator("body").inner_text().lower()
        b.close()
