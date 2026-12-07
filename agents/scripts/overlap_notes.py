"""Count-once notes and by-band pinning for live items, run by hand (as the SQL Entra admin) after a restatement or backfill.

  python agents/scripts/overlap_notes.py refresh --by NAME [--trigger INSIGHT_ID] [--dry-run]
  python agents/scripts/overlap_notes.py pin INSIGHT_ID [...] --by NAME [--dry-run]
  python agents/scripts/overlap_notes.py names FILE.json --by NAME [--dry-run]

refresh  Recompute every live idea's count-once note (keepsakes/overlap.py: pieces and $ from each item's Sizer SQL, only
         between matching cost lines) and write the ones that changed, each logged in pilot.overlap_note_changes. The
         Verifier does this itself when it publishes and lead_checks.py when it promotes; run it after a hand restatement.
pin      Pin a gap_to_peer_by_band item's cohort and peer filters to the pieces the Sizer uses (sized cohort rows,
         benchmarked peers), so rows = count. $ must not change (checked). Lineage SQL regenerated through the Sizer; the
         proposal's sizer_json gets the pooled peer rate over the pinned peers. Logged in pilot.ledger_changes.
names    Set short names (and, for flat cuts, the cost line) from a JSON file {insight_id: {"short_name": "...",
         "cost_line": "var:ohp"}}, logged in pilot.ledger_changes. Then run refresh.
Needs pilot_v13.sql (short_name, overlap_note_changes) for names and refresh.
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from keepsakes import db, overlap  # noqa: E402

NOTE = "count-once notes / by-band pinning (scripts/overlap_notes.py)"


def audit(by, iid, field, old, new):
    db.execute("admin", "INSERT INTO pilot.ledger_changes (changed_by, entity, entity_id, field, old_value, new_value, sync_file) "
                        "VALUES (?, 'insight', ?, ?, ?, ?, ?)", (by[:320], iid, field[:32], None if old is None else str(old)[:4000],
                                                               None if new is None else str(new)[:4000], NOTE))


def refresh(by, trigger, dry):
    if not dry and not db.fetch("admin", "SELECT OBJECT_ID('pilot.overlap_note_changes')")[1][0][0]:
        raise SystemExit("pilot_v13.sql isn't applied (no pilot.overlap_note_changes); run agents/scripts/apply_sql.py first.")
    ch = overlap.refresh_notes(f"overlap_notes:{by}", trigger=trigger or "", role="admin", dry=dry)
    for c in ch:
        print(f"{c['insight_id']} [{c['line']}] {c['pieces']} pieces, ${c['usd_season']:,.0f} a season, with {c['with']}")
        print(f"   was: {c['old']}\n   now: {c['new']}")
    print(f"{len(ch)} note(s) {'would change' if dry else 'changed'}")
    return ch


def pin(iids, by, dry):
    for iid in iids:
        c, r = db.fetch("admin", "SELECT lineage_json, n_skus, proposal_id FROM pilot.insights WHERE insight_id = ?", (iid,))
        if not r:
            raise SystemExit(f"No insight {iid}")
        lin, n0, pid = json.loads(r[0][0]), r[0][1], r[0][2]
        s = overlap.lineage_sizing(lin)
        p = overlap.pin_by_band(s) if s else None
        if not p:
            print(iid, "not a by-band item; nothing to pin")
            continue
        new = overlap.pinned_lineage(lin, p)
        chk = db.fetch("admin", new["sql"], new["sql_params"])[1][0]
        print(f"{iid}: ${p['sizer']['computed_value']:,.2f} (unchanged), cohort {p['cohort_skus']} SKUs / {p['sizer']['n_skus']} sized rows, "
              f"peers {p['peer_skus']} SKUs / {p['peer_rows']} rows, pooled peer {p['peer_value']}, exact {p['exact']}, rerun {chk[:2]}")
        if dry:
            continue
        db.execute("admin", "UPDATE pilot.insights SET lineage_json = ?, n_skus = ? WHERE insight_id = ?",
                   (json.dumps(new, default=str), p["sizer"]["n_skus"], iid))
        audit(by, iid, "lineage_json.filters", f"{len(lin.get('filters') or [])} filters",
              f"cohort {p['cohort_skus']} sized SKUs, peers {p['peer_skus']} benchmarked")
        if n0 != p["sizer"]["n_skus"]:
            audit(by, iid, "n_skus", n0, p["sizer"]["n_skus"])
        sj = json.loads(db.fetch("admin", "SELECT sizer_json FROM pilot.proposals WHERE proposal_id = ?", (pid,))[1][0][0] or "{}")
        old = (sj.get("peer_value"), sj.get("peer_n"))
        sj.update(peer_value=p["peer_value"], peer_n=p["peer_rows"])
        db.execute("admin", "UPDATE pilot.proposals SET sizer_json = ? WHERE proposal_id = ?", (json.dumps(sj, default=str), pid))
        audit(by, iid, "sizer_json.peer_value/peer_n", old, (p["peer_value"], p["peer_rows"]))


def names(path, by, dry):
    from keepsakes.verifier import COST_LINES, flat_cut_line_ok
    spec = json.load(open(path, encoding="utf-8"))
    for iid, d in spec.items():
        if iid.startswith("_"):
            continue
        c, r = db.fetch("admin", "SELECT short_name, lineage_json FROM pilot.insights WHERE insight_id = ?", (iid,))
        if not r:
            print(iid, "not found; skipped")
            continue
        old_name, lin = r[0][0], json.loads(r[0][1] or "{}")
        if d.get("short_name") and d["short_name"] != old_name:
            print(f"{iid} short_name {old_name!r} -> {d['short_name']!r}")
            if not dry:
                db.execute("admin", "UPDATE pilot.insights SET short_name = ? WHERE insight_id = ?", (d["short_name"][:60], iid))
                audit(by, iid, "short_name", old_name, d["short_name"])
        cl = d.get("cost_line")
        if cl:
            if not flat_cut_line_ok(lin.get("method"), cl):
                raise SystemExit(f"{iid}: cost_line {cl} doesn't fit {lin.get('method')} (a flat cut's own family, never cos; "
                                 f"lines: {sorted(COST_LINES - {'cos'})})")
            old = (lin.get("params") or {}).get("cost_line")
            if old != cl:
                print(f"{iid} cost_line {old!r} -> {cl!r}")
                if not dry:
                    lin["params"] = {**(lin.get("params") or {}), "cost_line": cl}
                    db.execute("admin", "UPDATE pilot.insights SET lineage_json = ? WHERE insight_id = ?", (json.dumps(lin, default=str), iid))
                    audit(by, iid, "lineage_json.params.cost_line", old, cl)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("refresh"); r.add_argument("--by", required=True); r.add_argument("--trigger"); r.add_argument("--dry-run", action="store_true")
    p = sp.add_parser("pin"); p.add_argument("insight_ids", nargs="+"); p.add_argument("--by", required=True); p.add_argument("--dry-run", action="store_true")
    n = sp.add_parser("names"); n.add_argument("file"); n.add_argument("--by", required=True); n.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "refresh":
        refresh(a.by, a.trigger, a.dry_run)
    elif a.cmd == "pin":
        pin(a.insight_ids, a.by, a.dry_run)
    else:
        names(a.file, a.by, a.dry_run)


if __name__ == "__main__":
    main()
