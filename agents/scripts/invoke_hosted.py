"""Call the hosted agents in Foundry (as your az login).

  python agents/scripts/invoke_hosted.py verifier '{"op":"ping"}'
  python agents/scripts/invoke_hosted.py analyst "question"            # Responses, non-streaming
  python agents/scripts/invoke_hosted.py hunt "HUNT lever=..."          # Responses background=true, polls to completion
"""
import json, os, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from azure.identity import AzureCliCredential  # noqa: E402

from keepsakes import config  # noqa: E402

cred = AzureCliCredential()


def tok():
    return cred.get_token("https://ai.azure.com/.default").token


def post(url, body, timeout=900):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok(), "Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}"), round(time.time() - t0, 1), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:2000], round(time.time() - t0, 1), {}


def get(url):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok()})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def agent_url(name, proto):
    return f"{config.PROJECT_ENDPOINT}/agents/{name}/endpoint/protocols/{proto}"


def text_of(resp):
    return "\n".join(c.get("text", "") for o in resp.get("output", []) if o.get("type") == "message" for c in o.get("content", []))


if __name__ == "__main__":
    which, arg = sys.argv[1], sys.argv[2]
    if arg.startswith("@"):
        arg = open(arg[1:], encoding="utf-8").read()
    if which == "verifier":
        s, r, dt, h = post(agent_url("keepsakes-verifier", "invocations") + "?api-version=v1", json.loads(arg))
        print(s, dt, "s", json.dumps(r, default=str)[:3000])
    elif which == "analyst":
        s, r, dt, h = post(agent_url("keepsakes-analyst", "openai/responses") + "?api-version=v1", {"input": arg, "stream": False})
        print(s, dt, "s", r.get("status") if isinstance(r, dict) else "", "\n", text_of(r) if isinstance(r, dict) else r)
    elif which == "hunt":
        s, r, dt, h = post(agent_url("keepsakes-analyst", "openai/responses") + "?api-version=v1",
                           {"input": arg, "background": True, "store": True})
        print("created", s, json.dumps(r, default=str)[:600])
        rid, sid = r.get("id"), r.get("agent_session_id")
        while r.get("status") in ("queued", "in_progress"):
            time.sleep(30)
            r = get(agent_url("keepsakes-analyst", "openai/responses") + f"/{rid}?api-version=v1"
                    + (f"&agent_session_id={sid}" if sid else ""))
            print(time.strftime("%H:%M:%S"), r.get("status"))
        print(r.get("status"), json.dumps(r.get("error"), default=str))
        print(text_of(r)[:6000])
