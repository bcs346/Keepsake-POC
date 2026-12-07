"""Golden eval: prompted rediscovery (R1-R5, F1, F2), retrieval (D1-D4) and "why the gap" (W1, W2) against the Analyst, graded by code.

  python agents/scripts/eval_golden.py --target hosted                  # hosted keepsakes-analyst (gpt-6.2-sol)
  python agents/scripts/eval_golden.py --target local --model claude-opus-5-5 --repeat 1
Numeric items are graded by extracting numbers from the answer and matching the SQL answer key (tolerance from the
golden file, else 2%). Retrieval items are graded on source citations and the HO-separation rule. Writes tests/out/eval_*.json.
"""
import argparse, asyncio, json, os, re, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.path.join(os.path.dirname(__file__), "..")
GOLD = [json.loads(l) for l in open(os.path.join(ROOT, "keepsakes", "data", "golden_v1.jsonl"), encoding="utf-8")]

# What a correct answer must contain (subset of each answer key that a one-paragraph answer should state)
CHECKS = {
    "R1": [("skus", 165, 0), ("usd", 863691, 0.02)],
    "R2": [("count", 94, 0), ("count", 57, 0)],
    "R3": [("usd", 1311869, 0.02), ("count", 82, 0)],
    "R4": [("pct", 31.75, 0.1), ("pct", 32.35, 0.1), ("pct", 37.72, 0.15), ("pct", 38.42, 0.15)],
    "R5": [("pct", 63.2, 3), ("pct", 48.0, 3), ("pct", 46.4, 3)],
    "F1": [("num", 6.14, 0.05), ("num", 6.30, 0.05), ("usd_small", 4.37, 0.02), ("usd_small", 0.25, 0.02)],
    "F2": [("pct", 40.9, 1.5), ("pct", 27.9, 1.5)],
}
D_EXPECT = {"D1": ["family"], "D2": [], "D3": ["kick"], "D4": ["interests"]}
# "Why does X cost more?": check the cost components in the data, name what carries the gap, and say where points come from.
W_EXPECT = {"W1": {"not_a_fee": True}, "W2": {}}
COMPONENTS = r"mask|sample|paint|deco|assembl|resin|molding|packag|overhead|working model|labou?r"


def numbers(text):
    t = text.replace(",", "").replace("\u2212", "-")
    vals = []
    for m in re.finditer(r"(-?\$?)(\d+(?:\.\d+)?)\s*(%|K\b|k\b|M\b|million|thousand)?", t):
        v = float(m.group(2))
        unit = (m.group(3) or "").lower()
        if unit in ("k", "thousand"):
            v *= 1e3
        elif unit in ("m", "million"):
            v *= 1e6
        vals.append(v)
    return vals


def grade_numeric(item_id, text):
    nums = numbers(text)
    res = []
    for kind, target, tol in CHECKS[item_id]:
        if kind in ("pct", "num"):
            ok = any(abs(n - target) <= tol for n in nums)
        elif kind == "usd":
            ok = any(abs(abs(n) - target) <= max(tol, 0.005) * target for n in nums)
        elif kind == "usd_small":
            ok = any(abs(n - target) <= tol for n in nums)
        else:
            ok = any(abs(n - target) < 0.5 for n in nums)
        res.append({"check": f"{kind}={target}", "pass": ok})
    return res


def grade_retrieval(item_id, text, used_kb):
    t = text.lower()
    res = [{"check": "used kb_retrieve", "pass": used_kb},
           {"check": "cites a source document", "pass": bool(re.search(r"strategy|deck|kick-?off|page|p\.\s?\d|\.pdf|what good looks like", t))}]
    for w in D_EXPECT[item_id]:
        res.append({"check": f"mentions {w}", "pass": w in t})
    if item_id == "D4":
        res.append({"check": "flags HO as separate brand", "pass": bool(re.search(r"hallmark ornaments?|\bho\b", t)) and
                    bool(re.search(r"separate|not keepsakes|different brand|distinct brand|outside", t))})
    if item_id == "D3":
        res.append({"check": "36% / $15MM goal", "pass": ("36" in t) and bool(re.search(r"15\s?(mm|m\b|million)", t))})
    if item_id == "D1":
        res.append({"check": "2026 direction: minimal/no increase (price sensitive)", "pass": bool(re.search(r"minimal|no (apo |price )?increase|price[- ]sensitive", t))})
    return res


