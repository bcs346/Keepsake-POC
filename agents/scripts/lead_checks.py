"""Lead -> discovery: track each lead's proving check as a data ask, load the evidence when it arrives, re-verify, promote.

  python agents/scripts/lead_checks.py record --by NAME [--owner NAME] [--due 2027-01-31] [--dry-run]
  python agents/scripts/lead_checks.py status
  python agents/scripts/lead_checks.py load-quotes CSV --lead INSIGHT_ID --by NAME [--dry-run]
  python agents/scripts/lead_checks.py evaluate INSIGHT_ID [--csv CSV] [--seasons 2027]
  python agents/scripts/lead_checks.py promote INSIGHT_ID --by NAME [--csv CSV] [--seasons 2027] [--dry-run]

record    One pilot.data_asks row per active lead (ask_id da-lead-<insight_id>, the id the Ledger sync uses) with the lead's
          verify_check, a check kind (paired_quote | refresh), the cost line(s) the check must show, owner and due date.
          Existing rows keep Hallmark's wording, status and owner; only empty fields are filled.
load-quotes  Paired same-spec quotes for one lead's check into pilot.check_quotes. CSV columns: item, side (cohort = the
          lead's costlier group or current spec; peer = the comparison or alternative), vendor, line (total | deco | assy |
          molding | ohp | pkg | components | mold | mask | other), unit_cost ($ per piece), qty, quote_date, source_file.
evaluate  The check result, computed by code: for paired quotes, the quoted gap per piece on the lead's cost line(s) vs the
          historical gap per piece the Sizer finds; for refresh, the lead's sizing re-run on the new season(s). Prints it.
promote   evaluate, then re-run the Verifier on the lead with that evidence attached (its $ scaled down when the check
          confirms less than the historical gap). If the Verifier accepts it as a discovery, the lead becomes a discovery in
          place (same insight_id, so verdicts and the Ledger row stay attached). Every run leaves a pilot.lead_promotions row.

The bar is unchanged: a check that doesn't confirm (>= 3 items, quoted gap >= 50% of the historical gap, the cohort costlier
on >= 2/3 of items) never reaches the reviewer, and the re-verification goes through the full Sizer -> rules -> reviewer ->
gate with the $100K materiality and discovery evidence bar. --dry-run writes nothing (the Verifier runs with KS_STORE_DRY).
Runs as the SQL Entra admin (az login), like sync_ledger.py. Needs pilot_v9.sql.
"""
import argparse, asyncio, csv, json, os, re, sys, uuid
from datetime import date, datetime, timezone

AGENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, AGENTS)

LINES = ("total", "deco", "assy", "molding", "ohp", "pkg", "components", "mold", "mask", "other")
LINE_OF_MEASURE = {"cos": "total", "variable_per_unit": "total", "fixed_per_unit": "mold", "mold_per_unit": "mold",
                   "mold_per_part": "mold", "mask_per_unit": "mask", "deco_per_step": "deco", "deco_per_unit": "deco",
                   "assy_per_unit": "assy", "assy_per_step": "assy", "molding_per_unit": "molding", "molding_per_part": "molding",
                   "quote_ohp_per_unit": "ohp", "ohp_rate": "ohp", "pkg_per_unit": "pkg", "components_per_unit": "components"}
REFRESH_WORDS = re.compile(r"sell-through|full-season|full season|deco log|rate-card|rate card", re.I)
PAIRED_WORDS = re.compile(r"paired|both suppliers|two quotes|quotes? from .{0,40}\band\b|side by side|next to the current", re.I)
MIN_ITEMS = 3
CONFIRM_RATIO, CONTRADICT_RATIO, CONFIRM_SHARE = 0.5, 0.25, 2 / 3


# ------------------------------------------------------------------ pure logic (unit-tested, no SQL)
def infer_check(verify_check: str, method: str, params: dict) -> dict:
    """Check kind and spec for a lead from its verify_check and sizing."""
    vc = verify_check or ""
    kind = "refresh" if REFRESH_WORDS.search(vc) and not PAIRED_WORDS.search(vc) else "paired_quote"
    line = LINE_OF_MEASURE.get((params or {}).get("measure"), "total")
    return {"kind": kind, "spec": {"lines": [line], "min_items": MIN_ITEMS,
                                   "sides": {"cohort": "the lead's group or current spec", "peer": "the comparison group or alternative"}}}


