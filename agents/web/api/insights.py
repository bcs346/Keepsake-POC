"""Feed, insight detail, SKU rows, run steps and What-If. Reads pilot.* as id-keepsakes-app; SKU rows via the
explore-tier guard. Nothing here writes."""
import json, re, threading, time

from fastapi import HTTPException

from . import columns, config, foundry, guard, sql, telemetry

GROUPS = {"discovery": "discoveries", "lead": "leads", "rediscovery": "already_known"}

LEDGER_COLS = """l.ledger_status AS l_status, l.disposition AS l_disposition, l.owner AS l_owner, l.next_step AS l_next_step,
       l.updated_at AS l_updated_at"""

FEED_SQL = """SELECT i.insight_id, i.title, i.tag, i.known_id, i.lever, i.act_year, i.impact_usd, i.impact_pts, i.n_skus,
       i.confidence, i.status, i.created_at, i.run_id, i.proposal_id, i.trace_id, i.verify_check, i.kpi_basis,
       JSON_VALUE(i.lineage_json, '$.method') AS method, JSON_VALUE(i.lineage_json, '$.view') AS lineage_view,
       JSON_QUERY(i.lineage_json, '$.season_year') AS lineage_years, (SELECT JSON_VALUE(p.sizer_json, '$.impact_basis') FROM pilot.proposals p WHERE p.proposal_id = i.proposal_id) AS impact_basis,
       i.claim, i.why_non_obvious, (SELECT JSON_QUERY(p.payload, '$.confounders') FROM pilot.proposals p WHERE p.proposal_id = i.proposal_id) AS confounders,
       {extra}""" + LEDGER_COLS + """
FROM pilot.insights i LEFT JOIN pilot.v_ledger l ON l.insight_id = i.insight_id {where}"""

# pilot_v8 (plain_action) and pilot_v10 (next step, proposed feasibility, same-money groups, count-once notes) columns.
# Read only when the column exists, so the app runs before and after each migration.
V10_COLS = ("plain_action", "next_step", "feasibility_score", "feasibility_reason", "group_id", "overlap_note")
_schema = {"at": 0.0, "cols": (), "groups": False}


def _v10() -> dict:
    if time.time() - _schema["at"] < 600:
        return _schema
    try:
        w = sql.QUICK_WAIT_S  # runs before the feed query, so it is the feed's first SQL after an idle hour
        found = sql.dicts("app", "SELECT name FROM sys.columns WHERE object_id = OBJECT_ID('pilot.insights') AND name IN ("
                          + ", ".join("?" for _ in V10_COLS) + ")", V10_COLS, wait_s=w)
        names = {r["name"] for r in found}
        grp = sql.one("app", "SELECT CASE WHEN OBJECT_ID('pilot.insight_groups') IS NULL THEN 0 ELSE 1 END AS ok", wait_s=w)
        _schema.update(at=time.time(), cols=tuple(c for c in V10_COLS if c in names), groups=bool(grp and grp["ok"]))
    except sql.Unavailable:
        raise  # 503 db_waking and the browser retries; caching "no columns" here served a feed without them
    except Exception:  # noqa: BLE001
        _schema.update(at=time.time() - 540)  # retry in a minute
    return _schema


def _fixture() -> dict:
    """Dev only: KS_V10_FIXTURE names a JSON file ({"insights": {id: {field: value}}, "groups": [...]}) that stands in for
    pilot_v10 until it's applied. Never set in Azure."""
    path = config.env("KS_V10_FIXTURE", "")
    if not path:
        return {}
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _overlay(iid: str, r: dict) -> dict:
    fx = (_fixture().get("insights") or {}).get(iid) or {}
    return {**r, **{k: v for k, v in fx.items() if r.get(k) in (None, "")}}


def idea_groups(rows: list, cards: dict) -> list:
    """Same-money groups with at least one member in the feed: pilot.insight_groups (pilot_v10), else the dev fixture.
    The range falls back to the members' per-season figures when the stored one is missing."""
    defs = {}
    if _v10()["groups"]:
        for g in sql.dicts("app", "SELECT group_id, title, summary, low_usd_season, high_usd_season, next_step FROM pilot.insight_groups"):
            defs[g["group_id"]] = g
    for g in _fixture().get("groups") or []:
        defs.setdefault(g["group_id"], g)
    out = []
    for gid, g in defs.items():
        members = [r["insight_id"] for r in rows if r.get("group_id") == gid and r["insight_id"] in cards]
        if not members:
            continue
        per = [v for v in (cards[m].get("impact_per_season_usd") or cards[m].get("impact_usd") for m in members) if v is not None]
        low = g.get("low_usd_season")
        high = g.get("high_usd_season")
        out.append({"group_id": gid, "title": g.get("title"), "summary": g.get("summary"), "next_step": g.get("next_step"),
                    "low_usd_season": float(low) if low is not None else (min(per) if per else None),
                    "high_usd_season": float(high) if high is not None else (max(per) if per else None),
                    "members": members})
    return out

VERDICTS_SQL = """WITH v AS (
    SELECT insight_id, user_upn, disposition, created_at,
           ROW_NUMBER() OVER (PARTITION BY insight_id, user_upn ORDER BY created_at DESC) AS rn
    FROM pilot.feedback WHERE kind = 'verdict' AND insight_id IS NOT NULL {test})
SELECT insight_id, disposition, COUNT(*) AS n, MAX(created_at) AS last_at FROM v WHERE rn = 1 {one}
GROUP BY insight_id, disposition"""

MINE_SQL = """WITH v AS (
    SELECT feedback_id, insight_id, disposition, reasons, comment, created_at,
           ROW_NUMBER() OVER (PARTITION BY insight_id ORDER BY created_at DESC) AS rn
    FROM pilot.feedback WHERE kind = 'verdict' AND insight_id IS NOT NULL AND user_upn = ? {one})
SELECT feedback_id, insight_id, disposition, reasons, comment, created_at FROM v WHERE rn = 1"""


def _j(s, default=None):
    if s in (None, ""):
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default


def verdict_counts(insight_id=None, include_test=False) -> dict:
    """Latest verdict per user per insight, counted by disposition. Contract-test rows are left out by default."""
    test = "" if include_test else f"AND user_upn NOT LIKE '%{config.TEST_UPN_SUFFIX}'"
    rows = sql.dicts("app", VERDICTS_SQL.format(test=test, one="AND insight_id = ?" if insight_id else ""),
                     (insight_id,) if insight_id else ())
    out: dict = {}
    for r in rows:
        c = out.setdefault(r["insight_id"], {"total": 0, "by_disposition": {}, "last_at": None})
        c["total"] += r["n"]
        c["by_disposition"][r["disposition"]] = r["n"]
        c["last_at"] = max(filter(None, [c["last_at"], r["last_at"]]), default=None)
    return out


def my_verdicts(user_upn: str, insight_id=None) -> dict:
    """The signed-in user's latest verdict per insight (one query for the whole feed)."""
    rows = sql.dicts("app", MINE_SQL.format(one="AND insight_id = ?" if insight_id else ""),
                     (user_upn, insight_id) if insight_id else (user_upn,))
    out = {}
    for r in rows:
        r["reasons"] = _j(r["reasons"], [])
        out[r.pop("insight_id")] = r
    return out


def _ledger(r):
    if r.get("l_status") is None:
        return None
    return {"status": r["l_status"], "disposition": r["l_disposition"], "owner": r["l_owner"], "next_step": r["l_next_step"],
            "source": "ledger" if r["l_updated_at"] else "default", "updated_at": r["l_updated_at"]}


# Dollar methods: their value adds up over seasons, so a multi-season figure also gets a per-season average.
ADDITIVE_USD = {"cohort_sum", "gap_to_peer", "gap_to_peer_by_band", "fixed_cost_cut", "variable_cost_cut", "per_unit_cut",
                "cos_gap_to_target"}


def total_usd(impact_usd, basis, years):
    """Since 12/2 the Sizer reports savings sized over several seasons per season (impact_basis 'per season, average of N
    seasons'); older insights store the multi-season total. The app shows the total plus a per-season average, so convert."""
    if impact_usd is None or not str(basis or "").startswith("per season"):
        return impact_usd
    ys = {int(y) for y in (years if isinstance(years, list) else [years] if years is not None else [])}
    return impact_usd * len(ys) if len(ys) > 1 else impact_usd


def impact_period(years, method, impact_usd) -> dict:
    """Which seasons the stored impact covers (lineage season_year). $ methods sum over those seasons, so a multi-season
    figure also gets a plain average per season (no annualization). Ratio/count methods describe the period only."""
    ys = sorted({int(y) for y in (years if isinstance(years, list) else [years] if years is not None else [])})
    if not ys:
        return {"impact_period": None, "impact_per_season_usd": None}
    if len(ys) == 1:
        label = f"{ys[0]} season"
    elif ys == list(range(ys[0], ys[-1] + 1)):
        label = f"{ys[0]}\u2013{str(ys[-1])[-2:]} total"
    else:
        label = " + ".join(map(str, ys)) + " total"
    summed = method in ADDITIVE_USD and impact_usd is not None
    if len(ys) > 1 and not summed:
        label = label.replace(" total", "")  # a ratio or count over several seasons isn't a total
    per = impact_usd / len(ys) if summed and len(ys) > 1 else None
    return {"impact_period": {"seasons": ys, "label": label, "summed": summed and len(ys) > 1},
            "impact_per_season_usd": per,
            **({"impact_per_season_label": "average per season"} if per is not None else {})}