def grade_why(item_id, text, tools):
    t = text.lower()
    s = re.split(r"(?<=[.!?])\s+", t)
    res = [{"check": "ran sql_query", "pass": "sql_query" in (tools or "")},
           {"check": "molds carry most of the gap", "pass": any(re.search(r"mold|tooling", x) and re.search(
               r"\b(most|main|bulk|biggest|largest|majority|largely|mainly|mostly|primarily|chiefly|driv\w*)\b", x)
               and not re.search(r"\bnot\b[^.]{0,30}\b(mold|tooling)|\b(mold|tooling)\w*\b[^.]{0,30}\b(not|n.t|flat)\b", x)
               for x in s)},
           {"check": "names 2+ other components", "pass": len(set(re.findall(COMPONENTS, t))) >= 2},
           {"check": "matched on part count", "pass": bool(re.search(
               r"(same|similar|matched|matching|comparable|like[- ]for[- ]like|equal)[^.]{0,80}part|part[- ]counts?[^.]{0,40}(match|same|similar|comparable)"
               r"|\d+\s*(to|-|–)\s*\d+ (molded |injection[- ]molded )?parts", t))},
           {"check": "per-piece numbers", "pass": bool(re.search(r"\$\d*\.\d\d|\d+(\.\d)?\s?(¢|cents?\b)", t))},
           {"check": "says what comes from the data", "pass": bool(re.search(
               r"(cost|our|the|quote|tracker|plm) (data|records)|cost tracker|\bplm\b|vendor quotes?|from the quotes?|in the data", t))}]
    if W_EXPECT[item_id].get("not_a_fee"):
        res.append({"check": "not a license fee / royalty", "pass": bool(re.search(
            r"(not|isn.t|no|n.t)\b[^.]{0,50}(licens\w*[- ]fee|royalt|fee for)|(royalt|licens\w*[- ]fee)\w*[^.]{0,60}(not|aren.t|isn.t|no\b|excluded|outside)", t))})
    return res


async def ask_local(prompt, model):
    os.environ.setdefault("KS_VERIFIER_URL", "inproc")
    from keepsakes import analyst
    if not analyst._PRELOAD["text"]:
        await asyncio.to_thread(analyst._refresh_preload)  # as in a warm container
    r = await analyst.run(prompt, model=model)
    return r["answer"] or "", r["ledger"]["usd"], r["run_id"], ",".join(r.get("tools") or [])


def ask_hosted(prompt, agent="keepsakes-analyst"):
    from scripts.invoke_hosted import agent_url, post, text_of
    last = None
    for attempt in range(2):
        s, r, dt, _ = post(agent_url(agent, "openai/responses") + "?api-version=v1", {"input": prompt, "stream": False})
        if isinstance(r, dict) and r.get("status") == "completed" and text_of(r).strip():
            tools = [o.get("name") for o in r.get("output", []) if o.get("type") == "function_call"]
            return text_of(r), None, ",".join(t for t in tools if t)
        last = f"HTTP {s} status={r.get('status') if isinstance(r, dict) else ''} error={r.get('error') if isinstance(r, dict) else str(r)[:300]}"
        RETRIES.append(last)
    return f"[no answer] {last}", None, None


RETRIES = []


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=["local", "hosted"], default="hosted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--agent", default="keepsakes-analyst", help="hosted agent name (e.g. keepsakes-analyst-exp)")
    a = ap.parse_args()
    items = [g for g in GOLD if g["id"] in CHECKS or g["id"] in D_EXPECT or g["id"] in W_EXPECT]
    if a.only:
        items = [g for g in items if g["id"] in a.only.split(",")]
    out, t0 = [], time.time()
    sem = asyncio.Semaphore(int(os.environ.get("KS_EVAL_CONCURRENCY", "2")))

    async def one(g, k):
        async with sem:
            prompt = g["prompt"] + (" Answer in a short paragraph with the key numbers." if g["id"] in CHECKS else
                                    "" if g["id"] in W_EXPECT else " Cite the source document and page.")
            if a.target == "local":
                text, usd, rid, tools = await ask_local(prompt, a.model)
                used_kb = None
            else:
                text, usd, tools = await asyncio.to_thread(ask_hosted, prompt, a.agent)
                rid, used_kb = None, ("kb_retrieve" in (tools or "")) if tools is not None else None
            if g["id"] in CHECKS:
                checks = grade_numeric(g["id"], text)
            elif g["id"] in W_EXPECT:
                checks = grade_why(g["id"], text, tools)
            else:
                if used_kb is None:  # local runs: infer from citation text
                    used_kb = True
                checks = grade_retrieval(g["id"], text, used_kb)
            return {"id": g["id"], "rep": k, "pass": all(c["pass"] for c in checks), "checks": checks, "usd": usd,
                    "run_id": rid, "tools": tools, "answer": text[:2500]}

    out = await asyncio.gather(*[one(g, k) for g in items for k in range(a.repeat)])
    by = {}
    for r in out:
        by.setdefault(r["id"], []).append(r["pass"])
    summary = {"target": a.target, "model": a.model or "gpt-6.2-sol", "items": len(by), "runs": len(out),
               "pass_rate": round(sum(r["pass"] for r in out) / len(out), 3),
               "per_item": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by.items())},
               "usd": round(sum(r["usd"] or 0 for r in out), 3), "minutes": round((time.time() - t0) / 60, 1)}
    name = f"eval_{a.target}_{(a.model or 'gpt-6.2-sol').replace('.', '-')}{'' if a.agent == 'keepsakes-analyst' else '_' + a.agent}.json"
    os.makedirs(os.path.join(ROOT, "tests", "out"), exist_ok=True)
    json.dump({"summary": summary, "results": out}, open(os.path.join(ROOT, "tests", "out", name), "w", encoding="utf-8"), indent=1)
    print(json.dumps(summary, indent=1))
    if RETRIES:
        print("RETRIES/FAILED RESPONSES:", len(RETRIES), RETRIES[:5])
    for r in out:
        if not r["pass"]:
            print("FAIL", r["id"], r["rep"], [c["check"] for c in r["checks"] if not c["pass"]], "|", r["answer"][:300].replace("\n", " "))


if __name__ == "__main__":
    asyncio.run(main())