def historical_gap_per_unit(z: dict, method: str, params: dict):
    """Historical $ gap per piece behind the lead's figure (Sizer output), or None when the sizing has no per-piece basis."""
    if method in ("gap_to_peer", "gap_to_peer_by_band"):
        share = float((params or {}).get("share") or 1)
        if z.get("computed_value") and z.get("cohort_units"):
            return z["computed_value"] / share / z["cohort_units"]
        return None
    if method == "per_unit_cut":
        from keepsakes import config
        return float(params["usd_per_unit"]) * config.FREIGHT
    return None


def evaluate_quotes(rows: list, lines: list, hist_per_unit) -> dict:
    """rows: [{item, side, line, unit_cost, qty}]. Gap per item = cohort - peer on the check's line(s) ('total' if quoted)."""
    by = {}
    for r in rows:
        by.setdefault(str(r["item"]).strip(), {}).setdefault(r["side"], {}).setdefault(r["line"], []).append(r)
    use = set(lines or ["total"])
    items = []
    for item, sides in sorted(by.items()):
        if not {"cohort", "peer"} <= set(sides):
            continue
        pick = sorted(x for x in use if x in sides["cohort"] and x in sides["peer"])  # the same lines on both sides
        if not pick:
            continue
        cost = {side: sum(sum(float(r["unit_cost"]) for r in sides[side][x]) / len(sides[side][x]) for x in pick)
                for side in ("cohort", "peer")}
        w = next((float(r["qty"]) for rs in sides["cohort"].values() for r in rs if r.get("qty")), 1.0)
        items.append({"item": item, "cohort": round(cost["cohort"], 4), "peer": round(cost["peer"], 4),
                      "gap": round(cost["cohort"] - cost["peer"], 4), "weight": w})
    out = {"kind": "paired_quote", "lines": sorted(use), "items": items, "n_items": len(items),
           "historical_gap_per_unit": None if hist_per_unit is None else round(hist_per_unit, 4)}
    if not items:
        return {**out, "verdict": "inconclusive", "why": "no item has both a cohort and a peer quote on the check's cost line"}
    tw = sum(i["weight"] for i in items)
    qg = sum(i["gap"] * i["weight"] for i in items) / tw
    pos = sum(i["gap"] > 0 for i in items) / len(items)
    out.update(quoted_gap_per_unit=round(qg, 4), share_items_cohort_costlier=round(pos, 3))
    if not hist_per_unit or hist_per_unit <= 0:
        return {**out, "verdict": "inconclusive", "why": "the lead's sizing has no historical per-piece gap to compare with"}
    ratio = qg / hist_per_unit
    out["ratio"] = round(ratio, 3)
    if len(items) >= MIN_ITEMS and (qg <= 0 or ratio <= CONTRADICT_RATIO):
        return {**out, "verdict": "contradicts", "why": f"quotes show {ratio:.0%} of the historical gap"}
    if len(items) >= MIN_ITEMS and ratio >= CONFIRM_RATIO and pos >= CONFIRM_SHARE:
        return {**out, "verdict": "confirms", "scale": round(min(1.0, ratio), 4),
                "why": f"{len(items)} items, quotes show {ratio:.0%} of the historical gap, cohort costlier on {pos:.0%}"}
    return {**out, "verdict": "inconclusive",
            "why": f"{len(items)} items (need {MIN_ITEMS}), {ratio:.0%} of the gap, cohort costlier on {pos:.0%}"}


def evaluate_refresh(old_per_season, new: dict, seasons) -> dict:
    """The lead's sizing re-run on the new season(s): does the per-season gap hold?"""
    from keepsakes import config
    nv = new.get("impact_usd") if new.get("status") == "ok" else None
    out = {"kind": "refresh", "seasons": seasons, "old_per_season_usd": old_per_season, "new_per_season_usd": nv,
           "n_skus": new.get("n_skus"), "error": new.get("error")}
    if nv is None or not old_per_season:
        return {**out, "verdict": "inconclusive", "why": new.get("error") or "no sizing on the new season(s)"}
    ratio = nv / old_per_season
    out["ratio"] = round(ratio, 3)
    if ratio <= CONTRADICT_RATIO:
        return {**out, "verdict": "contradicts", "why": f"the new season shows {ratio:.0%} of the gap"}
    if ratio >= CONFIRM_RATIO and nv >= config.MIN_DISCOVERY_USD:
        return {**out, "verdict": "confirms", "scale": round(min(1.0, ratio), 4), "why": f"the new season shows {ratio:.0%} of the gap"}
    return {**out, "verdict": "inconclusive", "why": f"the new season shows {ratio:.0%} of the gap (${nv:,.0f})"}