_INS_ID = re.compile(r"\b(ins-[0-9a-f]{10})\b")


def linked_findings(rows) -> dict:
    """Findings that name each other (claim, why-not-obvious, confounders), both ways, so neither row looks independent
    of the other: they may count some of the same SKUs or costs. Only findings present in `rows` are linked."""
    present = {r["insight_id"] for r in rows}
    out: dict = {i: set() for i in present}
    for r in rows:
        text = " ".join(str(r.get(k) or "") for k in ("claim", "why_non_obvious", "confounders"))
        for other in set(_INS_ID.findall(text)) & present - {r["insight_id"]}:
            out[r["insight_id"]].add(other)
            out[other].add(r["insight_id"])
    return {k: sorted(v) for k, v in out.items()}


def money3(v) -> str | None:
    """Same rounding as the frontend's money3 (format.js): three significant figures, K or M."""
    if v is None:
        return None
    a, sign = abs(float(v)), "-" if v < 0 else ""

    def sig3(x):
        s = f"{x:.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"
        return s.rstrip("0").rstrip(".") if "." in s else s
    if a >= 1e6:
        return f"{sign}${sig3(a / 1e6)}M"
    if a >= 1e3:
        return f"{sign}${sig3(a / 1e3)}K"
    return f"{sign}${round(a)}"


_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([KkMm])?\b")
PLAIN_TOLERANCE = 0.03  # same as the Verifier's plain_summary check: ±3% of the Sizer's figure


def plain_check(text, impact_usd, per_season_usd) -> dict | None:
    """Every dollar size in the plain summary ($K/$M, or $1,000 and up) must be the Sizer's per-season figure or its total,
    within ±3% (so "$220K" for $219,519 passes, "$306K" doesn't). Prices and per-piece amounts (under $1,000, e.g. the
    "$20-30" price band) aren't sizes."""
    if not text:
        return None
    targets = [x for x in (per_season_usd, impact_usd) if x]
    allowed = list(dict.fromkeys(money3(x) for x in targets))
    found, bad = [], []
    for m in _MONEY.finditer(text):
        n, unit = float(m.group(1).replace(",", "")), (m.group(2) or "").upper()
        v = n * (1e6 if unit == "M" else 1e3 if unit == "K" else 1)
        if v < 1000:
            continue
        shown = f"${m.group(1)}{unit}"
        found.append(shown)
        if not any(abs(v - t) <= PLAIN_TOLERANCE * abs(t) for t in targets):
            bad.append(shown)
    return {"ok": not bad, "figures": found, "allowed": allowed, "mismatched": bad}


def _card(r, counts, mine):
    m = mine.get(r["insight_id"])
    r = {**r, "impact_usd": total_usd(r["impact_usd"], r.get("impact_basis"), _j(r["lineage_years"]))}
    return {
        "insight_id": r["insight_id"], "title": r["title"], "tag": r["tag"], "group": GROUPS.get(r["tag"], "other"),
        "known_id": r["known_id"], "lever": r["lever"], "act_year": r["act_year"], "impact_usd": r["impact_usd"],
        **impact_period(_j(r["lineage_years"]), r["method"], r["impact_usd"]),
        "impact_pts": r["impact_pts"], "n_skus": r["n_skus"], "confidence": r["confidence"], "status": r["status"],
        "created_at": r["created_at"], "kpi_basis": r["kpi_basis"], "verify_check": r["verify_check"],
        "method": r["method"], "whatif_available": r["method"] in PEER_METHODS,
        "run_id": r["run_id"], "proposal_id": r["proposal_id"], "trace_id": r["trace_id"],
        "verdicts": {**counts.get(r["insight_id"], {"total": 0, "by_disposition": {}, "last_at": None}),
                     "mine": {"disposition": m["disposition"], "created_at": m["created_at"], "feedback_id": m["feedback_id"]} if m else None},
        "ledger": _ledger(r),
        **v10_fields(r),
    }


def v10_fields(r: dict) -> dict:
    """Next step, proposed feasibility, same-money group and count-once note (pilot_v10), each null until written.
    The page falls back to plain_action when next_step is null and hides the feasibility chip when the score is null."""
    def s(k):
        v = r.get(k)
        return v.strip() or None if isinstance(v, str) else v
    score = r.get("feasibility_score")
    return {"next_step": s("next_step"), "plain_action": s("plain_action"),
            "feasibility_score": int(score) if isinstance(score, (int, float)) and 1 <= score <= 10 else None,
            "group_id": s("group_id"), "overlap_note": s("overlap_note")}

_asof = {"at": 0.0, "v": None, "refreshing": False}
_asof_lock = threading.Lock()
ASOF_TTL_S, ASOF_RETRY_S = 600, 30


def data_as_of() -> dict:
    """Data dates (cached; stale values are served while one background refresh runs). The 2027 quantity snapshot and
    sales as-of dates are in SQL; the COS tracker files' own date isn't (SQL only has the 11/19 load date), so it comes
    from config (KS_TRACKER_AS_OF)."""
    with _asof_lock:
        v, age = _asof["v"], time.time() - _asof["at"]
        if v and age < ASOF_TTL_S:
            return v
        if v:
            if not _asof["refreshing"]:
                _asof["refreshing"] = True
                threading.Thread(target=_refresh_asof_quiet, name="asof", daemon=True).start()
            return v
    return _refresh_asof()


def _refresh_asof_quiet():
    try:
        _refresh_asof()
    except Exception:  # noqa: BLE001
        pass  # the stale value stays; the next feed request tries again


def _refresh_asof() -> dict:
    try:
        v, ok = _load_asof()
        with _asof_lock:
            if ok or not _asof["v"]:
                _asof["v"] = v
            # A failed lookup keeps the last good value (if any) and is retried after ASOF_RETRY_S, not the full TTL.
            _asof["at"] = time.time() - (0 if ok else ASOF_TTL_S - ASOF_RETRY_S)
            return _asof["v"]
    finally:
        with _asof_lock:
            _asof["refreshing"] = False


def _load_asof():
    sources, state = [], {"ok": True, "waking": False}

    def q(sql_text):
        if state["waking"]:
            return []
        try:
            return sql.fetch("explore", sql_text, wait_s=sql.QUICK_WAIT_S)[1]
        except sql.Unavailable:
            state.update(ok=False, waking=True)  # dates fall back to config; the feed itself doesn't fail over them
            return []
        except Exception:  # noqa: BLE001
            state["ok"] = False
            return []

    rr = q("SELECT MAX(snapshot) FROM dbo.v_qty_change_exposure")
    qty = rr[0][0] if rr else None
    sources.append({"name": "2027 quantity workbook", "as_of": qty or config.DATA_AS_OF,
                    "source": "sql: dbo.v_qty_change_exposure.snapshot" if qty else "config: KS_DATA_AS_OF"})
    rr = q("SELECT MAX(snapshot) FROM dbo.v_sku_cost_waterfall")
    loaded = rr[0][0] if rr else None
    sources.append({"name": "COS trackers 2025-2026", "as_of": config.TRACKER_AS_OF, "source": "config: KS_TRACKER_AS_OF",
                    "loaded": loaded, "note": "The tracker files' date isn't stored in SQL; 'loaded' is when they were loaded."})
    for y, d in q("SELECT season_year, MAX(as_of_date) FROM dbo.v_sell_through_by_attribute GROUP BY season_year "
                  "ORDER BY season_year"):
        sources.append({"name": f"Sell-through {y}", "as_of": d, "source": "sql: dbo.v_sell_through_by_attribute.as_of_date"})
    return {"data_as_of": sources[0]["as_of"], "data_as_of_source": sources[0]["source"], "data_sources": sources}, state["ok"]


def feed(user_upn: str, include_rejected=False, include_test=False) -> dict:
    w = sql.QUICK_WAIT_S  # the first request after an idle hour wakes the DB: 503 db_waking beats a long silent wait
    extra = "".join(f"i.{c}, " for c in _v10()["cols"])
    rows = sql.dicts("app", FEED_SQL.format(extra=extra, where="" if include_rejected else "WHERE i.status <> 'rejected'"), wait_s=w)
    rows = [_overlay(r["insight_id"], r) for r in rows]
    counts = verdict_counts(include_test=include_test)
    mine = my_verdicts(user_upn)
    groups = {"discoveries": [], "leads": [], "already_known": []}
    for r in rows:
        groups.setdefault(GROUPS.get(r["tag"], "other"), []).append(_card(r, counts, mine))
    for g in groups.values():
        g.sort(key=lambda c: (-(c["impact_usd"] or 0), c["created_at"] or ""))
    links = linked_findings(rows)
    for g in groups.values():
        for c in g:
            c["related"] = links.get(c["insight_id"], [])
    meta = {"drop_label": config.DROP_LABEL, "posted_at": max((r["created_at"] for r in rows if r["created_at"]), default=None),
            **data_as_of()}
    cards = {c["insight_id"]: c for g in groups.values() for c in g if c["group"] != "already_known"}
    return {"meta": meta, "groups": groups, "counts": {k: len(v) for k, v in groups.items()},
            "order": ["discoveries", "leads", "already_known"], "idea_groups": idea_groups(rows, cards)}

