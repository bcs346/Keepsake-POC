# Keepsake IQ web app

FastAPI BFF (`api/`) plus the static frontend (`static/`), one container on Azure Container
Apps (`ca-keepsakes-app`) behind Easy Auth. API contract with JSON examples: [`api/CONTRACT.md`](api/CONTRACT.md).

| Path | What |
|---|---|
| `api/main.py` | Routes, `/healthz` probe, static mount |
| `api/insights.py` | Feed (+ Ledger state, my verdict, drop meta), detail, SKU rows + CSV (stored lineage SQL via the explore-tier guard, full-cohort totals), run steps, What-If |
| `api/columns.py` | Row column labels, display kinds and total rules |
| `api/ask.py` | Ask threads: async turns, polling, timeout + retry, follow-ups in order, restart pick-up from `pilot.ask_jobs`, sharing, `pilot.ask_turns` logging. `_agent_start/_agent_get/_agent_cancel` are the only calls into the answering agent |
| `api/feedback.py`, `api/telemetry.py`, `api/spans.py` | Feedback writes + Foundry end-user trace annotations |
| `VERDICTS.md` | What the verdict form asks testers and why (Form B 12/3, research notes) |
| `api/sql.py`, `api/guard.py`, `api/identity.py`, `api/auth.py`, `api/foundry.py`, `api/thumbs.py` | SQL pools, SQL guard, keyless credentials, Easy Auth, hosted-agent calls, Blob thumbnails |
| `api/access.py` | Who gets in: Entra (Easy Auth) + pilot group check, admin dev key (`/_dev`), preview mode |
| `backfill_run_steps.py` | One-off: `pilot.run_steps` for pre-11/30 insight runs from App Insights (admin, az login) |
| `tests/` | `test_contract.py` (live SQL, hosted agents, App Insights), `test_ask_unit.py` (fake Analyst and SQL: threads, order, sharing, restart pick-up), `test_cold_start.py` + `test_cold_boot_ui.py` (offline: SQL waking after auto-pause, headless boot), `load_timing.py` (live page-load timing, warm or `--cold`) |

## Run and test (from `agents/web`, with your az login)

```powershell
python -m pip install -r requirements-dev.txt        # in your Python 3.13 venv
$env:KS_DEV_USER = "you@hallmark.com"; $env:KS_API_DOCS = "1"; python -m uvicorn api.main:app --port 8000   # http://localhost:8000/api/docs
python -m pytest            # ~3.5 min: one Sol Ask (~$0.05) and a wait for App Insights ingestion
```

Locally the app uses your `az login` and runs every SQL connection as `EXECUTE AS USER = 'id-keepsakes-app'`, so it has
exactly the app's rights. Annotations use Entra ingestion, which needs Monitoring Metrics Publisher on
`appi-keepsakes-cos-poc` (grant it to whoever runs the tests). Tests write a few rows as
`contract-test@keepsakes.invalid`; the app role can't delete them, and feed verdict counts ignore them.

Schema: `python agents/scripts/apply_sql.py` (SQL Entra admin, idempotent) applies `agents/sql/pilot*.sql`. The app
needs `pilot_v4.sql` (verdict detail and "Other" role columns on `pilot.feedback`) before this build writes feedback, and
`pilot_v5.sql` (Ask threads) before it answers questions, and `pilot_v7.sql` (`route_to` for "Outside my expertise") before it saves verdicts.
`pilot_v6.sql` (plain-English summaries) is optional: without it the detail page's "In short" falls back to the claim.
`pilot_v8.sql` (one-line "What to do") is optional too: without it the full action text shows. Drop 1 summaries and one-line actions: `python agents/scripts/backfill_plain_text.py` (dry run; `--apply` writes, SQL admin).

## Ask threads

- A thread is general or about one finding; every turn in a finding thread sends that finding to the Analyst. The dock
  remembers the open thread per user (localStorage) and the server keeps the rest, so a refresh, a closed tab or another
  page doesn't lose an answer in progress. Opening a different finding starts a new thread about it; going back to the
  feed reopens the one you left.
