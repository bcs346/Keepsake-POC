"""Cold start: the serverless DB waking after an idle hour (30-60 s) must never leave the page needing a manual refresh.
Offline: SQL is faked."""
import threading, time

import pytest

from api import sql

WAKING_ERR = "Database 'x' on server 'y' is not currently available. Please retry the connection later. (40613)"


@pytest.fixture
def db(monkeypatch):
    """A fake DB that refuses connects with the serverless 'resuming' error until wake() is called."""
    state = {"awake": False, "attempts": 0, "lock": threading.Lock(), "timers": []}

    def fake_open(timeout=sql.LOGIN_TIMEOUT_S):
        with state["lock"]:
            state["attempts"] += 1
        if not state["awake"]:
            raise RuntimeError(WAKING_ERR)
        return FakeCon()

    def wake_in(s):
        t = threading.Timer(s, lambda: state.update(awake=True))
        state["timers"].append(t)
        t.start()

    monkeypatch.setattr(sql, "_open", fake_open)
    monkeypatch.setattr(sql, "WAKE_POLL_S", 0.05)
    monkeypatch.setattr(sql, "WAKE_MAX_S", 5)
    monkeypatch.setattr(sql, "_wake", {"cur": None})
    monkeypatch.setattr(sql, "_pools", {})
    state["wake_in"] = wake_in
    yield state
    state["awake"] = True  # let any waker still polling finish against the fake before monkeypatch undoes it
    for t in state["timers"]:
        t.cancel()
    w = sql._wake["cur"]
    if w:
        w["event"].wait(2)


class FakeCon:
    """Enough of a DB-API connection for sql.fetch."""
    def __init__(self, dead=False):
        self.dead, self.closed, self.timeout = dead, False, None

    def cursor(self):
        con = self

        class Cur:
            description = [("x",)]

            def execute(self, *a):
                if con.dead:
                    raise RuntimeError("[08S01] Communication link failure")

            def fetchall(self):
                return [[1]]

            def close(self):
                pass
        return Cur()

    def close(self):
        self.closed = True


def test_resumed_db_is_used_within_a_poll_not_the_next_retry_rung(db):
    """The old 0/10/30/60 s ladder left a resumed DB unused for up to 30 s (seen 12/3: resumed 02:03:16.9, used 02:03:32)."""
    db["wake_in"](0.3)
    t = time.monotonic()
    assert sql._connect(wait_s=5) is not None
    assert time.monotonic() - t < 1.0


def test_still_waking_raises_unavailable_then_recovers(db):
    db["wake_in"](0.6)
    with pytest.raises(sql.Unavailable):
        sql._connect(wait_s=0.1)
    assert sql._connect(wait_s=5) is not None


def test_concurrent_requests_share_one_waker(db):
    db["wake_in"](0.5)
    out, errs = [], []

    def go():
        try:
            out.append(sql._connect(wait_s=5))
        except Exception as e:  # noqa: BLE001
            errs.append(e)

    ths = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ths]
    [t.join(10) for t in ths]
    assert not errs and len(out) == 4
    # one fast-path try per caller, ~10 polls by the single waker, then the late callers' own connects
    assert db["attempts"] < 4 + 0.5 / 0.05 + 4 + 4


def test_a_real_connect_error_fails_at_once(monkeypatch, db):
    monkeypatch.setattr(sql, "_open", lambda timeout=0: (_ for _ in ()).throw(RuntimeError("Login failed for user (18456)")))
    t = time.monotonic()
    with pytest.raises(RuntimeError, match="18456"):
        sql._connect(wait_s=5)
    assert time.monotonic() - t < 0.5


def test_a_login_held_while_the_db_resumes_never_holds_the_request(monkeypatch, db):
    """12/4 04:12 UTC: Azure held /api/me's login for the whole 35 s resume instead of refusing it, so the 5 s cap on role
    hints didn't apply. The connect now runs on its own thread: the caller gets Unavailable on time, and the next caller
    gets the connection the held login produced."""
    resumed = threading.Event()

    def held_open(timeout=0):
        resumed.wait(5)
        return FakeCon()

    monkeypatch.setattr(sql, "_open", held_open)
    t = time.monotonic()
    with pytest.raises(sql.Unavailable):
        sql._connect(wait_s=0.3)
    assert time.monotonic() - t < 0.6
    threading.Timer(0.2, resumed.set).start()
    assert isinstance(sql._connect(wait_s=5), FakeCon)


def test_pool_saturation_is_busy_not_waking(monkeypatch):
    from fastapi.testclient import TestClient
    from api import insights
    from api.main import app

    def busy(*a, **k):
        raise sql.Busy("SQL pool exhausted")

    monkeypatch.setattr(insights, "feed", busy)
    r = TestClient(app).get("/api/feed")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "db_busy"


