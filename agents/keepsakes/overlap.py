"""Count-once notes and by-band pinning for published items (12/03).

Count-once notes: two live ideas (discovery / lead) that size the same pieces on the same cost line would be counted twice
if added up. Each item's dollars per piece come from its own Sizer SQL (the Sizer's SUM taken row by row, so they add back
to the item's figure), and two items are compared only when their cost lines can hold the same dollars
(verifier.same_cost_line: the same quote / PLM line, a family total and one of its lines, or COS). Members of the same
group (pilot.insight_groups, same money) are already shown together and aren't noted. The note goes in
pilot.insights.overlap_note: "Shares 12 pieces with the Mona packaging and Mona markup ideas (about $33K a season). Count once."

By-band pinning: a gap_to_peer_by_band item's cohort and peer filters are pinned (base_sku in ...) to the pieces the Sizer
actually uses (sized cohort rows, benchmarked peers), so the rows the app lists equal the count on the card. $ can't change.

Run by the Verifier when it publishes, by scripts/lead_checks.py when a lead is promoted, and by scripts/overlap_notes.py
after a hand restatement.
"""
import json
from datetime import datetime, timezone
from typing import Optional

from . import db, sizer
from .contracts import Sizing

SAVINGS = ("fixed_cost_cut", "variable_cost_cut", "per_unit_cut", "cos_gap_to_target", "gap_to_peer", "gap_to_peer_by_band")
NOTE_MAX = 300
MIN_USD_SEASON = 10_000  # a partner is named only when at least this much a season would be counted twice
TOTAL_LINES = {"variable": "variable", "fixed": "fixed"}  # family totals; "cos" holds every line


def _family(line: str) -> str:
    line = line or ""
    return "cos" if line == "cos" else ("fixed" if line.startswith("fixed") else "variable")


def _partners_on_piece(vals: dict, lines: dict) -> float:
    """$ the named partners claim on one piece without counting a family total and its own lines twice: within each family
    take the larger of the total and the sum of its lines; a COS partner holds every line, so take the larger of it and the
    families together."""
    fam = {}
    for b, v in vals.items():
        f, line = _family(lines.get(b, "")), lines.get(b, "")
        t = fam.setdefault(f, {"total": 0.0, "lines": 0.0})
        if line == "cos" or TOTAL_LINES.get(line) == f:
            t["total"] = max(t["total"], v)
        else:
            t["lines"] += v
    per = {f: max(t["total"], t["lines"]) for f, t in fam.items()}
    cos = per.pop("cos", 0.0)
    return max(cos, sum(per.values()))


def shared_dollars(own: dict, partners: dict, lines: Optional[dict] = None, min_usd: float = MIN_USD_SEASON):
    """What would be counted twice if this idea were added to its partners. Row terms are $ a season (callers divide each
    idea's row terms by its own number of seasons, so a two-season idea and a one-season partner compare like for like).
    Per shared piece (SKU-season) it's the smaller of this idea's $ and the partners' $ on that piece; negative row terms count
    as 0 (a piece below its benchmark is no saving to double count). A partner is named only if its own pairwise double count
    is >= min_usd a season. Returns (named partner ids, biggest first; pieces with a positive double count; $ a season, capped
    at this idea's own figure). `lines`: partner cost lines, so a family total and its own lines aren't summed on one piece."""
    pos = lambda v: max(0.0, float(v or 0))
    own_total = sum(float(v or 0) for v in own.values())
    if own_total <= 0:
        return [], 0, 0.0
    lines = lines or {}
    pair = {b: sum(min(pos(own[k]), pos(c[k])) for k in set(own) & set(c)) for b, c in partners.items()}
    named = sorted((b for b, v in pair.items() if v >= min_usd), key=lambda b: (-pair[b], b))
    per_piece = {}
    shared = set().union(*[set(partners[b]) for b in named]) & set(own) if named else set()
    for k in shared:
        other = _partners_on_piece({b: pos(partners[b].get(k)) for b in named if k in partners[b]}, lines)
        v = min(pos(own[k]), other)
        if v > 0:
            per_piece[k] = v
    return named, len(per_piece), min(sum(per_piece.values()), own_total)


def lineage_sizing(lin: dict) -> Optional[Sizing]:
    """The card's sizing (lineage: what the card shows, including QA restatements)."""
    if lin.get("method") not in SAVINGS or not lin.get("view"):
        return None
    params = {k: v for k, v in (lin.get("params") or {}).items() if k != "peer_by_band"}
    if lin["method"] == "gap_to_peer_by_band":
        params.setdefault("min_peer", 3)
    return Sizing.model_validate({"method": lin["method"], "params": params, "claimed_value": 0,
                                  "cohort": {"view": lin["view"], "season_year": lin.get("season_year") or [],
                                             "filters": lin.get("filters") or []}})


