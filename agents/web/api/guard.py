"""Explore-tier SQL guard, copied from agents/keepsakes/tools.py (check_sql) so the BFF doesn't import agent code.

Defense in depth for SKU rows: the database role is read-only (keepsakes_explorer), this guard allows exactly one
SELECT / WITH statement with no DDL/DML/EXEC, and callers add a row cap and a query timeout.
"""
import re

BLOCK = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|DENY|EXEC|EXECUTE|INTO|OPENROWSET|"
                   r"OPENQUERY|OPENDATASOURCE|BULK|BACKUP|RESTORE|DBCC|SHUTDOWN|WAITFOR|xp_\w+|sp_\w+|REVERT|SETUSER)\b", re.I)

CLAIM_VIEWS = ("v_sku_cost_waterfall", "v_fixed_cost_amortization", "v_qty_change_exposure",
               "v_sell_through_by_attribute", "v_cohort_cos_explorer", "v_coo_vendor_compare",
               "v_deco_build_explorer", "v_sku_cost_2027")


class Rejected(ValueError):
    pass


def check_sql(sql: str) -> str:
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


_LINEAGE = re.compile(r"^SELECT\s+(?P<select>.+?)\s+FROM\s+dbo\.\[(?P<view>v_\w+)\]\s+WHERE\s+(?P<where>.+)$", re.I | re.S)


def split_lineage(sql: str):
    """The Sizer stores `SELECT <aggregate> FROM dbo.[v_view] WHERE <cohort>`. Returns (view, where) or raises."""
    m = _LINEAGE.match(check_sql(sql))
    if not m:
        raise Rejected("Stored lineage SQL is not in the Sizer's SELECT ... FROM dbo.[view] WHERE ... shape.")
    view = m.group("view")
    if view not in CLAIM_VIEWS:
        raise Rejected(f"Lineage view {view} is not a claim-tier view.")
    where = m.group("where").strip()
    if re.search(r"\b(GROUP\s+BY|ORDER\s+BY|UNION|HAVING)\b", where, re.I):
        raise Rejected("Unexpected clause in the lineage WHERE.")
    return view, where
