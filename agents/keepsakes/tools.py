"""Analyst tools: explore-tier SQL, data dictionary, Foundry IQ retrieval, sandboxed Python, Verifier client.

Explore freely: the Analyst writes its own read-only SQL over every curated table. Results are exploratory; any number
shown to Hallmark is recomputed by the Verifier's Sizer from a claim-tier view.
"""
import csv, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request

from . import config, db

MAX_ROWS = 2000
SHOW_ROWS = 60
SAVE_ROWS = 20000
TIMEOUT_S = 30
BLOCK = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|DENY|EXEC|EXECUTE|INTO|OPENROWSET|"
                   r"OPENQUERY|OPENDATASOURCE|BULK|BACKUP|RESTORE|DBCC|SHUTDOWN|WAITFOR|xp_\w+|sp_\w+|REVERT|SETUSER)\b", re.I)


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


def _fmt(v):
    if isinstance(v, float):
        return round(v, 6)
    return v if isinstance(v, (int, str, type(None))) else str(v)


def sql_query(sql: str, workdir: str, save_as: str = "") -> dict:
    t0 = time.time()
    try:
        s = check_sql(sql)
        limit = SAVE_ROWS if save_as else MAX_ROWS
        cols, rows = db.fetch("explorer", s, max_rows=limit + 1, timeout=TIMEOUT_S)
        truncated = len(rows) > limit
        rows = rows[:limit]
        out = {"status": "ok", "label": "exploratory: the Verifier recomputes any $ you claim", "columns": cols,
               "row_count": len(rows), "truncated": truncated, "rows": [[_fmt(v) for v in r] for r in rows[:SHOW_ROWS]]}
        if len(rows) > SHOW_ROWS:
            out["note"] = f"showing {SHOW_ROWS} of {len(rows)} rows" + ("" if save_as else "; pass save_as to get all rows as CSV for python_run")
        if save_as:
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", save_as)
            name = name if name.endswith(".csv") else name + ".csv"
            with open(os.path.join(workdir, name), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f); w.writerow(cols); w.writerows(rows)
            out["saved"] = name
    except Rejected as e:
        out = {"status": "rejected", "error": str(e)}
    except Exception as e:
        out = {"status": "error", "error": str(e).split("]")[-1].strip()[:400]}
    out["seconds"] = round(time.time() - t0, 2)
    return out


def sql_describe(table: str = "") -> dict:
    if table:
        t = table.replace("'", "").replace("dbo.", "")
        cols, rows = db.fetch("explorer", "SELECT column_name, data_type, description, null_pct, distinct_count, min_value, max_value, "
                                          "sample_values FROM dbo.meta_column WHERE object_name = ? ORDER BY column_name", (t,))
        return {"object": t, "columns": [dict(zip(cols, [_fmt(v) for v in r])) for r in rows]}
    c1, objs = db.fetch("explorer", "SELECT object_name, object_type, tier, grain, row_count, description FROM dbo.meta_table ORDER BY tier, object_name")
    c2, rules = db.fetch("explorer", "SELECT rule_id, applies_to, [rule], why FROM dbo.meta_rule ORDER BY rule_id")
    return {"objects": [dict(zip(c1, r)) for r in objs], "rules": [dict(zip(c2, r)) for r in rules]}


def _kb_post(body: dict) -> dict:
    from .llm import credential
    tok = credential().get_token("https://search.azure.com/.default").token
    url = f"{config.SEARCH_ENDPOINT}/knowledgebases/{config.KB_NAME}/retrieve?api-version={config.SEARCH_API}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


_KB_NOTE = "Documents explain why/what was decided; numbers come from SQL. Never use Hallmark Ornaments (HO) content as Keepsakes evidence."


def _kb_source(ref) -> str:
    from urllib.parse import unquote
    return unquote((ref.get("blobUrl") or "").split("/kb-docs/")[-1])