def contributions(s: Sizing) -> dict:
    """{(base_sku, season_year): $} for the rows the Sizer counts. The Sizer's value is a linear sum of row terms, so the
    row term is its expression with SUM(x) read as x; rows it leaves out (by-band rows without a benchmark) are NULL."""
    meta: dict = {}
    expr, kind = sizer._expr(s, meta)
    if kind != "usd":
        return {}
    row = expr.replace("SUM(", "(")
    where, params = sizer._where(s)
    _, rows = db.fetch("verifier", f"SELECT [base_sku], [season_year], {row} FROM dbo.[{s.cohort.view}] WHERE {where}", params)
    return {(r[0], int(r[1])): float(r[2]) for r in rows if r[2] is not None}


def cost_line(lin: dict) -> str:
    from .verifier import _bucket
    return _bucket(lin.get("method"), lin.get("params"))


def short_name(item: dict) -> str:
    """The idea's short name (pilot.insights.short_name), else the title up to its colon, at most 7 words."""
    n = (item.get("short_name") or "").strip()
    if n:
        return n
    t = (item.get("title") or "").split(":")[0].strip()
    words = t.split()
    return " ".join(words[:7]) if words else item.get("insight_id", "another")


def _usd(x: float) -> str:
    if x >= 999_500:
        return f"${x / 1e6:.1f}M"
    return f"${round(x / 1000):,.0f}K" if x >= 1000 else "under $1K"


def _names(names: list) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def note_text(n_pieces: int, names: list, usd_season: Optional[float]) -> str:
    money = f" (about {_usd(usd_season)} a season)" if usd_season and usd_season > 0 else ""
    for k in range(len(names), 0, -1):  # fit the column: list the biggest overlaps, then "and N other ideas"
        rest = len(names) - k
        tail = f" and {rest} other idea{'s' if rest > 1 else ''}" if rest else (" idea" if len(names) == 1 else " ideas")
        txt = f"Shares {n_pieces} piece{'s' if n_pieces != 1 else ''} with the {_names(names[:k]) if rest else _names(names)}{tail}{money}. Count once."
        if rest:
            txt = f"Shares {n_pieces} piece{'s' if n_pieces != 1 else ''} with the {', '.join(names[:k])}{tail}{money}. Count once."
        if len(txt) <= NOTE_MAX:
            return txt
    return f"Shares {n_pieces} pieces with {len(names)} other ideas{money}. Count once."[:NOTE_MAX]


def live_items(role="verifier") -> list:
    has_name = bool(db.fetch(role, "SELECT COL_LENGTH('pilot.insights', 'short_name')")[1][0][0])
    has_group = bool(db.fetch(role, "SELECT COL_LENGTH('pilot.insights', 'group_id')")[1][0][0])
    cols = "insight_id, tag, title, lineage_json, overlap_note" + (", short_name" if has_name else "") + (", group_id" if has_group else "")
    c, rows = db.fetch(role, f"SELECT {cols} FROM pilot.insights WHERE status <> 'rejected' AND tag IN ('discovery', 'lead')")
    out = []
    for r in rows:
        d = dict(zip(c, r))
        d["lineage"] = json.loads(d.pop("lineage_json") or "{}")
        out.append(d)
    return out


def compute_notes(items: list) -> dict:
    """{insight_id: {"note", "pieces", "usd_season", "with": [ids], "line"}} for every item (note None when nothing is shared)."""
    data = {}
    for it in items:
        lin = it["lineage"]
        s = lineage_sizing(lin)
        if s is None:
            continue
        try:
            c = contributions(s)
        except sizer.SizingError:
            continue
        data[it["insight_id"]] = {"item": it, "line": cost_line(lin), "n_seasons": len(set(s.cohort.season_year)) or 1}
        data[it["insight_id"]]["contrib"] = {k: v / data[it["insight_id"]]["n_seasons"] for k, v in c.items()}  # $ a season
    from .verifier import same_cost_line
    out = {}
    for a, A in data.items():
        partners = {}
        for b, B in data.items():
            if b == a or not same_cost_line(A["line"], B["line"]):
                continue
            ga, gb = A["item"].get("group_id"), B["item"].get("group_id")
            if ga and ga == gb:
                continue
            if set(A["contrib"]) & set(B["contrib"]):
                partners[b] = B["contrib"]
        order, pieces, usd = shared_dollars(A["contrib"], partners, {b: data[b]["line"] for b in partners})
        if not order or not pieces:
            out[a] = {"note": None, "pieces": 0, "usd_season": 0.0, "with": [], "line": A["line"]}
            continue
        names = list(dict.fromkeys(short_name(data[b]["item"]) for b in order))
        out[a] = {"note": note_text(pieces, names, usd), "pieces": pieces, "usd_season": usd, "with": order, "line": A["line"]}
    return out