DETAIL_SQL = """SELECT i.*, p.sizer_json, p.rules_json, p.reviewer_json, p.payload, p.analyst_model, p.reviewer_model,
       p.verdict AS gate_verdict, p.reason_codes, p.revision_of, p.received_at,
       r.kind AS run_kind, r.analyst_model AS run_model, r.started_at AS run_started_at, r.ended_at AS run_ended_at,
       r.status AS run_status, r.tool_calls AS run_tool_calls, r.cost_usd AS run_cost_usd, r.stop_reason AS run_stop_reason,
       """ + LEDGER_COLS + """
FROM pilot.insights i
LEFT JOIN pilot.v_ledger l ON l.insight_id = i.insight_id
LEFT JOIN pilot.proposals p ON p.proposal_id = i.proposal_id
LEFT JOIN pilot.runs r ON r.run_id = i.run_id
WHERE i.insight_id = ?"""

FORMULAS = {  # shown when the full tape can't be built: plain words and column labels, no Σ or column names
    "cohort_sum": "Total {column} over these SKUs",
    "cohort_count": "Number of SKUs in the group",
    "ratio": "Total {numerator} ÷ total {denominator}",
    "fixed_cost_cut": "{pct} × total fixed cost (landed)",
    "variable_cost_cut": "{pct} × total variable cost (landed)",
    "per_unit_cut": "${usd_per_unit} a piece × 1.0515 for freight × total units",
    "cos_gap_to_target": "Total cost of product − {target_cos} × total wholesale revenue",
    "gap_to_peer": "{share} × (total {num} − comparison {measure} × total {den})",
    "gap_to_peer_by_band": "For each {band_col} band: {num} − that band's comparison {measure} × {den}, added up",
}
# Mirrors agents/keepsakes/sizer.py MEASURES and COVERAGE (the BFF doesn't import agent code): keep them in step.
MEASURES = {"cos": ("cop_dollars", "whsl_rev"), "fixed_per_unit": ("fixed_landed", "units"),
            "variable_per_unit": ("variable_landed", "units"),
            "deco_per_step": ("deco_landed", "deco_step_units"), "deco_per_unit": ("deco_landed", "units"),
            "assy_per_unit": ("assy_landed", "units"), "molding_per_unit": ("molding_landed", "units"),
            "quote_ohp_per_unit": ("quote_ohp_landed", "units"), "pkg_per_unit": ("quote_pkg_landed", "units"),
            "mold_per_unit": ("fx_mold_landed", "units"), "mask_per_unit": ("fx_paint_mask_landed", "units"),
            "mold_per_part": ("fx_mold_landed", "part_units"), "molding_per_part": ("molding_landed", "part_units"),
            "assy_per_step": ("assy_landed", "assy_step_units"), "ohp_rate": ("quote_ohp_landed", "quote_basic_landed"),
            "components_per_unit": ("components_landed", "units")}
COVERAGE = {**{m: "has_deco_quote" for m in ("deco_per_step", "deco_per_unit", "assy_per_unit", "molding_per_unit",
                                              "quote_ohp_per_unit", "pkg_per_unit", "molding_per_part", "assy_per_step",
                                              "ohp_rate", "components_per_unit")},
            "mold_per_unit": "has_plm_line", "mask_per_unit": "has_plm_line", "mold_per_part": ("has_plm_line", "has_deco_quote")}
PEER_METHODS = ("gap_to_peer", "gap_to_peer_by_band")


def _coverage_cols(measure) -> tuple:
    c = COVERAGE.get(measure)
    return (c,) if isinstance(c, str) else tuple(c or ())


def _band_cols(params: dict) -> list:
    """gap_to_peer_by_band bands as the Sizer reads them: band_cols (list), or QA's older band_col ('season_year + unit_band')."""
    raw = (params or {}).get("band_cols", (params or {}).get("band_col"))
    if isinstance(raw, str):
        raw = raw.replace(",", "+").split("+")
    return [str(c).strip().lower() for c in raw or [] if str(c).strip() and str(c).strip().lower() != "season_year"]


BAND_WORDS = {"volume_band": "size", "step_band": "deco-step", "parts_band": "part-count", "price_band": "price",
              "unit_band": "run-size"}


def _bands_block(lineage: dict, sizer: dict) -> dict | None:
    """By-band findings: each season x band's comparison rate and signed gap, from the Sizer (or QA's restatement)."""
    if lineage.get("method") != "gap_to_peer_by_band":
        return None
    p = lineage.get("params") or {}
    b = sizer.get("bands") if isinstance(sizer.get("bands"), dict) and sizer.get("bands", {}).get("cells") else None
    if b:
        return {"band_cols": b.get("band_cols") or _band_cols(p), "min_peer": b.get("min_peer"), "coverage": b.get("band_coverage"),
                "peer_n": b.get("peer_n"), "cells": b.get("cells"), "source": "sizer"}
    rs = lineage.get("restated") if isinstance(lineage.get("restated"), dict) else {}
    pb, pn = p.get("peer_by_band") or {}, rs.get("peer_n_by_band") or {}
    if not pb:
        return None
    return {"band_cols": _band_cols(p), "min_peer": None, "coverage": None, "peer_n": sum(pn.values()) or None,
            "cells": [{"band": k, "peer_rate": v, "peer_n": pn.get(k)} for k, v in pb.items()], "source": "restated"}


def _math(lineage: dict, sizer: dict, impact_usd, impact_pts, stored_usd=None) -> dict:
    method = lineage.get("method") or ""
    p = dict(lineage.get("params") or {})
    if method in PEER_METHODS:
        num, den = MEASURES.get(p.get("measure"), ("?", "?"))
        num, den = columns.meta(num)["label"].lower(), columns.meta(den)["label"].lower()
        p["measure"] = RATE.get(p.get("measure"), (str(p.get("measure")).replace("_", " "),))[0].lower()
        bands = _band_cols(lineage.get("params") or {})
        p.update(num=num, den=den, share=p.get("share", 1),
                 band_col=" × ".join(BAND_WORDS.get(b, b.replace("_band", "").replace("_", " ")) for b in bands) or "size")
    for k in ("column", "numerator", "denominator"):
        if isinstance(p.get(k), str):
            p[k] = columns.meta(p[k])["label"].lower()
    try:
        formula = FORMULAS.get(method, method).format(**p)
    except (KeyError, IndexError, ValueError):
        formula = FORMULAS.get(method, method)
    m = {"method": method, "view": lineage.get("view"), "season_year": lineage.get("season_year"),
         "filters": lineage.get("filters"), "params": lineage.get("params"), "formula": formula,
         "kind": sizer.get("kind"), "computed_value": sizer.get("computed_value"), "claimed_value": sizer.get("claimed_value"),
         "match": sizer.get("match"), "n_skus": sizer.get("n_skus"), "impact_usd": impact_usd, "impact_pts": impact_pts,
         # Stored impact_usd and impact_pts share a basis (both per season since 12/2, both totals before), so the ratio
         # is one season's dollars per COS point; impact_usd here may already be converted to the total.
         "usd_per_point": ((stored_usd if stored_usd is not None else impact_usd) / impact_pts) if impact_usd and impact_pts else None,
         "cohort_whsl_rev": sizer.get("cohort_whsl_rev"), "is_savings": sizer.get("is_savings")}
    rs = lineage.get("restated")
    if isinstance(rs, dict) and rs.get("value") is not None:
        # QA restated the number after the Verifier sized it (the proposal's sizer_json keeps the original sizing).
        m.update(computed_value=rs["value"], claimed_value=rs["value"], match=True, n_skus=rs.get("n_skus") or m["n_skus"],
                 cohort_whsl_rev=rs.get("cohort_whsl_rev") or m["cohort_whsl_rev"],
                 restated={"date": rs.get("date"), "by": rs.get("by"), "basis": rs.get("basis"),
                           "note": "compared only with SKUs of a similar size" if "size-matched" in str(rs.get("basis")) else "resized",
                           "original_value": (lineage.get("original") or {}).get("impact_usd") or sizer.get("computed_value")})
    if method == "gap_to_peer":
        share = float(p.get("share") or 1)
        m["peer"] = {"value": sizer.get("peer_value"), "n": sizer.get("peer_n"), "filters": p.get("peer_filters"),
                     "measure": p.get("measure")}
        m["share"] = share
        v, rev, peer = sizer.get("computed_value"), sizer.get("cohort_whsl_rev"), sizer.get("peer_value")
        if p.get("measure") == "cos" and v is not None and rev and peer is not None:
            m["cohort_value"] = v / (share * rev) + peer  # cohort COS implied by the Sizer's own terms
    bb = _bands_block(lineage, sizer)
    if bb:
        m["bands"] = bb
        m["peer"] = {"value": None, "n": bb.get("peer_n"), "filters": (lineage.get("params") or {}).get("peer_filters"),
                     "measure": (lineage.get("params") or {}).get("measure"), "by_band": True}
    return m


