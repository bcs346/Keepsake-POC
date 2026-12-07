"""Foundry IQ (AI Search Serverless): Blob knowledge source (standard = Content Understanding extraction) + knowledge base.

  python dataprep\\foundry_iq.py stage-test     # copy 2 heaviest parts into kb-test container
  python dataprep\\foundry_iq.py create <ks> <container>
  python dataprep\\foundry_iq.py status <ks>
  python dataprep\\foundry_iq.py kb <kb> <ks>   # knowledge base over a knowledge source
  python dataprep\\foundry_iq.py retrieve <kb> "question"
  python dataprep\\foundry_iq.py delete-ks <ks>

Auth: keyless end to end. This script calls Search with your Entra token (Search Service/Index Data Contributor);
Search's managed identity reads Blob (ResourceId= connection) and calls Content Understanding, embeddings and
gpt-6.1-sol (Cognitive Services User / OpenAI User). Roles: infra\\scripts\\rbac_assign.py.
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error

RG = "rg-keepsakes-cos-poc"
SEARCH = "srch-keepsakes-cos-poc"
EP = f"https://{SEARCH}.search.windows.net"
API = "2026-11-01-preview"
CU = "fdry-keepsakes-cu-scus"
FDRY = "fdry-keepsakes-cos-poc"
ST = "stkeepsakescospoc"
TEST_PARTS = ["2026 Keepsake Strategies/2026 Family Strategy__p001-012.pdf",
              "2026 Keepsake Strategies/2026 Holiday General Strategy__p001-014.pdf"]


def az(cmd):
    return json.loads(subprocess.run("az " + cmd + " -o json", capture_output=True, text=True, shell=True, check=True).stdout)




import re


def redact(o):
    txt = o if isinstance(o, str) else json.dumps(o, indent=1, default=str)
    txt = re.sub(r'(AccountKey=)[^;"]+', r'\1***', txt)
    return re.sub(r'("apiKey"\s*:\s*")[^"]+', r'\1***', txt)


_tok = {}


def token():
    if "t" not in _tok or _tok["exp"] < time.time() + 120:
        from azure.identity import AzureCliCredential
        t = AzureCliCredential().get_token("https://search.azure.com/.default")
        _tok.update(t=t.token, exp=t.expires_on)
    return _tok["t"]


def req(method, path, body=None, raw=False):
    url = f"{EP}/{path}{'&' if '?' in path else '?'}api-version={API}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            txt = resp.read().decode()
            hdr = dict(resp.headers)
            out = json.loads(txt) if txt else {}
            return (resp.status, out, hdr) if raw else (resp.status, out)
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        return (e.code, txt, {}) if raw else (e.code, txt)


STORAGE_ID = f"/subscriptions/{os.environ.get('AZURE_SUBSCRIPTION_ID', '9793f68e-f341-4b58-a538-fd1194bea00b')}/resourceGroups/{RG}/providers/Microsoft.Storage/storageAccounts/{ST}"


def conn_str():
    return f"ResourceId={STORAGE_ID};"  # Search managed identity (Storage Blob Data Reader)


def model(resource, dep, name):
    # no apiKey -> Search calls the deployment with its system-assigned managed identity
    return {"kind": "azureOpenAI", "azureOpenAIParameters": {
        "resourceUri": f"https://{resource}.openai.azure.com", "deploymentId": dep, "modelName": name}}


def ks_body(name, container, desc):
    return {
        "name": name, "kind": "azureBlob", "description": desc,
        "azureBlobParameters": {
            "connectionString": conn_str(), "containerName": container, "folderPath": None, "isADLSGen2": False,
            "ingestionParameters": {
                "networkAccessMode": "public",
                "contentExtractionMode": "standard",
                "disableImageVerbalization": False,
                "aiServices": {"uri": f"https://{CU}.services.ai.azure.com"},
                "embeddingModel": model(CU, "text-embedding-3-large", "text-embedding-3-large"),
                "chatCompletionModel": model(CU, "gpt-6.1-sol", "gpt-6.1-sol"),
                "ingestionSchedule": None,
            }}}


def stage_test():
    from azure.storage.blob import BlobServiceClient
    from azure.identity import AzureCliCredential
    svc = BlobServiceClient(f"https://{ST}.blob.core.windows.net", credential=AzureCliCredential())
    t = svc.get_container_client("kb-test")
    if not t.exists():
        t.create_container()
    src = svc.get_container_client("kb-docs")
    for p in TEST_PARTS:
        b = src.get_blob_client(p)
        props = b.get_blob_properties()
        t.upload_blob(p, b.download_blob().readall(), overwrite=True, metadata=props.metadata,
                      content_settings=props.content_settings)
        print("staged", p)


def create(name, container):
    desc = ("Hallmark Keepsakes strategy decks and docs (2025-2026), COP kickoff, COS report guide, 'what good looks like' rubric. "
            "Keepsakes brand only; some decks reference Hallmark Ornaments (HO) slides, which are a separate brand. "
            "Page citations: blob name suffix __pNNN-MMM gives the source page offset.")
    s, r = req("PUT", f"knowledgesources/{name}", ks_body(name, container, desc))
    print(s, redact(r)[:1500])


def status(name):
    s, r = req("GET", f"knowledgesources/{name}/status")
    print(s, redact(r)[:4000])
    return r


def kb(name, ks):
    body = {
        "name": name,
        "description": "Keepsakes COS pilot: strategy and decision context. Use for 'why/what did the team decide' questions; "
                       "numbers come from the governed SQL views, not from here.",
        "knowledgeSources": [{"name": ks}],
        "models": [model(CU, "gpt-6.1-sol", "gpt-6.1-sol")],  # KB supports up to gpt-6.1-sol
        "retrievalReasoningEffort": {"kind": "low"},
        "outputMode": "answerSynthesis",
        "retrievalInstructions": "Prefer 2026 documents for current strategy; include 2025 when the question is about change over time.",
        "answerInstructions": "Answer in plain language for a Keepsakes merchant. Cite document and page. Say when the documents do not answer the question. "
                              "Never treat Hallmark Ornaments (HO) content as Keepsakes.",
    }
    s, r = req("PUT", f"knowledgebases/{name}", body)
    print(s, redact(r)[:1500])


def retrieve(kbname, q):
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": q}]}], "includeActivity": True}
    t0 = time.time()
    s, r, h = req("POST", f"knowledgebases/{kbname}/retrieve", body, raw=True)
    dt = time.time() - t0
    if isinstance(r, str):
        print(s, r[:3000]); return None
    ans = " ".join(c.get("text", "") for m in r.get("response", []) for c in m.get("content", []))
    from urllib.parse import unquote
    refs = [(round(x.get("rerankerScore") or 0, 2), unquote((x.get("blobUrl") or "").split("/kb-docs/")[-1]))
            for x in r.get("references", [])][:6]
    print(json.dumps({"status": s, "seconds": round(dt, 1), "cu_hours": h.get("x-ms-azs-compute-units-consumed"),
                      "answer": ans[:2500], "refs": refs,
                      "activity": [{k: a.get(k) for k in ("type", "count", "elapsedMs", "inputTokens", "outputTokens", "reasoningTokens")}
                                   for a in r.get("activity", [])]}, indent=1, default=str))
    return r


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "stage-test":
        stage_test()
    elif cmd == "create":
        create(sys.argv[2], sys.argv[3])
    elif cmd == "status":
        status(sys.argv[2])
    elif cmd == "kb":
        kb(sys.argv[2], sys.argv[3])
    elif cmd == "retrieve":
        retrieve(sys.argv[2], sys.argv[3])
    elif cmd == "delete-ks":
        print(req("DELETE", f"knowledgesources/{sys.argv[2]}"))
    elif cmd == "delete-kb":
        print(req("DELETE", f"knowledgebases/{sys.argv[2]}"))