def money3(v):
    a = abs(float(v))
    s = (f"{a / 1e6:.2f}".rstrip("0").rstrip(".") + "M") if a >= 1e6 else f"{a / 1e3:.0f}K"
    return f"${s}"


_USD = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s*(?:K|M|k|m)?\b")


_PTS = re.compile(r"(\d+(?:\.\d+)?)(\s*(?:COS |COP )?(?:points?|pts)\b)", re.I)


def restate_text(text: str, old_usd, new_usd) -> str:
    """Swap the lead's per-season $ and its COS points (within 5%) for the restated ones; other figures are left alone."""
    if not text or not old_usd or not new_usd or abs(new_usd - old_usd) < 0.5:
        return text
    from keepsakes import config
    op, np_ = old_usd / config.USD_PER_COP_POINT, new_usd / config.USD_PER_COP_POINT

    def pts(m):
        v = float(m.group(1))
        return f"{np_:.2f}{m.group(2)}" if abs(v - op) <= 0.05 * op + 0.005 else m.group(0)
    text = _PTS.sub(pts, text)

    def sub(m):
        raw = m.group(0).replace("$", "").replace(",", "").strip()
        mult = 1e6 if raw[-1:] in "Mm" else 1e3 if raw[-1:] in "Kk" else 1
        try:
            v = float(raw.rstrip("KkMm ")) * mult
        except ValueError:
            return m.group(0)
        return money3(new_usd) if abs(v - old_usd) <= 0.05 * old_usd else m.group(0)
    return _USD.sub(sub, text)


def promotion_sizing(lead_sizing: dict, scale: float) -> dict:
    """The lead's sizing with its $ scaled to what the check confirmed (share for gap methods, usd_per_unit for per_unit_cut)."""
    s = json.loads(json.dumps(lead_sizing))
    p = s.setdefault("params", {})
    if s["method"] in ("gap_to_peer", "gap_to_peer_by_band"):
        p["share"] = round(float(p.get("share") or 1) * min(1.0, scale), 6)
    elif s["method"] == "per_unit_cut":
        p["usd_per_unit"] = round(float(p["usd_per_unit"]) * min(1.0, scale), 6)
    elif s["method"] in ("fixed_cost_cut", "variable_cost_cut"):
        p["pct"] = round(float(p["pct"]) * min(1.0, scale), 6)
    return s


def lead_sizing(payload: dict, lineage: dict) -> dict:
    """What the card shows: QA restatements change the method and cohort (lineage), so size from the lineage."""
    s = dict(payload.get("sizing") or {})
    if lineage.get("method") and lineage.get("view"):
        params = {k: v for k, v in (lineage.get("params") or {}).items() if k != "peer_by_band"}
        if lineage["method"] == "gap_to_peer_by_band":
            params.setdefault("min_peer", 3)
        s = {"method": lineage["method"], "params": params, "claimed_value": 0,
             "cohort": {"view": lineage["view"], "season_year": lineage.get("season_year") or [], "filters": lineage.get("filters") or []}}
    return s


# ------------------------------------------------------------------ SQL
def _db():
    from keepsakes import db
    return db


def _rows(sql, params=()):
    cols, rows = _db().fetch("admin", sql, params)
    return [dict(zip(cols, r)) for r in rows]


def leads(insight_id=None):
    q = ("SELECT i.insight_id, i.title, i.claim, i.plain_summary, i.plain_action, i.act_year, i.verify_check, i.impact_usd, "
         "i.impact_pts, i.n_skus, i.tag, "
         "i.proposal_id, i.lineage_json, i.evidence_json, p.payload, l.ledger_status "
         "FROM pilot.insights i JOIN pilot.proposals p ON p.proposal_id = i.proposal_id "
         "LEFT JOIN pilot.v_ledger l ON l.insight_id = i.insight_id WHERE i.status <> 'rejected' ")
    rs = _rows(q + ("AND i.insight_id = ?" if insight_id else "AND i.tag = 'lead'"), (insight_id,) if insight_id else ())
    for r in rs:
        r["lineage"] = json.loads(r.pop("lineage_json") or "{}")
        r["payload"] = json.loads(r["payload"] or "{}")
    return rs


