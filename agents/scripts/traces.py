"""Query live traces in Application Insights (appi-keepsakes-cos-poc).

  python agents/scripts/traces.py op <operation_id>        # span tree summary for one run/trace
  python agents/scripts/traces.py recent [minutes]          # recent keepsakes spans by service
  python agents/scripts/traces.py kql "<query>"
Needs Monitoring Reader (or Contributor) on the App Insights resource.
"""
import json, os, sys, urllib.error, urllib.request

from azure.identity import AzureCliCredential

APP_ID = os.environ.get("KS_APPI_APP_ID", "4c902af1-43d9-4fcd-844f-453679e6620b")


def kql(q):
    tok = AzureCliCredential().get_token("https://api.applicationinsights.io/.default").token
    req = urllib.request.Request(f"https://api.applicationinsights.io/v1/apps/{APP_ID}/query",
                                 data=json.dumps({"query": q}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        t = json.load(urllib.request.urlopen(req, timeout=120))["tables"][0]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{e.code}: {e.read().decode(errors='replace')[:800]}")
    cols = [c["name"] for c in t["columns"]]
    return cols, t["rows"]


def show(cols, rows):
    print(" | ".join(cols))
    for r in rows:
        print(" | ".join(str(v)[:70] for v in r))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "op":
        oid = sys.argv[2]
        show(*kql(f"""union dependencies, requests | where timestamp > ago(2d) and operation_Id == '{oid}'
            | summarize n=count(), total_ms=round(sum(duration)), t0=min(timestamp) by name, cloud_RoleName, itemType
            | order by t0 asc"""))
    elif cmd == "recent":
        m = int(sys.argv[2]) if len(sys.argv) > 2 else 60
        show(*kql(f"""union dependencies, requests | where timestamp > ago({m}m)
            | summarize spans=count(), traces=dcount(operation_Id), t1=max(timestamp) by cloud_RoleName | order by t1 desc"""))
    else:
        show(*kql(sys.argv[2]))


