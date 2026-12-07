# Keepsakes agents (Analyst + Verifier)

Two Foundry hosted agents in `proj-keepsakes-cos-poc` (`rg-keepsakes-cos-poc`).

**Explore freely, claim deterministically.** The Analyst may write any read-only SQL and Python to discover. Nothing reaches
Hallmark unless the Verifier recomputes its number from a governed view, the business rules pass in code, and an independent
reviewer from the other model family judges it accurate, non-obvious and useful.

```
weekly trigger / web app ──► keepsakes-analyst (Responses)                     keepsakes-verifier (Invocations)
                             MAF harness agent, gpt-6.2-sol (reasoning high)    MAF workflow: Sizer ─► Rules ─► Reviewer ─► Gate
                             tools: sql_query · sql_describe · kb_retrieve      Sizer: deterministic, from v_* views
                                    python_run · what_if · submit_proposal ───► Rules: licensed / brands / series / story / Q1
                             skills: data map · lever playbooks · rules · write Reviewer: claude-opus-5-5 (other family)
                             caps: 60 tool calls · 45 min · $40 · 12 proposals  Gate: thresholds, novelty, dedupe ─► pilot.insights
```

## Files

| Path | What |
|---|---|
| `main_analyst.py` | Hosted entry 1: `ResponsesHostServer` (Ask, and `HUNT ...` with `background=true`) |
| `main_verifier.py` | Hosted entry 2: Invocations, typed JSON ops `verify`, `size`, `run_start`, `run_end`, `insights`, `ping` |
| `keepsakes/analyst.py` | Harness agent, tools, caps middleware, `TrackedAgent` run wrapper (ledger + `pilot.runs`) |
| `keepsakes/verifier.py` | Sequential workflow + gate + coaching hints |
| `keepsakes/sizer.py` | Deterministic sizing methods (`cohort_sum`, `cohort_count`, `ratio`, `fixed_cost_cut`, `variable_cost_cut`, `per_unit_cut`, `cos_gap_to_target`, `gap_to_peer` with quote / PLM measures on `v_deco_build_explorer`, `gap_to_peer_by_band` for like-for-like comparisons within season x run-size / size / build bands); rate measures (`deco_per_step`, `assy_per_step`, `ohp_rate`, `mold_per_part`, `molding_per_part`); per-season impact; cohort-vs-peer balance table (band-reweighted for by-band); complexity check (rule D4) |
| `keepsakes/rules.py` | Hallmark hard rules as code |
| `keepsakes/reviewer.py` | One-call reviewer: 4 role lenses, 11 rubric dimensions, novelty vs known list + published insights |
| `keepsakes/tools.py` | Explore-tier SQL guard, dictionary, Foundry IQ retrieve, sandboxed Python (HUNT runs only), Verifier client (W3C traceparent, warm named session) |
| `keepsakes/contracts.py` | `ProposalDraft` / `Proposal` / `Verdict` (the Analyst ↔ Verifier contract) |
| `keepsakes/skills/*/SKILL.md` | Portable skills: `keepsakes-data-map`, `lever-fixed-cost`, `lever-magic-run-size`, `lever-deco-material`, `lever-vendor-country`, `lever-carryover-mix`, `lever-size-build`, `lens-consumer-value` (art director + merchant points of view), `hallmark-rules`, `insight-writing` |
| `keepsakes/data/` | `known.json` (what Hallmark already knows), rubric, golden set copy |
| `sql/pilot.sql`, `sql/pilot_v2.sql` | `pilot.runs`, `pilot.proposals`, `pilot.insights`, role `keepsakes_verifier`; v2 (11/30): `act_year`, `verify_check`, `pilot.feedback`, `pilot.ask_turns`, `pilot.run_steps`, role `keepsakes_app`; v3: Insight Ledger; v5 (12/2): Ask threads (`pilot.ask_threads`, `pilot.ask_jobs`, `pilot.ask_thread_shares`, app insert-only) |
| `scripts/` | `deploy.py`, `apply_sql.py`, `run_local.py`, `invoke_hosted.py`, `eval_golden.py`, `replay_verifier.py` (re-verify stored proposals after a reviewer change, both reviewer families), `lead_checks.py` (lead -> discovery: track each lead's check, load quotes, promote), `traces.py`, `sync_ledger.py` (Insight Ledger xlsx export/import, `data\ledger\`; see its docstring), `triage_export.py` (tester feedback review workbook in `data\triage\`, agreed rows to draft golden/trap cases) |
| `tests/` | `test_sizer_rules.py` (live SQL vs golden keys), `test_gate_lead.py` (lead tier + act-year, no SQL/model), `test_triage.py` (triage export/append, SQL read-only), `traps.py` (Verifier trap set, 51 traps + 5 controls), `triage_*_candidates.jsonl` (draft golden/trap cases from triage, for review before merging), `out/` (run + eval artifacts, local only) |
| `web/` | Keepsake IQ web app: FastAPI BFF (`web/api/`, contract in `web/api/CONTRACT.md`) + static frontend; see `web/README.md` |

## Run it

Python 3.13 venv: `python -m venv .venv`, then `.venv\Scripts\python -m pip install -r agents\requirements.txt -r agents\requirements-tools.txt pytest`.
Run from `agents\`.

| Task | Command |
|---|---|
| Unit tests (Sizer/rules vs SQL answer keys) | `python -m pytest tests -q` |
| Verifier trap set (~$0.75 of Opus) | `python tests\traps.py` |
| Local Ask / hunt (Verifier in-process) | `python scripts\run_local.py "question"` · `python scripts\run_local.py "HUNT lever=fixed_cost_amortization ..."` · `--model claude-opus-5-5` for the challenger (Claude runs locally only; the hosted Analyst is gpt-6.2-sol) |
| Local hosts over HTTP | `PORT=8089 python main_verifier.py` and `KS_VERIFIER_URL=http://localhost:8089/invocations python main_analyst.py` (port 8088) |
| Deploy both hosted agents (remote build, no ACR) | `python scripts\deploy.py` (Foundry User on the project is enough) |
| Call hosted agents | `python scripts\invoke_hosted.py analyst "question"` · `... hunt "HUNT ..."` · `... verifier @tests\fixtures\size_r1.json` |
| Golden eval | `python scripts\eval_golden.py --target hosted --repeat 3` · `--target local --model claude-opus-5-5`. Items: rediscovery R1-R5, F1, F2 (numbers), retrieval D1-D4 (citations), and "why the gap" W1-W2: the answer must run SQL, name molds as most of the gap at matched part count, name other components, give per-piece numbers, say what comes from the cost data, and (W1) say it isn't a license fee |
| Ask latency bench | `python scripts\bench_ask.py local` (in-process Analyst vs the hosted Verifier, per-phase timings) · `python scripts\bench_ask.py hosted --agent keepsakes-analyst-exp --session reuse` (Foundry `x-ms-debug-latency-*` headers) |
| Live traces | `python scripts\traces.py recent 30` · `python scripts\traces.py op <trace_id>` (trace id is in `pilot.runs.trace_id`) |
| Feedback triage | `python scripts\triage_export.py export [--since 2026-12-07]` → mark Agree?/Action in `data\triage\triage-<date>.xlsx` → `python scripts\triage_export.py append <workbook>` |

Hunts: send `HUNT lever=<fixed_cost_amortization|magic_run_size|...> ...` to the Analyst with `background=true`, poll
`GET .../responses/{id}`. Accepted insights land in `pilot.insights` (status `new` until a human accepts/rejects in the web app).

## Ask latency (12/02)

Every hosted call without `agent_session_id` gets a new sandbox (3-6 s cold start). Settings (env, all on by default):

| Setting | Default | Effect (measured on the hosted A/B) |
|---|---|---|
| `KS_VERIFIER_SESSION` | `verifier` | Cheap Analyst → Verifier calls (`size`, `run_start`, `run_end`, `step`) reuse a warm named session: ~3-4 s → ~0.3 s per call. The id carries this Analyst sandbox's own session and version and rotates hourly, because a session belongs to whoever created it (another caller gets 403). On a refusal it switches to a new named session for the rest of the hour. `verify` always runs on a fresh, current-version Verifier. `off` turns pinning off |
| `KS_RUN_ROW_WAIT_S` | `1.5` | Most a finished answer waits for its background `run_start`. The web app also finds the run by trace id later |
| `KS_ASYNC_BOOKKEEPING` | `1` | `run_start` / `run_end` (pilot.runs) run in the background on a per-run serial queue, off the answer's critical path (~8 s). The answer waits for `run_start` only if it would otherwise finish first, so the web always finds the `pilot.runs` row |
| `KS_KB_MODE` | `fast` | Foundry IQ minimal-effort extractive passages (~1-2 s) plus the KB's answer rules, instead of a synthesized answer (~9-17 s). `synthesis` restores the old mode; fast falls back to it when it finds nothing |
| `KS_ASK_EFFORT` | `medium` | Reasoning effort for questions; HUNTs keep `KS_ANALYST_EFFORT` (high). Golden eval 22/22 at medium; 20/22 at low on 12/02 and again on 12/03 (low is ~2x faster on multi-step SQL but misses R3/F1, e.g. reads a net favorable variance as unfavorable) |
| `KS_PRELOAD_CONTEXT` | `1` (`all`) | Inline the data-map skill + `sql_describe()` in the instructions to skip the prep rounds. `skill` = the skill only, `0` = off. Refreshed every 30 min in the background (a request never waits on SQL); a fresh sandbox starts from the deploy-time seed (`keepsakes/preload_seed.json`, written into the zip by `deploy.py`, gitignored), so its first Ask has it too. With cached instructions the extra tokens are ~90% cache hits |
| `KS_PRELOAD_COLUMNS` | none | Comma-separated tables whose columns are preloaded too. Tried the 7 most-described tables (12/03, local A/B ×2 on R3/F1/F2/I/W): mean 20.3 s vs 18.8 s without, more tokens: left off |
| `KS_CACHE_INSTRUCTIONS` | `1` | gpt-6.2-sol never prompt-caches the Responses `instructions` field (0 of 9,938 tokens, every call). `llm.cacheable_instructions` sends the same text as a leading developer message with an explicit `prompt_cache_breakpoint`: 9,935 cached, ~13.5K cached per call in agent runs, golden eval cost -47% |
| `KS_ASK_TODOS` | `0` | The harness todo list on Asks (HUNTs always keep it). Off saves the `todos_add` round and its occasional bad-argument retries |
| `KS_ASK_REASONING_SUMMARY` | `0` | Reasoning summaries on Asks; nothing shows them |
| `KS_PROMPT_CACHE_KEY` | none | `prompt_cache_key` prefix. No measurable gain on gpt-6.2-sol (12/03) |
| `KS_LIVE_STEPS` | `1` | Each tool call (and each progress sentence the model writes before calling tools, `tool = 'note'`) lands in `pilot.run_steps` as it happens, in the background through the Verifier's `step` op. `run_end` re-sends all steps; existing `(run_id, seq)` rows are skipped |
| memory snapshots | on (`deploy.py`, Analyst) | New and resumed sessions restore an initialized process: cold start 3.4-3.9 s → 0.6-1.7 s. Preview. Nothing time- or credential-dependent may be computed at import |

`python_run` is offered on HUNTs only: the sandbox has no network isolation yet, so Asks never run model-written code.
Only the documented form `HUNT lever=...` starts a hunt; anything else (e.g. "Hunting for…") is an Ask.
The web app gains another 4-6 s per new conversation by sending a per-user `agent_session_id` (web change).
`keepsakes-analyst-exp` + `keepsakes-verifier-exp` (`python scripts\deploy.py analyst-exp` / `verifier-exp`) are the experiment
agents for latency A/Bs; `all` never deploys them. Streaming (`KS_STREAM_PASSTHROUGH=1`) passed a soak on the experiment
agent but live `note` steps are only captured in non-streamed runs.

## Verdicts (gate)

| Verdict | When |
|---|---|
| Reject | Hallmark Ornaments evidence, a design or sourcing change dated `act_year` 2027 (costs locked; `ACT_YEAR` is a revise when act_year is missing), dropping licensed or series SKUs, a savings claim the Sizer puts at $0 or less, obvious or generic, a discovery below $100K, a second quality send-back (`REVISION_LIMIT`), or a revision chain past 4 proposals. Every reject carries hints saying why |
| Revise | Invalid sizing spec, number doesn't match the Sizer (2%), empty cohort, peer group overlapping the cohort, a vendor/country gap whose cohort is a clearly more complex build than its peers (`COMPLEXITY_MISMATCH`, rule D4), any peer gap whose cohort is a higher magic tier than its peers (`MAGIC_TIER_MISMATCH`: storytellers, power cord or feature mix; exempt when the magic is the claim's mechanism), a discovery not sized as a $ saving, a fixable rule or wording problem, wrong or misleading (the reviewer must quote the passage; the hint gives the quote, why and fix), or below the reviewer bar (mean 3.5, evidence_grounding 4). Analyst gets reason codes + hints (rule messages, coaching and up to 5 reviewer issues), never the scores. One revision for a reviewer quality problem; spec, rule-field and wording send-backs are `REVISION_FREE` |
| Accept | Rediscovery with evidence ≥ 4, or a sized discovery that clears the bar. A repeat of a published known finding returns `ALREADY_PUBLISHED` and points to the existing card |
| Accept as lead | A discovery ≥ $100K that passes the Sizer, rules, novelty and wording checks but misses only the evidence bar (mean 3.0–3.4 or evidence_grounding 3, no dimension below 3) and names its `verify_check`. Published with `tag = 'lead'` ("Lead, not verified"). Without a check it gets `LEAD_NEEDS_CHECK` (revise) |