def record(by, owner=None, due=None, dry=False):
    asks = {r["ask_id"]: r for r in _rows("SELECT * FROM pilot.data_asks WHERE source_kind = 'lead'")}
    out = []
    for ld in leads():
        if ld["ledger_status"] == "closed" or not (ld["verify_check"] or "").strip():
            continue
        s = lead_sizing(ld["payload"], ld["lineage"])
        chk = infer_check(ld["verify_check"], s.get("method"), s.get("params"))
        aid = f"da-lead-{ld['insight_id']}"
        have = asks.get(aid)
        if have is None:
            out.append(("insert", aid, chk["kind"], chk["spec"]["lines"][0]))
            if not dry:
                _db().execute("admin", "INSERT INTO pilot.data_asks (ask_id, source_kind, source_ids, insight_id, source_text, status, "
                                       "owner, first_seen_at, updated_by, check_kind, check_spec, due_date) "
                                       "VALUES (?, 'lead', '[]', ?, ?, 'open', ?, SYSUTCDATETIME(), ?, ?, ?, ?)",
                              (aid, ld["insight_id"], ld["verify_check"], owner, by, chk["kind"], json.dumps(chk["spec"]), due))
        else:
            fill = {k: v for k, v in (("check_kind", chk["kind"]), ("check_spec", json.dumps(chk["spec"])), ("owner", owner),
                                      ("due_date", due)) if v and not have.get(k)}
            out.append(("fill" if fill else "keep", aid, ", ".join(fill) or "-", ""))
            if fill and not dry:
                _db().execute("admin", f"UPDATE pilot.data_asks SET {', '.join(f'{k} = ?' for k in fill)}, updated_by = ?, "
                                       f"updated_at = SYSUTCDATETIME() WHERE ask_id = ?", tuple(fill.values()) + (by, aid))
    return out


def read_csv(path):
    rows = []
    for i, r in enumerate(csv.DictReader(open(path, encoding="utf-8-sig")), 2):
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        if r.get("side") not in ("cohort", "peer") or r.get("line") not in LINES or not r.get("item"):
            raise SystemExit(f"{path}:{i}: need item, side (cohort|peer), line ({'|'.join(LINES)}), unit_cost")
        try:
            r["unit_cost"] = float(r["unit_cost"])
            r["qty"] = int(float(r["qty"])) if r.get("qty") else None
        except ValueError:
            raise SystemExit(f"{path}:{i}: unit_cost / qty must be numbers")
        rows.append(r)
    return rows


def load_quotes(path, insight_id, by, dry=False):
    rows, aid = read_csv(path), f"da-lead-{insight_id}"
    if not _rows("SELECT ask_id FROM pilot.data_asks WHERE ask_id = ?", (aid,)):
        raise SystemExit(f"No data ask {aid}; run `record` first.")
    if dry:
        return len(rows)
    for r in rows:
        _db().execute("admin", "INSERT INTO pilot.check_quotes (ask_id, insight_id, item, side, vendor, line, unit_cost, qty, quote_date, "
                               "source_file, loaded_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (aid, insight_id, r["item"], r["side"], r.get("vendor") or None, r["line"], r["unit_cost"], r["qty"],
                       r.get("quote_date") or None, r.get("source_file") or os.path.basename(path), by))
    _db().execute("admin", "UPDATE pilot.data_asks SET evidence_at = SYSUTCDATETIME(), status = CASE WHEN status IN ('open', 'in_progress') "
                           "THEN 'sent' ELSE status END, updated_by = ?, updated_at = SYSUTCDATETIME() WHERE ask_id = ?", (by, aid))
    return len(rows)


def _ask(insight_id):
    try:
        return (_rows("SELECT check_kind, check_spec FROM pilot.data_asks WHERE ask_id = ?", (f"da-lead-{insight_id}",)) or [{}])[0]
    except Exception:  # pilot_v9 not applied yet: fall back to the inferred check
        return {}


