"""Load curated Parquet into Azure SQL (serverless, free offer), create the six governed views and a read-only role.

Prereq (Owner): Microsoft.Sql registered; deploy SQL via infra\\main.bicep with deploySql=true.
  python dataprep\\load_sql.py load        # tables (drop+recreate), views, role, tie-out queries
  python dataprep\\load_sql.py check       # re-run tie-outs against SQL only

Auth: Entra (ActiveDirectoryDefault -> az CLI login). No SQL logins / passwords.
Two read-only roles ("explore freely, claim deterministically"):
  keepsakes_explorer  SELECT on every curated table + view + dictionary (agents write their own SQL to discover)
  keepsakes_reader    SELECT on the six claim-tier views + dictionary only (Sizer / DAB: numbers shown to Hallmark)
Both are denied INSERT/UPDATE/DELETE/ALTER/EXECUTE. The agents' managed identity `id-keepsakes-agents` is a contained
user in keepsakes_explorer. Server auditing sends every batch to Log Analytics (infra\\main.bicep).
"""
import os, sys
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_ROOT = os.environ.get("KEEPSAKES_DATA_ROOT", ROOT)  # set this when data/ (gitignored) lives outside the repo
CUR = os.path.join(DATA_ROOT, "data", "curated")
SERVER = "sql-keepsakes-cos-poc.database.windows.net"
DB = "sqldb-keepsakes-cos"
TABLES = ["dim_sku_year", "fact_sku_cost", "fact_fixed_cost_component", "fact_qty_2027", "fact_sales_season",
          "dim_sku_attribute", "ref_sku_xref", "ref_metric", "photo_attributes", "photo_sku_year"]
AGENTS_IDENTITY = ("id-keepsakes-agents", "8520db3f-3863-4d3b-b24a-7beb23c3f1f8")  # explore tier; name, client ID (SID source)
DAB_IDENTITY = ("id-keepsakes-dab", "7a2cd980-eb67-4e3c-874e-adb52c72ed80")         # claim tier (SQL MCP Server)
VIEWS = ["v_sku_cost_waterfall", "v_fixed_cost_amortization", "v_qty_change_exposure", "v_sell_through_by_attribute",
         "v_cohort_cos_explorer", "v_coo_vendor_compare", "v_deco_build_explorer", "v_sku_magic_tier",
         "v_sku_cost_2027"]


def connect(retries=4):
    """Serverless DB auto-pauses after 60 min idle; the first connection resumes it (~30-90 s), so retry."""
    import time, mssql_python
    for i in range(retries):
        try:
            return mssql_python.connect(f"Server=tcp:{SERVER},1433;Database={DB};Encrypt=yes;TrustServerCertificate=no;"
                                        "Authentication=ActiveDirectoryDefault;", timeout=60)
        except Exception as e:
            if i == retries - 1:
                raise
            print(f"  SQL connect attempt {i + 1} failed ({str(e)[:80]}); database may be resuming, retrying...")
            time.sleep(20)


def sqltype(s):
    if pd.api.types.is_integer_dtype(s):
        return "BIGINT"
    if pd.api.types.is_float_dtype(s):
        return "FLOAT"
    if pd.api.types.is_bool_dtype(s):
        return "BIT"
    m = s.astype("string").str.len().max()
    n = 1 if pd.isna(m) else int(m)
    return f"NVARCHAR({max(32, min(n * 2, 4000))})" if n < 2000 else "NVARCHAR(MAX)"


def load_table(cur, name):
    p = os.path.join(CUR, f"{name}.parquet")
    if not os.path.exists(p):
        print("skip (missing)", name); return
    df = pd.read_parquet(p)
    cols = ", ".join(f"[{c}] {sqltype(df[c])} NULL" for c in df.columns)
    cur.execute(f"DROP TABLE IF EXISTS dbo.[{name}]; CREATE TABLE dbo.[{name}] ({cols});")
    rows = [tuple(None if pd.isna(v) else (v.item() if hasattr(v, "item") else v) for v in r)
            for r in df.itertuples(index=False, name=None)]
    sql = f"INSERT INTO dbo.[{name}] ({', '.join(f'[{c}]' for c in df.columns)}) VALUES ({', '.join('?' * len(df.columns))})"
    for i in range(0, len(rows), 500):
        cur.executemany(sql, rows[i:i + 500])
    if {"base_sku", "season_year"} <= set(df.columns):
        cur.execute(f"CREATE INDEX ix_{name}_key ON dbo.[{name}] (base_sku, season_year);")
    print(f"loaded {name}: {len(df)} rows")


def create_views(cur):
    sql = open(os.path.join(os.path.dirname(__file__), "sql", "views.tsql.sql"), encoding="utf-8").read()
    for stmt in sql.split("\nGO"):
        body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            cur.execute(body)
    cur.execute("""IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'keepsakes_reader')
                   CREATE ROLE keepsakes_reader;""")
    for v in VIEWS:
        cur.execute(f"GRANT SELECT, VIEW DEFINITION ON dbo.{v} TO keepsakes_reader;")
    cur.execute("DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE ON SCHEMA::dbo TO keepsakes_reader;")
    cur.execute("""IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'keepsakes_explorer')
                   CREATE ROLE keepsakes_explorer;""")
    cur.execute("GRANT SELECT, VIEW DEFINITION ON SCHEMA::dbo TO keepsakes_explorer;")
    cur.execute("DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE ON SCHEMA::dbo TO keepsakes_explorer;")
    name, client_id = AGENTS_IDENTITY
    # SID = managed identity client ID; avoids needing Graph (Directory Readers) on the SQL server identity
    cur.execute(f"""IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = '{name}')
                    CREATE USER [{name}] WITH SID = {sid_hex(client_id)}, TYPE = E;""")
    cur.execute(f"ALTER ROLE keepsakes_explorer ADD MEMBER [{name}];")
    dab_name, dab_client = DAB_IDENTITY
    cur.execute(f"""IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = '{dab_name}')
                    CREATE USER [{dab_name}] WITH SID = {sid_hex(dab_client)}, TYPE = E;""")
    cur.execute(f"ALTER ROLE keepsakes_reader ADD MEMBER [{dab_name}];")
    print("views + roles keepsakes_reader / keepsakes_explorer + users", name, dab_name)


def sid_hex(guid):
    import uuid
    return "0x" + uuid.UUID(guid).bytes_le.hex().upper()


def check(cur):
    q = lambda s: cur.execute(s).fetchone()
    r1 = q("SELECT COUNT(*), SUM(exposure_landed_diff_total) FROM dbo.v_qty_change_exposure WHERE qty_drop_gt10_flag = 1")
    rev = q("SELECT SUM(whsl_rev) FROM dbo.v_cohort_cos_explorer WHERE season_year = 2026")[0]
    band = q("SELECT SUM(fixed_total)/SUM(units) FROM dbo.v_fixed_cost_amortization WHERE season_year = 2026 AND unit_band = '<5K'")[0]
    ok = r1[0] == 165 and abs(r1[1] - 863691) < 1 and abs(rev - 130.99e6) < 0.05e6 and abs(band - 4.373) < 0.01
    print({"R1": tuple(r1), "rev_2026": rev, "fixed_pp_lt5k_2026": band, "pass": ok})
    return ok


if __name__ == "__main__":
    con = connect(); cur = con.cursor()
    if sys.argv[1] == "load":
        for t in TABLES:
            load_table(cur, t); con.commit()
        create_views(cur); con.commit()
    sys.exit(0 if check(cur) else 1)