def test_unavailable_is_not_retried_as_a_dropped_connection(monkeypatch):
    calls = []

    class P:
        def conn(self, wait_s=None, fresh=False):
            calls.append(wait_s)
            raise sql.Unavailable("The database is waking up.")

    monkeypatch.setattr(sql, "_pool", lambda tier: P())
    with pytest.raises(sql.Unavailable):
        sql.fetch("app", "SELECT 1", wait_s=3)
    assert calls == [3]


def test_db_paused_under_a_warm_app_wakes_instead_of_500(db):
    """Every pooled connection dies when the DB auto-pauses under a running replica. The retry must not take a second
    dead one from the pool (that surfaced the raw 08S01 as a 500); it connects fresh, which starts the wake."""
    pool = sql._pool("app")
    dead = [FakeCon(dead=True) for _ in range(3)]
    for c in dead:
        pool.idle.put(c)
    db["wake_in"](0.3)
    assert sql.fetch("app", "SELECT 1", wait_s=5) == (["x"], [[1]])
    assert all(c.closed for c in dead)


def test_unclaimed_wake_connection_is_closed(db, monkeypatch):
    opened = []
    real = sql._open

    def tracking(timeout=sql.LOGIN_TIMEOUT_S):
        c = real(timeout)
        opened.append(c)
        return c

    monkeypatch.setattr(sql, "_open", tracking)
    db["wake_in"](0.3)
    with pytest.raises(sql.Unavailable):
        sql._connect(wait_s=0.05)  # starts the waker, then gives up before it finishes
    time.sleep(0.8)
    assert opened and all(c.closed for c in opened)


def test_data_dates_survive_a_waking_db_and_keep_the_last_good_value(monkeypatch):
    from api import insights
    good = {"data_as_of": "2026-09-28", "data_as_of_source": "sql", "data_sources": []}
    monkeypatch.setattr(insights, "_asof", {"at": 0.0, "v": None, "refreshing": False})

    def waking(*a, **k):
        raise sql.Unavailable("The database is waking up.")

    monkeypatch.setattr(sql, "fetch", waking)
    v = insights.data_as_of()  # cold cache: falls back to config dates instead of failing the feed
    assert v["data_as_of_source"].startswith("config")
    assert time.time() - insights._asof["at"] > insights.ASOF_TTL_S - insights.ASOF_RETRY_S - 5  # retried soon
    insights._asof.update(v=good, at=0.0)
    assert insights._refresh_asof() is good  # a failed refresh keeps the last good dates


@pytest.fixture
def api_client(monkeypatch):
    from fastapi.testclient import TestClient
    from api.main import app
    return TestClient(app)


def test_waking_db_is_503_db_waking_not_500(monkeypatch, api_client):
    from api import insights

    def waking(*a, **k):
        raise sql.Unavailable("The database is waking up.")

    monkeypatch.setattr(insights, "feed", waking)
    r = api_client.get("/api/feed")
    assert r.status_code == 503 and r.headers.get("retry-after")
    assert r.json()["detail"]["code"] == "db_waking"


def test_me_without_hints_never_touches_sql(monkeypatch, api_client):
    monkeypatch.setattr(sql, "one", lambda *a, **k: pytest.fail("SQL on /api/me?hints=0"))
    r = api_client.get("/api/me?hints=0")
    assert r.status_code == 200 and r.json()["role_hint"] is None


def test_me_hints_give_way_to_a_waking_db(monkeypatch, api_client):
    def waking(*a, **k):
        raise sql.Unavailable("The database is waking up.")

    monkeypatch.setattr(sql, "one", waking)
    r = api_client.get("/api/me")
    assert r.status_code == 200 and r.json()["role_hint"] is None


def test_static_js_is_gzipped(api_client):
    r = api_client.get("/js/feed.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"


def test_schema_probe_during_a_wake_is_503_not_a_feed_without_columns(monkeypatch):
    """The v10 column probe runs before the feed query. It used to swallow a waking DB and cache "no v10 columns", so the
    feed came back without next steps, groups or count-once notes until the next probe (a partial feed)."""
    from api import insights
    monkeypatch.setattr(insights, "_schema", {"at": 0.0, "cols": (), "groups": False})
    seen = []

    def waking(*a, **k):
        seen.append(k.get("wait_s"))
        raise sql.Unavailable("The database is waking up.")

    monkeypatch.setattr(sql, "dicts", waking)
    with pytest.raises(sql.Unavailable):
        insights.feed("x@y")
    assert insights._schema["at"] == 0.0  # nothing cached: the retry probes again
    assert seen == [sql.QUICK_WAIT_S]
