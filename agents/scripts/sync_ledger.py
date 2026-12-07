"""Insight Ledger sync: Azure SQL (source of truth) <-> Keepsakes-Insight-Ledger.xlsx (Hallmark's working copy).

  python scripts/sync_ledger.py export [--out PATH] [--dry-run]
  python scripts/sync_ledger.py import PATH [--by NAME] [--dry-run] [--force]

Week-1 loop (no Graph automation): import the pilot team's edited copy from SharePoint first, then export a fresh one and upload it.
Export reads SQL, records every individual data ask in pilot.data_asks_raw (the tab shows them grouped), and
writes data/ledger/ (local, in-tenant; never under agents/). The previous export is kept in
data/ledger/history/. Import writes only the purple-header columns to pilot.ledger / pilot.data_asks and logs every
changed field in pilot.ledger_changes. It is all-or-nothing: any bad row (unknown ID, bad value, a row changed in SQL
after this file was exported) stops the import with nothing written. Rows deleted from the sheet are left alone in SQL.
Runs as the SQL Entra admin; nothing else writes these tables. Text is stripped and CRLF becomes LF; nothing else is altered.
"""
import argparse, datetime as dt, hashlib, importlib.util, json, os, re, shutil, sys
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

AGENTS = Path(__file__).resolve().parents[1]
ROOT = AGENTS.parent
sys.path.insert(0, str(AGENTS))
from keepsakes import db  # noqa: E402

DEFAULT_OUT = ROOT / "data" / "ledger" / "Keepsakes-Insight-Ledger.xlsx"
FORMAT = "ledger-v1"
TZ = ZoneInfo("America/Chicago")  # Hallmark, Kansas City
XL_MAX = 32767                    # Excel's per-cell text limit