def check_result(ld, csv_path=None, seasons=None):
    """(check_result, lead sizing, Sizer output on the lead's sizing)."""
    from keepsakes import verifier
    s = lead_sizing(ld["payload"], ld["lineage"])
    z = verifier.size_only({**s, "claimed_value": 0})
    if z.get("status") != "ok":
        return {"kind": None, "verdict": "inconclusive", "why": f"the lead's sizing no longer runs: {z.get('error')}"}, s, z
    inferred = infer_check(ld["verify_check"], s["method"], s.get("params"))
    ask = _ask(ld["insight_id"])
    spec = json.loads(ask.get("check_spec") or "null") or inferred["spec"]
    kind = "refresh" if seasons else "paired_quote" if csv_path else (ask.get("check_kind") or inferred["kind"])
    if kind == "refresh":
        ys = seasons or spec.get("seasons")
        if not ys:
            return {"kind": "refresh", "verdict": "inconclusive", "why": "no new season given (--seasons)"}, s, z
        new = verifier.size_only({**s, "cohort": {**s["cohort"], "season_year": ys}, "claimed_value": 0})
        res = evaluate_refresh(z.get("impact_usd"), new, ys)
        res["source"] = f"{s['cohort']['view']} re-sized on {ys}"
        return res, s, z
    rows = read_csv(csv_path) if csv_path else _rows(
        "SELECT item, side, line, unit_cost, qty FROM pilot.check_quotes WHERE ask_id = ?", (f"da-lead-{ld['insight_id']}",))
    res = evaluate_quotes(rows, spec.get("lines"), historical_gap_per_unit(z, s["method"], s.get("params")))
    res["source"] = (f"quotes file {os.path.basename(csv_path)}" if csv_path
                     else f"pilot.check_quotes WHERE ask_id = 'da-lead-{ld['insight_id']}'")
    return res, s, z


def build_proposal(ld, s, z, res):
    """The lead's own proposal, re-sized to what the check confirmed, with the check attached as evidence."""
    from keepsakes import verifier
    d = json.loads(json.dumps(ld["payload"]))
    scale = float(res.get("scale") or 1)
    sizing = promotion_sizing(s, scale)
    nz = verifier.size_only({**sizing, "claimed_value": 0})
    sizing["claimed_value"] = nz.get("computed_value") or 0
    old, new = z.get("impact_usd"), nz.get("impact_usd")
    d.update(proposal_id=f"prop-{datetime.now(timezone.utc):%Y%m%d}-{uuid.uuid4().hex[:8]}", run_id=f"promote-{ld['insight_id']}",
             revision_of=None, sizing=sizing, title=restate_text(ld["title"], old, new)[:120],
             plain_summary=restate_text(ld.get("plain_summary") or d.get("plain_summary") or "", old, new),
             plain_action=ld.get("plain_action") or d.get("plain_action") or "",  # the card's text (backfilled for Drop 1)
             act_year=d.get("act_year") or ld.get("act_year"))
    note = (f"Check back ({res['kind']}): {res['why']}." + (f" The estimate is restated to {money3(new)} a season, the part the check "
                                                             f"confirms." if scale < 1 and new else ""))
    d["claim"] = (restate_text(ld["claim"], old, new) + " " + note).strip()
    d["evidence"] = list(d.get("evidence") or []) + [{"kind": "sql", "ref": res.get("source") or "lead check", "note": note[:500]}]
    return d, nz