OBJECT_LABELS = {
    "v_cohort_cos_explorer": "cohort COS view", "v_fixed_cost_amortization": "fixed-cost view",
    "v_qty_change_exposure": "2027 quantity view", "v_sell_through_by_attribute": "sell-through view",
    "v_sku_cost_waterfall": "cost waterfall view", "v_coo_vendor_compare": "country and vendor view",
    "v_deco_build_explorer": "decoration and build view",
    "v_sku_cost_2027": "2027 cost plan view",
    "fact_vendor_quote": "vendor quotes (sample)", "fact_vendor_quote_pkg": "vendor packaging quotes",
    "fact_vendor_cost_impact": "vendor cost-change proposals", "fact_qty_2027": "2027 quantity workbook",
    "fact_sku_cost": "COS trackers", "fact_sales_season": "sell-through data", "fact_fixed_cost_component": "fixed-cost components",
}
_OBJ = re.compile(r"\b((?:v|fact|dim|ref)_[a-z0-9_]+)\b", re.I)


def _evidence_label(e: dict) -> str | None:
    kind, ref = e.get("kind"), (e.get("ref") or "").strip()
    if kind == "sql":
        objs = list(dict.fromkeys(m.lower() for m in _OBJ.findall(ref)))
        names = [OBJECT_LABELS.get(o, o.replace("_", " ")) for o in objs[:2]]
        return ("SQL: " + ", ".join(names)) if names else "SQL query"
    if kind == "doc":
        return ("Document: " + re.split(r"[:;(]", ref, maxsplit=1)[0].strip()[:80]) if ref else "Document"
    if kind == "python":
        m = re.match(r"^\s*([\w.-]+\.csv)", ref)
        return "Python analysis" + (f" ({m.group(1)})" if m else "")
    if kind == "photo":
        return "Photo attributes"
    return None


def evidence(items) -> list:
    """{kind, ref, note} as stored, plus a short human label derived from the ref."""
    out = []
    for e in items or []:
        if isinstance(e, dict):
            lab = _evidence_label(e)
            out.append({**e, **({"label": lab} if lab else {})})
    return out


def _review(rv: dict | None) -> dict | None:
    """Humans see the reviewer's critique (dimensions, issues, role lenses); it never goes to the Analyst (DB grants
    keep pilot.proposals away from it, and Ask context is built from the insight's title/claim only)."""
    if not rv:
        return None
    return {"novelty": rv.get("novelty"), "matches_known": rv.get("matches_known"), "dimensions": rv.get("dimensions"),
            "issues": rv.get("issues") or [], "headline_rewrite": rv.get("headline_rewrite"),
            "wrong_or_misleading": rv.get("wrong_or_misleading"), "hard_rule_breaks": rv.get("hard_rule_breaks") or []}


def _safe(fn, *a):
    """Optional detail blocks: a failure omits the block rather than failing the page."""
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001
        return None


