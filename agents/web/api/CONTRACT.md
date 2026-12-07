# Keepsake IQ BFF API contract

Base path `/api`. JSON in and out, UTF-8. Served by `agents/web/api/main.py`; the frontend is static files in
`agents/web/static/` served from `/` by the same app, so all calls are same-origin and need no CORS or tokens in JS.
Interactive schema: `/api/docs` (OpenAPI at `/api/openapi.json`), **only when `KS_API_DOCS=1`** (local dev). Both are
off by default, so in Azure they return 404; this document is the contract.

> Example values below are **invented placeholders** (SKU-0001, round numbers). Real content only ever comes from the API.

## Conventions

| Topic | Rule |
|---|---|
| Auth | Every route except `/healthz` and the tab icons (`/favicon.ico`, `/favicon.svg`, `/favicon-32.png`, `/favicon-48.png`, `/apple-touch-icon.png`; 12/4) (static files and `/api/health` included) goes through `api/access.py`. Container Apps Easy Auth (Entra, keyless ID-token flow, AllowAnonymous) signs the user in, strips client-sent `X-MS-CLIENT-PRINCIPAL*` headers and injects its own. With `KS_EASYAUTH=1` the app trusts them and lets in members of the pilot group (`KS_ALLOWED_GROUPS`, from the token's `groups` claim), `KS_ADMIN_OIDS` and `KS_ALLOWED_OIDS`. Signed in but neither: `403 {"detail":{"code":"no_access"}}` (pages: a "You don't have access yet" page). Not signed in: `/api/*` and non-GET requests get `401 {"detail":{"code":"not_signed_in","login":"/.auth/login/aad?post_login_redirect_uri=/"}}`; the app page (`GET /`, `/index.html`) answers with a small sign-in page whose script sends the browser to `/.auth/login/aad` and carries a `#/…` route (e.g. a shared `#/threads/<id>` link) through sign-in as `?ks_route=`, which `main.js` turns back into the hash (the fragment never reaches the server and Entra's form POST drops it, so a plain redirect lost shared links on a first sign-in, 12/03); other page GETs and HEADs are redirected to `/.auth/login/aad`. Local dev: headers (tests) or `KS_DEV_USER`; in Azure without `KS_EASYAUTH=1` the headers are ignored. |
| Admin dev key | When the ACA secret `KS_PREVIEW_KEY` is set, `GET /_dev` shows a form and `POST /_dev` (`key=<key>`, form-encoded, constant-time compare) sets `ks_preview=<issued>.<HMAC-SHA256(key, issued)>; Max-Age=1209600; Path=/; HttpOnly; Secure; SameSite=Lax` and `303`s to `/`. That cookie signs in as `KS_PREVIEW_USER` (`source: "dev_key"`). With `as=test` in the form, the issued value gets a `t` suffix (inside the HMAC) and the cookie signs in as `e2e-test@keepsakes.invalid` (`source: "dev_key_test"`) for automated runs. Wrong key: `401`; 20 wrong keys in 15 min (all addresses together): `429`. The key is never accepted in a URL. Without Easy Auth (preview mode) only this cookie gets in: `/api/*` → `401 preview_required`, pages → `401` "Sign-in isn't set up yet". |
| Cross-site writes | Any non-GET request with `Sec-Fetch-Site` other than `same-origin`/`none`, or an `Origin` that isn't this host, gets `403 cross_site`. `/api/*` request bodies must be `application/json` (else `415 bad_content_type`). |
| Role | Picked by the user on first sign-in, **stored client-side** (localStorage) and sent as `user_role` on every write (`POST /api/ask`, `POST /api/feedback`). Values (from the pilot tester roster, 12/2, plus `finance` 12/3): `merchant`, `procurement`, `engineering`, `art_director`, `finance`, `other`; anything else is `422 bad_role`, including the pre-12/2 ids `product_dev`, `sourcing` (still labeled in exports). With `other`, `POST /api/feedback` also takes `role_other`, the tester's own words (single line, up to `role_other_max` = 60 chars, else `422 role_other_too_long`; dropped for any other role). The server keeps the role only on `pilot.feedback` / `pilot.ask_turns` / `pilot.ask_jobs` rows (`role_other` on `pilot.feedback` only). `GET /api/me` returns `role_hint` (the last role this user wrote; pre-12/2 ids map to `procurement` or `other`) and `role_other_hint` so a new device can preselect them. **The role is never sent to the Analyst.** |
| Errors | `{"detail": {"code": "<machine_code>", "message": "<human text>"}}` with 4xx/5xx. Pydantic validation errors (unknown fields, wrong types) are `422` with FastAPI's standard `detail` list. `503 db_waking` (with `Retry-After`) means the serverless database is resuming after an idle hour (~30 s; the free offer pauses even with auto-pause off), and `503 db_busy` that every SQL connection is in use: retry reads; the frontend does so automatically for `GET`s and shows the server's message. |
| Times | ISO 8601 UTC with `Z`. Money is USD (float). `impact_pts` = COS points. |
| Caching | `/api/*` is `Cache-Control: no-store`; thumbnails are `private, max-age=86400`. |
| Ids | `insight_id` (`ins-…`), `proposal_id` (`prop-…`), `run_id` (`run-…`), `trace_id` (32 hex, App Insights `operation_Id`), `turn_id` (`turn-…`), `thread_id` = `conversation_id` (`conv-…`), `feedback_id` (`fb-…`). |
| Test rows | Contract tests write as `contract-test@keepsakes.invalid`. Verdict counts leave those rows out unless `?include_test=1`. |

## Endpoints

| Method | Path | What |
|---|---|---|
| GET | `/healthz` | Probe. No auth, no dependencies. `{"status":"ok","version":"…"}` |
| GET | `/api/health?deep=1` | SQL + telemetry check (signed in; no role check) |
| GET | `/api/me` | Signed-in user, role options, `role_hint` |
| GET | `/api/config` | Roles, Ledger dispositions, reason chips, Ask timing, row caps (render pickers from this) |
| GET | `/api/feed` | Insights grouped Discoveries · Leads · Already known |
| GET | `/api/insights/{id}` | Full detail: claim, act-year, caveats, Sizer math, reviews, lineage, models, run/trace ids |
| GET | `/api/insights/{id}/rows?limit=&side=finding\|peer` | SKU rows from the stored lineage SQL (read-only explore tier); `side=peer` = the comparison cohort of a gap-to-peer finding |
| GET | `/api/insights/{id}/rows.csv?side=finding\|peer\|both` | Same rows as a CSV download (up to 20,000 per side); `both` adds a `Group` column |
| POST | `/api/insights/{id}/whatif` | Sizer what-if on gap-to-peer and by-band insights (hosted Verifier `size`) |
| GET | `/api/runs/{run_id}/steps?insight_id=` | "How the agent got here" (`pilot.run_steps`); with `insight_id`, only the steps up to the submission that produced it |
| GET | `/api/thumbs/{256\|512}/{year}/{SKU}.webp` | Product thumbnail proxy (Blob `thumbs`) |
| POST | `/api/ask` | Start an Ask turn (new thread, or `thread_id` to follow up) → `202` with `turn_id`, `thread_id` |
| POST | `/api/ask/warm` | Prewarm the user's Analyst session (app load, dock open) → `202`; never a turn |
| GET | `/api/ask/{turn_id}?wait=0-25` | Poll a turn (optionally long-poll up to 25 s) |
| POST | `/api/ask/{turn_id}/retry` | Re-ask a timed-out, failed or cancelled turn → new `turn_id` in the same thread |
| POST | `/api/ask/{turn_id}/cancel` | Cancel a running or waiting turn (owner only) → the turn; it ends `cancelled` |
| GET | `/api/threads` | Your Ask threads, latest activity first |
| GET | `/api/threads/{thread_id}` | One thread: finished turns plus any still running (yours, or shared with you) |
| POST | `/api/threads/{thread_id}/share` | Owner only: `{"shared": true\|false}` |
| GET | `/api/conversations/{conversation_id}` | Older name for `GET /api/threads/{thread_id}` |
| POST | `/api/feedback` | Verdict, answer rating, or app feedback → `201` |

---

### GET /api/me

```json
{
  "upn": "tester@example.com", "name": "Test Person", "oid": "00000000-0000-0000-0000-000000000000",
  "source": "easyauth", "idp": "aad",
  "role_hint": "other", "role_other_hint": "Licensing",
  "roles": [{"id": "merchant", "label": "Merchant"}, {"id": "procurement", "label": "Procurement"},
            {"id": "engineering", "label": "Engineering"}, {"id": "art_director", "label": "Art director"},
            {"id": "finance", "label": "Finance"}, {"id": "other", "label": "Other", "free_text": true}],
  "role_storage": "client: keep the picked role (localStorage) and send it as user_role on every write"
}
```

`?hints=0` (the browser already has a role) skips the database and returns `role_hint` / `role_other_hint` as `null`,
so the app shell never waits for the database to wake. With hints, a waking database also gives `null` hints after ~5 s.

### GET /api/config

```json
{
  "app_version": "c1-2026.11.30",
  "roles": [{"id": "merchant", "label": "Merchant"}], "role_other_max": 60,
  "dispositions": [
    {"id": "pursue", "label": "Pursue it", "ledger_tab": "Active", "score": 1, "why_required": true,
     "why_prompt": "What's the main reason for your choice?", "ask_issues": true, "abstain": false, "reasons": []},
    {"id": "need_data", "label": "Need more data", "ledger_tab": "Data Asks", "score": 1, "why_required": true,
     "why_prompt": "What would help you decide?", "ask_issues": true, "abstain": false, "reasons": []},
    {"id": "already_known", "label": "Already known", "ledger_tab": "Closed & Archive", "score": 0, "why_required": true,
     "why_prompt": "What did your team already know?", "ask_issues": false, "abstain": false, "reasons": []},
    {"id": "drop", "label": "Drop it", "ledger_tab": "Closed & Archive", "score": 0, "why_required": true,
     "why_prompt": "What's the main reason for your choice?", "ask_issues": true, "abstain": false, "reasons": []},
    {"id": "outside", "label": "Outside my expertise", "ledger_tab": null, "score": null, "why_required": false,
     "why_prompt": null, "ask_issues": false, "abstain": true, "reasons": []},
    {"id": "known_yes", "label": "Yes, it's right", "ledger_tab": null, "score": 1, "why_required": true, "known_check": true,
     "why_prompt": "What did you check it against?", "ask_issues": false, "abstain": false, "reasons": []},
    {"id": "known_no", "label": "No, it's off", "ledger_tab": null, "score": 0, "why_required": true, "known_check": true,
     "why_prompt": "What's off? Give the right figure if you know it.", "ask_issues": false, "abstain": false, "reasons": []},
    {"id": "known_unsure", "label": "Not sure", "ledger_tab": null, "score": null, "why_required": false, "known_check": true,
     "why_prompt": "What would help you check?", "ask_issues": false, "abstain": false, "reasons": []}
  ],
  "reasons": [{"id": "big_enough", "label": "Big enough to matter"}, {"id": "something_else", "label": "Something else"}],
  "issues": [{"id": "not_alike", "label": "The compared SKUs aren't really alike"},
             {"id": "numbers_off", "label": "The dollar math or data looks off"},
             {"id": "rule_blocks", "label": "A licensor, vendor or timing rule blocks it"},
             {"id": "hurts_design", "label": "Hurts design or collector value"},
             {"id": "safe_design", "label": "Safe for design and collector value"}],
  "issue_exclusive": [["hurts_design", "safe_design"]],
  "route_roles": [{"id": "merchant", "label": "Merchant"}, {"id": "procurement", "label": "Procurement"},
                  {"id": "engineering", "label": "Engineering"}, {"id": "art_director", "label": "Art director"},
                  {"id": "finance", "label": "Finance"}],
  "missed_prompt": "What did we miss? Where should the AI look next?",
  "known_question": "Does the tool get this number right?", "feasibility_note_max": 1000,
  "feedback_kinds": ["verdict", "answer", "app", "missed"],
  "ask": {"timeout_s": 150, "max_attempts": 2, "poll_ms": 750, "max_chars": 4000},
  "rows": {"max": 2000, "csv_max": 20000},
  "support": {"teams": "", "teams_url": "", "name": "Nick SanGeorge (Microsoft)", "email": "nsangeorge@microsoft.com",
              "note": "Questions or something broken?"},
  "data_catalog": {"numbers_intro": "…", "numbers": [{"name": "COS Trackers", "when": "2025 and 2026, booked", "what": "…"}, …],
                   "documents": "…", "footer": "…"}
}
```

`data_catalog` is the feed's "What data is in here" list (12/4): every source the agents use, from `config.DATA_CATALOG`.
Keep it in step with the kickoff note "What data is in Keepsake IQ". The feed no longer shows `meta.data_sources`; it's still
sent.

`support` is where testers go with questions (12/4): the pilot's Teams channel. The App feedback panel says "{note} Post in
the {teams} channel on Teams." (linked when `teams_url` is an https URL), or "… Post in the pilot's Teams channel." while
`teams` is empty (env `KS_SUPPORT_TEAMS`, `KS_SUPPORT_TEAMS_URL`, `KS_SUPPORT_NOTE`). `name` and `email` remain for the
no-access page (env `KS_SUPPORT_NAME`, `KS_SUPPORT_EMAIL`).

Verdict form B (12/3; design and sources: [`../VERDICTS.md`](../VERDICTS.md)). **Ids** land in SQL; labels can change
without frontend edits.
- `dispositions`: the four Ledger calls plus `outside` ("Outside my expertise"). `abstain: true` means no note, no Ledger tab,
  `score: null` (no pass/fail annotation) and left out of Reviewer and gate calibration. Since 12/4 it saves with Save verdict
  like the others (it used to save on the tap). `why_required` is true for the four calls; `why_prompt` is the box's neutral question.
- `issues` are the optional tags ("Do any of these apply?"), offered where `ask_issues` is true (Pursue, Need more data, Drop).
  Pairs in `issue_exclusive` can't both be picked. `something_else` was dropped on 12/4 (older rows keep it; still accepted).
- `route_roles`: the answers to "Who should look at this?", asked only after `outside`. Testers can pick several (12/4).
- `known_check` calls (12/3 redesign) replace the four calls on already-known items (`tag: rediscovery`): the page asks
  "The tool's figure: [figure, SKUs, period]. Does that match your records?" (12/4). An item with no single figure gets
  "Does this match what your team already knows?" and No asks "What's different from what your team knows?" instead of
  for the right figure. Yes = pass, No = fail, Not sure = no annotation. They're never Ledger decisions; the box is required for Yes and No, optional for Not sure.
- Feasibility: when the item has `feasibility_score` (1-10, `pilot_v10.sql`), the panel adds an optional
  "Proposed feasibility N/10" row: Agree / Disagree / Unsure, with the item's one-line `feasibility_reason`
  shown as "Why N/10: …" when there is one; Disagree opens an optional "What would you put it at, and why?"
  (`feasibility_note_max`).
- `reasons` (per-call chips), `confidence` and `change_mind` were retired on 12/3. Their ids and the 12/2 `issues` ids
  (`data`, `number`, `logic`, `feasibility`, `holds_up`) are still accepted from a tab opened before the deploy and still
  label older rows; nothing in the UI offers them. `/api/config` no longer lists `confidence`.

### GET /api/feed

Query: `include_rejected=0|1` (default hides `status='rejected'`), `include_test=0|1`. Each group is sorted by
`impact_usd` descending. `tag`: `discovery` → `discoveries`, `lead` → `leads` ("Lead, not verified"),
`rediscovery` → `already_known`.

```json
{
  "meta": {
    "drop_label": "Drop 1", "posted_at": "2026-11-30T17:16:06Z",
    "data_as_of": "2026-09-28", "data_as_of_source": "sql: dbo.v_qty_change_exposure.snapshot",
    "data_sources": [
      {"name": "2027 quantity workbook", "as_of": "2026-09-28", "source": "sql: dbo.v_qty_change_exposure.snapshot"},
      {"name": "COS trackers 2025-2026", "as_of": "2026-09-28", "source": "config: KS_TRACKER_AS_OF", "loaded": "2026-11-19",
       "note": "The tracker files' date isn't stored in SQL; 'loaded' is when they were loaded."},
      {"name": "Sell-through 2025", "as_of": "2025-12-24", "source": "sql: dbo.v_sell_through_by_attribute.as_of_date"},
      {"name": "Sell-through 2026", "as_of": "2026-10-24", "source": "sql: dbo.v_sell_through_by_attribute.as_of_date"}
    ]
  },
  "order": ["discoveries", "leads", "already_known"],
  "counts": {"discoveries": 1, "leads": 1, "already_known": 1},
  "groups": {
    "discoveries": [{
      "insight_id": "ins-0000000001", "title": "Example: tooling on cohort A costs more than cohort B",
      "tag": "discovery", "group": "discoveries", "known_id": null, "lever": "fixed_cost_amortization",
      "act_year": 2028, "impact_usd": 250000.0, "impact_pts": 0.19, "n_skus": 50, "confidence": "medium",
      "impact_period": {"seasons": [2025, 2026], "label": "2025–26 total", "summed": true},
      "impact_per_season_usd": 125000.0, "impact_per_season_label": "average per season",
      "status": "new", "created_at": "2026-11-21T02:33:58Z", "kpi_basis": "tracker COS ex-tariff",
      "verify_check": null, "method": "gap_to_peer", "whatif_available": true,
      "run_id": "run-20261121-000000-aaaaaa", "proposal_id": "prop-20261121-aaaaaaaa", "trace_id": "0123456789abcdef0123456789abcdef",
      "verdicts": {"total": 2, "by_disposition": {"pursue": 1, "need_data": 1}, "last_at": "2026-12-07T15:00:00Z",
                   "mine": {"disposition": "pursue", "created_at": "2026-12-07T15:00:00Z", "feedback_id": "fb-20261207-0123456789"}},
      "ledger": {"status": "active", "disposition": null, "owner": null, "next_step": null, "source": "default", "updated_at": null}
    }],
    "leads": [{"insight_id": "ins-0000000002", "tag": "lead", "verify_check": "Paired quote from vendor X", "...": "same shape"}],
    "already_known": [{"insight_id": "ins-0000000003", "tag": "rediscovery", "known_id": "R1",
                       "ledger": {"status": "closed", "disposition": "already_known", "owner": null, "next_step": null,
                                  "source": "default", "updated_at": null}, "...": "same shape"}]
  }
}
```

- `verdicts` counts the **latest verdict per user** (users can change their mind; rows are insert-only).
- **`related`** (12/3): ids of other findings in this feed that this one names in its claim, why-not-obvious or
  confounders, or that name it (both directions). They may count some of the same SKUs or costs, so their savings
  shouldn't be added up unchecked. `[]` when none. The page shows it only until pilot_v10 groups or count-once notes exist.
- **pilot_v10 on feed items (12/3)**: `next_step`, `plain_action`, `feasibility_score`, `group_id`, `overlap_note` (see
  the detail section). The top-level **`idea_groups`** lists same-money groups with at least one member in the feed:
  `{group_id, title, summary, next_step, low_usd_season, high_usd_season, members: [insight_id, …]}`. The range falls back
  to the members' per-season figures. The page shows discoveries and leads as one list ranked by per-season dollars
  (a group ranks by its top member); `already_known` folds at the bottom. The `groups` buckets are unchanged.
- **`impact_period`** (feed items and detail) says which seasons `impact_usd` covers, from the stored lineage
  (`lineage_json.season_year`) and the Sizer method, for every tag including rediscoveries: `seasons` (sorted),
  `label` (`"2026 season"`, `"2025–26 total"`, or `"2025 + 2027 total"` for non-adjacent years), and `summed` (true when
  a $ method added up more than one season). Ratio and count methods over several seasons get a plain range label
  (`"2025–26"`, no "total"). `null` if the lineage has no seasons.
- **`impact_per_season_usd`** = `impact_usd / len(seasons)` only when `summed` is true (otherwise `null`), with
  `impact_per_season_label: "average per season"`. It's a plain average of the summed seasons, not an annualized
  forecast. Rank or compare sizes on this figure (or on single-season `impact_usd`), never on a multi-season total.
  `verdicts.mine` is the signed-in user's latest verdict on that insight, or `null` (one query for the whole feed). The
  feed shows it read-only; verdicts are given only in the finding's detail view (12/2).
- `ledger` comes from `pilot.v_ledger`: `status` `active | closed`, `disposition` (web app ids), `owner`,
  `next_step`. `source` is `ledger` once Hallmark's Ledger has a row for it (`updated_at` set by the sync), or `default`
  until then (rediscoveries default to closed / `already_known`, discoveries and leads to active). `null` only if the
  insight has no `v_ledger` row.
- `meta.posted_at` is the latest `created_at` among the insights in the feed. `meta.data_as_of` is the 2027 quantity
  snapshot read from SQL (`dbo.v_qty_change_exposure.snapshot`), falling back to config `KS_DATA_AS_OF` (2026-09-28).
  The COS tracker files' own date isn't in SQL (only their 11/19 load date, shown as `loaded`), so it comes from config
  `KS_TRACKER_AS_OF` (2026-09-28). Each `data_sources[].source` says `sql: …` or `config: …`. `drop_label` is config
  `KS_DROP_LABEL`.

### GET /api/insights/{id}

```json
{
  "insight_id": "ins-0000000001", "title": "…", "claim": "2-3 plain sentences…", "tag": "discovery", "group": "discoveries",
  "known_id": null, "lever": "fixed_cost_amortization", "act_year": 2028, "status": "new", "created_at": "…",
  "impact_usd": 250000.0, "impact_pts": 0.19, "n_skus": 50, "confidence": "medium", "kpi_basis": "tracker COS ex-tariff",
  "impact_period": {"seasons": [2025, 2026], "label": "2025–26 total", "summed": true},
  "impact_per_season_usd": 125000.0, "impact_per_season_label": "average per season",
  "verify_check": null, "why_non_obvious": "…",
  "plain_summary": "Bigger licensed $20-30 ornaments cost more per piece in molds than smaller ones… could save an estimated $220K a season.",
  "plain_summary_check": {"ok": true, "figures": ["$220K"], "allowed": ["$220K", "$439K"], "mismatched": []},
  "plain_action": "At 2028 concept review, check the size of licensed $20-30 sculpts and quote molds at a smaller size unless the licensor needs scale.",
  "caveats": {
    "flags": ["L1_LICENSED: 50 licensed SKUs in cohort; licensor approval required for design changes."],
    "rule_flags": [{"rule": "L1_LICENSED", "status": "flag", "message": "…"}],
    "confounders": ["…"], "licensed_note": "…", "story_note": null
  },
  "action": {"type": "resource_vendor", "description": "What to bring to which review…"},
  "owner_role": "sourcing",
  "evidence": [{"kind": "sql", "ref": "v_cohort_cos_explorer 2025-26 … by unit band", "note": "", "label": "SQL: cohort COS view"},
               {"kind": "doc", "ref": "Strategy deck, p. 2", "note": "…", "label": "Document: Strategy deck, p. 2"},
               {"kind": "python", "ref": "np.csv: …", "note": "", "label": "Python analysis (np.csv)"}],
  "ledger": {"status": "active", "disposition": null, "owner": null, "next_step": null, "source": "default", "updated_at": null},
  "sizer": {
    "method": "gap_to_peer", "view": "v_cohort_cos_explorer", "season_year": [2026],
    "filters": [{"col": "unit_band", "op": "in", "value": ["5-10K"]}],
    "params": {"measure": "cos", "peer_filters": [{"col": "coo", "op": "=", "value": "Country B"}], "share": 1},
    "formula": "1 × (total cost of product − comparison cos before tariffs × total wholesale revenue)",
    "kind": "usd", "computed_value": 250000.0, "claimed_value": 250000.0, "match": true, "n_skus": 50,
    "impact_usd": 250000.0, "impact_pts": 0.19, "usd_per_point": 1300000.0, "cohort_whsl_rev": 2000000.0, "is_savings": true,
    "peer": {"value": 0.40, "n": 30, "filters": [{"col": "coo", "op": "=", "value": "Country B"}], "measure": "cos"},
    "share": 1.0, "cohort_value": 0.525
  },
  "rules": [{"rule": "B1_BRANDS", "status": "pass", "message": ""}],
  "role_reviews": {"merchant": {"score": 4, "concern": "…"}, "engineer": {"score": 4, "concern": "…"}},
  "review": {"novelty": "discovery", "matches_known": null, "dimensions": {"evidence_grounding": 4, "actionability": 5},
             "issues": ["Reviewer caveat…"], "headline_rewrite": "…", "wrong_or_misleading": false, "hard_rule_breaks": []},
  "lineage": {"view": "v_cohort_cos_explorer", "method": "gap_to_peer",
              "sql": "SELECT 1.0 * (SUM(…) - 0.4 * SUM(…)) AS value, COUNT(*) AS n, … FROM dbo.[v_cohort_cos_explorer] WHERE [season_year] IN (?) AND …",
              "sql_params": ["2026", "5-10K"], "season_year": [2026], "filters": [], "params": {},
              "top_skus": [{"base_sku": "SKU-0001", "season_year": 2026, "fixed_landed": 10000.0}], "verified_at": "…"},
  "models": {"analyst": "claude-opus-5-5", "reviewer": "gpt-6.2-astra"},
  "gate": {"verdict": "accept", "reason_codes": [], "revision_of": null, "received_at": "…"},
  "run": {"run_id": "run-…", "trace_id": "…", "proposal_id": "prop-…", "kind": "hunt", "model": "claude-opus-5-5",
          "started_at": "…", "ended_at": "…", "status": "completed", "tool_calls": 55, "cost_usd": 3.2, "stop_reason": ""},
  "verdicts": {"total": 2, "by_disposition": {"pursue": 2}, "last_at": "…",
               "mine": {"feedback_id": "fb-…", "disposition": "pursue", "reasons": [], "comment": "…",
                        "issues": ["safe_design"], "confidence": null, "change_mind": null, "route_to": null, "created_at": "…"}},
  "whatif": {"available": true, "defaults": {"share": 1, "measure": "cos", "season_year": [2026], "filters": [], "peer_filters": []},
             "adjustable": ["share", "measure", "season_year", "filters", "peer_filters"]},
  "peer": {
    "filters": [{"col": "coo", "op": "=", "value": "Country B", "label": "Country of origin is Country B"},
                {"col": "licensed_flag", "op": "=", "value": 1, "label": "Licensed: Yes"},
                {"col": "unit_band", "op": "in", "value": ["5-10K", "10-20K"], "label": "Unit band is one of 5-10K, 10-20K"}],
    "season_year": [2026], "n_skus": 30, "units": 400000.0,
    "rate": 0.40, "rate_label": "COS before tariffs (Cost of product ÷ Wholesale revenue)", "rate_kind": "pct",
    "numerator": {"column": "cop_dollars", "label": "Cost of product", "value": 2400000.0},
    "denominator": {"column": "whsl_rev", "label": "Wholesale revenue", "value": 6000000.0},
    "stored_rate": 0.40, "reproduces": true,
    "sql": "SELECT COUNT(*) AS n, SUM(CAST([cop_dollars] AS FLOAT)) AS numerator, … FROM dbo.[v_cohort_cos_explorer] WHERE [season_year] IN (?) AND [coo] = ? AND …",
    "sql_params": [2026, "Country B", 1, "5-10K", "10-20K"],
    "rows": "/api/insights/ins-…/rows?side=peer"
  },
  "links": {"rows": "/api/insights/ins-…/rows", "csv": "/api/insights/ins-…/rows.csv",
            "steps": "/api/runs/run-…/steps?insight_id=ins-…", "steps_all": "/api/runs/run-…/steps",
            "whatif": "/api/insights/ins-…/whatif", "peer_rows": "/api/insights/ins-…/rows?side=peer",
            "peer_csv": "/api/insights/ins-…/rows.csv?side=peer", "both_csv": "/api/insights/ins-…/rows.csv?side=both"}
}
```

- `peer` (gap-to-peer and by-band findings, else `null`). By-band (`gap_to_peer_by_band`) findings have one comparison
  rate per season x band, so their `peer` is `{filters, season_year, by_band: true, band_cols, n_skus, rows}` with no pooled
  rate; the per-band rates, peer counts and signed gaps are in `sizer.bands` (`{band_cols, min_peer, coverage, peer_n,
  cells[{band, cohort_n, cohort_rate, peer_rate, peer_n, gap_usd}], source: sizer | restated}`). For gap-to-peer: the comparison cohort, **recomputed** from the stored
  `peer_filters` + `season_year` on the same view, so the peer rate isn't just a literal inside the lineage SQL.
  `rate` = Σ numerator ÷ Σ denominator for the finding's measure (`cos`: cost of product ÷ wholesale revenue;
  `fixed_per_unit`: fixed cost (landed) ÷ units; `variable_per_unit`: variable cost (landed) ÷ units), `rate_kind`
  `pct | money_unit`. `stored_rate` is the Sizer's `peer_value` and `reproduces` compares them. `filters[].label` is
  the human text; `sql` / `sql_params` are the exact query run. `units` is Σ units of the peer cohort.
