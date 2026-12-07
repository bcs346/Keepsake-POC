"""Azure SQL access as id-keepsakes-app. Entra tokens only, no passwords.

Azure: the managed identity's token. Local: your az login token, then EXECUTE AS USER = 'id-keepsakes-app' on every
connection, so local runs and tests get exactly the app's rights (keepsakes_app + keepsakes_explorer).

Two pools on the same identity: "app" (pilot.* reads, feedback/ask_turns inserts) and "explore" (SKU rows through the
explore-tier guard, with a query timeout), so a slow lineage query can't starve the feed.

Serverless wake: the DB auto-pauses after an idle hour (the free offer pauses even with auto-pause set to -1: 12/4
03:53 UTC) and takes ~30 s to resume, starting at the first connect, which Azure holds open until the DB is back. New
connections are opened on a background thread that callers share; they wait at most WAIT_S (or QUICK_WAIT_S for the
feed, ME_WAIT_S in main.py for role hints) and then raise Unavailable, which the API returns as 503 db_waking so the
browser says so and retries.
"""
import contextlib, datetime as dt, decimal, logging, queue, struct, threading, time

from . import config, identity

log = logging.getLogger("keepsakes.web")

_pools: dict = {}
_plock = threading.Lock()

LOGIN_TIMEOUT_S = 60   # one connect attempt (background); Azure holds a login while a paused DB resumes (~30-35 s)
WAKE_POLL_S = 2        # between the waker's attempts, so a resumed DB is used within ~2 s
WAKE_MAX_S = 180       # the waker gives up after this; the next request starts a new one
WAIT_S = 90            # default wait for the waker (writes, Ask workers): about the old retry budget
QUICK_WAIT_S = 20      # boot reads (feed, me) wait this long, then 503 db_waking so the browser can say so and retry

# Errors a resuming (or briefly unreachable) serverless DB gives. Anything else (login failed, firewall, permission)
# is a real error and fails at once.
_WAKING = ("40613", "40197", "40501", "49918", "49919", "49920", "not currently available", "login timeout",
           "timeout expired", "timed out", "communication link", "08s01", "08001", "hyt00", "tcp provider",
           "transport-level", "connection reset", "physical connection")


class Unavailable(Exception):
    """The database is waking up. Retry in a few seconds."""


class Busy(Unavailable):
    """Every pooled connection is in use. Retry in a few seconds."""


def waking(e) -> bool:
    s = str(e).lower()
    return any(k in s for k in _WAKING)


def _open(timeout=LOGIN_TIMEOUT_S):
    """One connect attempt, no retry."""
    import mssql_python
    base = f"Server=tcp:{config.SQL_SERVER},1433;Database={config.SQL_DB};Encrypt=yes;TrustServerCertificate=no;"
    tok = identity.token("https://database.windows.net/.default").encode("utf-16-le")
    con = mssql_python.connect(base, attrs_before={1256: struct.pack(f"<I{len(tok)}s", len(tok), tok)},
                               timeout=max(1, int(timeout)))
    con.autocommit = True
    if not config.IN_AZURE:
        cur = con.cursor()
        cur.execute(f"EXECUTE AS USER = '{config.SQL_APP_USER}';")
        cur.close()
    return con


_wake = {"cur": None}  # the wake in progress: {"event", "con", "waiters", "done"}
_wlock = threading.Lock()


def _close(con):
    with contextlib.suppress(Exception):
        con.close()


def _waker(w):
    t0, con, err, unclaimed = time.monotonic(), None, None, None
    try:
        while time.monotonic() - t0 < WAKE_MAX_S:
            try:
                con = _open(min(LOGIN_TIMEOUT_S, WAKE_MAX_S - (time.monotonic() - t0)))
                break
            except Exception as e:  # noqa: BLE001
                if not waking(e):
                    err = e  # a real error (login failed, firewall, permission): waiters raise it
                    break
                time.sleep(WAKE_POLL_S)
        if con is None or time.monotonic() - t0 > 3:
            log.info("sql connect %s after %.1f s", "ok" if con else "failed", time.monotonic() - t0)
    finally:
        with _wlock:
            if con is not None and w["waiters"] == 0:
                unclaimed, con = con, None  # nobody is waiting for it (they timed out and will reconnect)
            w.update(con=con, err=err, done=True)
            _wake["cur"] = None
        w["event"].set()
        if unclaimed is not None:
            _close(unclaimed)


def _left(deadline, cap):
    return min(cap, max(0.0, deadline - time.monotonic()))


