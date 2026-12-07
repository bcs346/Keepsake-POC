"""Generate the Data API builder (SQL MCP Server) config for the claim tier from the live data dictionary.

The governed claim views (9 since 12/03) -> read-only entities with entity + field descriptions (from meta_table / meta_column), key
(base_sku, season_year). MCP DML tools other than describe/read are disabled; permissions are read-only.
DAB connects as its own managed identity `id-keepsakes-dab`, a contained user in role keepsakes_reader (views only).

  python dataprep\\dab\\build_dab_config.py   -> dataprep\\dab\\dab-config.json (loaded into the ACA secret by infra\\main.bicep)
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import load_sql

OUT = os.path.join(os.path.dirname(__file__), "dab-config.json")


def main():
    cur = load_sql.connect().cursor()
    views = cur.execute("SELECT object_name, description FROM dbo.meta_table WHERE object_type = 'VIEW' ORDER BY object_name").fetchall()
    entities = {}
    for name, desc in views:
        cols = cur.execute("SELECT column_name, description FROM dbo.meta_column WHERE object_name = ? ORDER BY column_name", (name,)).fetchall()
        fields = [{"name": c, "description": d[:500], **({"primary-key": True} if c in ("base_sku", "season_year") else {})} for c, d in cols]
        entities[name] = {
            "source": {"object": f"dbo.{name}", "type": "view"},
            "description": desc + " Rules: aggregate ratios as SUM/SUM; COS points = $ / SUM(whsl_rev) x 100; $1.3228M per COP point.",
            "fields": fields,
            "permissions": [{"role": "anonymous", "actions": [{"action": "read"}]}],
            "rest": {"enabled": True},
            "graphql": {"enabled": False},
        }
    cfg = {
        "$schema": "https://github.com/Azure/data-api-builder/releases/download/v2.0.8/dab.draft.schema.json",
        "data-source": {"database-type": "mssql", "connection-string": "@env('MSSQL_CONNECTION_STRING')",
                        "options": {"set-session-context": False}},
        "runtime": {
            "rest": {"enabled": True, "path": "/api", "request-body-strict": True},
            "graphql": {"enabled": False},
            "mcp": {"enabled": True, "path": "/mcp",
                    "dml-tools": {"describe-entities": True, "read-records": True, "create-record": False,
                                  "update-record": False, "delete-record": False, "execute-entity": False}},
            "host": {"mode": "production", "cors": {"origins": [], "allow-credentials": False},
                     "authentication": {"provider": "AppService"}},
            "pagination": {"default-page-size": 500, "max-page-size": 2000},
        },
        "entities": entities,
    }
    json.dump(cfg, open(OUT, "w", encoding="utf-8"), indent=1)
    print(f"wrote {OUT}: {len(entities)} entities, {sum(len(e['fields']) for e in entities.values())} fields, "
          f"{os.path.getsize(OUT)/1024:.0f} KB")


if __name__ == "__main__":
    main()