def _app_config():
    """Disposition, role and test-user settings come from the web app so the Ledger and the app record the same ids."""
    spec = importlib.util.spec_from_file_location("ks_app_config", AGENTS / "web" / "api" / "config.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


APP = _app_config()
# The Ledger's Decision column holds only real calls; "Outside my expertise" (abstain) is a tester answer, not a decision.
DISPOSITIONS = {d["id"]: d["label"] for d in APP.DISPOSITIONS if d.get("ledger_tab")}
VERDICT_LABELS = {d["id"]: d["label"] for d in APP.DISPOSITIONS}
ABSTAIN = {d["id"] for d in APP.DISPOSITIONS if d.get("abstain")}
TAGS = getattr(APP, "ISSUE_LABELS", {})
DATA_ASK_DISPS = {d["id"] for d in APP.DISPOSITIONS if d.get("ledger_tab") == "Data Asks"}
CLOSING_DISPS = {d["id"] for d in APP.DISPOSITIONS if d.get("ledger_tab") == "Closed & Archive"}
# Earlier app ids (early contract-test rows) and words people may type, mapped onto the app's current ids.
DISP_ALIASES = {k: v for k, v in {"needs_check": "need_data", "needs a check first": "need_data", "not_useful": "drop",
                                  "not useful or wrong": "drop", "dropped": "drop", "pursue": "pursue"}.items()
                if v in DISPOSITIONS}
ROLES = getattr(APP, "ROLE_LABELS", None) or {r["id"]: r["label"] for r in APP.ROLES}  # includes pre-12/2 role ids
REASONS = {r["id"]: r["label"] for r in APP.REASONS}


def _role(v):
    """A tester's role for the Ledger: their own words when they picked Other."""
    role = v.get("user_role")
    if role == "other" and (v.get("role_other") or "").strip():
        return v["role_other"].strip()
    return ROLES.get(role, role or "no role")
STATUS = {"active": "Active", "closed": "Closed"}
ASK_STATUS = {"open": "Open", "in_progress": "In progress", "sent": "Sent", "not_available": "Not available",
              "not_needed": "Not needed"}
TYPES = {"discovery": "Discovery", "lead": "Lead, not verified", "rediscovery": "Already known"}
LEVERS = {"deco_steps": "Deco steps", "fixed_cost_amortization": "Fixed cost spread", "magic_tech": "Magic features",
          "run_size": "Run size", "tooling_reuse": "Tooling reuse", "vendor_country": "Vendor and country"}
LEDGER_FIELDS = ("status", "disposition", "owner", "next_step", "savings_usd", "learning_note")
ASK_FIELDS = ("ask_text", "status", "owner", "note")

PURPLE, LILAC, RULE, INK = "604099", "F0E9F5", "D9D9D9", "293035"


class Col:
    def __init__(self, header, key, editable=False, width=14, kind="text"):
        self.header, self.key, self.editable, self.width, self.kind = header, key, editable, width, kind


ACTIVE = [
    Col("ID", "id", width=15), Col("Finding", "title", width=48), Col("Type", "type", width=16),
    Col("Act in", "act_year", width=8, kind="int"), Col("Estimated $/yr", "impact_usd", width=14, kind="usd"),
    Col("Status", "status", True, 10), Col("Team decision", "disposition", True, 20), Col("Owner", "owner", True, 16),
    Col("Next step", "next_step", True, 36), Col("Savings booked $/yr", "savings_usd", True, 14, "usd"),
    Col("Learning note", "learning_note", True, 40),
    Col("SME verdicts", "verdicts", width=24), Col("Latest SME comment", "latest_comment", width=40),
    Col("What would verify it", "verify_check", width=44), Col("Lever", "lever", width=16),
    Col("Confidence", "confidence", width=11), Col("Added", "created_at", width=12, kind="date"),
    Col("Last changed", "last_changed", width=26)]
CLOSED = [
    Col("ID", "id", width=15), Col("Finding", "title", width=48), Col("Type", "type", width=16),
    Col("Act in", "act_year", width=8, kind="int"), Col("Estimated $/yr", "impact_usd", width=14, kind="usd"),
    Col("Status", "status", True, 10), Col("Team decision", "disposition", True, 20),
    Col("Learning note", "learning_note", True, 48), Col("Savings booked $/yr", "savings_usd", True, 14, "usd"),
    Col("Owner", "owner", True, 16), Col("Closed on", "closed_at", width=12, kind="date"),
    Col("SME verdicts", "verdicts", width=24), Col("Known as", "known_id", width=9), Col("Lever", "lever", width=16),
    Col("Added", "created_at", width=12, kind="date"), Col("Last changed", "last_changed", width=26)]
ASKS = [
    Col("Ask ID", "id", width=17), Col("Data ask", "ask_text", True, 60), Col("Status", "status", True, 13),
    Col("Owner", "owner", True, 16), Col("Notes", "note", True, 40), Col("For", "for", width=40),
    Col("Asked by", "source", width=26), Col("What the agents asked", "details", width=70),
    Col("First asked", "first_seen_at", width=12, kind="date"),
    Col("Last changed", "last_changed", width=26)]
TABS = {"Active": ACTIVE, "Closed & Archive": CLOSED, "Data Asks": ASKS}

HOW_TO = [
    "1. In the weekly meeting, go down the Active tab and fill in the purple columns: status, team decision, owner and "
    "next step.",
    "2. When an item is done or dropped, set Status to Closed, add any savings booked, and write a learning note on why. "
    "It moves to Closed & Archive at the next sync. The agents read that tab before every hunt, so they won't bring it back.",
    "3. Data Asks lists the data the agents say would firm up a finding. Put a name on the ones you'll go get. To add "
    "your own, use a blank row and leave Ask ID empty.",
]


class LedgerError(Exception):
    pass


# ---------------------------------------------------------------- reading SQL

def _rows(sql, params=()):
    cols, rows = db.fetch("admin", sql, params)
    return [dict(zip(cols, r)) for r in rows]


def _clean(v):
    """Text as stored and compared: CRLF -> LF, stripped, '' -> None."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (dt.datetime, dt.date)):
        v = v.strftime("%Y-%m-%d")
    s = str(v).replace("\r\n", "\n").replace("\r", "\n").strip()
    return s or None


def _norm(text):
    return re.sub(r"[^a-z0-9$%]+", " ", text.lower()).strip()


def _sha(s, n):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


def parse_data_asks(summary):
    """Bullets under the last 'DATA ASKS' heading of a hunt's FINAL SUMMARY."""
    if not summary:
        return []
    heads = list(re.finditer(r"(?im)^[\s#*_>]*DATA ASKS\b[^\n]*$", summary))
    if not heads:
        return []
    out, cur = [], None
    for line in summary[heads[-1].end():].splitlines():
        s = line.strip().replace("**", "").replace("__", "")
        b = re.match(r"^(?:[-*\u2022]|\d+[.)])\s+(.*)$", s)
        if b:
            cur = b.group(1).strip()
            out.append(cur)
        elif not s:
            cur = None if out else cur
        elif out and cur is not None and not re.match(r"^(#|[A-Z][A-Z ]{3,}:?$)", s):
            out[-1] = f"{out[-1]} {s}"
            cur = out[-1]
        elif out:
            break
    out = [a for a in (x.strip() for x in out) if a and _norm(a) not in ("none", "n a", "na")]
    tail = summary.rstrip()
    if out and _norm(tail).endswith(_norm(out[-1])[-20:]) and not re.search(r"[.!?)\]]$", tail):
        out[-1] += " [cut off: the saved hunt summary ends here]"
    return out


def _words(text):
    return {w for w in _norm(text).split() if len(w) > 2 and w not in ("the", "and", "for", "with", "this", "that")}


def _same_ask(a, b, threshold=0.75):
    """Near-identical wording (e.g. a lead's check repeated in a hunt's DATA ASKS) counts as one ask."""
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= threshold


def load_state():
    # SQL's clock, read before the data: updated_at is SYSUTCDATETIME(), so conflict checks must compare like with like.
    db_now = db.fetch("admin", "SELECT SYSUTCDATETIME()")[1][0][0]
    ins = {r["insight_id"]: r for r in _rows("SELECT * FROM pilot.v_ledger")}
    raw = {r["insight_id"]: r for r in _rows("SELECT * FROM pilot.ledger")}
    verdicts = _rows("""WITH v AS (
        SELECT feedback_id, insight_id, user_upn, user_name, user_role, role_other, disposition, reasons, issues, comment, created_at,
               ROW_NUMBER() OVER (PARTITION BY insight_id, user_upn ORDER BY created_at DESC) AS rn
        FROM pilot.feedback WHERE kind = 'verdict' AND insight_id IS NOT NULL AND user_upn NOT LIKE ?)
        SELECT * FROM v WHERE rn = 1 ORDER BY created_at""", ("%" + APP.TEST_UPN_SUFFIX,))
    by_ins = {}
    for v in verdicts:
        by_ins.setdefault(v["insight_id"], []).append(v)
    runs = _rows("SELECT run_id, COALESCE(ended_at, started_at) AS at, summary FROM pilot.runs WHERE kind = 'hunt' AND summary LIKE '%DATA ASKS%' "
                 "ORDER BY started_at")
    levers = {}
    for r in _rows("SELECT DISTINCT run_id, lever FROM pilot.proposals WHERE lever IS NOT NULL"):
        levers.setdefault(r["run_id"], []).append(LEVERS.get(r["lever"], r["lever"]))
    stored = {r["ask_id"]: r for r in _rows("SELECT * FROM pilot.data_asks")}
    everything = _rows("SELECT insight_id, run_id, status, impact_usd FROM pilot.insights")
    hidden = {r[0] for r in db.fetch("admin", "SELECT insight_id FROM pilot.insights WHERE insight_id NOT IN "
                                         "(SELECT insight_id FROM pilot.v_ledger)")[1]}  # retired by our QA, unseen
    asks, raw_asks = _asks(ins, runs, levers, verdicts, stored, everything)
    return {"insights": ins, "raw": raw, "verdicts": by_ins, "asks": asks, "raw_asks": raw_asks,
            "hidden": hidden,
            "db_now": db_now.replace(tzinfo=dt.timezone.utc)}


# Hunt DATA ASKS are grouped into one row per topic. First match wins, so the order matters. Wording is the row text.
TOPICS = [
    ("licensor", "Licensor rules: approved factories by property, art-approval notes on required detail, and any caps "
                 "on quantity", r"^\W*(?:\w+\W+){0,3}(?:licensor|approved factor)"),  # the ask is *about* licensor rules
    ("supply", "Supplier codes for 2026-27, landed freight by country of origin, and 2028 vendor capacity",
     r"supplier codes|landed freight|freight by|capacity for 2028|2028 capacity"),
    ("concepts", "The 2028 concept and slot list: what's still open or changeable, with price, units and licensing",
     r"2028 concept list|concept ids|slot list|still changeable|changeable in 2028"),
    ("history", "Sell-through, customer research, and the reasons behind past calls (KC rejections, COS targets)",
     r"sell-through|customer research|reason(?:ing)? behind|\bkc\b"),
    ("other_quotes", "Paired quotes for other changes: run size, setup charges, packaging, alternate factories or countries",
     r"landed-cost quotes|setup-charge|re-quotes at|paired china and vietnam|alternate-factory|pad printing|packaging type|run size"),
    ("sl_th", "Paired Sri Lanka and Thailand quotes on the same quote form, compared line by "
              "line, for 2028 figure concepts", r"(sri lanka|\bmn\b).{0,250}(thailand|\bff\b|forward freeland)|\bff re-?quotes?"),
    ("features", "Cost breakdowns for motion, light, sound and battery features (bill of materials per piece), ideally "
                 "from one vendor", r"\bmotion\b|movement|\blight|\blit\b|\bled\b|sound|audio|batter|grommet|speaker"),
    ("deco_parts", "Deco step counts and part counts per SKU from cost sheets, PLM or engineering (today they're "
                   "estimated from photos)", r"step counts|part counts"),
    ("tooling", "Itemized mold, mask and tooling quotes for named sculpts, including from a second Thailand vendor",
     r"\bmasks?\b|mask-set|paint-mask|tampo|\bmolds?\b|mold-|tooling|cost breakdown|itemi[sz]ed|print plates|"
     r"thailand vendors|beyond forward freeland|other than forward freeland"),
    ("volumes", "Current-year volumes by SKU", r"volumes?\b"),
    ("duty", "Duty and tariff rates by country of origin", r"\bduty\b|tariff rates"),
    ("quality", "Quality data by vendor (defects, returns)", r"quality data|defect|returns"),
    ("other_quotes", None, r"quote"),
]
TOPIC_TEXT = {k: t for k, t, _ in TOPICS if t}
OTHER_TOPIC = ("other", "Other data the hunts asked for")
SKU_RE = re.compile(r"\bQ[A-Z]{2}\d{4}\b")
K_RE = re.compile(r"\$(\d+(?:\.\d+)?)K\b", re.I)


def topic_of(text):
    t = text.lower()
    return next((k for k, _, rx in TOPICS if re.search(rx, t, re.S)), OTHER_TOPIC[0])


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _asks(ins, runs, levers, verdicts, stored, everything):
    """One Data Asks row per feed lead's check, per 'Need more data' verdict, and per hunt topic. Returns (rows, raw):
    raw is every individual ask with the row it was folded into (or why it was skipped), saved to pilot.data_asks_raw."""
    rows, raw = {}, []

    def row(ask_id, kind, text, insight_id, when):
        r = rows.get(ask_id)
        if r is None:
            r = rows[ask_id] = {"ask_id": ask_id, "source_kind": kind, "source_ids": [], "insight_id": insight_id,
                                "source_text": text, "first_seen_at": when, "details": [], "hunts": set(), "checks": 0,
                                "smes": []}
        if when and (r["first_seen_at"] is None or when < r["first_seen_at"]):
            r["first_seen_at"] = when
        return r

    def fold(r, raw_id, text):
        if raw_id not in r["source_ids"]:
            r["source_ids"].append(raw_id)
        if not any(_norm(d) == _norm(text) for d in r["details"]):
            r["details"].append(text)

    def note(kind, source_id, insight_id, text, when, ask_id, topic, skipped=None):
        raw_id = "dr-" + _sha(f"{source_id}|{_norm(text)}", 12)
        raw.append({"raw_id": raw_id, "ask_id": ask_id, "source_kind": kind, "source_id": source_id,
                    "insight_id": insight_id, "raw_text": text, "topic": topic, "skipped_reason": skipped,
                    "first_seen_at": when})
        return raw_id

    # 1. Feed leads (still active): their check is the most important ask, one row each.
    leads = {i["insight_id"]: i for i in ins.values()
             if i["tag"] == "lead" and i["ledger_status"] == "active" and _clean(i["verify_check"])}
    for iid, i in sorted(leads.items(), key=lambda kv: kv[1]["created_at"]):
        text = _clean(i["verify_check"])
        r = row("da-lead-" + iid, "lead", text, iid, i["created_at"])
        fold(r, note("lead", iid, iid, text, i["created_at"], r["ask_id"], "lead"), text)
    lead_keys = {iid: ({k for k, _, rx in TOPICS if re.search(rx, i["verify_check"].lower(), re.S)},
                       set(SKU_RE.findall(i["verify_check"])), _clean(i["verify_check"]),
                       round((i["impact_usd"] or 0) / 1000)) for iid, i in leads.items()}

    def lead_for(text):
        """A hunt ask joins a lead's row if it repeats the check, cites the lead's $, or asks the same kind of thing
        about 2+ of the same SKUs."""
        t, skus, ks = topic_of(text), set(SKU_RE.findall(text)), {round(float(k)) for k in K_RE.findall(text)}
        return next((iid for iid, (lt, ls, lx, lk) in lead_keys.items()
                     if _same_ask(lx, text) or (lk and lk in ks) or (t in lt and len(ls & skus) >= 2)), None)

    # 2. "Need more data" verdicts, as they arrive.
    for v in verdicts:
        if DISP_ALIASES.get(v["disposition"], v["disposition"]) not in DATA_ASK_DISPS:
            continue
        text = _clean(v["comment"])
        if not text:  # no "why" typed: the reason chips plus the finding still say what data is missing
            try:
                chips = [REASONS.get(x, x) for x in json.loads(v["reasons"] or "[]") if x != "something_else"]
            except (TypeError, ValueError):
                chips = []
            title = (ins.get(v["insight_id"]) or {}).get("title") or v["insight_id"]
            text = f'More data for "{title}": {", ".join(chips) if chips else "no detail given yet"}'
        r = row("da-v-" + _sha(f"{v['insight_id']}|{_norm(text)}", 12), "verdict", text, v["insight_id"], v["created_at"])
        r["smes"].append(f"{v['user_name'] or v['user_upn']} ({_role(v)})")
        fold(r, note("verdict", v["feedback_id"], v["insight_id"], text, v["created_at"], r["ask_id"], "verdict"), text)

    # 3. Hunt DATA ASKS and the checks on discoveries, grouped by topic. Skip asks that only concern retired findings.
    visible = set(ins)
    by_run = {}
    for i in everything:
        by_run.setdefault(i["run_id"], []).append(i)
    k_owner = {}
    for i in everything:
        if i["impact_usd"]:
            k_owner.setdefault(round(i["impact_usd"] / 1000), set()).add(i["insight_id"])

    def retired_only(text, run_id):
        cited = {iid for k in K_RE.findall(text) for iid in k_owner.get(round(float(k)), ())}
        if cited:
            return not (cited & visible)
        mine = by_run.get(run_id, [])
        return bool(mine) and not any(i["insight_id"] in visible for i in mine)

    cands = [(i["created_at"], "check", i["insight_id"], i["insight_id"], _clean(i["verify_check"]))
             for i in ins.values() if i["insight_id"] not in leads and _clean(i["verify_check"])]
    for r_ in runs:
        cands += [(r_["at"], "hunt", r_["run_id"], None, text) for text in parse_data_asks(r_["summary"])]
    for when, kind, src, iid, text in sorted(cands, key=lambda c: c[0]):
        if kind == "hunt" and retired_only(text, src):
            note(kind, src, iid, text, when, None, topic_of(text), "only about a retired finding")
            continue
        lead = lead_for(text)
        if lead:
            r = rows["da-lead-" + lead]
            topic = "lead"
        else:
            topic = topic_of(text)
            r = row("da-t-" + topic, "topic", TOPIC_TEXT.get(topic, OTHER_TOPIC[1]), None, when)
        if kind == "hunt":
            r["hunts"].add(src)
        else:
            r["checks"] += 1
        fold(r, note(kind, src, iid, text, when, r["ask_id"], topic), text)

    out = {}
    for r in rows.values():
        if r["source_kind"] == "lead":
            asked = "Verifies a lead" + (f"; raised by {_plural(len(r['hunts']), 'hunt')}" if r["hunts"] else "")
        elif r["source_kind"] == "verdict":
            asked = "SME: " + ", ".join(dict.fromkeys(r["smes"]))
        else:
            parts = ([f"Raised by {_plural(len(r['hunts']), 'hunt')}"] if r["hunts"] else []) + \
                    ([f"{_plural(r['checks'], 'finding check')}"] if r["checks"] else [])
            asked = ", plus ".join(parts)
        s = stored.get(r["ask_id"])
        out[r["ask_id"]] = {**r, "hunts": sorted(r["hunts"]), "asked_by": asked, "stored": s,
                            "ask_text": (s and s["ask_text"]) or r["source_text"], "status": s["status"] if s else "open",
                            "owner": s and s["owner"], "note": s and s["note"],
                            "updated_by": s and s["updated_by"], "updated_at": s and s["updated_at"]}
    for aid, s in stored.items():
        if aid not in out:  # asks Hallmark added, or rows whose source has gone (e.g. the lead was closed)
            out[aid] = {"ask_id": aid, "source_kind": s["source_kind"], "source_ids": json.loads(s["source_ids"] or "[]"),
                        "asked_by": "Hallmark" if s["source_kind"] == "hallmark" else "Agent (no longer raised)",
                        "details": [], "insight_id": s["insight_id"], "source_text": s["source_text"],
                        "first_seen_at": s["first_seen_at"], "stored": s, "ask_text": s["ask_text"] or s["source_text"],
                        "status": s["status"], "owner": s["owner"], "note": s["note"], "updated_by": s["updated_by"],
                        "updated_at": s["updated_at"]}
    return out, raw


def save_raw(raw):
    """Keep every individual ask in SQL (pilot.data_asks_raw) so grouping never loses one. Insert new, update mapping."""
    have = {r[0]: r[1:] for r in db.fetch("admin", "SELECT raw_id, ask_id, topic, skipped_reason FROM pilot.data_asks_raw")[1]}
    n = 0
    for r in {x["raw_id"]: x for x in raw}.values():
        cur = have.get(r["raw_id"])
        if cur is None:
            db.execute("admin", "INSERT INTO pilot.data_asks_raw (raw_id, ask_id, source_kind, source_id, insight_id, "
                                "raw_text, topic, skipped_reason, first_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (r["raw_id"], r["ask_id"], r["source_kind"], r["source_id"], r["insight_id"], r["raw_text"],
                        r["topic"], r["skipped_reason"], r["first_seen_at"]))
            n += 1
        elif list(cur) != [r["ask_id"], r["topic"], r["skipped_reason"]]:
            db.execute("admin", "UPDATE pilot.data_asks_raw SET ask_id = ?, topic = ?, skipped_reason = ?, "
                                "updated_at = SYSUTCDATETIME() WHERE raw_id = ?",
                       (r["ask_id"], r["topic"], r["skipped_reason"], r["raw_id"]))
            n += 1
    return n


