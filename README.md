# Keepsakes IQ

Code for the Keepsakes cost-of-sales (COS) pilot that Microsoft and Hallmark run in the `Hallmark AI` subscription
(resource group `rg-keepsakes-cos-poc`, Central US). Two Foundry hosted agents look for cost-saving opportunities in the
Keepsakes line and check each other's work. A web app shows the findings to Hallmark testers and collects their verdicts.

- The Analyst (`agents/main_analyst.py`) explores the data with read-only SQL, Python and the document knowledge base,
  then submits proposals.
- The Verifier (`agents/main_verifier.py`) recomputes every number from a governed SQL view, applies Hallmark's business
  rules in code, and asks a reviewer from a different model family whether the finding is accurate, new and useful.
  Only proposals that pass all three are published to `pilot.insights`.
- The web app (`agents/web/`) is a FastAPI backend plus a static frontend on Azure Container Apps, behind Entra sign-in.

```
web app / weekly trigger ─► keepsakes-analyst ──submit_proposal──► keepsakes-verifier ─► pilot.insights
                            SQL (explore tier)                     Sizer ─► Rules ─► Reviewer ─► Gate
                            Foundry IQ (documents)                 SQL (claim tier views)
```

## Layout

| Path | What it holds |
|---|---|
| `agents/keepsakes/` | Agent code: `analyst.py`, `verifier.py`, `sizer.py` (deterministic sizing), `rules.py` (hard rules), `reviewer.py`, `tools.py` (SQL guard, retrieval, sandbox), `contracts.py` (Analyst/Verifier schema), `tracing.py` |
| `agents/keepsakes/skills/` | Playbooks the Analyst loads: data map, lever playbooks, Hallmark rules, insight writing |
| `agents/keepsakes/data/` | Known findings (`known.json`), review rubric, golden eval set, act-year rules |
| `agents/sql/` | `pilot.*` tables, the Insight Ledger tables and the agents' and app's SQL roles |
| `agents/scripts/` | Deploy, run locally, call the hosted agents, golden eval, traces, Ledger sync, feedback triage |
| `agents/tests/` | Sizer and rule tests, gate tests, Ledger and triage tests, the Verifier trap set |
| `agents/web/` | Web app: `api/` (contract in `api/CONTRACT.md`), `static/` frontend, `DESIGN.md`, deploy and sign-in runbook in `README.md` |
| `dataprep/` | Workbook ETL to Parquet and Azure SQL, governed views, data dictionary, photo attributes, document prep for Foundry IQ, SQL MCP Server (Data API builder) config, end-to-end checks |
| `infra/` | `main.bicep` for the resource group, web app templates (`app.json`, `app-identity.json`, `app-auth.json`), role assignment, Blob upload and REST helper scripts |

Runbooks with more detail: [`agents/README.md`](agents/README.md), [`agents/web/README.md`](agents/web/README.md),
[`dataprep/README.md`](dataprep/README.md). Schema reference: [`dataprep/DATA_DICTIONARY.md`](dataprep/DATA_DICTIONARY.md).

## Data

Hallmark's raw workbooks and databases are not in this repo (reference files such as the data dictionary, known findings and test fixtures do quote Hallmark SKUs and figures). It lives in the tenant: Azure SQL `sqldb-keepsakes-cos` and Blob storage
`stkeepsakescospoc` (`raw`, `kb-docs`, `curated`, `thumbs`, `eval`). The data-prep scripts expect a local `data/` folder at
the repo root, which `.gitignore` excludes:

| Folder | Contents |
|---|---|
| `data/raw/` | The channel export, laid out like the Teams channel library (same files as Blob `raw`) |
| `data/cache/` | Cached workbook cell values from `dataprep/sheetcache/cache_sheets.py` |
| `data/curated/` | ETL output (Parquet, tie-outs, photo attributes, run ledgers) |
| `data/prepped/` | PDFs prepared for Foundry IQ by `dataprep/prep_docs_pdf.py` |
| `data/ledger/`, `data/triage/` | Insight Ledger and feedback-triage workbooks |

Only the data-prep steps need `data/`. The agents and the web app read Azure SQL, Blob and Foundry IQ directly.

## Getting started

Python 3.13. Everything signs in with your Entra account (`az login`); there are no keys or connection strings in the
code. Resource names default to the pilot's and can be overridden with environment variables (see
`agents/keepsakes/config.py` and `agents/web/api/config.py`).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r agents\requirements.txt -r agents\requirements-tools.txt pytest

cd agents
python scripts\apply_sql.py                                          # pilot schema and roles (idempotent)
python scripts\run_local.py "What share of 2026 COS is fixed cost?"  # Analyst with an in-process Verifier
python scripts\deploy.py                                             # both hosted agents, remote build
python scripts\invoke_hosted.py analyst "question"
python -m pytest tests -q
```

Infrastructure: copy `infra/main.parameters.example.json` to `infra/main.parameters.json`, fill in your values, then

```powershell
az deployment group create -g rg-keepsakes-cos-poc -f infra\main.bicep -p "@infra\main.parameters.json"
python infra\scripts\rbac_assign.py
```

The web app build, deploy and Entra sign-in steps are in [`agents/web/README.md`](agents/web/README.md).

## Tests

| Suite | Command | Needs |
|---|---|---|
| Agents: Sizer, rules, gate, Ledger, triage, overlap | `cd agents; python -m pytest tests -q` | `az login` with read access to the pilot SQL database for the live checks |
| Verifier trap set | `cd agents; python tests\traps.py` | Live models (small model spend) |
| Web app: access, Ask, cold start, contract | `cd agents\web; python -m pip install -r requirements-dev.txt; python -m pytest` | `test_contract.py` calls live SQL, the hosted agents and App Insights; the rest run offline |
| Data suite (end to end) | `python dataprep\test_data_suite.py` | `az login`, the `data\` folder; writes `dataprep\DATA_SUITE_REPORT.md` |

## Identity and access

| Principal | Gets |
|---|---|
| `keepsakes-analyst` agent identity | SQL role `keepsakes_explorer` (read curated tables, views, dictionary, `pilot.insights`; writes denied), Search Index Data Reader, Cognitive Services OpenAI User |
| `keepsakes-verifier` agent identity | SQL role `keepsakes_verifier` (claim views and two dimensions, INSERT on `pilot.*`), Cognitive Services OpenAI User |
| `id-keepsakes-app` (web app) | SQL roles `keepsakes_app` and `keepsakes_explorer`, Foundry User on the project, Monitoring Metrics Publisher, Blob read on `thumbs`, Key Vault Secrets User |
| `id-keepsakes-agents` | Explore tier for local runs, Blob read for the sandbox |
| `id-keepsakes-dab` | SQL role `keepsakes_reader` (the nine claim views) behind the internal-only SQL MCP Server |

The Analyst's Python sandbox runs with identity variables stripped and gets data only as CSV files written by its own SQL
tool.
