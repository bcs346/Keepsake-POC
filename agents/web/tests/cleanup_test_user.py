"""Delete what automated runs left behind under the test identity (*@keepsakes.invalid): Ask threads, turns, jobs,
shares, and all its feedback (verdicts, answer ratings, app notes, "What did we miss?"). Real accounts are never touched. Needs the SQL admin identity.

    python tests/cleanup_test_user.py          # dry run: counts only
    python tests/cleanup_test_user.py --apply
    python tests/cleanup_test_user.py --apply --keep conv-20261203-67d1660f32   # leave one thread (e.g. a shared link
                                                                                 # someone still has to check)
Threads listed in tests/out/keep_threads.txt (one id per line) are always kept too.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from keepsakes import db  # noqa: E402

LIKE = "%@keepsakes.invalid"
KEEP_FILE = os.path.join(os.path.dirname(__file__), "out", "keep_threads.txt")


def _keep(argv) -> list:
    ids = [argv[i + 1] for i, a in enumerate(argv) if a == "--keep" and i + 1 < len(argv)]
    if os.path.exists(KEEP_FILE):
        ids += [l.strip() for l in open(KEEP_FILE, encoding="utf-8") if l.strip()]
    return sorted(set(ids)) or ["-"]


def _convs(keep) -> str:
    not_kept = f"NOT IN ({', '.join('?' * len(keep))})"
    return (f"SELECT thread_id FROM pilot.ask_threads WHERE user_upn LIKE ? AND thread_id {not_kept} "
            f"UNION SELECT conversation_id FROM pilot.ask_turns WHERE user_upn LIKE ? AND conversation_id {not_kept} "
            f"UNION SELECT thread_id FROM pilot.ask_jobs WHERE user_upn LIKE ? AND thread_id {not_kept}")
STEPS = [("shares", "pilot.ask_thread_shares WHERE thread_id IN ({c})", True),
         ("feedback (verdicts, ratings, notes)", "pilot.feedback WHERE user_upn LIKE ?", False),
         ("ask jobs", "pilot.ask_jobs WHERE thread_id IN ({c})", True),
         ("turns", "pilot.ask_turns WHERE conversation_id IN ({c})", True),
         ("threads", "pilot.ask_threads WHERE thread_id IN ({c})", True)]


def main(apply: bool, keep: list) -> None:
    con = db.connection("admin")
    cur = con.cursor()
    for name, where, scoped in STEPS:
        args = ([LIKE] + keep) * 3 if scoped else [LIKE]
        cur.execute(("DELETE FROM " if apply else "SELECT COUNT(*) FROM ") + where.format(c=_convs(keep)), args)
        print(f"{name}: {cur.rowcount if apply else cur.fetchone()[0]}{' deleted' if apply else ''}")
    if apply:
        con.commit()


if __name__ == "__main__":
    keep = _keep(sys.argv)
    if keep != ["-"]:
        print("keeping", ", ".join(keep))
    main("--apply" in sys.argv, keep)
