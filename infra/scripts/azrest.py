"""Tiny ARM/data-plane REST helper using the signed-in az CLI identity."""
import json, os, subprocess, sys, functools, urllib.request, urllib.error

SUB = os.environ.get("AZURE_SUBSCRIPTION_ID", "9793f68e-f341-4b58-a538-fd1194bea00b")  # Hallmark AI
RG = os.environ.get("KS_RESOURCE_GROUP", "rg-keepsakes-cos-poc")
ARM = "https://management.azure.com"

@functools.lru_cache(maxsize=None)
def token(resource="https://management.azure.com/"):
    import time
    for i in range(4):   # az token refresh occasionally drops the connection; retry
        out = subprocess.run(["az", "account", "get-access-token", "--resource", resource, "-o", "json"],
                             capture_output=True, text=True, shell=True)
        if out.returncode == 0:
            return json.loads(out.stdout)["accessToken"]
        time.sleep(5 * (i + 1))
    raise RuntimeError(out.stderr[:300])

def call(method, url, body=None, resource="https://management.azure.com/", headers=None, raw=False):
    h = {"Authorization": "Bearer " + token(resource), "Content-Type": "application/json"}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            txt = r.read()
            return (r.status, dict(r.headers), txt) if raw else (r.status, json.loads(txt) if txt else None)
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        return (e.code, {}, txt) if raw else (e.code, txt)

def az(*args):
    import time
    for i in range(3):
        out = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True, shell=True)
        if out.returncode == 0:
            return json.loads(out.stdout) if out.stdout.strip() else None
        time.sleep(5 * (i + 1))
    raise RuntimeError(out.stderr[:500])

if __name__ == "__main__":
    m, u = sys.argv[1], sys.argv[2]
    b = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    s, r = call(m, u if u.startswith("http") else ARM + u, b)
    print(s); print(json.dumps(r, indent=1) if not isinstance(r, str) else r[:4000])