# ---------------------------------------------------------------- export

def _when(t):
    return t.replace(tzinfo=dt.timezone.utc).astimezone(TZ) if t else None


def _clock(t):
    return f"{_when(t):%I:%M %p}".lstrip("0")


def _day(t):
    t = _when(t)
    return f"{t:%b} {t.day}"


def _last_changed(by, at):
    return f"{_day(at)}, {_when(at):%Y} {_clock(at)} by {by}" if at else None


def _verdict_text(vs):
    if not vs:
        return None, None
    c = Counter(VERDICT_LABELS.get(DISP_ALIASES.get(v["disposition"], v["disposition"]), v["disposition"]) for v in vs)
    calls = [v for v in vs if v["disposition"] not in ABSTAIN]
    last = (calls or vs)[-1]  # the newest real call; an "Outside my expertise" only if that's all there is
    who = f"{last['user_name'] or last['user_upn']} ({_role(last)})"
    disp = VERDICT_LABELS.get(DISP_ALIASES.get(last["disposition"], last["disposition"]), last["disposition"])
    try:
        chips = [REASONS.get(x, x) for x in json.loads(last["reasons"] or "[]")]
        chips += [TAGS.get(x, x) for x in json.loads(last.get("issues") or "[]")]
    except (TypeError, ValueError):
        chips = []
    latest = (f"{disp}, {who}, {_day(last['created_at'])}" + (f" ({', '.join(chips)})" if chips else "")
              + (f": {_clean(last['comment'])}" if _clean(last["comment"]) else ""))
    return "; ".join(f"{k}: {n}" for k, n in c.most_common()), latest


