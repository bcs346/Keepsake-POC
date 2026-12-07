"""In-environment smoke test for the claim-tier SQL MCP Server (runs as an ACA job in cae-keepsakes-cos-poc).
Standard library only. Prints one 'SMOKE {...}' JSON line per check (read back from Log Analytics by run_dab_smoketest.py).
"""
import json, time, urllib.request, urllib.error

BASE = "http://ca-keepsakes-dab"


def http(method, path, body=None, headers=None, timeout=120):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    h.update(headers or {})
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


def out(name, ok, **kw):
    print("SMOKE " + json.dumps({"check": name, "pass": bool(ok), **kw}, default=str), flush=True)


def sse_json(txt):
    for line in txt.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:])
    return json.loads(txt)


# 1. cold start + health
t0 = time.time(); st = None
while time.time() - t0 < 240:
    try:
        st, _, body = http("GET", "/", timeout=30)   # root status; /health is role-restricted in production mode
        if st == 200:
            break
    except Exception as e:
        body = str(e)
    time.sleep(10)
out("health", st == 200, status=st, seconds=round(time.time() - t0), body=body[:200])

# 2. REST read through a governed view: R1
rows, path = [], "/api/v_qty_change_exposure?$filter=qty_drop_gt10_flag%20eq%201&$select=base_sku,exposure_landed_diff_total&$first=1000"
while path:
    st, _, body = http("GET", path)
    d = json.loads(body) if st == 200 else {}
    rows += d.get("value", [])
    nl = d.get("nextLink")
    path = nl[nl.index("/api/"):] if nl else None
total = sum(r["exposure_landed_diff_total"] or 0 for r in rows)
out("rest_R1", len(rows) == 165 and abs(total - 863691) < 1, status=st, rows=len(rows), exposure=round(total, 2))

# 3. writes refused
st, _, body = http("POST", "/api/v_qty_change_exposure", {"base_sku": "QXX0000", "season_year": 2027})
out("rest_write_refused", st in (400, 403, 404, 405), status=st, body=body[:160])

# 4. MCP: initialize, list tools, describe, read
st, hdr, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "keepsakes-smoke", "version": "1"}}})
sid = hdr.get("Mcp-Session-Id") or hdr.get("mcp-session-id")
out("mcp_initialize", st == 200, status=st, session=bool(sid), body=body[:200])
h = {"Mcp-Session-Id": sid} if sid else {}
http("POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, h)
st, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, h)
tools = [t["name"] for t in sse_json(body).get("result", {}).get("tools", [])] if st == 200 else []
writes = [t for t in tools if any(w in t for w in ("create", "update", "delete", "execute"))]
out("mcp_tools", st == 200 and "read_records" in tools and not writes, status=st, tools=tools)
st, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "describe_entities", "arguments": {}}}, h)
txt = json.dumps(sse_json(body)) if st == 200 else body
out("mcp_describe", st == 200 and "v_qty_change_exposure" in txt and "base_sku" in txt, status=st, chars=len(txt), sample=txt[:300])
st, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "read_records", "arguments": {
    "entity": "v_qty_change_exposure", "select": "base_sku,qty_change_pct,exposure_landed_diff_total",
    "filter": "qty_drop_gt10_flag eq 1", "orderby": ["exposure_landed_diff_total desc"], "first": 3}}}, h)
txt = json.dumps(sse_json(body)) if st == 200 else body
out("mcp_read", st == 200 and "exposure_landed_diff_total" in txt and "isError\": true" not in txt, status=st, sample=txt[:500])
print("SMOKE_DONE", flush=True)