def _kb_fast(question: str) -> dict:
    """Minimal-effort retrieval, extractive passages (no second model writing an answer the Analyst then rewrites)."""
    out = _kb_post({"intents": [{"type": "semantic", "search": question}], "retrievalReasoningEffort": {"kind": "minimal"},
                    "outputMode": "extractiveData", "includeActivity": False})
    refs = {str(r.get("id")): _kb_source(r) for r in out.get("references", [])}
    passages = []
    for m in out.get("response", []):
        for c in m.get("content", []):
            try:
                items = json.loads(c.get("text") or "[]")
            except ValueError:
                continue
            for it in items if isinstance(items, list) else []:
                txt = re.sub(r"<!--\s*PageBreak\s*-->", "[page break]", it.get("content") or "")
                txt = re.sub(r"<!--.*?-->", " ", txt, flags=re.S)
                txt = re.sub(r"\s*\n\s*\n+", "\n", txt).strip()
                passages.append({"source": refs.get(str(it.get("ref_id")), ""), "text": txt[:1800]})
    return {"status": "ok", "passages": passages[:KB_PASSAGES], "sources": sorted({p["source"] for p in passages[:KB_PASSAGES]}),
            "how_to_use": KB_ANSWER_RULES, "note": _KB_NOTE}


KB_PASSAGES = 8
# The KB's own answerInstructions only apply in synthesis mode, so fast mode hands the same rules to the Analyst.
KB_ANSWER_RULES = ("Answer from these passages yourself, in plain language for a Keepsakes merchant. State the specific goals, "
                   "figures and decisions the passages give. Cite the document name (and the slide/page if the passage shows it; "
                   "if it doesn't, name the slide or section title instead of searching again for a page number). "
                   "Say when the documents do not answer the question. Hallmark Ornaments (HO) is a separate brand: if a passage "
                   "is HO content, say explicitly that it is Hallmark Ornaments, a separate brand, not Keepsakes.")


def kb_retrieve(question: str) -> dict:
    """Foundry IQ knowledge base: strategy decks/docs. KS_KB_MODE=fast (default): minimal-effort extractive passages
    (~1-2 s); synthesis: the KB's own model writes a cited answer (~9-17 s). Fast falls back to synthesis if it finds nothing."""
    t0 = time.time()
    if config.KB_MODE == "fast":
        try:
            r = _kb_fast(question)
            if r["passages"]:
                r["seconds"] = round(time.time() - t0, 1)
                return r
        except Exception:  # noqa: BLE001  fall back to the KB's own answer below
            pass
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": question}]}], "includeActivity": False}
    try:
        out = _kb_post(body)
    except urllib.error.HTTPError as e:
        return {"status": "error", "error": f"{e.code} {e.read().decode(errors='replace')[:300]}"}
    ans = " ".join(c.get("text", "") for m in out.get("response", []) for c in m.get("content", []))
    refs = [_kb_source(x) for x in out.get("references", [])][:8]
    return {"status": "ok", "answer": ans[:4000], "sources": refs, "seconds": round(time.time() - t0, 1), "note": _KB_NOTE}


_SCRUB = re.compile(r"^(IDENTITY_|MSI_|AZURE_|APPLICATIONINSIGHTS|FOUNDRY_|OTEL_|KS_|IMDS|AGENT_)", re.I)