async def promote(ld, by, csv_path=None, seasons=None, dry=False, reviewer_model=None):
    from keepsakes import verifier
    res, s, z = check_result(ld, csv_path, seasons)
    row = {"promotion_id": f"lp-{uuid.uuid4().hex[:12]}", "insight_id": ld["insight_id"], "ask_id": f"da-lead-{ld['insight_id']}",
           "check_kind": res.get("kind"), "check_result": res, "old_tag": ld["tag"], "old_impact_usd": ld["impact_usd"]}
    if ld["tag"] != "lead":
        row.update(outcome="not_promoted", note=f"{ld['insight_id']} is a {ld['tag']}, not a lead")
    elif res["verdict"] != "confirms":
        row.update(outcome=res["verdict"], note=res.get("why"))  # the reviewer isn't called: nothing to promote
    else:
        prop, _ = build_proposal(ld, s, z, res)
        out = await verifier.verify(prop, reviewer_model, check=res, promotes=ld["insight_id"])
        row.update(proposal_id=prop["proposal_id"], verdict=out["verdict"], reason_codes=",".join(out.get("reason_codes") or []),
                   new_impact_usd=out.get("impact_usd"), reviewer_model=out.get("reviewer_model"), cost_usd=out.get("verify_cost_usd"),
                   new_tag=out.get("tag"), note="; ".join(out.get("hints") or [])[:2000] or None, _verdict=out, _proposal=prop)
        row["outcome"] = ("promoted" if (out["verdict"], out.get("tag")) == ("accept", "discovery")
                          else "kept_lead" if out["verdict"] == "accept" else "not_promoted")
        if out.get("store_error") and not dry:  # the re-verification wasn't saved: don't point the card at it
            row.update(outcome="not_promoted", note=f"store error: {out['store_error']}")
    if dry:
        row["note"] = f"[dry run] {row.get('note') or ''}".strip()
        return row
    if row["outcome"] == "promoted":
        apply_promotion(ld, row, by)
    save_audit(row, by)
    if row["outcome"] == "promoted":  # pieces and $ changed: count-once notes follow (after the audit row, never blocking it)
        try:
            from keepsakes import overlap
            row["notes_changed"] = len(overlap.refresh_notes(f"lead_checks:{by}", trigger=ld["insight_id"], role="admin"))
        except Exception as e:
            row["notes_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    return row


def _has_col(table, col):
    return bool(_db().fetch("admin", "SELECT COL_LENGTH(?, ?)", (f"pilot.{table}", col))[1][0][0])


def apply_promotion(ld, row, by):
    """Lead -> discovery in place: tag, numbers and text from the re-verified proposal; the old lineage is kept under promoted_from."""
    prop, out = row["_proposal"], row["_verdict"]
    _, zr = _db().fetch("admin", "SELECT sizer_json, reviewer_json FROM pilot.proposals WHERE proposal_id = ?", (prop["proposal_id"],))
    z = json.loads(zr[0][0] or "{}") if zr else {}
    rv = json.loads(zr[0][1] or "{}") if zr else {}
    from keepsakes import overlap
    from keepsakes.contracts import Sizing
    try:
        pin = overlap.pin_by_band(Sizing.model_validate(prop["sizing"]))  # by-band rows = the pieces the Sizer uses
    except Exception as e:  # a display fix: never block the promotion on it
        pin, row["pin_error"] = None, f"{type(e).__name__}: {str(e)[:200]}"
    if pin:
        z = {**z, "sql": pin["sizer"]["sql"], "params": pin["sizer"]["params"], "peer_value": pin["peer_value"], "peer_n": pin["peer_rows"]}
        _db().execute("admin", "UPDATE pilot.proposals SET sizer_json = ? WHERE proposal_id = ?", (json.dumps(z, default=str), prop["proposal_id"]))
        prop["sizing"] = {**prop["sizing"], "cohort": {**prop["sizing"]["cohort"], "filters": pin["filters"]},
                          "params": {**prop["sizing"]["params"], "peer_filters": pin["peer_filters"]}}
    lin = {"view": z.get("view"), "method": prop["sizing"]["method"], "params": prop["sizing"].get("params"),
           "filters": prop["sizing"]["cohort"].get("filters"), "season_year": prop["sizing"]["cohort"].get("season_year"),
           "sql": z.get("sql"), "sql_params": z.get("params"), "top_skus": z.get("top_skus"),
           "analyst_model": prop.get("analyst_model"), "reviewer_model": row.get("reviewer_model"), "run_id": prop["run_id"],
           "verified_at": datetime.now(timezone.utc).isoformat(),
           "promotion": {"promotion_id": row["promotion_id"], "by": by, "check": row["check_result"]},
           "promoted_from": {k: ld["lineage"].get(k) for k in ("method", "params", "season_year", "restated", "verified_at")}}
    if pin:
        lin = overlap.pinned_lineage(lin, pin)
    sets = {"tag": "discovery", "proposal_id": prop["proposal_id"], "run_id": prop["run_id"], "impact_usd": out.get("impact_usd"),
            "impact_pts": out.get("impact_pts"), "n_skus": out.get("n_skus"), "title": prop["title"][:300], "claim": prop["claim"],
            "evidence_json": json.dumps(prop["evidence"]), "lineage_json": json.dumps(lin, default=str),
            "role_reviews": json.dumps(rv.get("roles") or {}), "flags": json.dumps(out.get("flags") or [])}
    if prop.get("plain_summary") and _has_col("insights", "plain_summary"):
        sets["plain_summary"] = prop["plain_summary"][:400]
    if prop.get("plain_action") and _has_col("insights", "plain_action"):
        sets["plain_action"] = prop["plain_action"][:200]
    extra = ", promoted_at = SYSUTCDATETIME()" if _has_col("insights", "promoted_at") else ""
    _db().execute("admin", f"UPDATE pilot.insights SET {', '.join(f'{k} = ?' for k in sets)}{extra} "
                           f"WHERE insight_id = ? AND tag = 'lead'", tuple(sets.values()) + (ld["insight_id"],))



def save_audit(row, by):
    _db().execute("admin", "INSERT INTO pilot.lead_promotions (promotion_id, by_upn, insight_id, ask_id, check_kind, check_result, outcome, "
                           "proposal_id, verdict, reason_codes, old_tag, new_tag, old_impact_usd, new_impact_usd, reviewer_model, "
                           "cost_usd, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (row["promotion_id"], by, row["insight_id"], row["ask_id"], row.get("check_kind"),
                   json.dumps(row["check_result"], default=str), row["outcome"], row.get("proposal_id"), row.get("verdict"),
                   (row.get("reason_codes") or "")[:400] or None, row["old_tag"], row.get("new_tag"), row["old_impact_usd"],
                   row.get("new_impact_usd"), row.get("reviewer_model"), row.get("cost_usd"), row.get("note")))
    _db().execute("admin", "UPDATE pilot.data_asks SET last_result = ?, updated_by = ?, updated_at = SYSUTCDATETIME() WHERE ask_id = ?",
                  (row["outcome"], by, row["ask_id"]))