def records(state):
    ins_recs = []
    for i in state["insights"].values():
        verdicts, latest = _verdict_text(state["verdicts"].get(i["insight_id"]))
        ins_recs.append({
            "id": i["insight_id"], "title": i["title"], "type": TYPES.get(i["tag"], i["tag"]), "tag": i["tag"],
            "act_year": i["act_year"], "impact_usd": i["impact_usd"], "known_id": i["known_id"],
            "status": STATUS.get(i["ledger_status"], i["ledger_status"]), "_status": i["ledger_status"],
            "disposition": DISPOSITIONS.get(i["disposition"], i["disposition"]), "_disposition": i["disposition"],
            "owner": i["owner"], "next_step": i["next_step"], "savings_usd": i["savings_usd"],
            "learning_note": i["learning_note"], "verdicts": verdicts, "latest_comment": latest,
            "verify_check": i["verify_check"], "lever": LEVERS.get(i["lever"], i["lever"]), "confidence": i["confidence"],
            "created_at": _when(i["created_at"]), "closed_at": _when(i["closed_at"]),
            "last_changed": _last_changed(i["updated_by"], i["updated_at"])})
    ask_recs = []
    for a in state["asks"].values():
        ins = state["insights"].get(a["insight_id"]) if a["insight_id"] else None
        ask_recs.append({
            "id": a["ask_id"], "ask_text": a["ask_text"], "status": ASK_STATUS.get(a["status"], a["status"]),
            "_status": a["status"], "_kind": a["source_kind"], "_n": len(a.get("hunts") or []),
            "owner": a["owner"], "note": a["note"],
            "for": ins["title"] if ins else ("Whole line (hunt summaries)" if a["source_kind"] == "topic" else None),
            "source": a["asked_by"], "details": "\n".join(f"- {d}" for d in a["details"]) or None,
            "first_seen_at": _when(a["first_seen_at"]),
            "last_changed": _last_changed(a["updated_by"], a["updated_at"])})
    return ins_recs, ask_recs