- Share: the owner shares read access with every signed-in tester; the link is `/#/threads/<id>` (still behind sign-in).
- Suggested questions live in `static/js/ask.js` (`GENERAL`, `findingPrompts`). Keep them short and plain, and ask each
  one of the real Analyst on the current findings before adding it: it has to get a real answer from the data. The
  12/2 set was checked against Drop 1 (discoveries, leads and Already known, with and without dollar sizes).

## Container

```powershell
docker build --platform linux/amd64 -t <registry>/keepsakes-web:<tag> agents/web
```

- Build for `linux/amd64` (Container Apps runs amd64; set it explicitly on arm64 machines). Port 8000; probe `GET /healthz`.
- Env: `AZURE_CLIENT_ID=8b43309f-ced8-41ad-a1db-5d717496f4a4` with **id-keepsakes-app** attached (`infra\app.json` does
  both). Set `APPLICATIONINSIGHTS_CONNECTION_STRING` to skip a startup call to the project.
- Min and max replicas 1 (always warm since 12/3): no container cold start. Max stays 1 because running Ask turns
  are driven from process memory. Each accepted question and its Foundry response id
  are in `pilot.ask_jobs`, so after a restart the next read of that thread picks the answer back up.
- Database (`sqldb-keepsakes-cos`, serverless, free offer). Since 12/3: `freeLimitExhaustionBehavior: BillOverUsage`, so
  running out of the monthly free vCore-seconds bills instead of pausing the database until next month. Auto-pause is off
  (`autoPauseDelay -1`, min 0.5 vCore) for the testing window. After 12/18 turn it back on:
  `az sql db update -g rg-keepsakes-cos-poc -s sql-keepsakes-cos-poc -n sqldb-keepsakes-cos --auto-pause-delay 60`
  (and set `autoPauseDelay: 60` in `infra/main.bicep`). The app's `db_waking` handling stays as a safety net for resumes.
  Needs `agents/sql/pilot_v5.sql` (Ask threads; `python agents\scripts\apply_sql.py`, idempotent).
- `X-MS-CLIENT-PRINCIPAL*` headers are trusted only with `KS_EASYAUTH=1`, i.e. behind Easy Auth, which strips client-sent
  copies (checked on ACA in AllowAnonymous mode, 12/2). In Azure without it, nobody gets in except with the admin dev key.
- `/api/docs` and `/api/openapi.json` are off unless `KS_API_DOCS=1`; don't set it in Azure.
- Access rules live in `api/access.py` (see "Entra sign-in" below). Only `/healthz` and the tab icons (`/favicon.*`, `/apple-touch-icon.png`) are open.

## Deploy (from the repo root unless a step says `cd`)

The app is `ca-keepsakes-app` in `cae-keepsakes-cos-poc`, running as `id-keepsakes-app` and pulling from
`acrkeepsakescospoc` with that identity. Docker isn't needed: ACR builds the image.

```powershell
cd agents\web
az acr build -r acrkeepsakescospoc -t keepsakes-web:<tag> --platform linux/amd64 .
cd ..\..
```

**Code changes: update the image only.** Redeploying `infra\app.json` resets the app's secrets and env, and needs Role Based
Access Control Administrator (PIM) on top of Contributor.

```powershell
az containerapp update -g rg-keepsakes-cos-poc -n ca-keepsakes-app --image acrkeepsakescospoc.azurecr.io/keepsakes-web:<tag> --set-env-vars KS_APP_VERSION=<tag>
```

ARM writes from a local `az login` can fail with AADSTS50078 (MFA expired). Run the same command in Azure Cloud Shell
(portal, Bash), which has a fresh MFA token. `az acr build` and reads still work locally.

## Entra sign-in

Live since 12/2. App registration "Keepsakes IQ Pilot (POC)", client ID `5d0df0c1-bccf-4820-9e5b-16be295ce88f`, single
tenant, ID tokens on, `groupMembershipClaims = ApplicationGroup` (the token carries only groups assigned to the app).
The enterprise app has "Assignment required" on; Hallmark IT assigns users and groups.