- `links.steps` is scoped to this insight (see run steps); `links.steps_all` is the whole run. `peer_rows`, `peer_csv`,
  `both_csv` appear only on gap-to-peer and by-band findings.
- `compare` (key present only when well-defined): for `ratio` findings whose stored filters single out one group with
  exactly one 0/1 flag (e.g. `magic_flag = 1`), the **other group**: same view, same seasons, same other filters, that
  flag flipped. Omitted for gap-to-peer, count and sum findings, ratios with no flag or more than one flag filter, or
  when the other group is empty.

  ```json
  "compare": {
    "filters": [{"col": "magic_flag", "op": "=", "value": 0, "label": "Magic: No"}],
    "season_year": [2025], "n_skus": 400,
    "numerator": {"column": "cop_dollars", "label": "Cost of product", "value": 28000000.0},
    "denominator": {"column": "whsl_rev", "label": "Wholesale revenue", "value": 100000000.0},
    "rate": 0.28,
    "sums": {"cop_dollars": 28000000.0, "whsl_rev": 100000000.0, "units": 5000000.0},
    "sql": "SELECT COUNT(*) AS n, SUM(CAST([cop_dollars] AS FLOAT)) AS numerator, … FROM dbo.[v_cohort_cos_explorer] WHERE [season_year] IN (?) AND [magic_flag] = ?",
    "sql_params": [2025, 0]
  }
  ```

  `rate` = Σ numerator ÷ Σ denominator for the other group. `sums` has `cop_dollars`, `whsl_rev`, `units` (null when
  the view lacks one), so margin per SKU = (`whsl_rev` − `cop_dollars`) ÷ `n_skus` for either group (the finding's
  side comes from `/rows` `totals`). `filters` lists every filter of the other group with its label.