def _style_sheet(ws, cols, n_rows, extra_blank=0):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    thin = Side(style="thin", color=RULE)
    for j, c in enumerate(cols, 1):
        h = ws.cell(row=1, column=j)
        h.font = Font(bold=True, color="FFFFFF" if c.editable else INK)
        h.fill = PatternFill("solid", fgColor=PURPLE if c.editable else RULE)
        h.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(j)].width = c.width
        for r in range(2, n_rows + 2 + extra_blank):
            cell = ws.cell(row=r, column=j)
            cell.alignment = Alignment(wrap_text=c.width >= 24, vertical="top")
            cell.border = Border(bottom=thin)
            if c.editable:
                cell.fill = PatternFill("solid", fgColor=LILAC)
            if c.kind == "usd":
                cell.number_format = '"$"#,##0'
            elif c.kind == "date":
                cell.number_format = "mmm d, yyyy"
            elif c.editable:
                cell.number_format = "@"  # keep typed dates and numbers as text in notes
    ws.freeze_panes = "C2"
    ws.row_dimensions[1].height = 32
    last = n_rows + 1 + extra_blank
    if n_rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{n_rows + 1}"
    lists = {"status": ",".join(STATUS.values()), "disposition": ",".join(DISPOSITIONS.values())}
    if cols is ASKS:
        lists = {"status": ",".join(ASK_STATUS.values())}
    for j, c in enumerate(cols, 1):
        if c.key in lists:
            dv = DataValidation(type="list", formula1=f'"{lists[c.key]}"', allow_blank=True, showErrorMessage=False)
            ws.add_data_validation(dv)
            dv.add(f"{get_column_letter(j)}2:{get_column_letter(j)}{max(last, 2)}")


def _put(ws, r, j, v, editable, warnings, where):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    if isinstance(v, dt.datetime):
        v = v.replace(tzinfo=None)
    if isinstance(v, str):
        if ILLEGAL_CHARACTERS_RE.search(v):
            warnings.append(f"{where}: removed control characters Excel can't hold.")
            v = ILLEGAL_CHARACTERS_RE.sub("", v)
        if len(v) > XL_MAX:
            if editable:
                raise LedgerError(f"{where}: {len(v)} characters is over Excel's {XL_MAX} limit; the round trip would lose text.")
            v = v[:XL_MAX - 1] + "\u2026"
    cell = ws.cell(row=r, column=j, value=v)
    if isinstance(v, str) and v.startswith("="):
        cell.data_type = "s"  # text, never a formula
    return cell


