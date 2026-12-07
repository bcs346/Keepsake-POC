"""Replay stored proposals through the current Verifier (no Analyst spend, no writes). Use after changing rules/reviewer.

  python agents/scripts/replay_verifier.py --label before                # every hunt chain's last proposal, paired reviewer
  python agents/scripts/replay_verifier.py --label after --reviewers both # also the other reviewer family (cross-model check)
  python agents/scripts/replay_verifier.py --limit 10
Each proposal is judged on merit (revision_of cleared). Proposals from before act_year / plain_summary / plain_action
existed get those fields backfilled (2028; the Sizer's per-season $; a stock action) and claimed_value is set to today's Sizer
number, the same way for every run, so the replay measures the reviewer and gate rather than later field rules. Prints old vs new verdicts and a summary (verdict x tag per reviewer,
wrong-or-misleading and cos_impact < 3 rates, cross-model agreement); writes tests/out/replay_<label>_<timestamp>.json.
"""
import argparse, asyncio, json, os, sys, time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["KS_STORE_DRY"] = "1"
from keepsakes import config, db, reviewer, verifier  # noqa: E402

FAMILIES = (config.OPUS, config.REVIEWER_FOR["claude"])


def outcome(r):
    return r["verdict"] if r["verdict"] != "accept" else f"accept:{r.get('tag')}"


def summarize(rows, reviewers):
    out = {}
    for rm in reviewers:
        rs = [r["new"][rm] for r in rows if rm in r["new"]]
        rv = [x["review"] for x in rs if x.get("review")]
        dims = [x.get("dimensions") or {} for x in rv]
        out[rm] = {"n": len(rs), "outcomes": dict(Counter(outcome(x) for x in rs)),
                   "codes": dict(Counter(c for x in rs for c in x["reason_codes"]).most_common(12)),
                   "reviewed": len(rv),
                   "wrong_or_misleading": sum(bool(x.get("wrong_or_misleading")) for x in rv),
                   "cos_impact_lt3": sum(isinstance(d.get("cos_impact"), (int, float)) and d["cos_impact"] < 3 for d in dims),
                   "model_cos_impact_lt3": sum(isinstance((x.get("_model_scores") or x.get("dimensions") or {}).get("cos_impact"), (int, float))
                                               and (x.get("_model_scores") or x.get("dimensions"))["cos_impact"] < 3 for x in rv),
                   "evidence_ge4": sum((d.get("evidence_grounding") or 0) >= 4 for d in dims),
                   "silent_rejects": sum(x["verdict"] == "reject" and not x.get("hints") for x in rs),
                   "cost_usd": round(sum(x.get("verify_cost_usd") or 0 for x in rs), 2)}
    if len(reviewers) == 2:
        both = [r for r in rows if all(rm in r["new"] for rm in reviewers)]
        a, b = reviewers
        same = sum(outcome(r["new"][a]) == outcome(r["new"][b]) for r in both)
        pub = lambda x: x["verdict"] == "accept"
        out["cross_model"] = {"n": len(both), "same_outcome": same,
                              "same_publish_decision": sum(pub(r["new"][a]) == pub(r["new"][b]) for r in both),
                              "ev_abs_diff_mean": round(sum(abs(((r["new"][a].get("review") or {}).get("dimensions") or {}).get("evidence_grounding", 0)
                                                                 - ((r["new"][b].get("review") or {}).get("dimensions") or {}).get("evidence_grounding", 0))
                                                             for r in both) / max(1, len(both)), 2)}
    out["stored"] = dict(Counter((r["old"] if r["old"] != "accept" else f"accept:{r['old_tag']}") for r in rows))
    return out