- `sizer.formula` is a readable form of the Sizer method; `cohort_value` (cohort COS) is derived only for `measure: cos`.
- `plain_summary` (12/3): two plain sentences for an average reader, from `pilot.insights.plain_summary`
  (`agents/sql/pilot_v6.sql`), else the proposal payload's `plain_summary`, else `null`. `plain_summary_check` (`null`
  when there's no summary) lists every dollar size in it ($K/$M or $1,000 and up; prices like "$20-30" aren't sizes) and
  `ok` is true only when each is within ±3% of the Sizer's per-season figure or total (the same tolerance as the
  Verifier's check); `allowed` shows those two as the page writes them. The detail page shows the summary only when `ok`.
- `plain_action` (12/3): one plain line saying who does what and when (at most 200 characters), from
  `pilot.insights.plain_action` (`agents/sql/pilot_v8.sql`), else the proposal payload's `plain_action`, else `null`. The
  detail page shows it as the "Next step" line when `next_step` is null.
- **pilot_v10 fields (12/3)**, all `null` until the Drop 1 backfill or the Verifier writes them (and when the columns don't exist yet;
  the BFF checks `sys.columns` every 10 minutes):
  - `next_step`: one plain line, what to check first and what to do if it holds. The page shows `next_step`, else
    `plain_action`, as "Next step", with `action.description` and `verify_check` folded under "The full steps".
  - `feasibility_score` (1–10, else `null`) and `feasibility_reason`: the "Proposed feasibility 7/10" chip and its
    reason line. No score, no chip.
  - `idea_group`: `{group_id, title}` when this item belongs to a same-money group (`pilot.insight_groups`); the page
    says "Part of: <title>". `null` otherwise.
  - `overlap_note`: a count-once line ("Shares 22 pieces (about $47K) with … Count once."), shown under "Before you start".
  - `confidence` is still returned but no longer shown anywhere.
