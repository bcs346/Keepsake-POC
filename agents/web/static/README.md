# Keepsake IQ frontend

Served at `/` by `api/main.py` (FastAPI `StaticFiles`, mounted only if `index.html` exists when the app starts). Plain HTML, CSS and ES modules: no build step, no framework, no external requests. Design rules: `../DESIGN.md`. API: `../api/CONTRACT.md`.

No Hallmark data lives in this folder. Every finding, figure and answer comes from `/api` at runtime and is rendered as text (never as HTML).

| File | What |
|---|---|
| `index.html` | Shell: top bar, main pane, Ask dock, icon sprite |
| `tokens.css` | Design tokens (color, type, spacing). The single source for every value in `app.css` |
| `app.css` | Component styles |
| `js/main.js` | Boot (`/api/me`, `/api/config`), role gate, hash router: `#/feed/<group>`, `#/insights/<id>`, `#/role` |
| `js/feed.js` | Feed tabs and table from `/api/feed`. Shows your verdict read-only; verdicts are given in the finding |
| `js/detail.js` | Finding page from `/api/insights/{id}`: head, Sizer tape, evidence, rows, What-If, verdict |
| `js/sizer.js`, `js/rows.js`, `js/whatif.js`, `js/land.js` | Sizer tape, SKU rows table and CSV, What-If, evidence-link landing |
| `js/verdict.js` | Verdict sign-off box (`POST /api/feedback`, `kind: verdict`). Why it asks what it asks: `../VERDICTS.md` |
| `js/ask.js` | Ask: submit, poll, phases and clock, 60 s notice, timeout and retry, cancel, queue, ratings, conversation restore |
| `js/dock.js` | Dock and the narrow-screen sheet (focus, `inert`, Esc) |
| `js/appfeedback.js` | App feedback (`POST /api/feedback`, `kind: app`) |
| `js/steps.js` | Run steps list from a `steps_url` (shared by Ask and detail) |
| `js/md.js` | Markdown-lite renderer for answers (DOM only) |
| `js/role.js`, `js/store.js`, `js/api.js`, `js/dom.js`, `js/format.js`, `js/views.js` | Role pick, client state, API client, DOM and format helpers |

Client state: the role is in `localStorage` (`ks.role`, plus `ks.roleOther` for the words typed with "Other") and sent as `user_role` (and `role_other` on feedback) on every write. The Ask conversation id is in `sessionStorage` (`ks.conversation`) and is restored from `/api/conversations/{id}` on reload.

Run locally from `agents/web`: `$env:KS_DEV_USER = "you@hallmark.com"; python -m uvicorn api.main:app --port 8000`, then open http://localhost:8000/.