def get_row(insight_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", insight_id or ""):
        raise HTTPException(404, detail={"code": "not_found", "message": "No such insight."})
    r = sql.one("app", DETAIL_SQL, (insight_id,))
    if not r:
        raise HTTPException(404, detail={"code": "not_found", "message": "No such insight."})
    return r


def _detail_groups() -> list:
    """Group titles for "Part of: …" on a member's page (pilot.insight_groups, else the dev fixture)."""
    out = []
    if _v10()["groups"]:
        out += sql.dicts("app", "SELECT group_id, title FROM pilot.insight_groups")
    return out + [g for g in (_fixture().get("groups") or []) if g.get("group_id") not in {x["group_id"] for x in out}]


def detail(insight_id: str, user_upn: str, include_test=False) -> dict:
    r = get_row(insight_id)
    lineage, sizer, payload = _j(r["lineage_json"], {}), _j(r["sizer_json"], {}), _j(r["payload"], {})
    stored_usd = r["impact_usd"]
    r = {**r, "impact_usd": total_usd(r["impact_usd"], (sizer or {}).get("impact_basis"), lineage.get("season_year"))}
    mine = sql.one("app", "SELECT TOP 1 feedback_id, disposition, reasons, comment, issues, confidence, change_mind, route_to, "
                          "feasibility_view, feasibility_note, feasibility_shown, created_at "
                          "FROM pilot.feedback "
                          "WHERE kind = 'verdict' AND insight_id = ? AND user_upn = ? ORDER BY created_at DESC", (insight_id, user_upn))
    if mine:
        mine["reasons"] = _j(mine["reasons"], [])
        mine["issues"] = _j(mine["issues"], [])
    rules = _j(r["rules_json"], []) or []
    flags = _j(r["flags"], []) or []
    period = impact_period(lineage.get("season_year"), lineage.get("method"), r["impact_usd"])
    # Plain-English summary: pilot.insights.plain_summary (pilot_v6), else the proposal payload's plain_summary.
    plain = (r.get("plain_summary") or payload.get("plain_summary") or "").strip() or None
    # One-line "What to do": pilot.insights.plain_action (pilot_v8), else the proposal payload's plain_action.
    plain_action = (r.get("plain_action") or payload.get("plain_action") or "").strip() or None
    r = _overlay(insight_id, r)
    v10 = v10_fields({**r, "plain_action": plain_action})
    grp = None
    if v10["group_id"]:
        g = next((x for x in (_safe(_detail_groups) or []) if x["group_id"] == v10["group_id"]), None)  # optional title
        grp = {"group_id": v10["group_id"], "title": g.get("title") if g else None}
    return {
        "insight_id": r["insight_id"], "title": r["title"], "claim": r["claim"], "tag": r["tag"],
        "plain_summary": plain,
        "plain_summary_check": plain_check(plain, r["impact_usd"], period["impact_per_season_usd"] or r["impact_usd"]),
        "plain_action": plain_action,
        "next_step": v10["next_step"], "feasibility_score": v10["feasibility_score"],
        "feasibility_reason": (str(r.get("feasibility_reason") or "").strip() or None) if v10["feasibility_score"] else None,
        "idea_group": grp, "overlap_note": v10["overlap_note"],
        "group": GROUPS.get(r["tag"], "other"), "known_id": r["known_id"], "lever": r["lever"], "act_year": r["act_year"],
        "status": r["status"], "created_at": r["created_at"], "impact_usd": r["impact_usd"], "impact_pts": r["impact_pts"],
        **period,
        "n_skus": r["n_skus"], "confidence": r["confidence"], "kpi_basis": r["kpi_basis"],
        "verify_check": r["verify_check"], "why_non_obvious": r["why_non_obvious"],
        "caveats": {"flags": flags, "rule_flags": [x for x in rules if x.get("status") != "pass"],
                    "confounders": payload.get("confounders") or [], "licensed_note": payload.get("licensed_note") or None,
                    "story_note": payload.get("story_note") or None},
        "action": payload.get("action"), "owner_role": payload.get("owner_role"),
        "evidence": evidence(_j(r["evidence_json"], [])),
        "ledger": _ledger(r),
        "sizer": _math(lineage, sizer, r["impact_usd"], r["impact_pts"], stored_usd),
        "rules": rules,
        "role_reviews": _j(r["role_reviews"], {}),
        "review": _review(_j(r["reviewer_json"])),
        "lineage": {"view": lineage.get("view"), "method": lineage.get("method"), "sql": lineage.get("sql"),
                    "sql_params": lineage.get("sql_params"), "season_year": lineage.get("season_year"),
                    "filters": lineage.get("filters"), "params": lineage.get("params"), "top_skus": lineage.get("top_skus"),
                    "verified_at": lineage.get("verified_at")},
        "models": {"analyst": r["analyst_model"] or lineage.get("analyst_model"),
                   "reviewer": r["reviewer_model"] or lineage.get("reviewer_model")},
        "gate": {"verdict": r["gate_verdict"], "reason_codes": [c for c in (r["reason_codes"] or "").split(",") if c],
                 "revision_of": r["revision_of"], "received_at": r["received_at"]},
        "run": {"run_id": r["run_id"], "trace_id": r["trace_id"], "proposal_id": r["proposal_id"], "kind": r["run_kind"],
                "model": r["run_model"], "started_at": r["run_started_at"], "ended_at": r["run_ended_at"],
                "status": r["run_status"], "tool_calls": r["run_tool_calls"], "cost_usd": r["run_cost_usd"],
                "stop_reason": r["run_stop_reason"]},
        "verdicts": {**verdict_counts(insight_id, include_test).get(insight_id, {"total": 0, "by_disposition": {}, "last_at": None}),
                     "mine": mine},
        "whatif": _whatif_defaults(lineage),
        "peer": peer_summary(r, lineage),
        **({"compare": cmp} if (cmp := _safe(compare_summary, r, lineage)) else {}),
        "links": {"rows": f"/api/insights/{insight_id}/rows", "csv": f"/api/insights/{insight_id}/rows.csv",
                  "steps": f"/api/runs/{r['run_id']}/steps?insight_id={insight_id}",
                  "steps_all": f"/api/runs/{r['run_id']}/steps", "whatif": f"/api/insights/{insight_id}/whatif",
                  **({"peer_rows": f"/api/insights/{insight_id}/rows?side=peer",
                      "peer_csv": f"/api/insights/{insight_id}/rows.csv?side=peer",
                      "both_csv": f"/api/insights/{insight_id}/rows.csv?side=both"} if lineage.get("method") in PEER_METHODS else {})},
    }


# ------------------------------------------------------------------ SKU rows (stored lineage SQL, explore tier)
_cols: dict = {}
_cols_lock = threading.Lock()
ORDER_COLS = ("fixed_landed", "exposure_landed_diff_total", "cop_dollars", "whsl_rev", "units")


def _view_cols(view):
    with _cols_lock:
        if view in _cols:
            return _cols[view]
    _, rows = sql.fetch("explore", "SELECT LOWER(COLUMN_NAME) FROM INFORMATION_SCHEMA.COLUMNS "
                                   "WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION", (view,))
    cols = [x[0] for x in rows]
    with _cols_lock:
        _cols[view] = cols
    return cols


def _lineage_query(insight_id):
    r = get_row(insight_id)
    lin = _j(r["lineage_json"], {})
    stored, params = lin.get("sql"), list(lin.get("sql_params") or [])
    if not stored:
        raise HTTPException(409, detail={"code": "no_lineage_sql", "message": "This insight has no stored lineage SQL."})
    try:
        view, where = guard.split_lineage(stored)
    except guard.Rejected as e:
        raise HTTPException(409, detail={"code": "lineage_rejected", "message": str(e)}) from None
    if where.count("?") != len(params):
        raise HTTPException(409, detail={"code": "lineage_params", "message": "Stored parameters don't match the SQL."})
    return r, lin, stored, view, where, params


SORT_BY_MEASURE = {m: num for m, (num, _) in MEASURES.items()}  # rows sort by the $ the finding is sized on
SORT_BY_METHOD = {"fixed_cost_cut": ("fixed_landed", "fixed_total"), "variable_cost_cut": ("variable_landed", "var_cost"),
                  "per_unit_cut": ("units", "qty_latest"), "cos_gap_to_target": ("cop_dollars",)}


def _sort_col(lin: dict, cols) -> str | None:
    """The column the finding is sized on: gap_to_peer by its measure's $ numerator, cohort_sum by its column, ratio by
    its numerator, the cut methods by the cost they cut. Falls back to the largest cost-like column."""
    cols = set(cols)
    p, method = lin.get("params") or {}, lin.get("method")
    wanted = []
    if method in PEER_METHODS:
        wanted = [SORT_BY_MEASURE.get(p.get("measure"))]
    elif method == "cohort_sum":
        wanted = [str(p.get("column") or "").lower()]
    elif method == "ratio":
        wanted = [str(p.get("numerator") or "").lower()]
    else:
        wanted = list(SORT_BY_METHOD.get(method, ()))
    return next((c for c in wanted + list(ORDER_COLS) if c and c in cols), None)


def _gap_order(r, lin, view, side):
    """gap_to_peer finding side: each row's 'Above comparison' amount = numerator − peer rate × denominator (its share
    of the gap before `share`). The peer rate is the Sizer's stored float, inlined as a numeric literal."""
    if side != "finding" or lin.get("method") != "gap_to_peer":
        return None
    meas = (lin.get("params") or {}).get("measure")
    peer = (_j(r["sizer_json"], {}) or {}).get("peer_value")
    if meas not in MEASURES or not isinstance(peer, (int, float)):
        return None
    num, den = MEASURES[meas]
    if not {num, den} <= set(_view_cols(view)):
        return None
    return {"expr": f"(CAST([{num}] AS FLOAT) - {float(peer)!r} * CAST([{den}] AS FLOAT))", "numerator": num,
            "denominator": den, "peer_rate": float(peer)}


def _sort(r, lin, view, side):
    """(ORDER BY expression or column, `sort` object)."""
    g = _gap_order(r, lin, view, side)
    if g:
        return g["expr"], {"column": "above_comparison", "label": "Biggest gap first", "direction": "desc",
                           "numerator": g["numerator"], "denominator": g["denominator"], "peer_rate": g["peer_rate"],
                           "formula": f"{columns.meta(g['numerator'])['label']} − comparison rate × {columns.meta(g['denominator'])['label']}"}
    col = _sort_col(lin, _view_cols(view))
    return (f"CAST([{col}] AS FLOAT)" if col else None,
            {"column": col, "label": columns.meta(col)["label"], "direction": "desc"} if col else None)


def _rows_sql(view, where, cap, order_expr):
    cols = _view_cols(view)
    tie = ", [base_sku], [season_year]" if {"base_sku", "season_year"} <= set(cols) else ""
    ob = f"ORDER BY {order_expr} DESC{tie}" if order_expr else ("ORDER BY " + tie[2:] if tie else "")
    return guard.check_sql(f"SELECT TOP ({int(cap) + 1}) * FROM dbo.[{view}] WHERE {where} {ob}")


def _run_rows(view, where, params, cap, order):
    q = _rows_sql(view, where, cap, order)
    try:
        cols, rows = sql.fetch("explore", q, params, max_rows=cap + 1, timeout=config.ROWS_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001
        msg = str(e).split("]")[-1].strip()[:300]
        code = 504 if "timeout" in msg.lower() else 502
        raise HTTPException(code, detail={"code": "rows_failed", "message": msg}) from None
    return q, cols, rows[:cap], len(rows) > cap


# ------------------------------------------------------------------ filters: SQL + human labels
SCALAR_OPS = {"=", "!=", "<", "<=", ">", ">=", "like"}
OP_WORDS = {"=": "is", "!=": "is not", "<": "<", "<=": "≤", ">": ">", ">=": "≥", "in": "is one of", "not in": "is not one of",
            "between": "between", "is null": "is blank", "is not null": "is not blank", "like": "matches"}


def _fmt_value(col, v):
    if columns.is_flag(col) and v in (0, 1, "0", "1"):
        return "Yes" if str(v) == "1" else "No"
    return str(v)


def label_filter(f: dict) -> dict:
    col, op, v = str(f.get("col", "")), str(f.get("op", "")).lower(), f.get("value")
    name = columns.meta(col)["label"]
    if op in ("is null", "is not null"):
        text = f"{name} {OP_WORDS[op]}"
    elif op == "between" and isinstance(v, list) and len(v) == 2:
        text = f"{name} between {_fmt_value(col, v[0])} and {_fmt_value(col, v[1])}"
    elif op in ("in", "not in"):
        vals = v if isinstance(v, list) else [v]
        text = f"{name} {OP_WORDS[op]} " + ", ".join(_fmt_value(col, x) for x in vals)
    elif op == "like" and isinstance(v, str):
        s = v.strip("%")
        text = (f"{name} starts with {s}" if v.endswith("%") and not v.startswith("%") else
                f"{name} contains {s}" if v.startswith("%") and v.endswith("%") else f"{name} matches {v}")
    elif columns.is_flag(col) and op == "=":
        text = f"{name}: {_fmt_value(col, v)}"
    else:
        text = f"{name} {OP_WORDS.get(op, op)} {_fmt_value(col, v)}"
    return {"col": col, "op": op, "value": v, "label": text}


def _where_from(view, years, filters):
    """Same shape as the Sizer's cohort WHERE: season_year first, then each filter, every value parameterized."""
    cols = set(_view_cols(view))
    years = [int(y) for y in (years if isinstance(years, list) else [years])]
    parts, params = [f"[season_year] IN ({','.join('?' * len(years))})"], list(years)
    for f in filters or []:
        c, op, v = str(f.get("col", "")).lower(), str(f.get("op", "")).lower(), f.get("value")
        if c not in cols:
            raise HTTPException(409, detail={"code": "peer_filter_column", "message": f"{c} is not in {view}."})
        if op in ("is null", "is not null"):
            parts.append(f"[{c}] {op.upper()}")
        elif op in ("in", "not in"):
            vals = v if isinstance(v, list) else [v]
            parts.append(f"[{c}] {op.upper()} ({','.join('?' * len(vals))})")
            params += vals
        elif op == "between" and isinstance(v, list) and len(v) == 2:
            parts.append(f"[{c}] BETWEEN ? AND ?")
            params += v
        elif op in SCALAR_OPS:
            parts.append(f"[{c}] {'LIKE' if op == 'like' else op} ?")
            params.append(v)
        else:
            raise HTTPException(409, detail={"code": "peer_filter_op", "message": f"Unsupported filter op {op}."})
    return " AND ".join(parts), params


# ------------------------------------------------------------------ cohort sides (finding | peer)
GROUP_LABELS = {"finding": "Finding", "peer": "Compared with"}
RATE = {"cos": ("COS before tariffs", "pct"), "fixed_per_unit": ("Fixed cost per piece", "money_unit"),
        "variable_per_unit": ("Variable cost per piece", "money_unit"),
        "deco_per_step": ("Deco cost per step", "money_unit"), "deco_per_unit": ("Deco cost per piece", "money_unit"),
        "assy_per_unit": ("Assembly cost per piece", "money_unit"), "molding_per_unit": ("Molding cost per piece", "money_unit"),
        "quote_ohp_per_unit": ("Vendor overhead and profit per piece", "money_unit"),
        "pkg_per_unit": ("Packaging cost per piece", "money_unit"), "mold_per_unit": ("Mold cost per piece", "money_unit"),
        "mask_per_unit": ("Paint mask cost per piece", "money_unit"),
        "mold_per_part": ("Mold cost per part", "money_unit"), "molding_per_part": ("Molding cost per part", "money_unit"),
        "assy_per_step": ("Assembly cost per step", "money_unit"),
        "ohp_rate": ("Vendor overhead and profit markup", "pct"),
        "components_per_unit": ("Electronics and components cost per piece", "money_unit")}


def _side(insight_id: str, side: str):
    """(insight row, lineage, view, where, params). 'finding' is the stored lineage cohort; 'peer' is rebuilt from the
    stored peer_filters + season_year, gap_to_peer findings only."""
    if side not in ("finding", "peer"):
        raise HTTPException(422, detail={"code": "bad_side", "message": "side must be finding or peer."})
    r, lin, stored, view, where, params = _lineage_query(insight_id)
    if side == "finding":
        return r, lin, stored, view, where, params
    p = lin.get("params") or {}
    if lin.get("method") not in PEER_METHODS or not p.get("peer_filters"):
        raise HTTPException(409, detail={"code": "no_peer", "message": "Only gap-to-peer findings have a peer cohort."})
    pw, pp = _where_from(view, lin.get("season_year") or [], p["peer_filters"])
    return r, lin, None, view, pw, pp


def _rate(view, where, params, lin):
    """The gap_to_peer measure over one cohort: Σ numerator ÷ Σ denominator, as the Sizer computes the peer rate."""
    meas = (lin.get("params") or {}).get("measure")
    if lin.get("method") not in PEER_METHODS or meas not in MEASURES:
        return None, None
    num, den = MEASURES[meas]
    cols = set(_view_cols(view))
    for cov in _coverage_cols(meas):
        if cov in cols:
            where = f"({where}) AND [{cov}] = 1"
    units = ", SUM(CAST([units] AS FLOAT)) AS units" if "units" in cols and den != "units" else ""
    q = guard.check_sql(f"SELECT COUNT(*) AS n, SUM(CAST([{num}] AS FLOAT)) AS numerator, SUM(CAST([{den}] AS FLOAT)) AS denominator, "
                        f"SUM(CAST([{num}] AS FLOAT)) / NULLIF(SUM(CAST([{den}] AS FLOAT)), 0) AS rate{units} "
                        f"FROM dbo.[{view}] WHERE {where}")
    names, rr = sql.fetch("explore", q, params, max_rows=1, timeout=config.ROWS_TIMEOUT_S)
    v = dict(zip(names, rr[0])) if rr else {}
    label, kind = RATE.get(meas, (meas.replace("_", " ").capitalize(), "money_unit"))
    nl, dl = columns.meta(num)["label"], columns.meta(den)["label"]
    out = {"measure": meas, "rate": v.get("rate"), "rate_label": f"{label} ({nl} ÷ {dl})", "rate_kind": kind,
           "n_skus": v.get("n"), "units": v.get("units", v.get("denominator") if den == "units" else None),
           "numerator": {"column": num, "label": nl, "value": v.get("numerator")},
           "denominator": {"column": den, "label": dl, "value": v.get("denominator")}}
    return out, q


def peer_summary(r, lin) -> dict | None:
    """Detail `peer`: the comparison cohort behind a gap_to_peer finding, recomputed (not just the literal in the SQL).
    By-band findings have one comparison rate per band (detail `sizer.bands`), so no pooled rate is shown for them."""
    p = lin.get("params") or {}
    if lin.get("method") not in PEER_METHODS or not p.get("peer_filters") or not lin.get("view"):
        return None
    if lin.get("method") == "gap_to_peer_by_band":
        bb = _bands_block(lin, _j(r["sizer_json"], {}) or {})
        return {"filters": [label_filter(f) for f in p["peer_filters"]], "season_year": lin.get("season_year"),
                "by_band": True, "band_cols": (bb or {}).get("band_cols") or _band_cols(p), "n_skus": (bb or {}).get("peer_n"),
                "rows": f"/api/insights/{r['insight_id']}/rows?side=peer"}
    try:
        where, params = _where_from(lin["view"], lin.get("season_year") or [], p["peer_filters"])
        rate, q = _rate(lin["view"], where, params, lin)
    except HTTPException as e:
        return {"error": e.detail}
    if rate is None:
        return None
    stored = (_j(r["sizer_json"], {}) or {}).get("peer_value")
    return {"filters": [label_filter(f) for f in p["peer_filters"]], "season_year": lin.get("season_year"),
            "n_skus": rate["n_skus"], "units": rate["units"], "rate": rate["rate"], "rate_label": rate["rate_label"],
            "rate_kind": rate["rate_kind"], "numerator": rate["numerator"], "denominator": rate["denominator"],
            "stored_rate": stored,
            "reproduces": None if stored is None or rate["rate"] is None else abs(rate["rate"] - stored) <= 1e-9 + 1e-6 * abs(stored),
            "sql": q, "sql_params": params, "rows": f"/api/insights/{r['insight_id']}/rows?side=peer"}


def compare_summary(r, lin) -> dict | None:
    """Detail `compare` for ratio findings that single out one group with a 0/1 flag (e.g. magic_flag = 1): the other
    group is the same view, seasons and other filters with that flag flipped. Omitted unless that's well-defined."""
    if lin.get("method") != "ratio" or not lin.get("view"):
        return None
    p, filters = lin.get("params") or {}, lin.get("filters") or []
    flags = [i for i, f in enumerate(filters) if columns.is_flag(str(f.get("col", ""))) and str(f.get("op")) == "="
             and str(f.get("value")) in ("0", "1")]
    num, den = str(p.get("numerator") or "").lower(), str(p.get("denominator") or "").lower()
    view = lin["view"]
    cols = set(_view_cols(view))
    if len(flags) != 1 or num not in cols or den not in cols:
        return None
    flipped = [dict(f) for f in filters]
    k = flags[0]
    flipped[k]["value"] = 0 if str(flipped[k]["value"]) == "1" else 1
    where, params = _where_from(view, lin.get("season_year") or [], flipped)
    sums = [c for c in ("cop_dollars", "whsl_rev", "units") if c in cols]
    q = guard.check_sql(
        f"SELECT COUNT(*) AS n, SUM(CAST([{num}] AS FLOAT)) AS numerator, SUM(CAST([{den}] AS FLOAT)) AS denominator, "
        f"SUM(CAST([{num}] AS FLOAT)) / NULLIF(SUM(CAST([{den}] AS FLOAT)), 0) AS rate"
        + "".join(f", SUM(CAST([{c}] AS FLOAT)) AS [{c}]" for c in sums) + f" FROM dbo.[{view}] WHERE {where}")
    names, rr = sql.fetch("explore", q, params, max_rows=1, timeout=config.ROWS_TIMEOUT_S)
    v = dict(zip(names, rr[0])) if rr else {}
    if not v.get("n") or v.get("rate") is None:
        return None
    return {"filters": [label_filter(f) for f in flipped], "season_year": lin.get("season_year"), "n_skus": v["n"],
            "numerator": {"column": num, "label": columns.meta(num)["label"], "value": v["numerator"]},
            "denominator": {"column": den, "label": columns.meta(den)["label"], "value": v["denominator"]},
            "rate": v["rate"], "sums": {c: v.get(c) for c in ("cop_dollars", "whsl_rev", "units")},
            "sql": q, "sql_params": params}


_quotes = {"keys": None}


def _quote_keys():
    """(base_sku, season_year) pairs that have a vendor quote (dbo.fact_vendor_quote, explore tier)."""
    if _quotes["keys"] is None:
        try:
            _, rr = sql.fetch("explore", "SELECT DISTINCT base_sku, season_year FROM dbo.fact_vendor_quote")
            _quotes["keys"] = {(str(a).upper(), int(b)) for a, b in rr if a and b is not None}
        except Exception:  # noqa: BLE001
            _quotes["keys"] = set()
    return _quotes["keys"]


REVENUE_BASIS = {"tracker": "booked", "msrp_x_0.5_proxy": "estimated"}


def _basis(r, cols, data):
    """Per-row basis, only when one really exists:
    - quote-grounded findings (evidence cites fact_vendor_quote) whose rows match quoted SKU-years: quoted | estimated
    - views with revenue_basis: booked (COS tracker revenue) | estimated (2027 plan, MSRP x 0.5 x latest qty).
    `source_column` is the row column it replaces (dropped from `columns`, so the basis shows once)."""
    lc = [c.lower() for c in cols]
    if "fact_vendor_quote" in (r.get("evidence_json") or "") and {"base_sku", "season_year"} <= set(lc):
        keys, i_s, i_y = _quote_keys(), lc.index("base_sku"), lc.index("season_year")
        vals = ["quoted" if (str(x[i_s]).upper(), int(x[i_y] or 0)) in keys else "estimated" for x in data]
        if "quoted" in vals:
            return {"label": "Cost basis", "values": vals, "source_column": None,
                    "legend": {"quoted": "Vendor quote on file for this SKU-year (sample only, rule V1)",
                               "estimated": "COS tracker cost, no vendor quote on file"}}
    if "revenue_basis" in lc:
        i = lc.index("revenue_basis")
        return {"label": "Revenue basis", "values": [REVENUE_BASIS.get(x[i], x[i]) for x in data], "source_column": "revenue_basis",
                "legend": {"booked": "Booked wholesale revenue from the COS tracker",
                           "estimated": "2027 plan: MSRP x 0.5 x latest quantity (proxy)"}}
    return None


def _shape(cols, data, drop=()):
    """Drop hidden columns (and any column `basis` replaces), turn 0/1 flags into Yes/No, describe each column."""
    drop = set(columns.HIDDEN) | {d for d in drop if d}
    keep = [i for i, c in enumerate(cols) if c.lower() not in drop]
    flags = {i for i in keep if columns.is_flag(cols[i])}
    out_rows = [[("Yes" if x[i] in (1, True) else "No" if x[i] in (0, False) else x[i]) if i in flags else x[i]
                 for i in keep] for x in data]
    sample = {i: next((x[i] for x in data if x[i] is not None), None) for i in keep}
    meta = [columns.meta(cols[i], sample[i]) for i in keep]
    return meta, out_rows


def _totals(view, where, params, drop=()):
    cols = set(_view_cols(view))
    exprs, rules = [], {}
    for c in _view_cols(view):
        if c in columns.HIDDEN or c in drop:
            continue
        e, rule = columns.total_expr(c, cols)
        if e:
            exprs.append(f"{e} AS [{c}]")
            rules[c] = rule
    q = guard.check_sql(f"SELECT COUNT(*) AS [__rows]{''.join(', ' + e for e in exprs)} FROM dbo.[{view}] WHERE {where}")
    cnames, rr = sql.fetch("explore", q, params, max_rows=1, timeout=config.ROWS_TIMEOUT_S)
    vals = dict(zip(cnames, rr[0])) if rr else {}
    n = vals.pop("__rows", None)
    return {"rows": n, "values": vals, "method": rules,
            "note": "Computed over the full cohort in SQL, not just the rows returned."}


def _check_finding(r, stored, params):
    """Re-run the stored aggregate as-is: the number on the card should reproduce from its own lineage."""
    try:
        _, agg = sql.fetch("explore", guard.check_sql(stored), params, max_rows=1, timeout=config.ROWS_TIMEOUT_S)
        value, n = (agg[0][0], agg[0][1]) if agg and len(agg[0]) >= 2 else (None, None)
        rs = (_j(r["lineage_json"], {}) or {}).get("restated")
        stored_v = rs["value"] if isinstance(rs, dict) and rs.get("value") is not None else (_j(r["sizer_json"], {}) or {}).get("computed_value")
        return {"rerun_value": value, "rerun_n": n, "stored_value": stored_v,
                "reproduces": None if value is None or stored_v is None else abs(value - stored_v) <= max(1.0, 0.005 * abs(stored_v))}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e).split("]")[-1].strip()[:200]}


