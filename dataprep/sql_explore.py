"""Explore tier: read-only, agent-written SQL over the curated Keepsakes tables (reference tool for the agents).

"Explore freely, claim deterministically": agents may write their own T-SQL to discover patterns over every curated
table and view. Results are labelled exploratory; any $ / COS-point figure shown to Hallmark is recomputed by the
Sizer from a claim-tier view (v_*). The agent-orchestration workstream wraps these two functions as tools.

Guardrails (defense in depth):
  1. Database: identity is in role keepsakes_explorer (SELECT only; INSERT/UPDATE/DELETE/ALTER/EXECUTE denied).
  2. Tool: one statement, must start with SELECT or WITH, blocklist (INTO, OPENROWSET, EXEC, xp_, DDL/DML ...).
  3. Limits: 30 s query timeout, max 2,000 rows returned (truncated flag), results never written back.
  4. Audit: SQL server auditing -> Log Analytics; plus a local JSONL log here.

  python dataprep\\sql_explore.py describe [table]
  python dataprep\\sql_explore.py query "SELECT TOP 5 * FROM dbo.v_qty_change_exposure"
In ACA the agents connect as managed identity `id-keepsakes-agents` (Authentication=ActiveDirectoryMSI). Locally the
tool connects as the signed-in Entra admin and impersonates that user with EXECUTE AS, so local tests get the agents' rights.
"""
import json, os, re, sys, time

sys.path.insert(0, os.path.dirname(__file__))
import load_sql

AGENT_USER = load_sql.AGENTS_IDENTITY[0]
MAX_ROWS = 2000
TIMEOUT_S = 30
LOG = os.path.join(os.path.dirname(__file__), "..", "data", "curated", "explore_log.jsonl")
BLOCK = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|DENY|EXEC|EXECUTE|INTO|OPENROWSET|"
                   r"OPENQUERY|OPENDATASOURCE|BULK|BACKUP|RESTORE|DBCC|SHUTDOWN|WAITFOR|xp_\w+|sp_\w+|REVERT|SETUSER)\b", re.I)


class Rejected(ValueError):
    pass


def check(sql: str) -> str:
    s = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).strip().rstrip(";").strip()
    if not re.match(r"^(SELECT|WITH)\b", s, re.I):
        raise Rejected("Only a single SELECT (or WITH ... SELECT) statement is allowed.")
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", s)
    if ";" in no_strings:
        raise Rejected("Only one statement per call.")
    m = BLOCK.search(no_strings)
    if m:
        raise Rejected(f"Keyword not allowed in the explore tier: {m.group(0)}")
    return s


_con = None


def _cursor():
    global _con
    if _con is None:
        _con = load_sql.connect()
        _con.timeout = TIMEOUT_S
        _con.autocommit = True
        if not os.environ.get("IDENTITY_ENDPOINT"):          # local run: take on the agents' database rights
            _con.cursor().execute(f"EXECUTE AS USER = '{AGENT_USER}';")
    return _con.cursor()


def query(sql: str, max_rows: int = MAX_ROWS, purpose: str = "") -> dict:
    """Run one read-only query. Returns columns, rows, truncated flag and the 'exploratory' label."""
    t0 = time.time()
    rec = {"ts": t0, "purpose": purpose, "sql": sql}
    try:
        s = check(sql)
        cur = _cursor()
        cur.execute(s)
        cols = [c[0] for c in cur.description]
        rows = cur.fetchmany(min(max_rows, MAX_ROWS) + 1)
        truncated = len(rows) > min(max_rows, MAX_ROWS)
        rows = [list(r) for r in rows[:min(max_rows, MAX_ROWS)]]
        out = {"status": "ok", "label": "exploratory - recompute from a claim-tier view before showing $",
               "columns": cols, "rows": rows, "row_count": len(rows), "truncated": truncated}
    except Rejected as e:
        out = {"status": "rejected", "error": str(e)}
    except Exception as e:
        out = {"status": "error", "error": str(e).split("]")[-1].strip()[:400]}
    out["seconds"] = round(time.time() - t0, 2)
    rec.update({k: out.get(k) for k in ("status", "row_count", "truncated", "seconds", "error")})
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")
    return out


def describe(table: str = None) -> dict:
    """Data dictionary: all objects + rules, or one object's columns (with live profile stats)."""
    if table:
        r = query("SELECT column_name, data_type, description, null_pct, distinct_count, min_value, max_value, sample_values "
                  f"FROM dbo.meta_column WHERE object_name = '{table.replace(chr(39), '')}' ORDER BY column_name", purpose="describe")
        return r
    objs = query("SELECT object_name, object_type, tier, grain, primary_key, row_count, description FROM dbo.meta_table ORDER BY tier, object_name", purpose="describe")
    rules = query("SELECT rule_id, applies_to, [rule], why FROM dbo.meta_rule ORDER BY rule_id", purpose="describe")
    return {"objects": objs, "rules": rules}


if __name__ == "__main__":
    if sys.argv[1] == "describe":
        print(json.dumps(describe(sys.argv[2] if len(sys.argv) > 2 else None), indent=1, default=str)[:6000])
    else:
        print(json.dumps(query(sys.argv[2]), indent=1, default=str)[:6000])