def backfill(d):
    """Fields added after a proposal was stored, filled the same way for every replay. Returns the list of fields filled."""
    filled = []
    if d.get("action", {}).get("type") == "none_rediscovery":
        return filled
    if not d.get("act_year"):
        d["act_year"] = 2028; filled.append("act_year")
    z = verifier.size_only({**d["sizing"], "claimed_value": d["sizing"].get("claimed_value") or 0})
    if z.get("status") == "ok" and z.get("computed_value") is not None and not z.get("match"):
        d["sizing"]["claimed_value"] = z["computed_value"]; filled.append("claimed_value")
    if not (d.get("plain_summary") or "").strip():
        usd = z.get("impact_usd") if z.get("is_savings") else None
        size = f"an estimated ${usd / 1000:,.0f}K a season" if usd and usd >= 1000 else "an amount to be confirmed"
        d["plain_summary"] = f"This group of ornaments costs more than its comparison group. Acting on it could be worth {size}."
        filled.append("plain_summary")
    if not (d.get("plain_action") or "").strip():
        d["plain_action"] = "Bring this to the 2028 quote review with the owner named in the claim."
        filled.append("plain_action")
    return filled


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--label", default="replay")
    ap.add_argument("--reviewers", choices=("paired", "both"), default="paired")
    ap.add_argument("--concurrency", type=int, default=6)
    a = ap.parse_args()
    top = f"TOP {a.limit} " if a.limit else ""
    _, rows = db.fetch("admin", f"""SELECT {top}p.proposal_id, p.verdict, p.tag, p.reason_codes, p.payload, p.reviewer_model, p.analyst_model
        FROM pilot.proposals p JOIN pilot.runs r ON r.run_id = p.run_id AND r.kind = 'hunt'
        WHERE NOT EXISTS (SELECT 1 FROM pilot.proposals c WHERE c.revision_of = p.proposal_id)
        ORDER BY p.received_at""")
    captured = {}
    real = reviewer.review

    def spy(p, *args, **kw):
        out = real(p, *args, **kw)
        captured[(p.proposal_id, args[2] if len(args) > 2 else kw.get("reviewer_model"))] = out
        return out
    reviewer.review = spy
    sem = asyncio.Semaphore(a.concurrency)

    async def one(pid, old, tag, codes, payload, rm, am):
        d = json.loads(payload)
        d["revision_of"] = None  # judge on merit, not the revision limit
        filled = await asyncio.to_thread(backfill, d)
        paired = config.reviewer_model(am or d.get("analyst_model") or config.ANALYST_MODEL)
        rms = [paired] + ([m for m in FAMILIES if m != paired] if a.reviewers == "both" else [])
        res = {"proposal_id": pid, "title": d["title"], "analyst_model": am, "old": old, "old_tag": tag,
               "old_codes": codes, "old_reviewer": rm, "backfilled": filled, "new": {}}
        for m in rms:
            async with sem:
                try:
                    new = await verifier.verify(dict(d), m)
                except Exception as e:  # noqa: BLE001
                    new = {"verdict": "error", "reason_codes": [f"{type(e).__name__}: {str(e)[:120]}"], "hints": []}
            new["review"] = {k: v for k, v in (captured.get((pid, m)) or {}).items() if k in (
                "dimensions", "novelty", "wrong_or_misleading", "misleading", "hard_rule_breaks", "issues", "_model_scores")} or None
            res["new"][m] = {k: new.get(k) for k in ("verdict", "tag", "reason_codes", "hints", "impact_usd", "verify_cost_usd", "review")}
        return res

    t0 = time.time()
    out = await asyncio.gather(*[one(*r) for r in rows])
    reviewers = list(dict.fromkeys(m for r in out for m in r["new"]))
    for r in out:
        cells = "  ".join(f"{m.split('-')[0][:6]}:{outcome(x):17}" for m, x in r["new"].items())
        print(f"{(r['old'] if r['old'] != 'accept' else 'accept:' + str(r['old_tag'])):17} -> {cells} {r['title'][:60]}")
    summary = {"label": a.label, "n": len(out), "reviewers": a.reviewers, **summarize(out, reviewers),
               "minutes": round((time.time() - t0) / 60, 1)}
    print(json.dumps(summary, indent=1))
    od = os.path.join(os.path.dirname(__file__), "..", "tests", "out")
    os.makedirs(od, exist_ok=True)
    json.dump({"summary": summary, "results": out}, open(os.path.join(od, f"replay_{a.label}_{int(time.time())}.json"), "w"), indent=1, default=str)


if __name__ == "__main__":
    asyncio.run(main())