Who gets in (`api/access.py`):

| Request | Result |
|---|---|
| Signed in, member of `SG-Keepsakes-IQ-Pilot` (`KS_ALLOWED_GROUPS`, default `60f4a2ba-…`) | In |
| Signed in, object ID in `KS_ADMIN_OIDS` | In (admins, without the group) |
| Signed in, object ID in `KS_ALLOWED_OIDS` | In (named people approved outside the group; access only) |
| Signed in, neither | 403 page: "You don't have access yet", with who to ask and a sign-out link |
| Not signed in, page | `/` and `/index.html`: a small sign-in page whose script carries a `#/…` route (e.g. a shared thread link) through sign-in as `?ks_route=`, then `main.js` restores it; other pages: 302 to `/.auth/login/aad`, back to the same page after sign-in |
| Not signed in, `/api/*` | 401 `not_signed_in` with `login`; the frontend sends the browser through sign-in once |
| Admin dev-key cookie | In as `KS_PREVIEW_USER` |
| `/healthz` | Open |
| `/favicon.ico`, `/favicon.svg`, `/favicon-32.png`, `/favicon-48.png`, `/apple-touch-icon.png` | Open (the Hallmark crown tab icon; browsers fetch it before sign-in) |

Two gates apply: Entra refuses anyone not assigned to the enterprise app, then the app checks the group claim.

**Easy Auth** (`infra\app-auth.json`) is keyless: no client secret, so it uses the ID-token (form_post) flow. It runs in
AllowAnonymous mode so the app can serve the admin dev key and the "no access" page; Easy Auth still strips client-sent
identity headers. Sessions last 8 hours. To re-apply: `az deployment group create -g rg-keepsakes-cos-poc -f infra\app-auth.json`
(or `az rest --method put` on `.../containerApps/ca-keepsakes-app/authConfigs/current?api-version=2024-03-01` with its properties).

App settings: `KS_EASYAUTH=1`, `KS_ADMIN_OIDS=<admin object IDs>`, `KS_ALLOWED_OIDS=<comma-separated object IDs>`,
optional `KS_ALLOWED_GROUPS`. Admin and allowed IDs differ only in name today: both skip the group check and nothing
else. People added by object ID must also be assigned to the enterprise app.

**Admin dev key.** The ACA secret `preview-key` (env `KS_PREVIEW_KEY`) plus `KS_PREVIEW_USER`. Open
`https://<fqdn>/_dev`, paste the key, and the browser gets a 14-day HttpOnly cookie that signs in as `KS_PREVIEW_USER`. The
key is never put in a URL (the old `?preview=<key>` link no longer works). 20 wrong keys in 15 minutes (from any address; X-Forwarded-For is spoofable) lock the form for 15 minutes. Rotate it with `az containerapp secret set ... --secrets preview-key=<new>` and restart the
revision; that ends every dev session. To turn dev-key sign-in off: `--remove-env-vars KS_PREVIEW_KEY KS_PREVIEW_USER`.

**Test user for automated runs.** Tick "Sign in as the test user" on the `/_dev` form (or POST `key=<key>&as=test`) to sign
in as `e2e-test@keepsakes.invalid` (`source: "dev_key_test"`) instead of `KS_PREVIEW_USER`. `tests/live_smoke.py`, `tests/e2e_live.py`
and `tests/ask_load.py` always do this, so their threads, ratings and verdicts never land in a real account (verdict counts
already leave out `@keepsakes.invalid`). After a run, `python tests/cleanup_test_user.py --apply` (SQL admin identity)
deletes the test user's Ask threads, turns, jobs and shares and all its feedback (verdicts, ratings, notes); without `--apply` it only counts them.

Check after any auth change: a pilot member signs in and lands on the role pick; someone outside the group gets the 403
page; a forged `X-MS-CLIENT-PRINCIPAL` header from a signed-out client gets a 401; `/healthz` answers without sign-in.