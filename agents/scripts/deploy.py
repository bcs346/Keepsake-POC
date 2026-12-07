"""Deploy both hosted agents from one source zip (remote build, no container registry).

  python agents/scripts/deploy.py                # zip, create versions for verifier then analyst, poll to active
  python agents/scripts/deploy.py verifier       # one agent only
  python agents/scripts/deploy.py status
Needs Foundry User (or Project Manager) on proj-keepsakes-cos-poc. Identity grants: scripts/apply_sql.py (SQL) and infra/scripts/rbac_assign.py (Azure roles).
"""
import hashlib, io, json, os, sys, time, zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from azure.ai.projects import AIProjectClient  # noqa: E402
from azure.ai.projects.models import (CodeConfiguration, HostedAgentDefinition, ProtocolVersionRecord,  # noqa: E402
                                      SessionConfiguration)
from azure.identity import AzureCliCredential  # noqa: E402

from keepsakes import analyst, config  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VERIFIER_URL = f"{config.PROJECT_ENDPOINT}/agents/{config.VERIFIER_AGENT}/endpoint/protocols/invocations?api-version=v1"
VERIFIER_EXP_URL = f"{config.PROJECT_ENDPOINT}/agents/keepsakes-verifier-exp/endpoint/protocols/invocations?api-version=v1"
COMMON_ENV = {"PYTHONNOUSERSITE": "1", "AZURE_EXPERIMENTAL_ENABLE_GENAI_TRACING": "true",
              "KS_ANALYST_MODEL": config.ANALYST_MODEL, "KS_ANALYST_EFFORT": config.ANALYST_EFFORT, "KS_ASK_EFFORT": config.ASK_EFFORT}
AGENTS = {
    "keepsakes-verifier": dict(entry="main_verifier.py", protocol="invocations", idle=600,
                               desc="Verifier: Sizer (deterministic) -> Hallmark rules -> independent reviewer -> gate. Writes pilot.*",
                               env={}),
    "keepsakes-analyst": dict(entry="main_analyst.py", protocol="responses", idle=1800, snapshot=True,
                              desc="Analyst: open-ended MAF harness agent over governed SQL, Foundry IQ and a Python sandbox",
                              env={"KS_VERIFIER_URL": VERIFIER_URL}),
    # Latency experiments: same code under their own names and identities, never deployed by "all". Each identity needs the
    # matching live agent's grants (scripts/apply_sql.py user ...; OpenAI User; Search reader for the Analyst).
    "keepsakes-analyst-exp": dict(entry="main_analyst.py", protocol="responses", idle=1800, snapshot=True, explicit=True,
                                  desc="EXPERIMENT (chat latency): Analyst code with latency changes; not used by the web app",
                                  env={"KS_VERIFIER_URL": VERIFIER_EXP_URL,
                                       "KS_STREAM_PASSTHROUGH": os.environ.get("KS_STREAM_PASSTHROUGH", "0")}),
    "keepsakes-verifier-exp": dict(entry="main_verifier.py", protocol="invocations", idle=600, explicit=True,
                                   desc="EXPERIMENT (chat latency): Verifier for keepsakes-analyst-exp; not used by the web app",
                                   env={}),
}


def build_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for top in ("keepsakes",):
            for d, _, files in os.walk(os.path.join(ROOT, top)):
                if "__pycache__" in d:
                    continue
                for f in files:
                    p = os.path.join(d, f)
                    if f != os.path.basename(analyst.SEED_FILE):
                        z.write(p, os.path.relpath(p, ROOT).replace("\\", "/"))
        for f in ("main_analyst.py", "main_verifier.py", "requirements.txt"):
            z.write(os.path.join(ROOT, f), f)
        # The Analyst's preload seed (live dictionary now), so a fresh sandbox's first Ask needn't wait for SQL.
        try:
            z.writestr("keepsakes/" + os.path.basename(analyst.SEED_FILE), json.dumps(analyst.preload_seed(), default=str))
        except Exception as e:  # noqa: BLE001
            print("WARNING: no preload seed (first Ask per sandbox runs without the preloaded data map):", e)
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()


def client():
    return AIProjectClient(endpoint=config.PROJECT_ENDPOINT, credential=AzureCliCredential(), allow_preview=True)


def deploy(name, data, sha):
    a = AGENTS[name]
    pc = client()
    definition = HostedAgentDefinition(
        cpu="1", memory="2Gi",
        code_configuration=CodeConfiguration(runtime="python_3_13", entry_point=["python", a["entry"]], dependency_resolution="remote_build"),
        protocol_versions=[ProtocolVersionRecord(protocol=a["protocol"], version="2.0.0")],
        session_configuration=SessionConfiguration(idle_timeout_seconds=a["idle"]),
        environment_variables={**COMMON_ENV, **a["env"]},
        # Memory snapshots (preview): new sessions restore an initialized process instead of a cold container start
        # (cold session start 3.4-3.9 s -> 0.6-1.0 s, golden eval 22/22 on keepsakes-analyst-exp v6). KS_MEMORY_SNAPSHOT=0/1 overrides.
        enable_memory_snapshot={"1": True, "0": None}.get(os.environ.get("KS_MEMORY_SNAPSHOT", ""), a.get("snapshot")),
    )
    v = pc.agents.create_version_from_code(agent_name=name, definition=definition, code=("keepsakes-agents.zip", data, "application/zip"),
                                           code_zip_sha256=sha, description=a["desc"])
    print(name, "version", v.version, v.status)
    t0 = time.time()
    while True:
        v = pc.agents.get_version(agent_name=name, agent_version=v.version)
        st = v["status"] if isinstance(v, dict) else v.status
        if st in ("active", "failed") or time.time() - t0 > 1500:
            break
        time.sleep(15)
    d = v.as_dict() if hasattr(v, "as_dict") else dict(v)
    print(name, st, round(time.time() - t0), "s", json.dumps({k: d.get(k) for k in ("version", "status", "instance_identity", "error")}, default=str))
    return d


def status():
    pc = client()
    for name in AGENTS:
        try:
            a = pc.agents.get(agent_name=name)
            d = a.as_dict() if hasattr(a, "as_dict") else dict(a)
            latest = d.get("versions", {}).get("latest", {})
            print(name, json.dumps({k: latest.get(k) for k in ("version", "status", "instance_identity")}, default=str))
        except Exception as e:
            print(name, "missing", str(e)[:120])


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which == "status":
        status(); sys.exit()
    data, sha = build_zip()
    print("zip", len(data) // 1024, "KB", sha[:12])
    out = {}
    for name in AGENTS:
        if which == name or (which == "all" and not AGENTS[name].get("explicit")) or which == name.replace("keepsakes-", ""):
            out[name] = deploy(name, data, sha)
    os.makedirs(os.path.join(ROOT, "tests", "out"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "tests", "out", "deploy_last.json"), "w"), indent=1, default=str)