def rows(insight_id: str, limit: int | None = None, side: str = "finding") -> dict:
    r, lin, stored, view, where, params = _side(insight_id, side)
    cap = max(1, min(int(limit or config.ROWS_MAX), config.ROWS_MAX))
    order_expr, sort = _sort(r, lin, view, side)
    q, cols, data, truncated = _run_rows(view, where, params, cap, order_expr)
    lc = [c.lower() for c in cols]
    thumbs = None
    if "base_sku" in lc and "season_year" in lc:
        i_sku, i_year = lc.index("base_sku"), lc.index("season_year")
        thumbs = [f"/api/thumbs/256/{x[i_year]}/{x[i_sku]}.webp" if x[i_sku] and x[i_year] else None for x in data]
    basis = _basis(r, cols, data)
    drop = (basis or {}).get("source_column"),
    meta, shaped = _shape(cols, data, drop)
    try:
        totals = _totals(view, where, params, drop)
    except Exception as e:  # noqa: BLE001
        totals = {"rows": None, "values": {}, "method": {}, "error": str(e).split("]")[-1].strip()[:200]}
    try:
        rate, _ = _rate(view, where, params, lin)
    except Exception:  # noqa: BLE001
        rate = None
    if rate:
        totals["rate"] = rate
    total_rows = totals.get("rows")
    if side == "finding":
        check = _check_finding(r, stored, params)
    else:
        sp = (_j(r["sizer_json"], {}) or {}).get("peer_value")
        got = (rate or {}).get("rate")
        check = {"rate": got, "stored_peer_value": sp,
                 "reproduces": None if got is None or sp is None else abs(got - sp) <= 1e-9 + 1e-6 * abs(sp)}
    out = {"insight_id": insight_id, "side": side, "view": view, "columns": meta, "rows": shaped, "row_count": len(shaped),
           "total_rows": total_rows, "truncated": truncated,
           "truncation_note": (f"Showing the first {len(shaped):,} of {total_rows:,} rows"
                               + ((", biggest gap first" if sort["column"] == "above_comparison"
                                   else f", largest {sort['label'].lower()} first") if sort else "")
                               + ". The CSV has all rows." if truncated and total_rows else None),
           "totals": totals, "sort": sort, "limit": cap, "order_by": (sort or {}).get("column"), "thumbs": thumbs,
           "sql": q, "sql_params": params,
           "lineage_sql": stored, "check": check,
           "csv": f"/api/insights/{insight_id}/rows.csv" + ("?side=peer" if side == "peer" else ""),
           "label": ("Peer cohort rows, rebuilt from the stored peer filters and seasons, run read-only (explore tier)."
                     if side == "peer" else "Rows from the insight's stored lineage SQL, run read-only (explore tier).")}
    if side == "peer":
        out["filters"] = [label_filter(f) for f in (lin.get("params") or {}).get("peer_filters") or []]
    if basis:
        out["basis"] = {k: v for k, v in basis.items() if k != "source_column"}
    return out