def _connect(wait_s=None):
    """A new connection, opened on a background thread so no caller waits longer than wait_s: Azure holds a login to a
    paused DB until the DB has resumed (35 s on 12/4), it doesn't refuse it. Callers that arrive meanwhile share the
    attempt. Past wait_s, raise Unavailable (503 db_waking); the attempt keeps going for the next request."""
    deadline = time.monotonic() + (WAIT_S if wait_s is None else wait_s)
    while True:
        with _wlock:
            w = _wake["cur"]
            if w is None:
                w = {"event": threading.Event(), "con": None, "err": None, "waiters": 0, "done": False}
                _wake["cur"] = w
                threading.Thread(target=_waker, args=(w,), name="sql-connect", daemon=True).start()
            w["waiters"] += 1
        ok, con, leftover = False, None, None
        try:
            ok = w["event"].wait(_left(deadline, WAKE_MAX_S))
        finally:
            with _wlock:
                w["waiters"] -= 1
                if ok:
                    con, w["con"] = w["con"], None
                elif w["done"] and w["waiters"] == 0:
                    leftover, w["con"] = w["con"], None
        if leftover is not None:
            _close(leftover)
        if con is not None:
            return con
        if ok and w["err"] is not None:
            err = w["err"]
            raise RuntimeError(f"{type(err).__name__}: {err}") from err  # a copy per caller: waiters share the original
        if time.monotonic() >= deadline:
            raise Unavailable("The database is waking up.")
        # Another caller took that connection, or the attempt gave up: start (or join) the next one in the background.


class _Pool:
    def __init__(self, size):
        self.idle: queue.LifoQueue = queue.LifoQueue()
        self.slots = threading.BoundedSemaphore(size)

    def drain(self):
        """Close idle connections: after one dropped, the rest are likely dead too (the DB paused or failed over)."""
        while True:
            try:
                _close(self.idle.get_nowait())
            except queue.Empty:
                return

    @contextlib.contextmanager
    def conn(self, wait_s=None, fresh=False):
        t0 = time.monotonic()
        if not self.slots.acquire(timeout=90 if wait_s is None else max(0.1, wait_s)):
            raise Busy("SQL pool exhausted")
        con, ok = None, False
        try:
            if fresh:
                self.drain()
            try:
                con = self.idle.get_nowait()
            except queue.Empty:
                con = _connect() if wait_s is None else _connect(max(0.0, wait_s - (time.monotonic() - t0)))
            yield con
            ok = True
        finally:
            if con is not None:
                if ok:
                    self.idle.put(con)
                else:
                    _close(con)
            self.slots.release()

def _pool(tier):
    with _plock:
        if tier not in _pools:
            _pools[tier] = _Pool(config.SQL_POOL)
        return _pools[tier]


def _val(v):
    if isinstance(v, dt.datetime):
        return (v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)).isoformat().replace("+00:00", "Z")
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return v


def _transient(e):
    s = str(e).lower()
    return any(k in s for k in ("communication link", "08s01", "connection is closed", "connection reset", "closed connection",
                                "physical connection", "transport-level"))


def fetch(tier: str, sql: str, params=(), max_rows=None, timeout=30, wait_s=None):
    """One SELECT; returns (columns, rows as lists of JSON-ready values). Retries once on a dropped connection.
    Raises Unavailable if the DB is still waking after wait_s (default WAIT_S)."""
    for attempt in (0, 1):
        try:
            with _pool(tier).conn(wait_s, fresh=attempt == 1) as con:
                con.timeout = timeout
                cur = con.cursor()
                try:
                    cur.execute(sql, params) if params else cur.execute(sql)
                    cols = [c[0] for c in cur.description] if cur.description else []
                    rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
                finally:
                    with contextlib.suppress(Exception):
                        cur.close()
                return cols, [[_val(v) for v in r] for r in rows]
        except Unavailable:
            raise
        except Exception as e:
            if attempt == 0 and _transient(e):
                continue
            raise


def dicts(tier, sql, params=(), **kw):
    cols, rows = fetch(tier, sql, params, **kw)
    return [dict(zip(cols, r)) for r in rows]


def one(tier, sql, params=(), **kw):
    r = dicts(tier, sql, params, **kw)
    return r[0] if r else None


def execute(tier: str, sql: str, params=()):
    """One write. Retries once on a dropped pooled connection (serverless SQL closes idle ones); a statement that
    reached the server and failed for another reason is not retried."""
    for attempt in (0, 1):
        try:
            with _pool(tier).conn(fresh=attempt == 1) as con:
                con.timeout = 30
                cur = con.cursor()
                try:
                    cur.execute(sql, params) if params else cur.execute(sql)
                finally:
                    with contextlib.suppress(Exception):
                        cur.close()
            return
        except Unavailable:
            raise
        except Exception as e:
            if attempt == 0 and _transient(e):
                continue
            raise