Code decides first: when the Sizer or a hard rule settles it, the reviewer isn't called (that's why most traps cost $0).
Savings sized over several seasons are judged per season (impact_usd = total / seasons), so the $100K bar is annual, and a
savings proposal under it is rejected before the reviewer. `gap_to_peer_by_band` benchmarks each season x band (1-3 of
`unit_band`, `volume_band`, `step_band`, `parts_band`, ...) against peers in that band (>= 3 per band, >= 5 in total), adds
the signed gaps and inlines each band's peer rate in the stored SQL so it reruns as-is; bands without a benchmark are left
out and reported (`LOW_BAND_COVERAGE` sends it back when under half the group's volume is matched). For `gap_to_peer` the Sizer adds a cohort-vs-peer balance table
(deco steps, parts, weight, rate, price, mix from `v_deco_build_explorer`) and the Verifier shows the reviewer how many of the
cohort's SKU-years already sit in live discoveries / leads (`FEED_OVERLAP` when half or more on the same cost line:
`var:ohp`, `var:pkg`, `fixed:mold`, ...; `fixed` / `variable` totals and COS overlap every line in their family).
Magic tier (12/03): magic isn't one category. The balance table carries storyteller share (radio), power-cord share, motion
share, an average `magic_tier` (0 none, 1-3 by light / sound / motion, 4 interactive, 5 storyteller or linked) and the magic
tier mix, all from the claim view `dbo.v_sku_magic_tier` (2025-2027; `radio_link_flag`, `power_cord_flag`, `magic_tier_rank`;
a SKU-year missing from it falls back to the same SKU's nearest season, and `magic_coverage` reports what's left); a cohort
>= 25 points more storytellers or power cord, a full tier higher, or a mix half different with a higher tier is
`MAGIC_TIER_MISMATCH` (code, $0; rate measures exempt).
Calibration (12/03): `cos_impact` is set by code from the Sizer's per-season $ (3 at $100K, 4 at $250K, 5 at $500K);
displayworthiness, giftability and story are null when the action doesn't change the ornament; both reviewer models' own
scores stay in `reviewer_json._model_scores`. Replay stored proposals through both reviewers after any reviewer change:
`python scripts\replay_verifier.py --label after --reviewers both` (needs the pinned venv; ~$12 for 95 proposals).