def rows_csv(insight_id: str, side: str = "finding"):
    import csv, io
    if side not in ("finding", "peer", "both"):
        raise HTTPException(422, detail={"code": "bad_side", "message": "side must be finding, peer or both."})
    parts = []
    for s in (("finding", "peer") if side == "both" else (side,)):
        r, lin, _, view, where, params = _side(insight_id, s)
        order_expr, _ = _sort(r, lin, view, s)
        _, cols, data, truncated = _run_rows(view, where, params, config.CSV_MAX, order_expr)
        basis = _basis(r, cols, data)
        meta, shaped = _shape(cols, data, ((basis or {}).get("source_column"),))
        parts.append((s, meta, shaped, basis, truncated))
    labels = [m["label"] for m in parts[0][1]]
    basis_label = next((b["label"] for _, _, _, b, _ in parts if b), None)
    buf = io.StringIO()
    buf.write("\ufeff")  # Excel opens UTF-8 CSVs correctly with a BOM
    w = csv.writer(buf)
    w.writerow((["Group"] if side == "both" else []) + labels + ([basis_label] if basis_label else []))
    for s, _, shaped, basis, truncated in parts:
        for i, x in enumerate(shaped):
            w.writerow(([GROUP_LABELS[s]] if side == "both" else []) + x + ([basis["values"][i] if basis else ""] if basis_label else []))
        if truncated:
            w.writerow([f"# {s} rows truncated at {config.CSV_MAX:,}"])
    return buf.getvalue()


# ------------------------------------------------------------------ run steps
def _submit_match(steps_, proposal_id, titles, impact_usd=None):
    """Index of the submit_proposal step that produced this insight: proposal_id in the step, else the last accepted
    submission carrying the proposal (or insight) title, else the last accepted one with the same Sizer $."""
    subs = [(i, s) for i, s in enumerate(steps_) if s["tool"] == "submit_proposal"]
    for i, s in subs:
        if proposal_id and proposal_id in (s.get("detail") or "") + (s.get("summary") or ""):
            return i

    def accepted(s):
        return "accept" in ((s.get("detail") or "") + (s.get("summary") or "")[-30:]).lower()

    norm = [re.sub(r"\s+", " ", t or "").strip().lower()[:80] for t in titles]
    titled = [(i, s) for i, s in subs if any(t and t in re.sub(r"\s+", " ", s.get("summary") or "").lower() for t in norm)]
    acc = [i for i, s in titled if accepted(s)]
    if acc:
        return acc[-1]
    if titled:
        return titled[-1][0]
    if impact_usd is not None:
        for i, s in reversed(subs):
            d = _j(s.get("detail"), {})
            v = d.get("impact_usd") if isinstance(d, dict) else None
            if accepted(s) and isinstance(v, (int, float)) and abs(v - impact_usd) <= max(1.0, 1e-6 * abs(impact_usd)):
                return i
    return None


