"""Run dab_smoketest.py as a manual ACA job inside cae-keepsakes-cos-poc and read its results from Log Analytics.

  python dataprep\\dab\\run_dab_smoketest.py
The job (job-keepsakes-dab-smoke) is kept: 0 cost when idle; rerun any time.
"""
import base64, json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "infra", "scripts"))
from azrest import call, ARM, SUB, RG

JOB = "job-keepsakes-dab-smoke"
SCRIPT = open(os.path.join(os.path.dirname(__file__), "dab_smoketest.py"), encoding="utf-8").read()
B64 = base64.b64encode(SCRIPT.encode()).decode()


def az(*a):
    return subprocess.run(["az", *a, "-o", "json"], capture_output=True, text=True, shell=True)


def main():
    env = f"/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.App/managedEnvironments/cae-keepsakes-cos-poc"
    url = f"{ARM}/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.App/jobs/{JOB}?api-version=2024-03-01"
    body = {"location": "centralus", "tags": {"project": "keepsakes-cos-pilot", "purpose": "dab-smoke"},
            "properties": {"environmentId": env, "workloadProfileName": "Consumption",
                           "configuration": {"triggerType": "Manual", "replicaTimeout": 600, "replicaRetryLimit": 0,
                                             "manualTriggerConfig": {"parallelism": 1, "replicaCompletionCount": 1}},
                           "template": {"containers": [{"name": "smoke", "image": "docker.io/library/python:3.12-alpine",
                                                        "command": ["python", "-c", f"import base64;exec(base64.b64decode('{B64}'))"],
                                                        "resources": {"cpu": 0.25, "memory": "0.5Gi"}}]}}}
    s, r = call("PUT", url, body)
    assert s in (200, 201), r
    for _ in range(30):
        if call("GET", url)[1]["properties"]["provisioningState"] == "Succeeded":
            break
        time.sleep(5)
    s, r = call("POST", url.replace("?api", "/start?api"), {})
    run = r.get("name") if isinstance(r, dict) else None
    print("started", s, run)
    ws = json.loads(az("monitor", "log-analytics", "workspace", "show", "-g", RG, "-n", "log-keepsakes-cos-poc").stdout)["customerId"]
    q = (f"ContainerAppConsoleLogs_CL | where ContainerJobName_s == '{JOB}' and ContainerGroupName_s startswith '{run}' "
         "| where Log_s startswith 'SMOKE' | project TimeGenerated, Log_s | order by TimeGenerated asc")
    lines, t0 = [], time.time()
    while time.time() - t0 < 900:
        time.sleep(45)
        res = az("monitor", "log-analytics", "query", "-w", ws, "--analytics-query", q)
        lines = [x["Log_s"] for x in json.loads(res.stdout or "[]")] if res.returncode == 0 else []
        if any(l.startswith("SMOKE_DONE") for l in lines):
            break
    results = [json.loads(l[6:]) for l in lines if l.startswith("SMOKE {")]
    for x in results:
        print(json.dumps(x)[:600])
    ok = bool(results) and all(x["pass"] for x in results) and any(l.startswith("SMOKE_DONE") for l in lines)
    out = os.path.join(os.path.dirname(__file__), "..", "..", "data", "curated", "dab_smoketest.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({"run": run, "results": results, "pass": ok}, open(out, "w"), indent=1)
    print("DAB SMOKE", "PASS" if ok else "FAIL", f"({sum(x['pass'] for x in results)}/{len(results)})")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