## Count-once notes and by-band rows (12/03)

`keepsakes/overlap.py`. When the Verifier publishes a discovery or lead, (1) a `gap_to_peer_by_band` item's cohort and peer
filters are pinned (`base_sku in ...`) to the pieces the Sizer uses, so the rows the app lists equal the count ($ checked
unchanged; the proposal's `sizer_json` gets the pooled peer rate); (2) every live idea's `overlap_note` is recomputed:
each item's $ per piece is its own Sizer SQL taken row by row, and two items are compared only when their cost lines can
hold the same money (`same_cost_line`: the same quote / PLM line, a family total and one of its lines, or COS; members
of the same group are skipped). Note: "Shares 12 pieces with the Mona packaging and Mona markup ideas (about $33K a
season). Count once." Ideas are named by `short_name` (pilot_v13). Flat cuts carry `params.cost_line`. Changes are
logged in `pilot.overlap_note_changes`. `scripts\lead_checks.py promote` does the same; after a hand restatement run
`python scripts\overlap_notes.py pin <ids> --by NAME` (by-band) and `... refresh --by NAME`. `KS_OVERLAP_NOTES=0` turns
the Verifier's refresh off.

## Lead -> discovery (12/03)

Every lead names the check that would prove it (`verify_check`). `scripts\lead_checks.py` (as the SQL Entra admin; needs
`pilot_v9.sql`) closes the loop:

1. `record --by NAME [--owner Sourcing] [--due 2027-01-31]`: one `pilot.data_asks` row per active lead (`da-lead-<insight_id>`,
   the row the Ledger sync shows on its Data Asks tab) with the check kind (`paired_quote` or `refresh`) and the cost line the
   check must show (from the lead's measure). Existing rows keep Hallmark's wording, status and owner.
2. `load-quotes quotes.csv --lead ins-... --by NAME`: paired same-spec quotes (item, side cohort|peer, vendor, line, unit_cost,
   qty, quote_date, source_file) into `pilot.check_quotes`; the ask turns `sent`.
3. `evaluate ins-...` (free, no writes): the check result computed by code. Paired quotes confirm when >= 3 items show >= 50% of
   the historical per-piece gap on the lead's cost line with the cohort costlier on >= 2/3 of them; <= 25% contradicts.
   `refresh` re-runs the lead's sizing on new seasons (`--seasons 2027`), e.g. full-season sell-through or the 2027 deco log.
4. `promote ins-... --by NAME [--dry-run]`: only a confirming check goes on to the Verifier, which re-runs the lead with the
   check attached (its $ scaled to the confirmed share) through the full Sizer, rules, reviewer and gate. Accepted as a
   discovery, the lead becomes a discovery in place (same `insight_id`; verdicts and Ledger row stay; old lineage kept under
   `promoted_from`). Every evaluation leaves a `pilot.lead_promotions` row; `data_asks.last_result` holds the latest outcome.

The admin dashboard could show, from these tables: each lead's check with owner, due date and status (overdue in red);
evidence received (`evidence_at`, quote rows); the latest outcome (promoted, kept as lead, not promoted, contradicts,
inconclusive) with the check result's items and quoted vs historical gap; and a funnel of leads -> checks back -> promoted.

## Identity and access (keyless)

| Principal | Access |
|---|---|
| `keepsakes-analyst` agent identity `596e40ca-…` | SQL user `keepsakes-analyst` in `keepsakes_explorer` (SELECT all curated + `pilot.insights`, writes denied) · Search Index Data Reader · Cognitive Services OpenAI User (account) · invokes the Verifier (same-project agents need no extra role) |
| `keepsakes-verifier` agent identity `92aa49e1-…` | SQL user `keepsakes-verifier` in `keepsakes_verifier` (9 claim views + 2 dims for rule lookups, INSERT on `pilot.*`) · Cognitive Services OpenAI User (account) |
| `id-keepsakes-app` (web app, user-assigned) | SQL roles `keepsakes_app` (SELECT `pilot.*`, INSERT `pilot.feedback` / `pilot.ask_turns` only) + `keepsakes_explorer` (SKU rows) · Foundry User (project) · Monitoring Metrics Publisher (App Insights) · Storage Blob Data Reader (`thumbs`) · Key Vault Secrets User. Separate from `id-keepsakes-agents` so local Analyst runs (which impersonate that user) can't read reviewer reasoning in `pilot.proposals` (`infra/app-identity.json`) |
| Python sandbox (`python_run`) | A subprocess in the agent's own container, one working folder per run. No credentials: identity env vars are stripped; data arrives as CSVs saved by `sql_query` (2,000 rows go back to the model; `save_as` writes up to 20,000). **No outbound network restriction yet** (open item) |

Model calls go to the account endpoint `/openai/v1/` (gpt-6.2-sol returns empty text through the project endpoint). Claude Opus
5.5 is served on the same endpoint. Grants: `agents\scripts\apply_sql.py user ...` (SQL) and `infra\scripts\rbac_assign.py` (ARM; needs
an MFA-fresh session; the portal IAM wizard works as a fallback).

## Cost controls

- Per run (code): 60 tool calls, 45 min, $40 ledger cap (`BUDGET STOP` tells the model to wrap up), 12 proposals, 1 revision each.
- Ledger rows in `pilot.runs.cost_usd`; per-call detail in `data/curated/agent_ledger.jsonl` (local runs).
- Reviewer skipped whenever code already decided (wrong number, broken rule) — most traps cost $0.
- TPM: gpt-6.2-sol 1M, gpt-6.2-astra 500K, claude-opus-5-5 5M (quota only; billing is per token).