- Dev only: `KS_V10_FIXTURE=<json>` fills null v10 fields from a file (`{"insights": {id: {...}}, "groups": [...]}`).
  Never set it in Azure.
- `review` is a **curated** view of the other-family reviewer (`dimensions`, `issues`, novelty). Humans should see the
  critique; it is never forwarded to the Analyst (the Analyst's DB role can't read `pilot.proposals`, and Ask context
  is built from the insight's title and claim only). Reviewer cost/model internals and the raw blob are not returned.
- Leads: `verify_check` names the check that would verify the lead. `whatif.available` is true for `gap_to_peer` and `gap_to_peer_by_band`.
- `evidence[]` keeps `{kind, ref, note}` as the Analyst wrote them and adds `label`, derived from `ref`: `SQL: <views or
  tables named in it>` (human names, e.g. "cohort COS view", "vendor quotes (sample)"), `Document: <title, page>`,
  `Python analysis (<csv>)`, `Photo attributes`. No URLs.
- `ledger`: same object as on the feed item.

### GET /api/insights/{id}/rows?limit=2000&side=finding

Runs the stored lineage SQL's cohort (`FROM dbo.[view] WHERE …` exactly as stored, same parameters) as
`SELECT TOP (limit+1) * … ORDER BY <sized column> DESC`, through the explore-tier guard (one SELECT, no DDL/DML/EXEC,
claim-tier view only), with a 30 s timeout and the row cap. It also re-runs the stored aggregate SQL unchanged and
reports whether it reproduces the stored number.

`side=peer` (gap-to-peer and by-band findings; `409 no_peer` otherwise, `422` for any other value) returns the **peer cohort**
instead: the stored `peer_filters` + `season_year` on the same view, with the same columns, sort and metadata, plus
`filters` (labeled, as in detail `peer.filters`). Its `check` is `{rate, stored_peer_value, reproduces}`.

```json
{
  "insight_id": "ins-0000000001", "side": "finding", "view": "v_cohort_cos_explorer",
  "columns": [
    {"name": "season_year", "label": "Season", "kind": "year", "align": "right"},
    {"name": "base_sku", "label": "SKU", "kind": "text", "align": "left"},
    {"name": "licensed_flag", "label": "Licensed", "kind": "text", "align": "left"},
    {"name": "units", "label": "Units", "kind": "count", "align": "right"},
    {"name": "whsl_rev", "label": "Wholesale revenue", "kind": "money", "align": "right"},
    {"name": "cop_dollars", "label": "Cost of product", "kind": "money", "align": "right"},
    {"name": "fixed_landed", "label": "Fixed cost (landed)", "kind": "money", "align": "right"},
    {"name": "st_pct", "label": "Sell-through", "kind": "pct", "align": "right"}
  ],
  "rows": [[2026, "SKU-0001", "Yes", 12000, 180000.0, 90000.0, 10000.0, 0.55]],
  "thumbs": ["/api/thumbs/256/2026/SKU-0001.webp"],
  "row_count": 1, "total_rows": 50, "truncated": true,
  "truncation_note": "Showing the first 1 of 50 rows, largest cost of product first. The CSV has all rows.",
  "totals": {
    "rows": 50,
    "values": {"units": 600000.0, "whsl_rev": 9000000.0, "cop_dollars": 4500000.0, "fixed_landed": 500000.0, "st_pct": 0.52},
    "method": {"units": "sum", "whsl_rev": "sum", "cop_dollars": "sum", "fixed_landed": "sum",
               "st_pct": "Units sold ÷ Units shipped"},
    "rate": {"measure": "cos", "rate": 0.50, "rate_label": "COS before tariffs (Cost of product ÷ Wholesale revenue)",
             "rate_kind": "pct", "n_skus": 50, "units": 600000.0,
             "numerator": {"column": "cop_dollars", "label": "Cost of product", "value": 4500000.0},
             "denominator": {"column": "whsl_rev", "label": "Wholesale revenue", "value": 9000000.0}},
    "note": "Computed over the full cohort in SQL, not just the rows returned."
  },
  "sort": {"column": "cop_dollars", "label": "Cost of product", "direction": "desc"},
  "basis": {"label": "Revenue basis", "values": ["booked"],
            "legend": {"booked": "Booked wholesale revenue from the COS tracker",
                       "estimated": "2027 plan: MSRP x 0.5 x latest quantity (proxy)"}},
  "limit": 1, "order_by": "cop_dollars",
  "sql": "SELECT TOP (2) * FROM dbo.[v_cohort_cos_explorer] WHERE … ORDER BY CAST([cop_dollars] AS FLOAT) DESC, [base_sku], [season_year]",
  "sql_params": ["2026", "5-10K"], "lineage_sql": "SELECT 1.0 * (…) AS value, COUNT(*) AS n, … WHERE …",
  "check": {"rerun_value": 250000.0, "rerun_n": 50, "stored_value": 250000.0, "reproduces": true},
  "csv": "/api/insights/ins-0000000001/rows.csv",
  "label": "Rows from the insight's stored lineage SQL, run read-only (explore tier)."
}
```

- **Columns**: render from `columns[]`; show `label`, never `name` (the raw SQL column, kept for keys and CSV mapping).
  Labels are plain words with no SQL or finance shorthand: e.g. `cos_ex_tariff` is "COS before tariffs",
  `cos_incl_tariff` "COS with tariffs"; the same wording is used in `sort.label`, `totals.rate.rate_label` and the CSV
  header. Raw names appear only in `sql`.
  `kind`: `money` (additive $), `money_unit` ($ per piece), `count`, `pct` (a **fraction**: 0.3235 = 32.35%; values
  can exceed 1 for small cohorts), `text`, `year`. `align`: `left | right`. 0/1 flag columns arrive as `"Yes"` / `"No"`.
  The internal thumbnail path column is dropped (use `thumbs`).
- **Totals** are computed in SQL over the **whole cohort** (same WHERE), whatever `limit` is. `totals.values` has an
  entry only for columns with a meaningful total, and `totals.method` says how: `sum`; `average per piece, weighted by
  units` (money_unit); `weighted by wholesale revenue` (COS-type ratios); or a ratio of sums (`Cost of product ÷ Wholesale
  revenue` for COS before tariffs, `Units sold ÷ Units shipped` for sell-through). Text, year, score and per-store columns have
  no total. `totals.rows` = cohort size.
- **Truncation**: `truncated` is true when the cohort has more rows than `limit` (default and max 2,000); then
  `total_rows` > `row_count` and `truncation_note` is a ready sentence. Otherwise `truncation_note` is `null`.
- **Sort** (`sort`): rows are ordered descending by what the finding is sized on.
  - **gap-to-peer, finding side:** by each row's **Above comparison** amount, its share of the gap =
    numerator − comparison rate × denominator (fixed cost (landed) − rate × units for `fixed_per_unit`, etc.; the
    rate is the Sizer's stored peer value). `sort` = `{"column": "above_comparison", "label": "Biggest gap first",
    "direction": "desc", "numerator", "denominator", "peer_rate", "formula"}`. `above_comparison` is not a returned
    column; compute it per row from `numerator` / `denominator` / `peer_rate`. The rows' amounts add up to the estimate
    before `share`. The CSVs use the same order.
  - **gap-to-peer, peer side:** by the measure's raw cost column (`fixed_per_unit` → Fixed cost (landed),
    `variable_per_unit` → Variable cost (landed), `cos` → Cost of product), `{column, label, direction}`.
  - Other methods: `cohort_sum` → its summed column; `ratio` → its numerator; the cut methods → the cost they cut;
    anything else (e.g. `cohort_count`) → the first of fixed cost (landed), exposure, cost of product, wholesale
    revenue, units.
- **Rate** (`totals.rate`, gap-to-peer findings only): the finding's measure over that cohort (Σ numerator ÷ Σ
  denominator), with both sums, `n_skus` and `units`. On `side=peer` this is the peer rate the Sizer used.
- **Basis** (optional key, present only when a real per-row basis exists; otherwise the key is absent and the UI shows
  no basis column): `values[i]` matches `rows[i]`. Two sources today: views with `revenue_basis` (`booked` vs
  `estimated` 2027 plan revenue; the raw `revenue_basis` column is then **left out of `columns`/`rows`**, so the basis
  appears once, as "Revenue basis"), and quote-grounded findings (evidence cites `fact_vendor_quote`) whose rows match a
  quoted SKU-year (`quoted` vs `estimated`, label "Cost basis"). Current quote-grounded findings are 2025-26 cohorts and
  the quotes are 2027, so no rows match and they carry no `basis`.

`thumbs[i]` matches `rows[i]` (null when the view has no SKU/year). Thumbnails can 404 (no photo for that SKU-year).
Errors: `409 no_lineage_sql | lineage_rejected | lineage_params`, `504 rows_failed` (timeout), `502 rows_failed`.

### GET /api/insights/{id}/rows.csv

`text/csv; charset=utf-8` with a BOM (opens cleanly in Excel), `Content-Disposition: attachment;
filename="<id>-rows.csv"` (`-rows-peer.csv`, `-rows-both.csv` for the other sides). Header row = column **labels**
(plus the basis label once, when `basis` applies); flags as Yes/No; numbers unformatted; same sort as JSON. Up to
20,000 rows per side (a final `# … truncated` line if hit).

`side=finding` (default) | `peer` (gap-to-peer only, `409` otherwise) | `both`: finding rows then peer rows, with a
first column `Group` = `Finding` or `Compared with`.

### POST /api/insights/{id}/whatif

gap-to-peer and by-band insights only (`409 whatif_unavailable` otherwise; by-band what-ifs keep the finding's bands and
per-band peer minimum, and their baseline is QA's restated figure when the card was restated). All fields optional; omitted ones use the insight's
stored values, while an explicit `[]` for `filters` / `peer_filters` means "no filters" (an empty peer cohort is a
`422 BAD_PARAMS` from the Sizer). Unknown fields → 422.

```json
{"share": 0.5, "measure": "cos", "season_year": [2026], "filters": [{"col": "unit_band", "op": "in", "value": ["5-10K"]}],
 "peer_filters": [{"col": "coo", "op": "=", "value": "Country B"}]}
```

```json
{
  "insight_id": "ins-0000000001",
  "inputs": {"share": 0.5, "measure": "cos", "season_year": [2026], "filters": [], "peer_filters": []},
  "params": {"share": 0.5, "measure": "cos", "measure_label": "COS before tariffs", "measure_kind": "pct", "season_year": [2026],
             "filters": [{"col": "unit_band", "op": "in", "value": ["5-10K"], "label": "Unit band is one of 5-10K"}],
             "peer_filters": [{"col": "coo", "op": "=", "value": "Country B", "label": "Country of origin is Country B"}]},
  "result": {"kind": "usd", "computed_value": 125000.0, "n_skus": 50, "impact_usd": 125000.0, "impact_pts": 0.095,
             "cohort_whsl_rev": 2000000.0, "peer_value": 0.40, "peer_n": 30,
             "top_skus": [{"base_sku": "SKU-0001", "season_year": 2026, "fixed_landed": 10000.0}],
             "view": "v_cohort_cos_explorer", "sql": "SELECT …", "params": ["2026"]},
  "seasons": [2026], "impact_per_season_usd": 125000.0, "impact_per_season_label": "average per season",
  "baseline": {"impact_usd": 250000.0, "impact_pts": 0.19, "n_skus": 50, "peer_value": 0.40, "peer_n": 30,
               "seasons": [2026], "impact_per_season_usd": 250000.0},
  "delta_usd": -125000.0, "trace_id": "…",
  "label": "Deterministic Sizer what-if (no model). Estimate, not a verified insight."
}
```

`share` is 0 (exclusive) to 1; `measure` is `cos | fixed_per_unit | variable_per_unit`; filters are
`{col, op, value}` with ops `= != < <= > >= in "not in" between "is null" "is not null" like`. Sizer errors come back as
`422` with the Verifier's code (`BAD_COLUMN`, `EMPTY_PEER`, `SMALL_PEER`, `BAD_FILTER`…); `502 verifier_unavailable`
if the hosted Verifier can't be reached (one retry is built in; a cold start takes ~7 s).

`params` is what the Sizer was actually given (after defaults), with human `label`s on every filter and
`measure_label`. `seasons` are the summed seasons; `impact_per_season_usd` = `result.impact_usd / len(seasons)` and is
**always set** here (equal to `impact_usd` for one season), labeled "average per season", so a What-If over 2025–26
can be compared with a one-season finding. `baseline` carries the same pair for the stored finding.

### GET /api/runs/{run_id}/steps

```json
{
  "run": {"run_id": "run-…", "kind": "hunt", "analyst_model": "gpt-6.2-sol", "started_at": "…", "ended_at": "…",
          "status": "completed", "tool_calls": 60, "cost_usd": 0.8, "stop_reason": "", "trace_id": "…"},
  "steps": [
    {"seq": 0, "at": "…", "tool": "run", "summary": "Hunt started with gpt-6.2-sol", "detail": "{\"trace_id\": \"…\", \"span_id\": \"…\", …}", "n_rows": null, "ms": null},
    {"seq": 1, "at": "…", "tool": "load_skill", "summary": "Loaded a playbook: keepsakes-data-map", "detail": null, "n_rows": null, "ms": 0},
    {"seq": 2, "at": "…", "tool": "sql_query", "summary": "Queried the data: count quoted SKUs", "detail": "SELECT …", "n_rows": 1, "ms": 87},
    {"seq": 9, "at": "…", "tool": "submit_proposal", "summary": "Submitted to the Verifier: <title>", "detail": "Verdict: accept. Sizer: $250,000, tag discovery. Proposal prop-….", "n_rows": null, "ms": 21000}
  ],
  "count": 3, "total_steps": 3, "scoped": false, "insight_id": null, "note": null
}
```

`?insight_id=<id>` scopes the steps to that insight: from run start through the `submit_proposal` step that produced
it, matched on the proposal id in the step, else the last accepted submission carrying the proposal's (or insight's)
title, else the last accepted one with the same Sizer $. Then `scoped: true`, `steps` = that prefix, `count` = its
length, `total_steps` = the whole run, `matched_seq` = the submission's `seq`. If no submission matches, the whole run
comes back with `scoped: false` and a `note`. `422 insight_not_in_run` if the insight came from another run, `404` if it
doesn't exist. Insight detail links here as `links.steps`.

Runs from 11/30 on are written by the Analyst (via the Verifier's `run_end`). Older runs were backfilled from App
Insights by `agents/web/backfill_run_steps.py`; those traces didn't record tool arguments, so their SQL steps say
"Queried the data (read-only SQL)" without the query, and they have `tool: run` (step 0) and `tool: run_end` rows.
Empty `steps` + `note` when nothing was recorded.

### GET /api/thumbs/{size}/{year}/{SKU}.webp

`image/webp` bytes from Blob `thumbs/<size>/<year>/<SKU>.webp`, read with the app's managed identity. `size` is `256`
or `512`. `404` when missing.

### Ask

**Pattern: threads of async turns + polling.** Answers take 15-90 s and arrive whole (no token streaming).

1. `POST /api/ask` → `202` immediately. Without `thread_id` it starts a new thread (about `insight_id` when sent, else
   general); with `thread_id` it adds a follow-up to that thread.
2. Poll `GET /api/ask/{turn_id}` every ~1.5 s (or `?wait=20` to long-poll) and show `phase_label` + `elapsed_s`.
3. On `status: timeout | error | cancelled`, show `error` and offer **Retry** (`POST` the `retry` URL). **Cancel**:
   `POST` the `cancel` URL (present while the turn is running). The Analyst's response is cancelled at the next server
   poll (≤ 0.5 s; phase `cancelled` until then) and the turn ends `status: cancelled`, `error` "You cancelled this
   question.", logged to `pilot.ask_turns` like any other turn. A turn still `waiting` behind the one above ends at once.
   A turn that completed first stays `ok`.
4. **The clock.** Send `sent_at` (browser epoch ms when the person pressed send). The server adds the gap between that
   and accepting the request (a cold-starting app holds the request ~30 s at the ingress) to `elapsed_s` and
   `latency_ms`, so a refresh shows the same clock. Ignored when negative or over 120 s (wrong browser clock). Nothing hangs: a turn ends
   by `timeout_s` (150 s) after it starts at the latest; transient Foundry errors (429/5xx/network) and failed Analyst
   runs retry automatically once (`attempt`/`max_attempts`).

```json
POST /api/ask
{"question": "Which SKUs drive this gap?", "thread_id": null, "insight_id": "ins-0000000001", "user_role": "merchant", "sent_at": 1796310000000}
```

```json
202
{
  "turn_id": "turn-20261207-0123456789", "thread_id": "conv-20261207-abcdefabcd", "conversation_id": "conv-20261207-abcdefabcd",
  "insight_id": "ins-0000000001",
  "question": "Which SKUs drive this gap?", "status": "running", "phase": "sending",
  "phase_label": "Sending your question to the Analyst", "elapsed_s": 0.0, "timeout_s": 150.0, "attempt": 0, "max_attempts": 2,
  "answer": null, "interim": null, "error": null, "created_at": "…", "run_id": null, "steps_url": null, "trace_id": "…", "response_id": null,
  "final": false, "logged": false, "log_error": null, "resumable": true, "steps_live": [],
  "retry_of": null, "poll": "/api/ask/turn-20261207-0123456789", "retry": null
}
```

Later polls: `phase` moves through only what the server observes:

| phase | phase_label | Meaning |
|---|---|---|
| `waiting` | Waiting for the answer above | A follow-up waits for the turn before it in the same thread (so it can chain from it). `elapsed_s` stays 0 until it starts. |
| `sending` | Sending your question to the Analyst | Request going to Foundry |
| `queued` | Waiting for the Analyst to start | Foundry reports `queued` |
| `thinking` | The Analyst is working on it | Foundry reports `in_progress` |
| `analyzing` | Analysis started | The Analyst's run row exists in `pilot.runs` (it has started its tools) |
| `retrying` | That attempt failed, trying again | Automatic retry |
| `cancelled` | Cancelled | Cancel requested; final once the server has cancelled the Analyst response |
| `done` / `timeout` / `error` / `cancelled` | | Final |

```json
{"turn_id": "turn-…", "status": "ok", "phase": "done", "phase_label": "Answered", "elapsed_s": 24.6, "attempt": 1,
 "answer": "Estimated … (tracker COS ex-tariff, $1.32M/pt).", "error": null, "run_id": "run-…",
 "steps_url": "/api/runs/run-…/steps", "trace_id": "…", "response_id": "caresp_…",
 "final": true, "logged": true, "log_error": null, "poll": null, "retry": null, "...": "…"}
```

```json
{"turn_id": "turn-…", "status": "timeout", "phase": "timeout", "phase_label": "No answer in time", "elapsed_s": 150.2,
 "error": "No answer within 150 s. Try again, or ask a narrower question.", "retry": "/api/ask/turn-…/retry", "...": "…"}
```

- `answer` is only the text of the Analyst's **last** assistant message. Any earlier assistant text from its tool loops
  ("I'll verify the calculation…") is in `interim` (joined with blank lines; `null` when there is none). Don't show
  `interim` by default. `pilot.ask_turns.answer` stores the final text only, so turns read back from SQL (after a
  restart, or in `/api/threads/{id}`) have no `interim`.
- **Threads.** `thread_id` and `conversation_id` are the same id; the request accepts either (`422 bad_conversation` if
  both are sent and differ). Only the thread's owner can ask in it (`404 not_found` otherwise, also for an unknown id).
  Follow-ups run one at a time and chain `previous_response_id` from the last good turn. Foundry only chains a
  `previous_response_id` inside the agent session that produced it (another session or none fails the response with
  "Cannot find an existing agent session for previous_response_id"; checked live 12/03, a stopped session still chains).
  So when the last good turn ran in a different session than this ask will use (an Analyst redeploy changed the
  versioned id), the follow-up is sent without it, prefixed with a recap of the thread's last 3 questions and answers
  (`[Earlier in this conversation …]`, clipped). If Foundry still fails a chained response that way, the turn is asked
  once more the same way, on top of the normal attempts.
- **Scope.** `insight_id` on the first question makes it a thread about that insight: every turn in it sends that
  insight's id, title, claim, tag and act-year to the Analyst as text, plus how the Sizer computed its number (from
  `lineage_json`: view, method, params, filters, season year, SKU count, impact, basis and the top 10 SKUs; no SQL text,
  run ids or reviewer output), so "Which SKUs drive this?" starts from the finding's own group. `insight_id` on a follow-up is ignored (the
  thread's scope wins). The prompt is exactly the question plus that context: **no role, user identity or reviewer critique**.
- **Warm sessions.** Every Ask from one user runs in the same Foundry agent session (`agent_session_id` =
  `ks-ask-v<Analyst version>-` + the first 24 hex of SHA-256 of the UPN), so the Analyst's sandbox stays warm between
  questions; it idles out after 30 min. A session stays on the agent version it started on, so the id carries the
  version (read from the agent, cached 5 min): after an Analyst redeploy, new asks get fresh sessions by themselves and
  nothing needs stopping; existing threads continue in the new session with a recap (see Threads). Two threads asking at once share a session (checked live 12/2).
- **Answers outlive the browser and the app.** The agent runs as a Foundry background response. The accepted question
  (`attempt` 0) and every agent response it starts (`attempt` 1..n, with `response_id`) are inserted into
  `pilot.ask_jobs` before the worker waits. If the app restarts mid-answer, the next read of that turn or its thread
  picks the response back up from Foundry (no new agent call; the deadline still counts from the first start). A
  question that never reached the agent and is older than twice the timeout ends as `error` with a `retry` link.
  `resumable` is false if the job insert failed (the answer still arrives unless the app restarts).
- Every finished turn (ok / timeout / error) is inserted into `pilot.ask_turns` with `conversation_id` (= thread),
  `user_upn`, `user_role`, `insight_id`, `latency_ms`, `response_id`, `run_id`, `trace_id`. The turn's trace id is sent
  to Foundry as W3C `traceparent`, so the Analyst's `pilot.runs.trace_id` equals the turn's `trace_id`.
- `final` is true once the turn is completely finished (stop polling). `logged` is true only if the `ask_turns` insert
  succeeded; if it failed, `logged` is false and `log_error` says so (the answer is still shown, but it can't be rated,
  since ratings need the SQL row).
- `steps_url` (`/api/runs/{run_id}/steps`) links "How the agent got here" for the answer once `run_id` is known
  (normally by the final poll). No structured citations are returned.
- `steps_live` (running turns only; `null` once final): what the agent has recorded doing so far in this turn's run, read
  from `pilot.run_steps` while it runs, `[{"seq", "tool", "summary", "n_rows", "ms"}]` (no SQL text). Empty until the
  run records a step. The client turns these into plain lines; nothing is shown that the run didn't record.
- `POST /api/ask/warm` → `202 {"warm": "started" | "recent"}`. Starts the user's agent session ahead of the first
  question, at most once per `KS_ASK_WARM_EVERY_S` (25 min; real asks count). Never a turn, never in a thread. It
  creates the session (`POST …/agents/keepsakes-analyst/endpoint/sessions`, `{"agent_session_id"}`) or, if it exists,
  starts its compute (`…/sessions/<id>/computes/default:start`, preview header `Foundry-Features: SessionCompute=V1Preview`).
  No model call, no `pilot.runs` row. Any unexpected error skips the warm-up; the Ask then just starts cold.
- A shared thread's readers can poll its turns (`GET /api/ask/{turn_id}`) but not retry them.
- Errors: `422 empty_question | question_too_long | bad_role | bad_conversation`, `404 not_found`,
  `409 still_running` (retry on a running turn).

`GET /api/threads` → your threads (up to 50), latest activity first. Includes conversations from before threads
existed (titled by their first question).

```json
{"threads": [{"thread_id": "conv-…", "title": "Which SKUs drive this gap?", "insight_id": "ins-0000000001",
  "insight_title": "…", "created_at": "…", "last_at": "…", "n_turns": 3, "running": false, "shared": false}]}
```

`GET /api/threads/{thread_id}` → readable by its owner, or by anyone signed in while it's shared; otherwise `404`.
`turns` are the finished turns (`answer` for `ok`, `error` for the rest, `retry` URL for the owner), `running` are turn
views still in progress. `mine` false means read-only; `owner` is then the owner's name (or sign-in address).

```json
{"thread_id": "conv-…", "conversation_id": "conv-…", "title": "…", "insight_id": "ins-…", "insight_title": "…",
 "insight_tag": "lead", "insight_kind": "usd", "created_at": "…", "mine": true, "owner": null, "shared": false, "share_url": null,
 "turns": [{"turn_id", "thread_id", "created_at", "insight_id", "question", "answer", "error", "status", "latency_ms",
            "run_id", "trace_id", "response_id", "steps_url", "retry"}],
 "running": [<turn views>]}
```

`POST /api/threads/{thread_id}/share` `{"shared": true}` → `{"thread_id", "shared": true, "share_url": "/#/threads/conv-…"}`.
Owner only: a reader of a shared thread gets `403 not_owner`, anyone else `404`. Sharing gives every signed-in tester read access through the link; `{"shared": false}`
takes it back. Rows are insert-only (`pilot.ask_thread_shares`), the latest wins. The link opens the app at
`#/threads/<id>`, so it still needs sign-in.


### POST /api/feedback

Four kinds. The server resolves `insight_id → proposal_id, run_id, trace_id` and `turn_id → run_id, trace_id,
response_id` from SQL; client-sent `run_id`/`trace_id`/`proposal_id` are ignored.

```json
{"kind": "verdict", "insight_id": "ins-0000000001", "user_role": "other", "role_other": "Finance", "disposition": "need_data",
 "comment": "A paired quote from the second vendor.", "issues": ["not_alike"], "page": "/insights/ins-0000000001", "app_version": "d7-1"}
```

```json
{"kind": "verdict", "insight_id": "ins-0000000001", "user_role": "engineering", "disposition": "outside", "route_to": "art_director"}
```

```json
{"kind": "answer", "turn_id": "turn-20261207-0123456789", "rating": 1, "user_role": "procurement", "comment": "optional"}
```

```json
{"kind": "app", "comment": "The rows table is hard to read on a phone.", "page": "/feed", "user_role": "merchant"}
```

```json
{"kind": "missed", "comment": "Nobody looked at packaging inserts.", "page": "Drop 1", "user_role": "art_director"}
```

```json
201
{
  "feedback_id": "fb-20261207-0123456789", "kind": "verdict", "annotation": "written", "annotation_span": "run_steps",
  "created_at": "2026-12-07T15:00:00Z",
  "links": {"insight_id": "ins-0000000001", "proposal_id": "prop-…", "run_id": "run-…", "trace_id": "…", "turn_id": null}
}
```

| Field | Rule |
|---|---|
| `kind` | `verdict` (needs `insight_id` + `disposition` from `/api/config`), `answer` (needs your own `turn_id` + `rating` 1 / -1), `app` (needs `comment`), `missed` ("What did we miss?", once per test window; needs `comment`; `page` = the drop label) |
| `disposition` | `pursue`, `need_data`, `already_known`, `drop`, or `outside` (Outside my expertise). Already-known items (`tag: rediscovery`): `known_yes`, `known_no`, `known_unsure`; on any other item those are `422 bad_disposition` |
| `feasibility_view` | Optional, any call but `outside`: `agree`, `disagree` or `unsure` (12/4). r38's `harder` / `right` / `easier` are still accepted from an old tab and stay readable on older rows |
| `feasibility_shown` | The 1-10 score the tester saw. Needed with `feasibility_view`; if left out, the server uses the item's stored `feasibility_score` |
| `feasibility_note` | Only with `disagree` (or r38's `harder` / `easier`): "What would you put it at, and why?", up to 1,000 chars |
| `comment` | Required for the four calls (`why_required`), optional and not asked for `outside`; up to 8,000 chars. For `need_data` it becomes the Ledger's Data Ask text at the next sync |
| `issues` | Verdict tags: distinct ids from `/api/config` `issues`, only on calls with `ask_issues`; `issue_exclusive` pairs can't both be sent. Stored as a JSON array. Dropped for other kinds |
| `route_to` | Only with `outside`: a list of distinct `route_roles` ids (12/4), a single id (older clients), or null. Stored comma-joined and returned that way (`"merchant,art_director"`). Anything else is `422 bad_route` |
| `reasons`, `confidence`, `change_mind` | Retired 12/3 (see `/api/config`). Still validated if sent; `outside` refuses `reasons` |
| `role_other` | With `user_role: "other"` only: the tester's own words, up to 60 chars. Ignored for other roles |
| `annotation` | `written` (App Insights accepted the Foundry annotation), `skipped` (no pass/fail: app feedback, `missed`, `outside`), `failed:<reason>`. The SQL row lands either way. |
| `annotation_span` | Which span the annotation is attached to: `run_steps` / `app_insights` (the run's root `analyst.run` span), `ask_span` (the turn's own `keepsakes.ask` span, root of the Ask trace), `feedback_span` (a `keepsakes.feedback` span the BFF records in the run's trace when the root span id isn't known) |

Errors: `422 bad_kind | bad_disposition | bad_reasons | bad_issues | bad_route | bad_feasibility | bad_confidence | bad_rating |
bad_role | role_other_too_long | missing_insight | missing_turn | missing_comment | comment_too_long | change_mind_too_long |
feasibility_note_too_long`, `404 not_found`.

### Feedback data for reporting (`pilot.feedback`)

One insert-only row per submission; a tester's newest verdict on an item is the one that counts (`ROW_NUMBER() OVER
(PARTITION BY insight_id, user_upn ORDER BY created_at DESC)`). Leave out `user_upn LIKE '%@keepsakes.invalid'` (test rows).

| Column | Meaning |
|---|---|
| `feedback_id`, `created_at`, `kind` | `kind`: `verdict` · `answer` · `app` · `missed` |
| `user_upn`, `user_name`, `user_role`, `role_other` | Who, and their self-picked role (`role_other` = their words for Other). Pre-12/2 role ids: `product_dev`, `sourcing` |
| `insight_id`, `proposal_id`, `run_id`, `trace_id` | Verdicts (and answers asked from an item): the exact agent run and trace |
| `turn_id`, `rating` | Answer ratings: 1 helpful / -1 not helpful |
| `disposition` | Verdict call: `pursue`, `need_data`, `already_known`, `drop`, `outside` (abstention; exclude it from agreement rates). Already-known items: `known_yes`, `known_no`, `known_unsure` ("Does the tool get this number right?") |
| `feasibility_view`, `feasibility_shown`, `feasibility_note` | `agree` / `disagree` / `unsure` (12/3, `unsure` from 12/4) or r38's `harder` / `right` / `easier`, the 1-10 score they saw, and the note (disagree, harder or easier only). NULL when not answered or before 12/3 |
| `comment` | The tester's words (verdict box, app note, or "What did we miss?") |
| `issues` | JSON array of verdict tags: `not_alike`, `numbers_off`, `rule_blocks`, `hurts_design`, `safe_design`, `something_else` (dropped 12/4) (12/2 rows may hold `data`, `number`, `logic`, `feasibility`, `holds_up`) |
| `route_to` | With `outside`: who the tester thinks should look, comma-joined (`merchant`, `procurement`, `engineering`, `art_director`, `finance`). Rows before 12/4 hold one id. NVARCHAR(100) from `pilot_v15.sql` |
| `reasons`, `confidence`, `change_mind` | Pre-12/3 verdicts only |
| `page`, `app_version`, `annotation` | Where it was sent from (for `missed`: the drop label), the client build, and the trace-annotation outcome |

Labels for every id are in `web/api/config.py` (`DISPOSITIONS`, `ISSUE_LABELS`, `ROLE_LABELS`, `REASONS`).

## Trace annotation (dual-write)

Each verdict and answer rating is also written to App Insights `appi-keepsakes-cos-poc` as a Foundry end-user
annotation, **before** the SQL insert (the app role can't update rows), following *Log end user feedback* (Foundry
docs, 2026-09) and `azure-ai-projects` `samples/evaluations/sample_human_evaluations.py`:

- An OpenTelemetry log record routed to `customEvents` with name `gen_ai.evaluation.result`
  (`microsoft.custom_event.name`), emitted in the annotated trace context: `operation_Id` = the run's trace id,
  `operation_ParentId` = the annotated span.
- Binary (thumbs) type: `gen_ai.evaluation.name = task_completion` (the default portal template),
  `gen_ai.evaluation.score.value` 1.0 / 0.0, `gen_ai.evaluation.score.label` pass / fail,
  `microsoft.gen_ai.human_evaluation.source = end_user`, `microsoft.gen_ai.evaluation.actor.type = human`,
  `internal_properties` = `{"gen_ai.evaluation.type":"boolean","min_value":"0.0","max_value":"1.0","threshold":"1.0","desirable_direction":"increase"}`.
- `microsoft.gen_ai.human_evaluation.id` = `feedback_id`; `gen_ai.evaluation.explanation` =
  `[tags: issues] [reason chips] comment | Would change my mind: change_mind` (empty parts left out; the last two are pre-12/3);
  answers add `gen_ai.response.id` and `gen_ai.conversation.id`; `gen_ai.agent.name = keepsakes-analyst`.
- Tags `microsoft.gen_ai.evaluation.tags.*`: `kind`, `disposition`, `reasons`, `issues`, `tester_confidence`, `insight_id`,
  `proposal_id`, `run_id`, `turn_id`, `feedback_id`, `insight_tag`, `app`, and `test` for contract-test rows (`tester_confidence` is empty since 12/3).
- Verdict → score: `pursue`, `need_data`, `known_yes` = pass; `already_known`, `drop`, `known_no` = fail (`/api/config` `score`).
  `outside` and `known_unsure` write no annotation. Tags add `feasibility_view` and `feasibility_shown` when answered.
- **No UPN or role in telemetry**: `enduser.pseudo.id` is a SHA-256 prefix of the UPN. SQL holds the identity.
- Ingestion is Entra-authenticated (the app identity has Monitoring Metrics Publisher). Query it back:

```kusto
customEvents
| where name == "gen_ai.evaluation.result"
| extend fid = tostring(customDimensions["microsoft.gen_ai.human_evaluation.id"]),
         score = todouble(customDimensions["gen_ai.evaluation.score.value"]),
         disposition = tostring(customDimensions["microsoft.gen_ai.evaluation.tags.disposition"])
| project timestamp, operation_Id, operation_ParentId, fid, score, disposition
```

## Configuration (environment)

| Variable | Default | Notes |
|---|---|---|
| `AZURE_CLIENT_ID` | `8b43309f-…` (id-keepsakes-app) | Managed identity used in Azure (`IDENTITY_ENDPOINT` present) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | read from the Foundry project | Configuration, not a credential (ingestion uses Entra) |
| `KS_APPI_ENTRA` | `1` | `0` = ingest without Entra (not for Azure) |
| `KS_SQL_SERVER`, `KS_SQL_DB` | pilot server / DB | |
| `FOUNDRY_PROJECT_ENDPOINT` | proj-keepsakes-cos-poc | Agents `keepsakes-analyst`, `keepsakes-verifier` |
| `KS_ASK_TIMEOUT_S`, `KS_ASK_MAX_ATTEMPTS` | 150, 2 | |
| `KS_ASK_POLL_S`, `KS_ASK_POLL_MS` | 0.5, 750 | Server polling of Foundry; browser polling (`/api/config` `ask.poll_ms`) |
| `KS_VERIFIER_SESSION` | `ks-web-verifier-v<Verifier version>` | Agent session the what-if reuses, so the Verifier stays warm |
| `KS_ASK_WARM_EVERY_S` | 1500 | Prewarm throttle per user (the agent session idles out after 30 min) |
| `KS_FOUNDRY_PROJECT_ID` | unset | Optional ARM id stamped on annotations |
| `KS_DEV_USER` | unset | Local only; ignored in Azure |
| `KS_EASYAUTH` | `0` | `1` = behind Easy Auth: trust `X-MS-CLIENT-PRINCIPAL*` and check the pilot group |
| `KS_ALLOWED_GROUPS` | `60f4a2ba-…` (SG-Keepsakes-IQ-Pilot) | Comma-separated Entra group object IDs let in |
| `KS_ADMIN_OIDS` | unset | Comma-separated Entra object IDs let in without the group |
| `KS_ALLOWED_OIDS` | unset | Same as `KS_ADMIN_OIDS` (access without the group, nothing more), for named non-admins |
| `KS_PREVIEW_KEY` | unset | Admin dev key (ACA secret `preview-key`), used at `/_dev` |
| `KS_PREVIEW_USER` | unset | Identity the admin dev key signs in as |
| `KS_DROP_LABEL` | `Drop 1` | Feed `meta.drop_label` |
| `KS_SUPPORT_TEAMS`, `KS_SUPPORT_TEAMS_URL` | unset | The pilot's Teams channel name and link, shown in App feedback |
| `KS_SUPPORT_NAME`, `KS_SUPPORT_EMAIL`, `KS_SUPPORT_NOTE` | Nick / nsangeorge@microsoft.com / "Questions or something broken?" | `/api/config` `support`; name and email on the no-access page |
| `KS_DATA_AS_OF` | `2026-09-28` | Fallback for `meta.data_as_of` if the 2027 quantity snapshot can't be read from SQL |
| `KS_TRACKER_AS_OF` | `2026-09-28` | COS tracker files' date (not stored in SQL) |
| `KS_API_DOCS` | `0` | `1` serves `/api/docs` and `/api/openapi.json` (local dev only) |