def build_workbook(state, now=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    now = now or state.get("db_now") or dt.datetime.now(dt.timezone.utc)
    ins, asks = records(state)
    warnings = []
    active = sorted((r for r in ins if r["_status"] != "closed"),
                    key=lambda r: (r["tag"] != "discovery", r["act_year"] or 9999, -(r["impact_usd"] or 0)))
    closed = sorted((r for r in ins if r["_status"] == "closed"),
                    key=lambda r: (r["closed_at"] is None, -(r["closed_at"].timestamp() if r["closed_at"] else 0),
                                   r["tag"], -(r["impact_usd"] or 0)))
    order = list(ASK_STATUS)
    kinds = ["lead", "verdict", "hallmark", "topic"]  # lead checks first, then SME asks, then topics by how often raised
    asks = sorted(asks, key=lambda r: (order.index(r["_status"]) if r["_status"] in order else 9,
                                       kinds.index(r["_kind"]) if r["_kind"] in kinds else 9, -r["_n"],
                                       r["first_seen_at"] or dt.datetime.max.replace(tzinfo=TZ)))

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    for name, cols, rows in (("Active", ACTIVE, active), ("Closed & Archive", CLOSED, closed), ("Data Asks", ASKS, asks)):
        sh = wb.create_sheet(name)
        for j, c in enumerate(cols, 1):
            sh.cell(row=1, column=j, value=c.header)
        for i, rec in enumerate(rows, 2):
            for j, c in enumerate(cols, 1):
                _put(sh, i, j, rec.get(c.key), c.editable, warnings, f"{name} row {i} ({c.header})")
        _style_sheet(sh, cols, len(rows), extra_blank=50 if cols is ASKS else 0)

    _summary(ws, now)
    meta = wb.create_sheet("_sync")
    for k, v in (("format", FORMAT), ("exported_at_utc", now.strftime("%Y-%m-%dT%H:%M:%S.%f")),
                 ("exported_by", os.environ.get("USERNAME", "")), ("database", f"{db.config.SQL_DB}"),
                 ("insights", len(ins)), ("data_asks", len(asks))):
        meta.append([k, v])
    meta.sheet_state = "hidden"
    wb.properties.title = "Keepsakes Insight Ledger"
    wb.calculation.fullCalcOnLoad = True  # openpyxl stores no cached results; Excel computes the Summary on open
    return wb, {"active": len(active), "closed": len(closed), "data_asks": len(asks)}, warnings


def _lit(s):
    return '"' + str(s).replace('"', '""') + '"'


def _rng(tab, cols, key):
    from openpyxl.utils import get_column_letter
    col = get_column_letter([c.key for c in cols].index(key) + 1)
    return f"'{tab}'!${col}:${col}"


def _items(fn, crit, sum_key=None):
    """One COUNTIFS/SUMIFS/SUM per item tab, added together (rows can sit on either tab until the next sync)."""
    parts = []
    for tab, cols in (("Active", ACTIVE), ("Closed & Archive", CLOSED)):
        args = ([_rng(tab, cols, sum_key)] if sum_key else []) + [x for k, v in crit for x in (_rng(tab, cols, k), v)]
        parts.append(f"{fn}({', '.join(args)})")
    return "=" + "+".join(parts)


def _summary(ws, now):
    from openpyxl.styles import Alignment, Font, PatternFill
    bold, head = Font(bold=True), PatternFill("solid", fgColor=RULE)
    ws.column_dimensions["A"].width = 30
    for col in "BCDE":
        ws.column_dimensions[col].width = 16
    ws["A1"] = "Keepsakes Insight Ledger"
    ws["A1"].font = Font(bold=True, size=16, color=PURPLE)
    ws["A2"] = (f"Last sync: {_when(now.replace(tzinfo=None)):%a} {_day(now.replace(tzinfo=None))}, {now:%Y}, {_clock(now.replace(tzinfo=None))} Central. "
                "This file is a copy of the Keepsake IQ database. Your edits reach the database at the next sync.")
    ws["A4"] = "How to use it"
    ws["A4"].font = bold
    for k, line in enumerate(HOW_TO, 5):
        ws.cell(row=k, column=1, value=line).alignment = Alignment(wrap_text=False)
    ws["A8"] = "Purple headers are yours to fill in. Grey headers are reference and get refreshed at every sync."
    ws["A8"].font = Font(italic=True, color="535353")

    ws["A10"] = "For the two-week share-out"
    ws["A10"].font = Font(bold=True, size=13, color=PURPLE)
    r = 11

    def table(title, header, rows, money=()):
        nonlocal r
        ws.cell(row=r, column=1, value=title).font = bold
        r += 1
        for j, h in enumerate(header, 1):
            c = ws.cell(row=r, column=j, value=h)
            c.font, c.fill = bold, head
        r += 1
        for row in rows:
            for j, v in enumerate(row, 1):
                c = ws.cell(row=r, column=j, value=v)
                if j - 1 in money:
                    c.number_format = '"$"#,##0'
            r += 1
        r += 1

    # Live formulas over the tabs, keyed on each row's Status cell, so edits made in the meeting (a row set to Closed
    # while it still sits on Active) show here before the next sync.
    act, clo = ("status", _lit("Active")), ("status", _lit("Closed"))
    table("Items by type", ["Type", "Active", "Closed", "Active, estimated $/yr", "Savings booked $/yr"],
          [[lbl, _items("COUNTIFS", [("type", _lit(lbl)), act]), _items("COUNTIFS", [("type", _lit(lbl)), clo]),
            _items("SUMIFS", [("type", _lit(lbl)), act], "impact_usd"), _items("SUMIFS", [("type", _lit(lbl))], "savings_usd")]
           for lbl in TYPES.values()] +
          [["All", _items("COUNTIFS", [act]), _items("COUNTIFS", [clo]), _items("SUMIFS", [act], "impact_usd"),
            _items("SUM", [], "savings_usd")]], money=(3, 4))
    years = [("2027", "2027"), ("2028", "2028"), ("2029 and later", _lit(">=2029")), ("Not set", _lit(""))]
    table("Items by act-year", ["Act in", "Active", "Closed", "Active, estimated $/yr"],
          [[lbl, _items("COUNTIFS", [("act_year", crit), act]), _items("COUNTIFS", [("act_year", crit), clo]),
            _items("SUMIFS", [("act_year", crit), act], "impact_usd")] for lbl, crit in years], money=(3,))
    table("Team decisions", ["Decision", "Active", "Closed"],
          [[lbl or "Not decided yet", _items("COUNTIFS", [("disposition", _lit(lbl or "")), act]),
            _items("COUNTIFS", [("disposition", _lit(lbl or "")), clo])] for lbl in list(DISPOSITIONS.values()) + [None]])
    st, tx = _rng("Data Asks", ASKS, "status"), _rng("Data Asks", ASKS, "ask_text")
    table("Data asks", ["Status", "Count"],
          [[lbl, f"=COUNTIFS({st}, {_lit(lbl)})" + (f"+COUNTIFS({tx}, {_lit('<>')}, {st}, {_lit('')})" if k == "open" else "")]
           for k, lbl in ASK_STATUS.items()])
    ws.cell(row=r, column=1, value="Estimated $/yr comes from the agents, and findings can overlap, so a total is a "
                                   "ceiling. Savings booked is your team's own number.").font = Font(italic=True, color="535353")


def _safe_path(p):
    p = Path(p).resolve()
    if p == AGENTS or AGENTS in p.parents:
        raise LedgerError(f"Write the Ledger under data\\ledger\\, not inside agents\\ ({p}). Hallmark data stays out of the code folder.")
    return p


def export(out=None, dry_run=False, keep_history=True, now=None):
    out = _safe_path(out or DEFAULT_OUT)
    state = load_state()
    wb, counts, warnings = build_workbook(state, now)
    for w in warnings:
        print("warning:", w)
    if dry_run:
        print(f"dry run: would write {out} with {counts}; {len(state['raw_asks'])} raw asks not saved")
        return out, counts
    counts["raw_asks_saved"] = save_raw(state["raw_asks"])
    out.parent.mkdir(parents=True, exist_ok=True)
    if keep_history and out.exists():
        hist = out.parent / "history"
        hist.mkdir(exist_ok=True)
        shutil.copy2(out, hist / f"{out.stem}-{dt.datetime.now():%Y%m%d-%H%M%S}{out.suffix}")
    wb.save(out)
    print(f"wrote {out}: {counts}")
    return out, counts


# ---------------------------------------------------------------- import

def _parse_status(v, table):
    s = _clean(v)
    if s is None:
        return None
    k = s.casefold().replace(" ", "_")
    for key, lbl in table.items():
        if k in (key, lbl.casefold().replace(" ", "_")):
            return key
    raise ValueError(f"'{s}' isn't one of: {', '.join(table.values())}")


def _parse_disposition(v):
    s = _clean(v)
    if s is None:
        return None
    k = s.casefold()
    for key, lbl in DISPOSITIONS.items():
        if k in (key, lbl.casefold()):
            return key
    if k in DISP_ALIASES:
        return DISP_ALIASES[k]
    raise ValueError(f"'{s}' isn't one of: {', '.join(DISPOSITIONS.values())}")


def _parse_usd(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = v.strip().replace(",", "").replace("$", "").replace(" ", "").lower()
    mult = {"k": 1e3, "m": 1e6}.get(s[-1:], 1)
    try:
        return float(s[:-1] if mult != 1 else s) * mult
    except ValueError:
        raise ValueError(f"'{v}' isn't a dollar amount (try 120000 or $120K)")


PARSE = {"status": lambda v: _parse_status(v, STATUS), "disposition": _parse_disposition, "savings_usd": _parse_usd}
ASK_PARSE = {"status": lambda v: _parse_status(v, ASK_STATUS)}


def read_workbook(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    meta = {}
    if "_sync" in wb.sheetnames:
        meta = {str(r[0]): r[1] for r in wb["_sync"].iter_rows(values_only=True) if r and r[0]}
    tabs, warnings = {}, []
    for name, cols in TABS.items():
        if name not in wb.sheetnames:
            warnings.append(f"Tab '{name}' is missing; nothing on it was imported.")
            continue
        ws = wb[name]
        hdr = [_clean(c.value) for c in ws[1]]
        known = {c.header.casefold(): c for c in cols}
        pos = {}
        for j, h in enumerate(hdr):
            if not h:
                continue
            c = known.get(h.casefold())
            if c is None:
                warnings.append(f"{name}: column '{h}' isn't a Ledger column; it won't survive the next export.")
            elif c.key in pos:
                raise LedgerError(f"{name}: column '{h}' appears twice.")
            else:
                pos[c.key] = (j, c)
        if "id" not in pos:
            raise LedgerError(f"{name}: the '{cols[0].header}' column is missing, so rows can't be matched. Restore it.")
        for c in cols:
            if c.editable and c.key not in pos:
                warnings.append(f"{name}: column '{c.header}' is missing; that field was left as is.")
        rows = []
        for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
            vals = {k: (row[j] if j < len(row) else None) for k, (j, c) in pos.items() if c.editable or k == "id"}
            rows.append((i, vals))
        tabs[name] = rows
    by = None
    try:
        by = _clean(wb.properties.lastModifiedBy)
    except Exception:
        pass
    return meta, tabs, warnings, by


def _same(field, a, b):
    if field == "savings_usd":
        return (a is None and b is None) or (a is not None and b is not None and abs(a - b) < 0.005)
    return a == b


def plan_import(path, state):
    meta, tabs, warnings, by = read_workbook(path)
    errors = []
    if meta.get("format") not in (None, FORMAT):
        errors.append(f"This file is format '{meta.get('format')}', expected '{FORMAT}'.")
    exported = None
    if meta.get("exported_at_utc"):
        exported = dt.datetime.fromisoformat(str(meta["exported_at_utc"]))
    else:
        warnings.append("No export time in the file (hidden _sync tab missing), so newer SQL edits can't be detected.")
    ins, asks = state["insights"], state["asks"]

    seen = {}
    for tab in ("Active", "Closed & Archive"):
        for rownum, vals in tabs.get(tab, []):
            rid = _clean(vals.pop("id", None))
            where = f"{tab} row {rownum}"
            parsed = {}
            for f, v in vals.items():
                try:
                    parsed[f] = PARSE.get(f, _clean)(v)
                except ValueError as e:
                    errors.append(f"{where}, {f.replace('_', ' ')}: {e}.")
            if not rid:
                if any(v is not None for v in parsed.values()):
                    errors.append(f"{where} has no ID. Findings come from the agents; put your own idea in Data Asks "
                                  "or in a learning note.")
                continue
            if rid in state.get("hidden", ()):
                warnings.append(f"{where}: '{rid}' was retired in QA before review and isn't in the Ledger; "
                                "the row was skipped.")
                continue
            if rid not in ins:
                errors.append(f"{where}: ID '{rid}' isn't in the Ledger database. Don't type or edit IDs; "
                              "re-export to get a clean copy.")
                continue
            if "status" in parsed and parsed["status"] is None:
                errors.append(f"{where}: Status is blank. Use Active or Closed.")
            if rid in seen and seen[rid][1] != parsed:
                errors.append(f"{where}: ID '{rid}' is also on {seen[rid][0]} with different values. Keep one row.")
                continue
            seen[rid] = (where, parsed)

    ins_changes = {}
    for rid, (where, parsed) in seen.items():
        cur = ins[rid]
        current = {"status": cur["ledger_status"], "disposition": cur["disposition"], "owner": _clean(cur["owner"]),
                   "next_step": _clean(cur["next_step"]), "savings_usd": cur["savings_usd"],
                   "learning_note": _clean(cur["learning_note"])}
        ch = {f: (current[f], v) for f, v in parsed.items() if not _same(f, current[f], v)}
        if not ch:
            continue
        if exported and cur["updated_at"] and cur["updated_at"] > exported:
            errors.append(f"{where}: '{rid}' was changed in the database after this file was exported "
                          f"({_last_changed(cur['updated_by'], cur['updated_at'])}). Re-export, or use --force.")
            ins_changes.setdefault("_conflicts", []).append(rid)
        new_status = ch.get("status", (None, current["status"]))[1]
        new_note = ch.get("learning_note", (None, current["learning_note"]))[1]
        new_disp = ch.get("disposition", (None, current["disposition"]))[1]
        if new_status == "closed" and not new_note:
            warnings.append(f"{where}: closed without a learning note. The agents learn the most from the why.")
        if new_status == "active" and new_disp in CLOSING_DISPS:
            warnings.append(f"{where}: decision is '{DISPOSITIONS[new_disp]}' but Status is Active. Set Status to Closed "
                            "to move it to Closed & Archive.")
        ins_changes[rid] = ch

    ask_changes, new_asks = {}, {}
    by_norm = {_norm(a["ask_text"]): aid for aid, a in asks.items() if a["ask_text"]}
    for rownum, vals in tabs.get("Data Asks", []):
        rid = _clean(vals.pop("id", None))
        where = f"Data Asks row {rownum}"
        parsed = {}
        for f, v in vals.items():
            try:
                parsed[f] = ASK_PARSE.get(f, _clean)(v)
            except ValueError as e:
                errors.append(f"{where}, {f.replace('_', ' ')}: {e}.")
        if not rid:
            if not parsed.get("ask_text"):
                if any(v is not None for v in parsed.values()):
                    errors.append(f"{where}: a new ask needs its text in the 'Data ask' column.")
                continue
            rid = by_norm.get(_norm(parsed["ask_text"])) or new_asks.get(_norm(parsed["ask_text"]))
            if rid:  # already known (e.g. this file was imported before): blanks on an ID-less row mean "not given"
                parsed = {f: v for f, v in parsed.items() if v is not None}
                if ask_changes.get(rid, {}).get("_new"):
                    continue  # the same new ask typed twice in this file
            else:
                rid = "da-h-" + _sha(_norm(parsed["ask_text"]), 10)
                new_asks[_norm(parsed["ask_text"])] = rid
                ask_changes[rid] = {"_new": True, **{f: (None, parsed.get(f)) for f in ASK_FIELDS if parsed.get(f)}}
                if "status" not in ask_changes[rid]:
                    ask_changes[rid]["status"] = (None, "open")
                continue
        if rid not in asks:
            errors.append(f"{where}: Ask ID '{rid}' isn't in the Ledger database. To add an ask, leave Ask ID empty.")
            continue
        a = asks[rid]
        if "ask_text" in parsed and not parsed["ask_text"]:
            errors.append(f"{where}: the ask text is blank. To retire an ask, set Status to Not needed.")
        if "status" in parsed and parsed["status"] is None:
            errors.append(f"{where}: Status is blank. Use one of: {', '.join(ASK_STATUS.values())}.")
        current = {"ask_text": _clean(a["ask_text"]), "status": a["status"], "owner": _clean(a["owner"]),
                   "note": _clean(a["note"])}
        ch = {f: (current[f], v) for f, v in parsed.items() if current[f] != v}
        if not ch:
            continue
        if rid in ask_changes and not ask_changes[rid].get("_new"):
            if {f: v[1] for f, v in ask_changes[rid].items()} != {f: v[1] for f, v in ch.items()}:
                errors.append(f"{where}: Ask ID '{rid}' appears twice with different values. Keep one row.")
            continue
        if exported and a["updated_at"] and a["updated_at"] > exported:
            errors.append(f"{where}: '{rid}' was changed in the database after this file was exported "
                          f"({_last_changed(a['updated_by'], a['updated_at'])}). Re-export, or use --force.")
            ask_changes.setdefault("_conflicts", []).append(rid)
        ask_changes[rid] = ch
    return {"errors": errors, "warnings": warnings, "insights": ins_changes, "asks": ask_changes, "by": by,
            "exported": exported}


def _s(v):
    return None if v is None else (json.dumps(v) if isinstance(v, (list, dict)) else str(v))


def _apply(plan, state, by, sync_file):
    n = 0
    db_now = db.fetch("admin", "SELECT SYSUTCDATETIME()")[1][0][0]
    db.execute("admin", "BEGIN TRANSACTION")
    try:
        for rid, ch in plan["insights"].items():
            if rid.startswith("_"):
                continue
            raw = state["raw"].get(rid)
            row = {f: (raw[f] if raw else None) for f in LEDGER_FIELDS + ("closed_at",)}
            if not raw:
                row["status"] = state["insights"][rid]["ledger_status"]
            for f, (old, new) in ch.items():
                row[f] = "" if (f == "disposition" and new is None and old is not None) else new
            if "status" in ch:
                row["closed_at"] = db_now if row["status"] == "closed" else None
            vals = [row["status"], row["disposition"], row["owner"], row["next_step"], row["savings_usd"],
                    row["learning_note"], row["closed_at"], by]
            if raw:
                db.execute("admin", "UPDATE pilot.ledger SET status = ?, disposition = ?, owner = ?, next_step = ?, "
                           "savings_usd = ?, learning_note = ?, closed_at = ?, updated_by = ?, updated_at = SYSUTCDATETIME() "
                           "WHERE insight_id = ?", tuple(vals + [rid]))
            else:
                db.execute("admin", "INSERT INTO pilot.ledger (status, disposition, owner, next_step, savings_usd, "
                           "learning_note, closed_at, updated_by, insight_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           tuple(vals + [rid]))
            for f, (old, new) in ch.items():
                db.execute("admin", "INSERT INTO pilot.ledger_changes (changed_by, entity, entity_id, field, old_value, "
                           "new_value, sync_file) VALUES (?, 'insight', ?, ?, ?, ?, ?)", (by, rid, f, _s(old), _s(new), sync_file))
                n += 1
        for rid, ch in plan["asks"].items():
            if rid.startswith("_"):
                continue
            a = state["asks"].get(rid)
            fields = {f: v[1] for f, v in ch.items() if not f.startswith("_")}
            if a is None:  # Hallmark added it
                db.execute("admin", "INSERT INTO pilot.data_asks (ask_id, source_kind, source_ids, insight_id, source_text, "
                           "ask_text, status, owner, note, first_seen_at, updated_by) "
                           "VALUES (?, 'hallmark', '[]', NULL, NULL, ?, ?, ?, ?, SYSUTCDATETIME(), ?)",
                           (rid, fields["ask_text"], fields["status"], fields.get("owner"), fields.get("note"), by))
            else:
                cur = {"ask_text": a["stored"]["ask_text"] if a["stored"] else None, "status": a["status"],
                       "owner": a["owner"], "note": a["note"]}
                for f, v in fields.items():
                    cur[f] = v
                if a["source_text"] and cur["ask_text"] == a["source_text"]:
                    cur["ask_text"] = None  # same as the agent's wording
                if a["stored"]:
                    db.execute("admin", "UPDATE pilot.data_asks SET ask_text = ?, status = ?, owner = ?, note = ?, "
                               "source_ids = ?, updated_by = ?, updated_at = SYSUTCDATETIME() WHERE ask_id = ?",
                               (cur["ask_text"], cur["status"], cur["owner"], cur["note"], json.dumps(a["source_ids"]),
                                by, rid))
                else:
                    db.execute("admin", "INSERT INTO pilot.data_asks (ask_id, source_kind, source_ids, insight_id, "
                               "source_text, ask_text, status, owner, note, first_seen_at, updated_by) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (rid, a["source_kind"], json.dumps(a["source_ids"]), a["insight_id"], a["source_text"],
                                cur["ask_text"], cur["status"], cur["owner"], cur["note"], a["first_seen_at"], by))
            for f, v in ch.items():
                if f.startswith("_"):
                    continue
                db.execute("admin", "INSERT INTO pilot.ledger_changes (changed_by, entity, entity_id, field, old_value, "
                           "new_value, sync_file) VALUES (?, 'data_ask', ?, ?, ?, ?, ?)",
                           (by, rid, f, _s(v[0]), _s(v[1]), sync_file))
                n += 1
        db.execute("admin", "COMMIT TRANSACTION")
    except Exception:
        db.execute("admin", "IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION")
        raise
    return n


def import_(path, by=None, dry_run=False, force=False, keep_copy=True, quiet=False):
    path = Path(path).resolve()
    if not path.exists():
        raise LedgerError(f"No file at {path}.")
    state = load_state()
    plan = plan_import(path, state)
    errors = plan["errors"]
    if force:
        errors = [e for e in errors if "after this file was exported" not in e]
    by = by or plan["by"] or os.environ.get("USERNAME") or "sync_ledger"
    out = print if not quiet else (lambda *a, **k: None)
    for w in plan["warnings"]:
        out("warning:", w)
    if errors:
        raise LedgerError("Import stopped; nothing was written:\n  " + "\n  ".join(errors))
    changes = [(k, rid, f, v) for k in ("insights", "asks") for rid, ch in plan[k].items() if not rid.startswith("_")
               for f, v in ch.items() if not f.startswith("_")]
    for k, rid, f, (old, new) in changes:
        out(f"{'insight' if k == 'insights' else 'data ask'} {rid}  {f}: {_preview(old)} -> {_preview(new)}")
    if dry_run:
        out(f"dry run: {len(changes)} field change(s), nothing written.")
        return plan, 0
    if not changes:
        out("No changes.")
        return plan, 0
    n = _apply(plan, state, by, path.name)
    if keep_copy:
        imp = DEFAULT_OUT.parent / "imports"
        imp.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, imp / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{path.name}")
    out(f"imported {n} field change(s) as {by}.")
    return plan, n


def _preview(v, n=60):
    s = "(blank)" if v is None else str(v).replace("\n", " ")
    return repr(s if len(s) <= n else s[:n] + "...")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--out", default=None)
    e.add_argument("--dry-run", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("path")
    i.add_argument("--by", default=None, help="who made the edits (default: the file's last-modified-by)")
    i.add_argument("--dry-run", action="store_true")
    i.add_argument("--force", action="store_true", help="overwrite rows changed in SQL after the file was exported")
    a = ap.parse_args()
    try:
        if a.cmd == "export":
            export(a.out, a.dry_run)
        else:
            import_(a.path, a.by, a.dry_run, a.force)
    except LedgerError as err:
        print(err, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
