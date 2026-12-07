"""Backfill the plain-English fields on pilot.insights for Drop 1 discoveries and leads (SQL admin identity):
  plain_summary (pilot_v6.sql) from plain_summaries_drop1.json: every dollar size must be within 3% of the Sizer's
    per-season figure or total (api/insights.py plain_check), or the row is skipped.
  plain_action (pilot_v8.sql) from plain_actions_drop1.json: one line, at most 200 characters.
Texts reviewed and approved 12/3.

    python agents/scripts/backfill_plain_text.py            # dry run: checks every text, writes nothing
    python agents/scripts/backfill_plain_text.py --apply    # writes rows whose field is still NULL
    python agents/scripts/backfill_plain_text.py --apply --force   # overwrites existing texts too
"""
import json, os, sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "web"))
from keepsakes import db  # noqa: E402
from api.insights import impact_period, plain_check, total_usd  # noqa: E402

FILES = {"plain_summary": "plain_summaries_drop1.json", "plain_action": "plain_actions_drop1.json"}


def check(field, text, row) -> str | None:
    """None when the text is fine, else why it's skipped."""
    if field == "plain_action":
        return None if len(text) <= 200 and "\n" not in text else f"too long or not one line ({len(text)} chars)"
    stored, _, years, method, basis = row
    years = json.loads(years) if years else None
    usd = total_usd(stored, basis, years)
    per = impact_period(years, method, usd)["impact_per_season_usd"] or usd
    chk = plain_check(text, usd, per)
    return None if chk["ok"] else f"{chk['mismatched']} not in {chk['allowed']}"


def main(apply: bool, force: bool) -> int:
    con = db.connection("admin")
    cur = con.cursor()
    bad = 0
    for field, name in FILES.items():
        texts = json.load(open(os.path.join(HERE, name), encoding="utf-8"))
        for iid, text in texts.items():
            cur.execute(f"SELECT i.impact_usd, i.{field}, JSON_QUERY(i.lineage_json, '$.season_year'), JSON_VALUE(i.lineage_json, '$.method'), "
                        "JSON_VALUE(p.sizer_json, '$.impact_basis') FROM pilot.insights i "
                        "LEFT JOIN pilot.proposals p ON p.proposal_id = i.proposal_id WHERE i.insight_id = ?", iid)
            row = cur.fetchone()
            if not row:
                print(f"{field} {iid}: not found")
                bad += 1
                continue
            why = check(field, text, row)
            if why:
                print(f"{field} {iid}: SKIP, {why}")
                bad += 1
                continue
            if row[1] and not force:
                print(f"{field} {iid}: has one already, kept")
                continue
            if apply:
                cur.execute(f"UPDATE pilot.insights SET {field} = ? WHERE insight_id = ?", text, iid)
            print(f"{field} {iid}: {'written' if apply else 'ok'}")
    if apply:
        con.commit()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv, "--force" in sys.argv))
