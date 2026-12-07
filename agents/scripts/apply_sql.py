"""Apply agents/sql/pilot.sql + pilot_v2.sql ... pilot_v15.sql (pilot schema, Insight Ledger tables, verdict detail
columns, Ask threads, plain-English summaries, verdict route_to, one-line actions, lead checks and promotions,
next step / feasibility / same-money groups, feasibility verdicts (v11; harder/right/easier v14), several route_to roles (v15),
keepsakes_verifier + keepsakes_app roles) and optionally create DB users.

  python agents/scripts/apply_sql.py                       # schema + roles (idempotent)
  python agents/scripts/apply_sql.py user <name> <client_id> <role>   # contained user for a hosted agent identity
Runs as the SQL Entra admin (az login).
"""
import os, sys, uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from keepsakes import db  # noqa: E402


def apply():
    con = db.connection("admin")
    for name in ("pilot.sql", "pilot_v2.sql", "pilot_v3.sql", "pilot_v4.sql", "pilot_v5.sql", "pilot_v6.sql", "pilot_v7.sql", "pilot_v8.sql",
                 "pilot_v9.sql", "pilot_v10.sql", "pilot_v11.sql", "pilot_v12.sql",
                 "pilot_v13.sql", "pilot_v14.sql", "pilot_v15.sql"):
        sql = open(os.path.join(os.path.dirname(__file__), "..", "sql", name), encoding="utf-8").read()
        for stmt in sql.split("\nGO"):
            body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
            if body:
                con.cursor().execute(body)
        print("applied", name)


def user(name, client_id, role):
    sid = "0x" + uuid.UUID(client_id).bytes_le.hex().upper()
    con = db.connection("admin")
    con.cursor().execute(f"IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = '{name}') "
                         f"CREATE USER [{name}] WITH SID = {sid}, TYPE = E;")
    con.cursor().execute(f"ALTER ROLE {role} ADD MEMBER [{name}];")
    print("user", name, "->", role)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "user":
        user(*sys.argv[2:5])
    else:
        apply()
    _, rows = db.fetch("admin", "SELECT r.name, m.name FROM sys.database_role_members rm JOIN sys.database_principals r "
                                "ON r.principal_id = rm.role_principal_id JOIN sys.database_principals m ON m.principal_id = rm.member_principal_id "
                                "WHERE r.name LIKE 'keepsakes%'")
    print(rows)