def refresh_notes(by: str, trigger: str = "", role="verifier", dry=False) -> list:
    """Recompute every live item's count-once note; write the ones that changed, each with a log row. Returns the changes."""
    if not dry and not db.fetch(role, "SELECT OBJECT_ID('pilot.overlap_note_changes')")[1][0][0]:
        return []  # pilot_v13 not applied yet: nothing to write to (the code may deploy before the migration)
    items = live_items(role)
    notes = compute_notes(items)
    changes = []
    for it in items:
        new = (notes.get(it["insight_id"]) or {}).get("note")
        if notes.get(it["insight_id"]) is None or (new or None) == (it.get("overlap_note") or None):
            continue
        changes.append({"insight_id": it["insight_id"], "old": it.get("overlap_note"), "new": new,
                        **{k: notes[it["insight_id"]][k] for k in ("pieces", "usd_season", "with", "line")}})
        if dry:
            continue
        db.execute(role, "UPDATE pilot.insights SET overlap_note = ? WHERE insight_id = ?", (new, it["insight_id"]))
        db.execute(role, "INSERT INTO pilot.overlap_note_changes (by_upn, insight_id, old_note, new_note, trigger_id) VALUES (?,?,?,?,?)",
                   (by[:320], it["insight_id"], it.get("overlap_note"), new, (trigger or None) and trigger[:64]))
    return changes


# ------------------------------------------------------------------ by-band pinning
def pin_by_band(s: Sizing) -> Optional[dict]:
    """Pinned cohort / peer filters for a gap_to_peer_by_band sizing, its re-sized output (same $) and the pooled peer rate over
    the benchmarked peers. None for other methods."""
    if s.method != "gap_to_peer_by_band":
        return None
    z = sizer.size(s)
    keys = z["bands"]["band_cols"]
    ok = {tuple([c["band"]["season_year"]] + [c["band"][k] for k in keys]) for c in z["bands"]["cells"] if c["peer_rate"] is not None}
    meta: dict = {}
    sizer._expr(s, meta)
    ok |= set(meta["bands"]["rates"])  # every benchmarked band (cells are capped at 24 for display)
    cols = ", ".join(f"[{c}]" for c in ["base_sku", "season_year"] + keys)

    def pick(filters):
        where, params = sizer._where(s, filters=filters)
        _, rows = db.fetch("verifier", f"SELECT {cols} FROM dbo.[{s.cohort.view}] WHERE {where}", params)
        keep = {r[0] for r in rows if tuple(r[1:]) in ok}
        exact = all(tuple(r[1:]) in ok for r in rows if r[0] in keep)  # a SKU in a benchmarked band in one season only
        return sorted(keep), exact

    p = s.params or {}
    coh, ex_c = pick([f.model_dump() for f in s.cohort.filters])
    peer, ex_p = pick(p["peer_filters"])
    strip = lambda fs: [f for f in fs if not (str(f.get("col")).lower() == "base_sku" and str(f.get("op")).lower() == "in")]
    nf = strip([f.model_dump() for f in s.cohort.filters]) + [{"col": "base_sku", "op": "in", "value": coh}]
    npf = strip(p["peer_filters"]) + [{"col": "base_sku", "op": "in", "value": peer}]
    s2 = Sizing.model_validate({**s.model_dump(), "cohort": {**s.cohort.model_dump(), "filters": nf}, "params": {**p, "peer_filters": npf}})
    z2 = sizer.size(s2)
    if z["computed_value"] is None or abs((z2["computed_value"] or 0) - z["computed_value"]) > 1e-6 * max(1.0, abs(z["computed_value"])):
        raise ValueError(f"pinning changed the $: {z['computed_value']} -> {z2['computed_value']}")
    num, den = sizer._peer_measure(s2)
    where, params = sizer._where(s2, filters=npf)
    _, rr = db.fetch("verifier", f"SELECT {cols}, {num}, {den} FROM dbo.[{s.cohort.view}] WHERE {where}", params)
    rr = [r for r in rr if tuple(r[1:1 + len(keys) + 1]) in ok]  # benchmarked peer rows only (a SKU can be in one season's band only)
    sn, sd = sum(float(r[-2] or 0) for r in rr), sum(float(r[-1] or 0) for r in rr)
    rate, n = (sn / sd if sd else None), len(rr)
    return {"filters": nf, "peer_filters": npf, "sizing": s2, "sizer": z2, "peer_value": None if rate is None else float(rate),
            "peer_rows": int(n or 0), "cohort_skus": len(coh), "peer_skus": len(peer), "exact": ex_c and ex_p}


def pinned_lineage(lin: dict, pin: dict) -> dict:
    out = dict(lin)
    out["filters"], out["params"] = pin["filters"], {**(lin.get("params") or {}), "peer_filters": pin["peer_filters"]}
    out["sql"], out["sql_params"] = pin["sizer"]["sql"], pin["sizer"]["params"]
    out["pinned"] = {"at": datetime.now(timezone.utc).isoformat(), "cohort_skus": pin["cohort_skus"], "peer_skus": pin["peer_skus"],
                     "peer_rows": pin["peer_rows"], "exact": pin["exact"]}
    if isinstance(out.get("restated"), dict):
        out["restated"] = {**out["restated"], "n_skus": pin["sizer"]["n_skus"]}
    return out
