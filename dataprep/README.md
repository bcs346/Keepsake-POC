# Data prep runbook

Every source is on Azure and validated (11/20/2026). Access is keyless end to end (no keys or connection strings in our code; note the pre-existing Foundry account `fdry-keepsakes-cos-poc` still has API keys enabled), and agents have two governed ways into the numbers plus one into the documents. Latest end-to-end result: [`DATA_SUITE_REPORT.md`](DATA_SUITE_REPORT.md), produced by `python dataprep\test_data_suite.py`.

## How agents consume the data

**Explore freely, claim deterministically.** Agents can write their own SQL to discover. Any $ or COS-point figure shown to Hallmark is recomputed by the Sizer from a governed view.

| Need | Endpoint / object | Identity → permission | Notes |
|---|---|---|---|
| **Explore** (Scout, chat drill-down) | Azure SQL `sql-keepsakes-cos-poc.database.windows.net` / `sqldb-keepsakes-cos`, all `dbo` tables + views + dictionary | `id-keepsakes-agents` (UAMI, client `8520db3f-…`) → role **`keepsakes_explorer`**: SELECT + VIEW DEFINITION only | Reference tool: [`sql_explore.py`](sql_explore.py) (`query()`, `describe()`). It allows one SELECT/WITH statement per call, blocks writes and escapes, applies a 30 s timeout and a 2,000-row cap (agent tool `save_as` writes up to 20,000 rows to CSV for Python), and labels results "exploratory". SQL auditing logs every batch to Log Analytics |
| **Claim** (Sizer, feed cards, business case) | SQL MCP Server (Data API builder 2.0.8) `ca-keepsakes-dab`: `http://ca-keepsakes-dab/mcp` (MCP), `/api/<view>` (REST). **Internal ingress only** | DAB runs as `id-keepsakes-dab` → role **`keepsakes_reader`**: SELECT on the 9 claim views + dictionary | MCP tools: `describe_entities`, `read_records`, `aggregate_records` (no write tools). Entity and field descriptions come from the dictionary. Scales to zero; first call ~10–20 s |
| **Documents** (why / what the team decided) | Foundry IQ knowledge base `kb-keepsakes` on `srch-keepsakes-cos-poc`: retrieve API or MCP `…/knowledgebases/kb-keepsakes/mcp` | Foundry project MI (connection `kb-keepsakes-mcp`) or `id-keepsakes-agents` → Search Index Data Reader | 75 files (73 PDFs + 2 workbooks; +3 on 12/03: 2027 COS Tracker and Pre-Cost Form method tabs, HO 2026 interests), 1,375 chunks. CU layout and tables, figure descriptions by gpt-6.1-sol, text-embedding-3-large; answers cite document + page and keep HO separate from Keepsakes |
| **Schema / meaning** | `dbo.meta_table`, `meta_column`, `meta_rule`, also [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) | Both roles | 35 objects, 937 columns (all documented, with live null %, distinct count, range and top values), 32 rules/traps |
| **Sandbox files** (Scout's code interpreter) | Blob `curated/v1/*.parquet` (same snapshot as SQL) | `id-keepsakes-agents` → Storage Blob Data Reader | The sandbox gets no credentials; the orchestrator copies extracts in |
| **Thumbnails** (UX) | Blob `thumbs/256|512/<year>/<SKU>.webp` | same | Display only |
| **Eval** | Blob `eval/v1/golden_v1.jsonl` (30 items), `rubric_v1.json` (10 hard rules, 11 dimensions) | same | Answer keys computed from SQL (R1, R2, R3, R5 verified) |

## What's on Azure (`rg-keepsakes-cos-poc`)

| Resource | Holds / does |
|---|---|
| `stkeepsakescospoc` | `raw` (11/19 export, 1,021 files, record copy; time-based WORM 42 days from creation ≈ 12/31, policy **unlocked** so an admin could still remove it; SHA-256 per blob; + `2026-11-30-vendor-quotes/` 30 .xls, not in Foundry IQ; + `2026-12-02-plm-qty-deco/` 5 files: PLM line sheets 2025-27, the 2027 Qty COS re-send (content-identical to the 11/19 copy) and 3 H.K. deco-steps logs, not in Foundry IQ; + `2026-12-03-tracker-precost-ho/` 3 files: 2027 COS Tracker (with COS categories), Hallmark's Pre-Cost Form (rate card) and the HO 2026 interests docx; all three also prepped into `kb-docs`) · `kb-docs` (75 prepped files, the only container an indexer reads) · `curated/v1` (Parquet star tables, dictionary, tie-outs, view SQL, DAB config) · `thumbs` (1,890) · `eval/v1`. **Shared key disabled** |
| `sql-keepsakes-cos-poc` / `sqldb-keepsakes-cos` | Serverless GP_S_Gen5_2, **free offer** (bills over the free limit since 12/3), auto-pause off for the pilot testing window (back to 60 min after 12/18; see `agents/web/README.md`); Entra-only; auditing → `log-keepsakes-cos-poc`. 10 tables, 6 views, 3 dictionary tables, 2 roles, 2 managed-identity users. Since 11/30 also 3 explore-only vendor-quote tables (`fact_vendor_quote` 30, `fact_vendor_quote_pkg` 210, `fact_vendor_cost_impact` 42; [`etl_quotes.py`](etl_quotes.py); sample of 30 Forward Freeland Thailand 2027 quotes, rule V1; read via `keepsakes_explorer`'s schema-wide SELECT, not granted to `keepsakes_reader`/`keepsakes_verifier`). Since 12/02 also 3 explore-only tables from the 12/02 delivery: `fact_plm_line` 1,989 ([`etl_plm_lines.py`](etl_plm_lines.py); PLM line sheets 2025-27, rules P1-P3), `fact_deco_quote` 1,221 and `ref_deco_step_kpi` 50 ([`etl_deco_steps.py`](etl_deco_steps.py); H.K. deco-steps log 2024-26, all vendors, rules D1-D3); same grants as the quote tables. Since 12/03 also 7 explore-only tables from the 2027 COS Tracker ([`etl_tracker_2027.py`](etl_tracker_2027.py): `fact_sku_cost_2027` 459, `ref_cos_category_2027` 32, `dim_line_sheet_2027` 486, `fact_cos_tracker_2027_snapshot` 224, `ref_tracker_2027_assumption` 22; rules T1-27..T3-27) and the Pre-Cost Form ([`etl_precost_form.py`](etl_precost_form.py): `ref_precost_rate` 525 with `as_of` per row, `fact_component_cost_2019` 1,282; rules PC1-PC2), PLM magic tier / `coo_code` columns on `fact_plm_line` (MG1, CO1) and the claim views `v_sku_magic_tier` and `v_sku_cost_2027` (the 2027 tracker plan per SKU with units; both granted to `keepsakes_reader` and `keepsakes_verifier`, both DAB entities since revision cfg1203b). Since 11/21 also schema `pilot` (`runs`, `proposals`, `insights`; [`agents/sql/pilot.sql`](../agents/sql/pilot.sql)), role `keepsakes_verifier` (9 claim views + 2 dims, INSERT on `pilot.*`) and the agent-identity users `keepsakes-analyst` (in `keepsakes_explorer`, also SELECT on `pilot.insights`) and `keepsakes-verifier` |
| `srch-keepsakes-cos-poc` (Foundry IQ Serverless) | `ks-keepsakes-docs` (Blob, standard = Content Understanding, **managed identity**) → `ks-keepsakes-docs-index`; `kb-keepsakes` (gpt-6.1-sol via MI). **API keys disabled**; semantic ranker standard |
| `fdry-keepsakes-cu-scus` (South Central US) | Content Understanding, `text-embedding-3-large`, `gpt-6.1-sol` (1M TPM each). **Local auth disabled** |
| `fdry-keepsakes-cos-poc` (existing) | `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-sol`; project connection `kb-keepsakes-mcp` (ProjectManagedIdentity) |
| `cae-keepsakes-cos-poc` | `ca-keepsakes-dab` (SQL MCP Server), job `job-keepsakes-dab-smoke` (in-environment test; $0 idle) |
| `id-keepsakes-agents`, `id-keepsakes-dab` | User-assigned identities: explore tier and claim tier |
| `log-keepsakes-cos-poc`, `budget-keepsakes-cos-pilot` | Logs (0.5 GB/day cap) · $1,500 budget alerts |

Everything is in [`infra/main.bicep`](../infra/main.bicep) (`az deployment group create -g rg-keepsakes-cos-poc -f infra\main.bicep -p "@infra\main.parameters.json"`). Role assignments are in [`infra/scripts/rbac_assign.py`](../infra/scripts/rbac_assign.py) (idempotent).

## Re-run order

```powershell
python dataprep\sheetcache\cache_sheets.py                       # cache workbook cell values to data\cache (local, read-only)
python dataprep\etl_curated.py                                     # -> data\curated\*.parquet + tieouts.json (exit 1 on a failed tie-out)
python dataprep\photo_attributes.py run; python dataprep\photo_attributes.py thumbs; python dataprep\photo_attributes.py finalize; python dataprep\photo_attributes.py aliases   # aliases: <size>/<year>/<SKU>.webp + thumbs/index/fallback_v1.json
python dataprep\views.py build                                     # -> dataprep\sql\views.tsql.sql
python dataprep\load_sql.py load                                   # tables, views, roles, MI users -> Azure SQL (+ tie-out check)
python dataprep\etl_quotes.py                                      # 30 vendor quotes (.xls, xlrd) -> 3 Parquet + 3 explore tables (exit 1 on a failed tie-out)
python dataprep\etl_plm_lines.py                                   # 12/02 PLM line sheets 2025-27 -> fact_plm_line (exit 1 on a failed tie-out)
python dataprep\etl_deco_steps.py                                  # 12/02 deco-steps logs 2024-26 -> fact_deco_quote + ref_deco_step_kpi (after etl_plm_lines)
python dataprep\etl_tracker_2027.py                                # 12/03 2027 COS Tracker -> 5 tables (snapshot images read once by gpt-6.2-astra, cached)
python dataprep\etl_precost_form.py                                # 12/03 Pre-Cost Form -> ref_precost_rate + fact_component_cost_2019
python dataprep\data_dictionary.py                                 # meta_* tables + DATA_DICTIONARY.md (fails if a column is undocumented)
python dataprep\etl_quotes.py publish                              # quote Parquet + quote_tieouts.json + DATA_DICTIONARY.md -> Blob curated/v1
python dataprep\etl_plm_lines.py publish; python dataprep\etl_deco_steps.py publish   # same for the 12/02 tables
python dataprep\etl_tracker_2027.py publish; python dataprep\etl_precost_form.py publish   # same for the 12/03 tables
python dataprep\views.py validate                                  # claim-tier tie-outs in Azure SQL
python dataprep\build_eval.py                                      # golden set; answer keys from SQL
python dataprep\dab\build_dab_config.py                            # then redeploy infra\main.bicep to load the config into DAB
python infra\scripts\upload_blob.py raw|kb-docs                    # + `verify raw|kb-docs`
python dataprep\prep_docs_pdf.py                                  # strategy docs -> PDFs in data\prepped (Windows + Office)
python dataprep\foundry_iq.py create ks-keepsakes-docs kb-docs; python dataprep\foundry_iq.py kb kb-keepsakes ks-keepsakes-docs
python dataprep\test_data_suite.py [--dab]                         # end-to-end readiness (writes DATA_SUITE_REPORT.md)
```

All scripts use your Entra sign-in (`az login`); no keys anywhere. `data\` is gitignored and normally sits at the repo root. If it lives elsewhere, set `$env:KEEPSAKES_DATA_ROOT` to the folder that holds it (honoured by `load_sql.py`, the 12/02 ETLs and `upload_blob.py`); for `test_data_suite.py` also link it (`New-Item -ItemType Junction -Path data -Target <that folder>\data`), since `views.py`, `sql_explore.py` and the smoke tests resolve `data\` relative to the repo.

## Validation (11/20)

| Area | Result |
|---|---|
| Tie-outs (SQL) | 2025 tracker $154.31M / 31.75% · 2026 $130.99M / 32.35% · **R1 165 SKUs / $863,691** · R2 94 / 57 · **R3 +$1.84M / −$3.15M / net −$1.31M, 82 SKUs** · **R5** Accessories 63%, Mini Acc. 48%, Line Ext. 46%, Magic 40%, Family 22%, Baby 20% (category covers 97.6% of 2026 revenue) · fixed $/unit $4.37 (<5K) → $0.25 (40K+) · fixed pts 6.14 / 6.30 / 6.06 |
| Explore tier | A hand-written query run through the explore tool as `id-keepsakes-agents` reproduced licensed tooling load (7.97 vs 3.96 fixed pts, 2026) and mold $ rising with photo part count ($8.5K → $19.8K). 7 write/escape patterns rejected by the tool. Separately, a 9-case role matrix shows the database itself denies writes and DDL |
| Claim tier (DAB, from inside the environment) | Root status healthy · REST R1 = 165 rows / $863,691.01 · write → 403 · MCP initialize, tool list (read-only), `describe_entities`, `read_records` all pass |
| Foundry IQ | Re-indexed on managed identity: 72/72 files, 0 failures, 4 min · retrieval answers cite pages, keep HO separate, ~8–16 s |
| Foundry project | Prompt agent + KB MCP via project MI: 5/5 |
| Security | Storage shared key off, Search keys off, CU local auth off, SQL Entra-only + audited, DAB internal-only, 13 role assignments present, raw WORM + SHA-256 spot check |

## Decisions made while building

| Decision | Why |
|---|---|
| **12/03 delivery: 2027 tracker and Pre-Cost Form as explore tables; claim views for magic tiers and the 2027 cost plan** (12/03) | 2027 plan rows stay out of `fact_sku_cost` because the claim views read it without a year filter (T1-27). Hallmark's rate card keeps each value's vintage (`as_of`, PC1); the 2019 component list is structure, not price (PC2). Tracker snapshot screenshots are model-read and kept only when rows sum to the image's own grand total (7 of 8; T3-27). The PLM magic coding gets a claim view (`v_sku_magic_tier`) because the Verifier / Sizer magic-tier check needs it for 2027 and can't read explore tables. The 2027 plan gets `v_sku_cost_2027` so 2027 cost claims can be sized and served through DAB. Workbook method tabs (tracker Notes, Pre-Cost method tabs) and the HO docx went to Foundry IQ; their numbers come from SQL. Zip audit: every file in the 12/03 delivery zip is in SQL, Foundry IQ, the photo set or a documented exclusion (PII, pilot tester material, duplicates) |
| **12/02 delivery: additive explore tables, existing PLM tables and claim views untouched** (12/02) | `fact_plm_line` carries the 11/06-11/30 PLM pull keyed on line-sheet year; `dim_sku_year` / `fact_fixed_cost_component` stay on the 10/30 pull (keyed on original sell year) because the claim views, golden keys and R1-R5 tie-outs run on them. Deltas are rules P1-P3. The Qty COS re-send is content-identical to the loaded file (0 cell differences; dashboard = R1/R2/R3), so nothing was reloaded. The `(sale year 2025)[34].xls` deco file is a cell-identical duplicate and was not copied. Nothing went to Foundry IQ: all three sources are numeric workbooks and numbers come from SQL. No claim-tier view yet: vendor cohorts can be sized via `coo`; deco-step / size cohorts need a new view + DAB redeploy (open decision) |
| **Two tiers: explore (agent-written SQL over curated tables) + claim (6 governed views via DAB)** (11/20) | The curated tables already fix the traps in the raw workbooks; six views can't anticipate the non-obvious cohort. Numbers shown to Hallmark stay reproducible because the Sizer recomputes them from a view. Useful exploratory queries get promoted to views |
| Sources: 6 workbooks to SQL, the COS report guide to Foundry IQ, Finance Baselines summary only | The ETL reads the relevant sheets of the 6 .xlsx files (PLM, COS trackers 2025/2026, 2027 Qty, Holiday 2026 ST, SKU Sales 2025). The COS report guide (.docx) is a document, so it went to Foundry IQ. Finance Baselines is restricted: only summary figures ($ per COP point, 2027–29 targets) are hand-entered in `ref_metric`; the workbook is neither loaded nor indexed |
| ETL, photos and PDF prep run from the local copy | The local `data/raw` is hash-identical to Blob `raw`; only the Foundry IQ indexer reads from Blob (`kb-docs`). `curated` and `thumbs` in Blob are outputs |
| DuckDB removed (11/20) | Azure SQL is now the single engine for validation, eval keys and agents. Parquet stays as the snapshot exchange format and the sandbox input |
| DAB config mounted from a Container Apps secret, not baked into an image | No container registry to run or pay for; config is regenerated from the dictionary and redeployed with Bicep |
| DAB internal ingress | Its read permission is anonymous inside the environment; nothing is internet-reachable. Entra auth on DAB needs an app registration (Hallmark-only) |
| Managed identity everywhere; keys disabled at the resource | RBAC Admin granted 11/20. CU keys can't be regenerated while local auth is off; regenerate before ever re-enabling it |
| CU capacity 1M TPM | At 150K, figure verbalization hit 429s and 8-minute CU timeouts. Re-index now takes 4 min with 0 failures |
| Photos by direct calls, not Batch | No Batch SKU for gpt-6.2-astra. $16.69 for 944 photos |
| gpt-6.1-sol for the knowledge base and the Foundry test agent | KB supports up to 6.1-sol. The Agent Service returned empty output for gpt-6.2-* on 11/19; recheck when building agents |