def status():
    return _rows("SELECT a.ask_id, a.insight_id, a.status, a.check_kind, a.owner, a.due_date, a.evidence_at, a.last_result, "
                 "(SELECT COUNT(*) FROM pilot.check_quotes q WHERE q.ask_id = a.ask_id) AS quote_rows, i.tag, i.impact_usd "
                 "FROM pilot.data_asks a LEFT JOIN pilot.insights i ON i.insight_id = a.insight_id "
                 "WHERE a.source_kind = 'lead' ORDER BY a.due_date, a.ask_id")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("record"); r.add_argument("--by", required=True); r.add_argument("--owner"); r.add_argument("--due")
    r.add_argument("--dry-run", action="store_true")
    sp.add_parser("status")
    lq = sp.add_parser("load-quotes"); lq.add_argument("csv"); lq.add_argument("--lead", required=True); lq.add_argument("--by", required=True)
    lq.add_argument("--dry-run", action="store_true")
    for name in ("evaluate", "promote"):
        x = sp.add_parser(name); x.add_argument("insight_id"); x.add_argument("--csv"); x.add_argument("--seasons", type=int, nargs="*")
        if name == "promote":
            x.add_argument("--by", required=True); x.add_argument("--dry-run", action="store_true"); x.add_argument("--reviewer-model")
    a = ap.parse_args(argv)
    if getattr(a, "dry_run", False) or a.cmd == "evaluate":
        os.environ["KS_STORE_DRY"] = "1"  # before keepsakes.store is imported: the Verifier writes nothing
    if a.cmd == "record":
        due = date.fromisoformat(a.due) if a.due else None
        for x in record(a.by, a.owner, due, a.dry_run):
            print(*x)
    elif a.cmd == "status":
        for x in status():
            print(json.dumps(x, default=str))
    elif a.cmd == "load-quotes":
        print("rows", load_quotes(a.csv, a.lead, a.by, a.dry_run))
    else:
        ld = (leads(a.insight_id) or [None])[0]
        if not ld:
            raise SystemExit(f"No live insight {a.insight_id}.")
        if a.cmd == "evaluate":
            print(json.dumps(check_result(ld, a.csv, a.seasons)[0], indent=1, default=str))
        else:
            row = asyncio.run(promote(ld, a.by, a.csv, a.seasons, a.dry_run, a.reviewer_model))
            print(json.dumps({k: v for k, v in row.items() if not k.startswith("_")}, indent=1, default=str))


if __name__ == "__main__":
    main()