def _owns_ask_run(run_id: str, upn: str, trace_id: str | None = None) -> bool:
    """An Ask run belongs to the person who asked. Matched on run_id, or on the turn's trace id: a fast answer can be
    logged before its pilot.runs row lands, leaving ask_turns.run_id empty (ask.py resolves it by trace id too)."""
    from . import ask
    with ask._lock:
        live = [t for t in ask._turns.values() if t.get("run_id") == run_id or (trace_id and t.get("trace_id") == trace_id)]
    if live:
        return any(t["user_upn"] == upn for t in live)
    return bool(sql.one("app", "SELECT TOP 1 1 AS ok FROM pilot.ask_turns WHERE (run_id = ? OR (run_id IS NULL AND trace_id = ?)) "
                               "AND user_upn = ?", (run_id, trace_id or "", upn)))


def steps(run_id: str, insight_id: str | None = None, upn: str | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", run_id or ""):
        raise HTTPException(404, detail={"code": "not_found", "message": "No such run."})
    run = sql.one("app", "SELECT run_id, kind, analyst_model, started_at, ended_at, status, tool_calls, cost_usd, stop_reason, "
                         "trace_id FROM pilot.runs WHERE run_id = ?", (run_id,))
    if not run or (run.get("kind") == "ask" and not _owns_ask_run(run_id, upn or "", run.get("trace_id"))):
        # Insight runs are shared; an Ask run belongs to the person who asked.
        raise HTTPException(404, detail={"code": "not_found", "message": "No such run."})
    st = sql.dicts("app", "SELECT seq, at, tool, summary, detail, n_rows, ms FROM pilot.run_steps WHERE run_id = ? ORDER BY seq",
                   (run_id,))
    out = {"run": run, "steps": st, "count": len(st), "total_steps": len(st), "scoped": False, "insight_id": None,
           "note": None if st else "No steps recorded for this run yet."}
    if insight_id:
        ins = sql.one("app", "SELECT i.insight_id, i.run_id, i.proposal_id, i.title, i.impact_usd, p.title AS proposal_title "
                             "FROM pilot.insights i LEFT JOIN pilot.proposals p ON p.proposal_id = i.proposal_id "
                             "WHERE i.insight_id = ?", (insight_id,))
        if not ins:
            raise HTTPException(404, detail={"code": "not_found", "message": "No such insight."})
        if ins["run_id"] != run_id:
            raise HTTPException(422, detail={"code": "insight_not_in_run", "message": f"{insight_id} came from run {ins['run_id']}."})
        out["insight_id"] = insight_id
        k = _submit_match(st, ins["proposal_id"], [ins["proposal_title"], ins["title"]], ins["impact_usd"])
        if k is None:
            if st:
                out["note"] = "Couldn't find the submission for this insight in the run's steps; showing the whole run."
        else:
            out.update(steps=st[: k + 1], count=k + 1, scoped=True, matched_seq=st[k]["seq"])
    return out

# ------------------------------------------------------------------ What-If (Verifier `size`, gap_to_peer only)
def _whatif_defaults(lin: dict):
    if lin.get("method") not in PEER_METHODS:
        return {"available": False, "reason": "What-If is offered on gap-to-peer findings only."}
    p = lin.get("params") or {}
    return {"available": True, "defaults": {"share": p.get("share", 1), "measure": p.get("measure"),
                                            "season_year": lin.get("season_year"), "filters": lin.get("filters"),
                                            "peer_filters": p.get("peer_filters")},
            "adjustable": ["share", "measure", "season_year", "filters", "peer_filters"]}


def _filters(v, name):
    if v is None:
        return None
    if not isinstance(v, list) or len(v) > 16:
        raise HTTPException(422, detail={"code": "bad_whatif", "message": f"{name} must be a list of up to 16 filters."})
    out = []
    for f in v:
        if not isinstance(f, dict) or not isinstance(f.get("col"), str) or not isinstance(f.get("op"), str):
            raise HTTPException(422, detail={"code": "bad_whatif", "message": f"Each {name} entry needs col, op, value."})
        out.append({"col": f["col"], "op": f["op"], "value": f.get("value")})
    return out


def whatif(insight_id: str, body: dict) -> dict:
    r = get_row(insight_id)
    lin, base = _j(r["lineage_json"], {}), _j(r["sizer_json"], {}) or {}
    method = lin.get("method")
    if method not in PEER_METHODS:
        raise HTTPException(409, detail={"code": "whatif_unavailable", "message": "What-If is offered on gap-to-peer findings only."})
    p = dict(lin.get("params") or {})
    share = body.get("share", p.get("share", 1))
    try:
        share = float(share)
    except (TypeError, ValueError):
        share = -1
    if not 0 < share <= 1:
        raise HTTPException(422, detail={"code": "bad_whatif", "message": "share must be between 0 (exclusive) and 1."})
    measure = body.get("measure") or p.get("measure")
    if measure not in MEASURES:
        raise HTTPException(422, detail={"code": "bad_whatif", "message": f"measure must be one of {list(MEASURES)}."})
    years = body.get("season_year", lin.get("season_year"))
    years = [years] if isinstance(years, int) else years
    if not isinstance(years, list) or not years or not all(isinstance(y, int) and 2020 <= y <= 2035 for y in years):
        raise HTTPException(422, detail={"code": "bad_whatif", "message": "season_year must be a list of years."})
    # An explicit [] means "no filters"; only an omitted field falls back to the stored lineage.
    f_in, p_in = _filters(body.get("filters"), "filters"), _filters(body.get("peer_filters"), "peer_filters")
    filters = f_in if f_in is not None else (lin.get("filters") or [])
    peer = p_in if p_in is not None else (p.get("peer_filters") or [])
    params = {"measure": measure, "peer_filters": peer, "share": share}
    if method == "gap_to_peer_by_band":  # same bands and per-band peer minimum as the finding (QA's older ones: >= 3)
        params.update(band_cols=_band_cols(p), min_peer=p.get("min_peer") or 3)
    sizing = {"method": method, "cohort": {"view": lin.get("view"), "season_year": years, "filters": filters},
              "params": params, "claimed_value": 0}
    seed = telemetry.hex_id(f"whatif:{insight_id}:{json.dumps(sizing, sort_keys=True)}:{time.time_ns()}", 32)
    with telemetry.span("keepsakes.whatif", seed, seed[:16], attributes={"insight_id": insight_id}) as (_, tp):
        try:
            res = foundry.verifier("size", {"sizing": sizing}, traceparent=tp)
        except foundry.FoundryError as e:
            raise HTTPException(502, detail={"code": "verifier_unavailable", "message": e.message[:300]}) from None
    if res.get("status") != "ok":
        raise HTTPException(422, detail={"code": res.get("code") or "sizing_error", "message": res.get("error") or "Sizer error"})
    keep = ("kind", "computed_value", "n_skus", "impact_usd", "impact_pts", "cohort_whsl_rev", "peer_value", "peer_n", "peer_overlap",
            "top_skus", "view", "sql", "params", "band_coverage")
    out = {k: res.get(k) for k in keep}
    out["impact_usd"] = total_usd(res.get("impact_usd"), res.get("impact_basis"), years)
    bu = total_usd(base.get("impact_usd"), base.get("impact_basis"), lin.get("season_year"))
    rs = lin.get("restated") if isinstance(lin.get("restated"), dict) else None
    if rs and rs.get("value") is not None:  # QA restated the card after the Verifier sized it: compare with what the card shows
        base = {**base, "n_skus": rs.get("n_skus") or base.get("n_skus"), "peer_value": None,
                "peer_n": sum((rs.get("peer_n_by_band") or {}).values()) or base.get("peer_n")}
        bu = float(rs["value"])
    n_seasons = len(set(years))
    base_years = lin.get("season_year") or []
    base_years = base_years if isinstance(base_years, list) else [base_years]
    rl, rk = RATE.get(measure, (measure, None))
    return {"insight_id": insight_id, "inputs": {"share": share, "measure": measure, "season_year": years, "filters": filters,
                                                 "peer_filters": peer},
            "params": {"share": share, "measure": measure, "measure_label": rl, "measure_kind": rk,
                       "season_year": sorted(set(years)),
                       "filters": [label_filter(f) for f in filters], "peer_filters": [label_filter(f) for f in peer]},
            "result": out,
            "seasons": sorted(set(years)),
            "impact_per_season_usd": None if out.get("impact_usd") is None else out["impact_usd"] / n_seasons,
            "impact_per_season_label": "average per season",
            "baseline": {"impact_usd": bu, "impact_pts": base.get("impact_pts"), "n_skus": base.get("n_skus"),
                         "peer_value": base.get("peer_value"), "peer_n": base.get("peer_n"),
                         "seasons": sorted({int(y) for y in base_years}),
                         "impact_per_season_usd": None if bu is None or not base_years else bu / len(set(base_years))},
            "delta_usd": None if bu is None or out.get("impact_usd") is None else out["impact_usd"] - bu,
            "trace_id": seed, "label": "Deterministic Sizer what-if (no model). Estimate, not a verified insight."}
