"""Azure SQL connections. Entra only, no passwords.

Hosted: the agent's own Entra identity (DefaultAzureCredential -> database.windows.net token).
Local: your az login; the explore tier impersonates the agents' DB user (EXECUTE AS) so local runs get the
same rights as the hosted Analyst.
"""
import struct, threading, time

from . import config

_lock = threading.Lock()
_cons: dict = {}
_role_locks = {r: threading.RLock() for r in ("explorer", "verifier", "admin")}


def _token_attrs():
    from azure.identity import DefaultAzureCredential
    tok = DefaultAzureCredential(exclude_interactive_browser_credential=True).get_token(
        "https://database.windows.net/.default").token.encode("utf-16-le")
    return {1256: struct.pack(f"<I{len(tok)}s", len(tok), tok)}  # SQL_COPT_SS_ACCESS_TOKEN


def _connect():
    import mssql_python
    base = f"Server=tcp:{config.SQL_SERVER},1433;Database={config.SQL_DB};Encrypt=yes;TrustServerCertificate=no;"
    for i in range(4):  # serverless DB resumes on first connect (30-90 s)
        try:
            if config.HOSTED:
                return mssql_python.connect(base, attrs_before=_token_attrs(), timeout=60)
            return mssql_python.connect(base + "Authentication=ActiveDirectoryDefault;", timeout=60)
        except Exception:
            if i == 3:
                raise
            time.sleep(20)


def connection(role: str):
    """role: 'explorer' (read-only, agent-written SQL) or 'verifier' (claim views + pilot.* inserts)."""
    with _lock:
        con = _cons.get(role)
        if con is None:
            con = _connect()
            con.autocommit = True
            if role == "explorer" and not config.HOSTED:
                con.cursor().execute(f"EXECUTE AS USER = '{config.EXPLORER_USER}';")
            _cons[role] = con
        return con


def reset(role: str):
    with _lock:
        con = _cons.pop(role, None)
    if con is not None:
        try:
            con.close()
        except Exception:
            pass


def fetch(role: str, sql: str, params=(), max_rows=None, timeout=30):
    """Run one SELECT; returns (columns, rows). Reconnects once on a dropped connection."""
    with _role_locks[role]:
        return _fetch(role, sql, params, max_rows, timeout)


def _fetch(role, sql, params, max_rows, timeout):
    for attempt in (0, 1):
        try:
            con = connection(role)
            con.timeout = timeout
            cur = con.cursor()
            try:
                cur.execute(sql, params) if params else cur.execute(sql)
                cols = [c[0] for c in cur.description] if cur.description else []
                rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
            finally:
                try:
                    cur.close()  # discard unread rows, or the shared connection stays "busy with results"
                except Exception:
                    pass
            return cols, [list(r) for r in rows]
        except Exception as e:
            if attempt == 0 and any(s in str(e).lower() for s in ("communication link", "connection", "08s01", "closed")):
                reset(role)
                continue
            raise


def execute(role: str, sql: str, params=()):
    with _role_locks[role]:
        con = connection(role)
        cur = con.cursor()
        cur.execute(sql, params) if params else cur.execute(sql)