def python_run(code: str, workdir: str, timeout_s: int = 120) -> dict:
    """Run Python in a subprocess inside this session sandbox. No credentials: identity env vars are stripped."""
    env = {k: v for k, v in os.environ.items() if not _SCRUB.match(k)}
    env["PYTHONIOENCODING"] = "utf-8"
    env["MPLBACKEND"] = "Agg"
    path = os.path.join(workdir, f"_cell_{int(time.time() * 1000)}.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, path], cwd=workdir, env=env, capture_output=True, text=True, timeout=timeout_s)
        out = {"status": "ok" if p.returncode == 0 else "error", "stdout": p.stdout[-6000:], "stderr": p.stderr[-2500:]}
    except subprocess.TimeoutExpired:
        out = {"status": "timeout", "error": f"exceeded {timeout_s}s"}
    out["files"] = sorted(f for f in os.listdir(workdir) if not f.startswith("_cell_"))[:40]
    out["seconds"] = round(time.time() - t0, 1)
    return out


def new_workdir(run_id: str) -> str:
    base = os.path.join(os.path.expanduser("~"), "work") if config.HOSTED else os.path.join(tempfile.gettempdir(), "ks-analyst")
    d = os.path.join(base, re.sub(r"[^A-Za-z0-9_-]", "_", run_id))
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- Verifier client
def _verifier_headers():
    from opentelemetry import propagate
    h = {"Content-Type": "application/json"}
    propagate.inject(h)  # W3C traceparent: joins the Verifier's spans to this run
    if config.VERIFIER_URL.startswith("https://"):
        from .llm import credential
        h["Authorization"] = "Bearer " + credential().get_token("https://ai.azure.com/.default").token
    return h


_SESSION = {"id": None, "bucket": None}
_PINNED_OPS = ("size", "run_start", "run_end", "step")  # cheap ops; "verify" always gets a fresh, current-version Verifier


def _verifier_session():
    """Named Verifier session for warm calls. A session belongs to the identity that created it (another caller gets 403)
    and stays on the Verifier version it started on, so the id carries the caller (this agent + its version, or a hash of
    the local user) and rotates hourly: at most an hour of an older Verifier for sizing/bookkeeping after a Verifier-only
    deploy. Returns "" when pinning is off."""
    if not config.VERIFIER_SESSION:
        return ""
    bucket = time.strftime("%Y%m%d%H", time.gmtime())
    if _SESSION["id"] is None or _SESSION["bucket"] != bucket:
        if config.HOSTED:
            import hashlib
            # this Analyst sandbox's own session: whoever started it is the caller Foundry checks, so a shared id 403s
            own = hashlib.sha256(os.environ.get("FOUNDRY_AGENT_SESSION_ID", "").encode()).hexdigest()[:12]
            who = f"{os.environ.get('FOUNDRY_AGENT_NAME', 'agent')}-v{os.environ.get('FOUNDRY_AGENT_VERSION', '0')}-{own}"
        else:
            import getpass, hashlib
            who = "local-" + hashlib.sha256(getpass.getuser().encode()).hexdigest()[:10]
        _SESSION.update(id=f"ks-{config.VERIFIER_SESSION}-{who}-{bucket}", base=f"ks-{config.VERIFIER_SESSION}-{who}-{bucket}", bucket=bucket)
    return _SESSION["id"]


def _rotate_session():
    """The named session refused us (someone else's, failed, gone): use a new one for the rest of this hour."""
    _SESSION["id"] = f"{_SESSION.get('base') or 'ks-verifier'}-r{os.urandom(3).hex()}"


def _verifier_url(op=None):
    """Hosted Verifier: pin cheap ops to one named session so they land on a warm sandbox instead of cold-starting one."""
    url = config.VERIFIER_URL
    sid = _verifier_session() if op in _PINNED_OPS else ""
    if sid and url.startswith("https://") and "agent_session_id=" not in url:
        url += ("&" if "?" in url else "?") + "agent_session_id=" + sid
    return url


def call_verifier(op: str, payload: dict, timeout=300) -> dict:
    if config.VERIFIER_URL == "inproc":
        import asyncio
        from . import store, verifier
        if op == "verify":
            return asyncio.run(verifier.verify(payload["proposal"]))
        if op == "size":
            return verifier.size_only(payload["sizing"])
        if op == "run_start":
            store.run_start(payload["run_id"], payload.get("kind", "ask"), payload.get("model"), payload.get("trace_id"))
        if op == "run_end":
            store.run_end(**{k: payload.get(k) for k in ("run_id", "status", "tool_calls", "tokens_in", "tokens_out",
                                                          "cost_usd", "stop_reason", "summary", "steps")})
        if op == "step":
            store.save_steps(payload["run_id"], [payload["step"]])
        return {"status": "ok"}
    url = _verifier_url(op)
    body = json.dumps({"op": op, **payload}, default=str).encode()
    last, rotated = None, False
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, method="POST", headers=_verifier_headers())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                txt = r.read().decode()
                data = json.loads(txt)
                return data.get("response", data) if isinstance(data.get("response"), dict) else data
        except urllib.error.HTTPError as e:
            last = f"{e.code} {e.read().decode(errors='replace')[:300]}"
            if url != config.VERIFIER_URL and e.code in (400, 403, 404, 409, 424):
                # named session unusable (missing / conflict / not ready / created by another caller, which Foundry
                # refuses with 403 session_not_accessible): switch to a new named session once (every later call in
                # this process uses it), then fall back to a fresh one
                if not rotated:
                    rotated = True
                    _rotate_session()
                    url = _verifier_url(op)
                else:
                    url = config.VERIFIER_URL
                continue
            if e.code < 500 and e.code != 429:
                break
        except Exception as e:
            last = str(e)[:300]
        time.sleep(3 * (attempt + 1))
    return {"status": "error", "error": f"Verifier unavailable: {last}"}
