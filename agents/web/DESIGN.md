---
name: Keepsake IQ
description: An internal Hallmark tool where every cost finding reads like a page in a line-review binder, with the arithmetic laid out like a cost sheet and a sign-off box at the bottom.
colors:
  hm-purple: "#604099"
  hm-violet: "#753bbd"
  hm-ink: "#293035"
  hm-gray: "#535353"
  hm-mid-gray: "#767676"
  hm-rule: "#d9d9d9"
  hm-offwhite: "#f3f4f3"
  hm-lavender: "#f8f6fc"
  hm-lilac: "#f0e9f5"
  hm-link: "#095c9c"
  hm-link-dark: "#043c8f"
  hm-berry: "#8c0043"
  hm-rose-tint: "#ffdddc"
  hm-magenta: "#de1d8a"
  hm-green: "#005016"
  hm-green-tint: "#e4f3dc"
  hm-amber-ink: "#602e00"
  hm-amber-tint: "#fff0cc"
  white: "#ffffff"
typography:
  figure:
    fontFamily: "system-ui, Segoe UI Variable Text, Segoe UI, -apple-system, BlinkMacSystemFont, Helvetica Neue, Arial, sans-serif"
    fontSize: "28px"
    fontWeight: 600
    lineHeight: "32px"
    letterSpacing: "-0.01em"
    fontFeature: "tnum"
  title:
    fontFamily: "system-ui, Segoe UI Variable Text, Segoe UI, -apple-system, BlinkMacSystemFont, Helvetica Neue, Arial, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: "28px"
  body:
    fontFamily: "system-ui, Segoe UI Variable Text, Segoe UI, -apple-system, BlinkMacSystemFont, Helvetica Neue, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: "22px"
  small:
    fontFamily: "system-ui, Segoe UI Variable Text, Segoe UI, -apple-system, BlinkMacSystemFont, Helvetica Neue, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: "18px"
  code:
    fontFamily: "Cascadia Mono, Consolas, SF Mono, Menlo, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: "20px"
  input-touch:
    fontSize: "16px"
rounded:
  r1: "2px"
  r2: "4px"
  r3: "8px"
  circle: "50%"
spacing:
  s1: "4px"
  s2: "8px"
  s3: "12px"
  s4: "16px"
  s5: "24px"
  s6: "32px"
  s7: "48px"
components:
  button-primary:
    backgroundColor: "{colors.hm-purple}"
    textColor: "{colors.white}"
    rounded: "{rounded.r2}"
    height: "36px"
    padding: "8px 16px"
  button-primary-hover:
    backgroundColor: "{colors.hm-violet}"
  button-primary-pressed:
    backgroundColor: "{colors.hm-ink}"
  button-secondary:
    backgroundColor: "{colors.white}"
    textColor: "{colors.hm-ink}"
    borderColor: "{colors.hm-mid-gray}"
    rounded: "{rounded.r2}"
    height: "36px"
  wordmark:
    textColor: "{colors.hm-ink}"
    typography: "{typography.title}"
  tag-discovery:
    backgroundColor: "{colors.hm-lavender}"
    textColor: "{colors.hm-purple}"
    rounded: "{rounded.r2}"
    height: "26px"
  tag-lead:
    backgroundColor: "{colors.hm-amber-tint}"
    textColor: "{colors.hm-amber-ink}"
    rounded: "{rounded.r2}"
    height: "26px"
  tag-known:
    backgroundColor: "{colors.hm-offwhite}"
    textColor: "{colors.hm-gray}"
    rounded: "{rounded.r2}"
    height: "26px"
  signoff-box:
    backgroundColor: "{colors.white}"
    borderColor: "{colors.hm-ink}"
    rounded: "{rounded.r3}"
    padding: "16px 24px 24px"
  sizer-tape:
    borderColor: "{colors.hm-ink}"
    maxWidth: "640px"
  ask-progress:
    backgroundColor: "{colors.white}"
    borderColor: "{colors.hm-rule}"
    rounded: "{rounded.r3}"
    padding: "12px 16px"
---

# Keepsake IQ: design system

How the web app looks, reads and behaves. `static/tokens.css` holds the values; `api/CONTRACT.md` defines the data each component renders. The theme is light only.

## Direction contract

**THESIS.** Every finding is a page in a line-review binder, readable top-down at any depth.
- The top of the page has the title, the estimated dollars, and two plain sentences saying what was found.
- Then one place says what to do about it.
- The arithmetic (laid out like a cost sheet) and the evidence fold underneath.
- A sign-off bar stays on screen; the verdict opens in a panel beside the page.

The feed is the binder's index: a table, not a wall of cards. This direction rejects the category default, which is an AI dashboard with KPI tiles, a chat bubble and sparkle chrome.

**OWN-WORLD.**
- **Pages and text.** White pages on Hallmark's off-white `#f3f4f3`. Ink `#293035` text with one secondary gray, `#535353`. The top bar carries Hallmark's own crown logo (ink `#293035`).
- **Interaction.** Hallmark purple `#604099` is the one interactive hue, used for primary buttons, the active tab and selected state. It hovers to Hallmark's violet `#753bbd`, as `.b-button:hover` does on hallmark.com. Links are Hallmark blue `#095c9c` and visible at rest. Focus is Hallmark's own 2px `#753bbd` ring.
- **Rules.** Hairlines (`#d9d9d9`) do the separating. Only two elements get a 1px ink rule: the Sizer total and the sign-off box.
- **Status and shape.** Status tints come from Hallmark's alert set (lavender, amber, green, rose). Corners are 4px on controls and 8px on panels. One system sans with tabular figures.

**STORY.** On Monday a merchant opens the feed.
1. She sees three discoveries ranked in a table, each with its act-year, its estimated size and a line of quote coverage. Each row is one link.
2. She opens one. The detail sits beside the docked Ask. "Estimated $220K a season" sits under the title, "Act in 2028" beside it, and two plain sentences say what's going on.
3. She opens "How we got $439K" and checks the arithmetic line by line. She opens the SKU rows and downloads the CSV.
4. She asks a follow-up. The dock shows which phase the request is in and an elapsed clock while she keeps reading.
5. She clicks "Give your verdict" in the bar at the foot of the page, picks "Drop it", marks two reasons, writes the required note, and signs. The panel offers the next one.
6. Back on the feed, the row she came from is marked and has focus.

**FIRST VIEWPORT (feed, 1440 px).**
- **Top bar.** 56px and white: the Hallmark crown logo (40px tall), a hairline, "Keepsake IQ", then name and role and "App feedback" on the right.
- **Main column.** "Discoveries" (20/28) over a 13px freshness line, then the tabs (Discoveries, Leads, Already known) with counts and a 3px purple underline on the active tab. Under the tabs is the feed table: Discovery (Lead on the Leads tab), Act in, Estimated size, Confidence, Your verdict. Titles are underlined at rest.
- **Ask dock.** 400px on the right, with the compose box pinned to the bottom.

The only filled purple in the viewport is Send.

## Color

The strategy is restrained: neutrals plus one accent hue. Every hex comes from hallmark.com's published CSS (pulled 11/30/2026), except white.

| Token | Hex | Role |
|---|---|---|
| `--text` | `#293035` | Body text, titles, figures (the logo file is drawn in this ink) |
| `--text-2` | `#535353` | Meta lines, table headers, "Already known" tag, "Required/Optional" |
| `--text-3` | `#767676` | Placeholders and disabled text, **on white only** |
| `--surface` | `#ffffff` | Pages, dock, inputs |
| `--ground` | `#f3f4f3` | Page ground, row hover, code, user chat bubble, skeletons |
| `--surface-accent` | `#f8f6fc` | Discovery tag, Ask scope block, the row you came back to |
| `--surface-selected` | `#f0e9f5` | Selected disposition, pressed chips and thumbs |
| `--line` | `#d9d9d9` | Hairlines. Decorative only. |
| `--line-strong` | `#767676` | Control edges (non-text, 3:1 or better). Also the at-rest underline color on ink links. |
| `--line-ink` | `#293035` | Sizer total rule, sign-off box, rows totals |
| `--accent` | `#604099` | Primary button, active tab, selected borders |
| `--accent-hover` | `#753bbd` | Primary button hover (hallmark.com `.b-button:hover`) |
| `--accent-pressed` | `#293035` | Primary button pressed |
| `--focus` | `#753bbd` | 2px focus ring, 2px offset (feed rows: inset) |
| `--link` / `--link-hover` | `#095c9c` / `#043c8f` | Text links, underlined at rest |
| `--status-lead-*` | `#602e00` on `#fff0cc` | Lead tag, slow-Ask notice, caveat icon |
| `--success-*` | `#005016` on `#e4f3dc` | Saved, passed checks, re-run match |
| `--error-*` | `#8c0043` on `#ffdddc` | Errors, invalid field border |
| `--hm-magenta` | `#de1d8a` | **Reserved; not used.** There is no real unseen-state data yet. |

Rules:

- **One accent per region.** Purple plus at most one status hue in any viewport region.
- **Purple marks only what you can press or what is selected.**
- **Berry only on errors.** Magenta isn't used at all.
- **Links are visible at rest.**
  - Blue links are underlined.
  - Ink links (feed titles, the detail figure) carry a 1px `#767676` underline at rest that turns ink and 2px on hover.
  - Link blue against ink is only 1.93:1, so color alone never marks a link.
- **No new hex values in components.** Use a token.

### Contrast (WCAG 2.x, computed 11/30/2026)

Text needs 4.5:1, or 3:1 when large. Non-text UI and focus indicators need 3:1. Pairs added or changed in revision 1 are marked *new*.

| Foreground | Background | Ratio | Use | Passes |
|---|---|---|---|---|
| `#293035` ink | `#ffffff` | 13.39 | Body text | AA |
| ink | `#f3f4f3` | 12.14 | Text on ground, hovered row | AA |
| ink | `#f8f6fc` | 12.48 | Came-from row, Ask scope title *(new)* | AA |
| ink | `#f0e9f5` | 11.27 | Text on selected | AA |
| ink | `#fff0cc` | 11.85 | Warning notice body | AA |
| ink | `#e4f3dc` | 11.57 | Success notice body | AA |
| ink | `#ffdddc` | 10.60 | Error notice body | AA |
| `#535353` gray | `#ffffff` | 7.69 | Meta, Required/Optional *(new)* | AA |
| gray | `#f3f4f3` | 6.98 | Known tag, meta on ground | AA |
| gray | `#f8f6fc` | 7.17 | Ask scope label *(new)* | AA |
| gray | `#f0e9f5` | 6.48 | Meta on selected | AA |
| gray | `#fff0cc` | 6.81 | Meta in a warning | AA |
| `#767676` | `#ffffff` | 4.54 | Placeholder, disabled | AA (white only) |
| `#767676` | `#f3f4f3` | 4.12 | Not allowed as text | Fails text. Passes 3:1 as a control edge or underline. |
| `#767676` | `#f8f6fc` | 4.23 | Not allowed as text | Fails text. Passes 3:1 as an underline. |
| `#604099` purple | `#ffffff` | 7.80 | Selected text | AA |
| purple | `#f3f4f3` | 7.08 | Active tab marker | AA |
| purple | `#f8f6fc` | 7.28 | Discovery tag, act-year cell | AA |
| purple | `#f0e9f5` | 6.57 | Selected chip and disposition | AA |
| `#ffffff` | purple | 7.80 | Primary button label | AA |
| `#ffffff` | `#753bbd` violet | 6.74 | Primary hover label *(new)* | AA |
| `#ffffff` | ink | 13.39 | Primary pressed label *(new)* | AA |
| `#604099` purple | `#f0e9f5` lilac | 6.57 | Selected verdict tile and chip text *(new)* | AA |
| `#005016` green | `#ffffff` | 9.73 | Saved-verdict status, verdict check *(new)* | AA |
| `#753bbd` focus | `#ffffff` | 6.74 | Focus ring | 3:1 non-text |
| focus | `#f3f4f3` | 6.11 | Focus ring on a hovered row *(new: inset row ring)* | 3:1 non-text |
| focus | `#f8f6fc` | 6.28 | Focus ring on the came-from row | 3:1 non-text |
| `#095c9c` link | `#ffffff` | 6.95 | Links | AA |
| link | `#f3f4f3` | 6.30 | Links on ground | AA |
| link | `#f8f6fc` | 6.48 | "Open the discovery" in the scope block *(new)* | AA |
| link | `#f0e9f5` | 5.85 | Links on selected | AA |
| `#043c8f` | `#ffffff` | 10.25 | Hovered link | AA |
| `#8c0043` berry | `#ffdddc` | 7.57 | Error notice | AA |
| berry | `#ffffff` | 9.56 | Field error, invalid border *(new: border)* | AA, and 3:1 non-text |
| berry | `#f3f4f3` | 8.67 | Error on ground | AA |
| `#005016` green | `#e4f3dc` | 8.41 | Success notice | AA |
| green | `#ffffff` | 9.73 | Check icons, re-run match *(new)* | AA |
| `#602e00` amber ink | `#fff0cc` | 9.84 | Lead tag, warning | AA |
| amber ink | `#ffffff` | 11.12 | Caveat icon | AA |
| `#767676` edge | `#ffffff` | 4.54 | Input, button and chip borders | 3:1 non-text |
| purple edge | `#ffffff` | 7.80 | Selected toggle border | 3:1 non-text |
| `#d9d9d9` hairline | `#ffffff` | 1.41 | Dividers | Decorative, exempt |

Magenta pairs were removed with the color's only use.

## Typography

- **Family.** `system-ui, "Segoe UI Variable Text", "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif`. No font files load.
- **Brand slot.** `--font-brand` stays on the UI stack. If Hallmark brand approves, Beam fills `--font-brand` and `--font-ui`, and Queens Hat fills the 20px title. Font files get self-hosted, never hotlinked. The logo is Hallmark's own PNG (`static/assets/hallmark-logo-96.png`, 2x `-192.png`), not a font.
- **Mono** (`Cascadia Mono, Consolas, SF Mono, Menlo`) is for SQL only.

| Role | Spec | Where |
|---|---|---|
| Figure | 28/32, 600, -0.01em, tabular | One per screen: the detail figure |
| Figure qualifier | 20/28, 400 | The word "Estimated" before the figure |
| Title | 20/28, 600 | Page title, detail claim |
| Body | 15/22, 400 and 600 | Text, table cells, buttons, tabs, the current Ask phase |
| Small | 13/18, 400 and 600 | Meta, headers, tags, chips, completed Ask phases, clock |
| Code | 13/20 mono | SQL |
| Touch input | 16px | Inputs on coarse pointers only |

Four sizes (28, 20, 15, 13) and two weights. Nothing under 13px. Sentence case. Prose caps at 72ch, and that includes notes under tables. Glue "Vendor&nbsp;A"-style names with a no-break space.

## Layout and spacing

**Scale.** 4, 8, 12, 16, 24, 32, 48.
- **Spacing.** Gaps are 4–12 inside a component, container padding is 12–24, and sections sit 32 apart.
- **Icon alignment.** Icons sit in a box as tall as the line (22px for body text, 18px for small text) instead of using 1–3px nudges.

**Shell.** Every view, the feed and the finding detail alike, lives inside the app shell beside the Ask dock. The main pane is a CSS container (`container: pane / inline-size`). Its components respond to the pane's width, not the viewport's, so the 900–1199 band (pane 540–840px beside a 360px dock) doesn't cramp.

| Viewport | Shell |
|---|---|
| ≥1200 px | Top bar 56px. Main pane and Ask dock split 60/40 (the dock at least 400px). Content capped at 1040px. "Expand" in the dock head gives the same thread the whole width (centred at 820px); "Side by side", Esc or any route change puts the page back. |
| 900–1199 px | 60/40, dock at least 360px |
| <900 px | The dock is hidden. "Ask" in the top bar opens it as a right-hand sheet, `min(400px, 100%)` wide, over a scrim. "Ask" always opens the conversation, even if App feedback was the last mode; the feedback draft is kept. `aria-expanded` is true only on the control that opened the sheet. Focus moves to the dock heading. The rest of the page goes `inert`. Esc, the close button or the scrim closes it and returns focus to the opener. The browser or phone Back button also closes it and stays on the page: opening the sheet pushes a same-URL history entry (`state.ksSheet`), Back pops it, and closing another way on the same URL drops it again. A link inside the sheet navigates once that entry is gone, so Back from the new page returns in one press. Forward onto a closed sheet's entry reopens the sheet. An Ask in progress keeps running while the sheet is closed. |
| <640 px | The sheet is full width. Gutters are 16px. Name, role and "App feedback" move into a "Menu" button (a disclosure: `aria-expanded`, Esc closes, focus returns) holding "Signed in as …", "Change your role" and "App feedback", so "Keepsake IQ" stays visible at 390. |

| Pane width | Component change |
|---|---|
| ≤680 px | Detail header goes to one column. Dispositions sit 2 × 2. |
| ≤600 px | The feed table turns into stacked rows with labeled cells |
| ≤440 px | The sign-off panel gets 16px padding. |

**Option 2 (12/4; supersedes the matching parts below).**
- **Feed card:** rank number, title, "Up to $X a season", "Feasibility 6/10" as plain small text. No Next step and no count-once
  line on the card (both stay on the detail page). A trailing "up to $X a season" is dropped from the card title when it repeats
  the size. One instruction above the list: "Pick one you know. Ask it why. Then tell us what you'd do." (plus your verdict count);
  the freshness line carries "Biggest first. Each figure is a ceiling, not booked savings." and "What data is in here".
- **Detail top:** under the size, "2026 season only. Arithmetic rechecked. See the math" and "Act in 2028. Feasibility 5/10, an
  AI guess. Why?" (Why? opens `feasibility_reason`). The facts row stays only on Already known. Then the **What it compared**
  box (`#d-compare`): these SKUs and the comparison group side by side, up to 5 photos each (same photo dialog), the rate each
  side is worked out from (`compareSummary`, the tape's own totals), and "See the math · All the SKUs". Hidden when there are no
  rows or photos.
- **Dig deeper:** three rows: "What could make this wrong" (`#d-wrong`: confounders, design and quality, licensed notes),
  "Check the numbers" (`#d-check`: the math, SKUs, compared SKUs, Try other numbers) and "How the AI got here" (`#d-how`: full
  explanation, What changed, how it was found, sources, the query). Land-on links open the row around their target.
- **Ask:** the question box stays at the foot of the panel in every state; an empty thread's starters sit right above it. The
  scope is an "About: …" label on the box; its × starts a general question. After an answer, up to 3 unasked starters stay as
  follow-up pills (no "What can I ask?"). Thread bar: Your threads, Share, New thread.
- **Verdict:** the panel opens over the page (left), so the chat stays in view. Save sits right under the required note; tags
  and the feasibility agree/disagree fold under "More, optional" above Save (opened when a draft already has them).
- **Verdict panel fixes (12/4):** the panel covers the whole page side (lines stay 720px) and the page under it is `inert`; every
  choice, Outside included, saves only with Save verdict; no Ledger line before a choice unless a person set it; "Unsaved
  changes. Last saved: …" after an edit; the fold is "Optional details"; feasibility is Harder than this / About right / Easier
  than this; already-known items ask about the page's own figure. The wording is in [VERDICTS.md](VERDICTS.md) and supersedes
  the Sign-off box row below where they differ. The math tape ends "Cost gap at the comparison rate, [period]" for gap sizing.
  Feed rows that share pieces show their count-once note in grey.
- **UI feedback (12/4, supersedes the lines above where they differ):** the freshness line is gone; "What data is in
  here" sits beside the Discoveries heading and lists every source (`/api/config` `data_catalog`). The page/chat split is
  55/45. No Ledger lines in the verdict panel. Feasibility is "Proposed feasibility N/10" with Agree / Disagree / Unsure
  (Disagree opens "What would you put it at, and why? (optional)"); the page says "Proposed feasibility 5/10". "Who should look
  at this?" takes several roles. App feedback points to the pilot's Teams channel (`KS_SUPPORT_TEAMS`).
- **Feed rows (12/4, later):** each card is two lines: the title, then "Feasibility N/10" in grey under it; the figure
  and your verdict sit on the right. No count-once text on the list; the detail page says "Shares pieces with other ideas, so
  don't add their figures together. Which ones?" under the figure (the link lands on Next step, where the full note is).
  The verdict count is "N of 13 verdicts given" with a slim purple bar at the right of the heading; the line under it is just
  "Pick one you know. Ask it why. Then tell us what you'd do." The verdict panel's line is "Give us your read on this one."

**Detail page order (12/3, one list).** Each step goes one level deeper; a reader can stop anywhere and still know what
the discovery is and what to do next.
1. "Back to discoveries" (to the open group for a group member, to Already known for those), plus "3 of 12" and
   Previous/Next in the feed's ranked order.
2. Title (h1). No eyebrow or tag above it.
3. "Up to $220K a season" ("Baseline $864K" on Already known), then the total and "See the math".
4. Facts row (`dl`): Act in, Feasibility (the "Proposed feasibility 7/10" chip), SKUs, Ledger id, and "Math: Rechecked
   from the data". Already known adds a Status tag. No Confidence. Under it: "Why this score: …
   You can agree or disagree in your verdict." (`feasibility_reason`).
5. "Part of: <group title>. 5 related ideas look at the same money, so don't add their savings together." (amber tint,
   links to the open group), for group members only.
6. **In short**: `plain_summary` at 17/26, two sentences, when `plain_summary_check.ok`; else the claim's first two
   sentences.
7. **Next step**: `next_step`, else `plain_action`, at 17/26. "The full steps" (link-styled disclosure, closed) holds
   `action.description` and "What would prove it. …" (`verify_check`). With no one-liner the full steps show as they
   are. Then "Suggested owner: …" and the act-year sentence. "Before you start" lists the count-once note, caveats and
   QA corrections.
8. **Dig deeper**, all closed: "Check the numbers" (How we got $X, SKUs, SKUs it's compared with, Try other numbers) and
   "How the AI got here" (The full explanation, Caveats and notes, How it was found, Sources, The query).
9. **Action bar**, sticky at the foot of the pane: your verdict status, "Give your verdict" (primary; "Change your
   verdict" once given), "Next". No "Ask about this" (12/4): the Ask panel beside the page, or the top bar's "Ask" below
   900 px, already carries the "About: …" scope. Below 640 px the bar is the verdict button plus an arrow-only Next.

The sign-off box opens in a panel (`dialog#v-panel`): beside the page over the Ask dock at ≥900 px (non-modal, so the
finding stays readable; Esc or Close returns focus), full screen and modal below 900 px. `#/insights/<id>/verdict` opens
it. After a save the panel offers "Next lead" and "Back to Leads".

## Density budget

| Budget | Limit |
|---|---|
| Loud figures | 1 per screen (detail only) |
| Type sizes, weights | 4, 2 |
| Accent | Purple plus 1 status hue per region |
| Filled primary buttons | 1 per decision area ("Give your verdict", "Save verdict", "Send") |
| Container depth | 2 |
| Feed row | Claim (2 lines max), 1 coverage line, 4 short cells. The whole row is one link. |
| Feed length | About 10 rows per tab |
| Detail above the evidence | About 70 words |
| Chat answer | The first sentence answers. At most 120 words before a table or link. No structured citations: the API doesn't send them. |
| Suggested questions | 3 general, 5 on a finding (including "Explain where this number comes from…" and "Is this comparing like to like?"), in an empty thread, and behind "What can I ask?" once a thread has answers. Tapping one puts it in the box (focused, cursor at the end) to edit or send; it never sends on its own |
| Gray text | At most 1 line in 4 |
| Spinners | 1 on screen, on the current Ask phase only |

## Components

The **BFF source** column names the `api/CONTRACT.md` field each component renders. Rendering anything the API doesn't send is a bug.

| Component | Spec | BFF source |
|---|---|---|
| **Top bar** | The Hallmark crown logo, `<img>` 40px tall (77×40, `srcset` 1x `hallmark-logo-96.png`, 2x `hallmark-logo-192.png`, `alt="Hallmark"`), a hairline, "Keepsake IQ" (15/600); the whole lockup links to the feed. On the right: name and role (a button to "Change your role"; only the name truncates), "App feedback", and "Ask" below 900px. Below 640px the first two move into "Menu". The name is `/api/me` `name` when it contains a space, otherwise the sign-in address (`upn`). App feedback is reachable from the first-run role page. | `/api/me` |
| **Role pick** | First sign-in only. A 480px left-aligned form in the main pane. Legend: "Which best describes your work on Keepsakes?" Labels come from the API (Merchant, Procurement, Engineering, Art director, Finance, Other: generalized from the pilot tester roster, plus Finance for the tester guide's role table). Picking "Other" opens a short "Your role" text box under it (required with Other; error "Type your role, for example “Licensing”."); the words are sent as `role_other` and shown wherever the role is. Below it: "We save it with your feedback. The AI never sees it." Then "Continue". Kept in localStorage. Preselect `role_hint` and `role_other_hint`. | `/api/me` `roles`, `role_hint`, `role_other_hint` |
| **Feed header** | "Discoveries" (testers say discovery, not finding; leads stay leads) plus a freshness line built from the feed `meta`: "[drop_label], posted [posted_at]. Tracker data as of [data_as_of]." | `/api/feed` `meta.drop_label`, `meta.posted_at`, `meta.data_as_of` |
| **Feed (one ranked list, 12/3)** | No tabs. One line under the heading: "Biggest possible saving a season first. Each figure is a ceiling, not booked savings." Then the verdict nudge ("Open a discovery to give your verdict." / "Your verdicts: 2 of 11. Open one to add yours."). An `<ol>` of cards, discoveries and leads together, ranked by the per-season figure (`impact_per_season_usd`, else single-season `impact_usd`); a group ranks by its top member. Feasibility never changes the order. **Card (glance, nothing else):** the title (underlined, stretched over the card, so the card is one link), "Next step: …" (`next_step`, else `plain_action`), and on the right "Up to $220K a season" plus the "Proposed feasibility 7/10" chip (lavender, purple edge; hidden when `feasibility_score` is null). A count-once line (`overlap_note`, amber icon) shows when there is one. Your verdict, once given, sits under the chip in 13px. No Act in, no Confidence, no lead badge, no "~". Until pilot_v10 groups or notes exist, the older "Linked to N other discoveries. Check before adding up the savings." line stands in. **Group row:** the group title, "5 related ideas" (a link-styled `button`, `aria-expanded`), the group's Next step, and on the right "Up to $109K–$261K a season" over "Don't add these together" (amber). Collapsed by default; members open as an indented list of normal cards. Open groups are remembered for the session; `#/feed/group/<id>` and coming back from a member open it. **Already known (N):** a closed disclosure at the bottom with title links and "Baseline $864K"; `#/feed/already_known` opens it. Below everything, once per drop: "What did we miss?". The came-from card is tinted and focused on return. | `groups`, `idea_groups`, `next_step`, `plain_action`, `feasibility_score`, `overlap_note`, `impact_per_season_usd`, `impact_usd`, `verdicts.mine` |
| **Status tag** | 26px, 4px radius, 13/600, text plus tint. One per item. Discovery rows don't need it, because the tab already says so. On the detail page it's the first item of the facts row, never above the title. | `tag` |
| **Detail figure** | "Estimated" (20/28 400) plus the amount (28/32 600). Under it, in body ink, the period plus "See the math": "$439K over 2025–26, average of 2 seasons. See the math" or "2026 season only. See the math". Then the facts row: Status, Act in, Confidence, SKU count ("74" under "SKU-seasons" when two seasons are summed), Ledger id, and "Math: Rechecked from the data" when the Sizer matched. The old 13px basis line (source, COS points) moved into the math disclosure. **Ratio and count findings** name what the number measures, from the sizing: a caption ("COS, 2025 season"; the numerator/denominator pair maps to COS, "Fixed cost as a share of revenue", and so on), the value, then "Cost of product ÷ wholesale revenue for the 121 SKUs where Magic is Yes. Not a dollar saving." **If the value doesn't appear in the title**, an amber line says so: "Only this COS was checked, not the claim in the title." | `impact_usd`, `impact_period`, `impact_per_season_usd`, `impact_pts`, `sizer.kind/params/filters/n_skus/match`, `confidence`, `kpi_basis` |
| **Act-in sentence** | Replaces the year ruler (12/3). Under What to do: "Act in 2028: the first year design, sourcing and run-size changes are still open." (2027: "only freight and allocation can still change"; 2029+: "it needs more lead time"). The facts row repeats the year as "Act in 2028". | `act_year` |
| **In short** | Section after the facts row, h2 "In short", one 17/26 paragraph. `plain_summary` when `plain_summary_check.ok` (every $ size within ±3% of the Sizer's per-season figure or total), else the claim's first two sentences. Internal ids become links. | `plain_summary`, `plain_summary_check`, `claim` |
| **Action bar** | Sticky at the foot of the detail pane, white with a strong top hairline. Left: "No verdict from you yet." or a green check and "Your verdict: **Pursue it**". Right: "Give your verdict" (primary; the only filled button on the page) and "Next" (no "Ask about this" since 12/4). Below 640 px: the verdict button takes the width (its label may wrap) and Next is the arrow alone, named by its `aria-label`; the status shows once a verdict exists. Nothing scrolls sideways at 390 px, even with "Change your verdict". | `verdicts.mine` |
| **Caveat** | Inline amber icon plus ink text, in "Before you start" under What to do. Never a banner. Lines are the `rule_flags` messages, except `L1_LICENSED` on Already known findings (nothing to change, so no approval to get). QA notes ("QA 11/30: …") that changed something collapse to one line, "Fixed on Nov 30. See what changed", which lands on "Caveats and notes". Copy edits ("meaning unchanged") appear only in the notes. Other discoveries or leads named in the claim, why-not-obvious or confounders (or that name this one) get one line: "Linked to [title] and [title]. They may count the same SKUs or costs, so check before adding up the savings." The feed row says the same as "Linked to 2 other discoveries and leads. Check before adding up the savings." (`related`). On screen, say "discovery", "lead" or "already known", never "finding". | `caveats.rule_flags`, `caveats.flags`, `caveats.confounders`, `related` |
| **Caveats and notes** | A disclosure. In order: "What changed" (all QA notes, plain words), "What could make this wrong" (`confounders`), "Licensed products", "Story and quality", then other flags as sentences. Internal ids in any Analyst text become links titled with that finding ("(see Sri Lanka tooling…)"); Ledger shorthand like "Rediscovery R1," is dropped. | `caveats.*` |
| **Sizer tape** (signature) | The first "Dig deeper" disclosure, closed until opened; "See the math" beside the figure opens it and lands focus on its summary. Summary "How we got $439K over 2025–26", hint "The math, line by line"; inside, the basis line (SKU count and source, COS points, confidence, Ledger) comes first. A 24px operator gutter, label, right-aligned value, ink rules on the total. Built from the server's whole-set `/rows` `totals`, never the visible page. **Gap findings:** these SKUs' numerator ÷ denominator = cost per piece (or COS); then, when the API sends peer rows, a "Compared with" block (their numerator ÷ denominator = comparison cost per piece) from the peer `totals`; else one "Comparison cost per piece, 15 SKUs" line; = difference per piece, × units, × share when not 1, = "Estimated saving, [period]". **Multi-season totals** go ÷ seasons = average per season **before** ÷ dollars per COS point = "COS points per season"; points are never computed from a two-season total. Under the tape: who is in each group in words ("These SKUs: Country of origin is Sri Lanka [LK]; Magic is No…" / "Compared with: …", from `sizer.filters` and `sizer.peer.filters`), a links line ("See the SKUs, the SKUs it's compared with and the query."; each opens and focuses its disclosure), a note while peer rows are missing ("The comparison rate comes from 15 SKUs. Their list isn't in the app yet."), then the checks: "Recalculated from the data: $384,055. No AI in this step.", "Ran again just now: $384,055. Same answer.", "The SKU totals give the same number.", "The comparison SKUs give the same rate: $1.839." (peer rows only), "Business rules: 3 passed, 1 to check (at the top of the page).", "A second AI review accepted it. See how it was found." Any mismatch is a berry line in numbers. Then "Found Fri Nov 20, 9:26 PM." The figure link lands focus on the tape heading (visible ring). | `sizer.*`, `/rows` `totals`, `check`, peer `/rows?set=peer` `totals`, `rules`, `gate`, `run` |
| **What-If** ("Try other numbers") | Gap findings only. **The last disclosure, closed by default**, so keyboard users reach the SKUs first. Intro: "Change these to see a new estimate. It isn't checked the way the finding is." Share slider (5–100%), seasons when more than one, and a checkbox per filter under "These SKUs" and "Compared with", written in words (snake_case values read as words, values with commas are quoted). "Recalculate" POSTs the whole state; unchecking every cohort filter sends an explicit `[]`. At least one "Compared with" box must stay ticked ("Keep at least one “Compared with” box ticked."). **Comparisons are like for like:** with the finding's seasons it compares totals ("Same as the finding's $434K."); with different seasons it compares per season ("Per season, −$54K against the finding's $217K average per season."). COS points are per season. "Show the SQL" shows `result.sql` plus `result.params`. | `whatif`, `POST /api/insights/{id}/whatif` |
| **Evidence links** | Every link to evidence (the figure, the review check, and the Ask answer's "Open the finding's SKU rows") opens the matching `<details>`, scrolls to it and moves focus to its summary. **From inside the <900px Ask sheet**, the link first closes the sheet and clears `inert`, without returning focus to "Ask". Then it opens, scrolls and focuses the target. | client |
| **SKUs** (rows) | A disclosure, "SKUs", hint "16 SKUs". In order: (1) the re-run line ("Ran again just now: $384,055. Same answer.", or berry). (2) "Copy CSV" and "Download CSV"; when the API offers `links.csv_all`, the download holds both groups and says so ("Includes the SKUs it's compared with, marked in the Group column."). (3) The sort, named: "Biggest cost above the comparison rate first." (gap findings), else the sized column (`cohort_sum` by size, `ratio` by numerator); sorted in the browser only when the whole set is here (`truncated` false), else the query's order is named. If the CSV order differs: "The CSV is sorted by fixed cost (landed)." (4) "Showing 10 of 16." (5) The table, rendered from `/rows` `columns` metadata. **Column order:** SKU (sticky, with a fixed 32×32 thumbnail box even when the photo 404s; the thumbnail is a button that opens the 512px photo in a modal `dialog#photo-view` with the SKU, "Close", Esc and backdrop click, focus returning to the thumbnail; it falls back to the small photo if the large one 404s), then for gap findings a computed "Above comparison" column (numerator − denominator × comparison rate per row; its total from server totals equals the estimate before share), then the sized columns, Season, Units, Wholesale revenue, other numbers, and text columns last (text wraps at 32ch). (6) tfoot: server `totals` only. (7) A note: "Above comparison = variable cost (landed) − units × $1.839. Its total is the estimate." and "Totals are for all 16. Some are averages, not sums: …". A basis column and its legend appear only when the view doesn't already carry a column with the same label. Narrow panes keep every column with the scroll cue. | `/rows` `columns`, `rows`, `thumbs`, `basis`, `totals`, `truncated`, `order_by`, `check`, `csv` |
| **Comparison SKUs** (peer rows) | Only when the API sends `links.peer_rows`. Same table as SKUs, labeled "SKUs it's compared with", sorted by the sized numerator, no "Above comparison" column, no tools when the combined CSV exists. | `/rows?set=peer` |
| **SQL** ("The query", hint "SQL, for analysts") | Two blocks, each with "Copy SQL". "Recompute: the Verifier's Sizer query" is the stored aggregate with its `SUM`, exactly as run. "Rows: the SKU table" is the rows query; "Peer rows: the comparison group" is the peer query when the API sends it. Parameters are listed under each. The `<pre>` wraps, so it takes no tab stop. | `lineage.sql`, `sql_params`, `/rows` `sql` |
| **How it was found** (steps) | Loaded with the page so the hint has a real count. **Scoped to this finding:** steps from the start of the session up to the submit step that accepted this finding's proposal (the API's `scope.to_seq` when sent; else the submit whose detail names `run.proposal_id`; else the one accept whose tag and amount match). Hint "38 steps"; intro "The same session found other things too. These are the steps up to this finding."; "Show the whole session (51 steps)" toggles. Tool summaries are plain: "Worked out the size", "Sent for checking: [title]. Result: published / published, not proven yet / published under Already known / sent back for changes / turned down" (the logged "-> accept (lead)" tag and any trailing note never show), "Looked up what a table holds"; known playbooks are reworded, other bookkeeping omitted. Query `<pre>` blocks scroll and take `tabindex="0"`. After the list: review notes, headed "Review notes from before the Nov 30 fixes" plus "Numbers in these notes may be out of date. See what changed." when QA corrected numbers; then the run id and time. Model names live only here. | `/api/runs/{id}/steps`, `run`, `models`, `review` |
| **Sources** | Plain text, never links and never read dates. Each item is its `label` (or `ref` when there is no label) in body text, then `kind`, `ref` and `note` in 13px. For example: "Vendor B quotes", then "SQL table demo.vendor_b_quotes. 30 SKUs with a quote." | `evidence[]` `{kind, ref, note, label}` |
| **Ask dock** | Head: "Ask" (no subtext). From a detail page, a new thread shows a lavender scope block: "Asking about:" and the bold title (see Ask threads). The user's question sits in a `--ground` bubble. Answers carry the label "Analyst" and **no structured citations**. Under the answer: (a) a "How the Analyst got this answer" toggle button (`aria-expanded`, `aria-controls`). On first open it fetches the turn's `steps_url` and renders the steps exactly like the detail's "How the agent got here" list (`summary`, `n_rows`, `ms`, "Show query"). It is a button plus a `hidden` region, not `<details>`, because the content loads on demand. (b) When the turn has an `insight_id`, a scope link, "Open the finding's SKU rows". (c) "Answered in 0:31" and thumbs (`kind: answer`). After a rating, an optional note box: "What was good or wrong about it? (optional)" and "Send note", which posts the same rating with a `comment` ("Thanks. Note sent."). The compose box: textarea plus Send, with the placeholder "Ask another; it sends next…" while an answer is running. The disclaimer line sits under it. | `/api/ask` (`steps_url`, `insight_id`), `/api/conversations/{id}`, `/api/feedback` |
| **Ask progress** | See States. A hairline box with 8px radius. The observed phases are listed in order: completed ones in 13px with a green check and the time first seen, the current one in 15/600 with the single spinner and the elapsed clock. Footer: "You can leave this page. The answer will be here." and "Cancel". | `phase`, `phase_label`, `elapsed_s`, `attempt` |
| **Ask threads** | A bar under the dock head. In a thread: "All threads" (back arrow link) on the left; "General question" (when the thread, or the new thread on this page, is about a discovery or lead: one click to a general thread; since 12/4 "Ask about this discovery instead" by the box brings the scoped one back), then "Share" ("Shared" once it is) and "New thread" once the thread has a question. All are links like "All threads"; a read-only thread has none of them. The list view swaps the log and compose for "Your threads" plus "New thread": one row per thread, hairline-separated, the first question (2 lines max), "About: [title]" (1 line) for threads about a discovery or lead, left out where the list is already about one, then "3:14 PM · 3 questions · Shared" or "Answering…". The open thread's row has the lilac selected fill. A new thread's empty state: "Ask anything about the discoveries or the cost data. For example:" (or "…about this discovery/lead…") with 3 starters and nothing else; past threads are under "All threads". Thread titles are the first question with markup-like tags stripped. A finding thread keeps the lavender scope block: "This thread is about this discovery:" ("lead") plus the title, or "This thread is about:" plus "Open the discovery" elsewhere. Opening a different one starts a new thread about it; returning to the feed with that thread still empty reopens the one you left. **Share** opens an inline box (never a modal): "Anyone in the pilot with the link can read this thread, but not ask in it." and "Share and copy link"; once shared, "Shared. Anyone in the pilot with the link can read it, but not ask in it.", "Copy link" and "Stop sharing". **Read-only** (someone else's shared thread): the compose box is replaced by "Shared by [name]. You can read it, but only they can ask in it." and "Start your own thread" (about the same finding, if any); no thumbs. **"What can I ask?"**: a small toggle above the compose box once a thread has answers; it shows the 3 starters for the thread's scope as small link rows, and closes the share box. | `/api/threads`, `/api/threads/{id}`, `POST /api/threads/{id}/share` |
| **Sign-off box** | Form B (12/3). `section#verdict`, hosted in the verdict panel (`dialog#v-panel`, see "Detail page order"), opened from the action bar's "Give your verdict" ("Change your verdict" once given) or `#/insights/<id>/verdict`. The panel's top row repeats the finding's title and size and has "Close"; after any save (including "Outside my expertise", which saves on tap) it offers "Next" and "Back to …". Interface: `verdictBox(d, { onSaved })`. Inside the panel the box has no border of its own. Heading "Your verdict", then the line: "Comment on the part you know. Design and consumer value matter just as much as the numbers." (1) "What should happen with it?": the four calls as radio tiles (on already-known items, "Does the tool get this number right?" with Yes, it's right / No, it's off / Not sure instead), and "Outside my expertise" alone on the row below in a quieter style. Nothing is preselected. (2) The call's line: "Goes on the Ledger's Data Asks tab." or, for Outside, "It won't count for or against this discovery." (3) Four calls: the box, labeled with `why_prompt` ("What most influenced your call?", "What would help you decide?", "What part did you already know?") plus "(required)". (4) "Anything here? (optional)": the `issues` tags as toggle chips, after the box so they don't steer what people write; Hurts and Safe for design rule each other out. Not shown for Already known. (4b) When the item has a Proposed feasibility score: "Proposed feasibility 7/10 (optional)", then the one-line reason from `feasibility_reason` ("Why 7/10: …", left out when there's none), then Agree / Disagree chips; Disagree opens "Why? (optional)". (5) Outside my expertise saves on the tap, hides Save, and offers "Who should look at this? (optional)" with the five named roles (`route_roles`) as single-select chips; each tap saves again. Each call keeps its own text and tags. Signature row: who's signing, the Ledger status until a call is picked, and "Save verdict". Errors: "Pick one of the options first.", "Add a few words here first." (right under the box, which gets focus), "Couldn't save it. … Your choices are still here." Saved: "Saved at 3:38 PM: Need more data." (Outside adds "Suggested: Art director."). Preloaded from `verdicts.mine`. POST sends `insight_id`, `user_role`, `role_other`, `disposition`, `comment`, `issues`, `route_to`, `page`, `app_version`. Why: [VERDICTS.md](VERDICTS.md). | `/api/config`; `verdicts.mine`; `ledger`; `POST /api/feedback kind: verdict` |
| **App feedback** | Opens in the dock's place, or as the sheet below 900px. Never a modal. Fields: "What happened?" plus "Include the page I'm on: [page title]" (the title, never a raw route; the route still goes in `page`). Button: "Send to the pilot team". Under it, the "phone a friend" contact from `/api/config` `support`: its `note`, then the name and a `mailto:` link. The line is hidden when `support` is missing. The draft survives switching to Ask and back. | `POST /api/feedback kind: app`, `/api/config` `support` |
| **Notices** | Inline tint, icon and words. Errors use `role="alert"`. Nothing auto-dismisses. | |


### Dispositions (live in `/api/config`)

| id | Label | Ledger tab | Box (required) | Tags | Notes |
|---|---|---|---|---|---|
| `pursue` | Pursue it | Active | "What most influenced your call?" | Yes | |
| `need_data` | Need more data | Data Asks | "What would help you decide?" (becomes the Data Ask) | Yes | |
| `already_known` | Already known | Closed & Archive | "What part did you already know?" (goes to known.json triage) | No | |
| `drop` | Drop it | Closed & Archive | "What most influenced your call?" | Yes | |
| `outside` | Outside my expertise | none | none | No | Saves on the tap; optional "Who should look at this?"; no pass/fail, left out of calibration and the Ledger's Decision list |

Render labels from the API. Ledger sync is manual in week 1; the call line says which tab it goes on ("Goes on the Ledger's Data Asks tab.") without promising timing. These labels still need the business owner's sign-off.

## States

| State | Behavior |
|---|---|
| **Loading** | Static skeleton rows that match the final row heights. 200ms show-delay, 400ms minimum display. |
| **Empty tab** | Says what would appear there and why it's empty |
| **Error (load)** | First load: rose notice with the problem, status code, what is safe, and "Try again". Background refresh failure: the rows stay, and an amber notice reads "Couldn't refresh. [problem] Showing findings from [time of last good load]. Try again". |
| **Rows don't reproduce** | `check.reproduces = false` gets a berry notice in place of the green re-run line: "The stored SQL now returns $X, not $Y. The data may have changed since the run." |
| **Error (save verdict)** | Inputs are kept. The error sits beside Save. "Try again". |
| **Validation** | Any of the four calls with an empty box puts an error under the form ("Add a few words here first."), sets `aria-invalid` and focuses the field. Save is never disabled ahead of time. |
| **Saved** | "Saved at 10:42 AM: Need more data." The button becomes "Update verdict". |
| **Offline** | A floating amber notice under the bar while `navigator.onLine` is false: "You're offline. Changes will fail until you reconnect." It clears on `online`. |

### Ask: the slow path (aligned with `api/CONTRACT.md`)

Honesty rule: the UI shows only phases the server reports and steps the agent itself recorded for this run (`steps_live`, from `pilot.run_steps`). Each recorded step is the agent's own plain summary with a check ("Looked up the data: 2027 costs for licensed figures", "Searched Hallmark's strategy documents: …"), clipped to one or two lines; its `note` steps (its own interim sentence) show without a check. Never the query or spec (`detail`), and never bookkeeping (`load_skill`, `todos_*`). Repeats in a row collapse ("(3 times)"); at most 6 show, with "N earlier steps" above. Nothing is timed or invented: until a step is recorded the box shows only the phase and the clock, and the current line then reads "Working on it". The full detail lives in "How the agent got here", from `/api/runs/{id}/steps`. There is no percent bar and there are no typing dots.

| Server state | What the user sees |
|---|---|
| `POST /api/ask` → 202 | The question appears at once. The compose box clears and stays usable; the next question is queued. |
| `sending` | Progress box, current phase "Sending your question to the Analyst", and the clock from `elapsed_s` |
| `queued` | The previous phase becomes "Sent" (check, time). Current: "Waiting for the Analyst to start". |
| `thinking` | Current: "The Analyst is working on it". Completed: "The Analyst started". |
| `analyzing` (the run row exists) | Current: "Analysis started". Completed: "Analysis ran". The phase only means the Analyst's run row exists, so the UI names no check. Name a check only when one is observed. |
| `retrying` | "That attempt failed, trying again. Attempt 2 of 2, 0:41." The server retries once on 429/5xx/network errors. |
| 90s elapsed | Amber notice: "Still working, 1:12. That's longer than usual. The answer appears here as soon as it's ready, or by 2:30 at the latest." Button: "Cancel". |
| `timeout` (150s) | Rose notice with the API's message: "No answer within 150 seconds. Try again, or ask a narrower question." The question stays in the box. "Try again" calls `retry`. |
| `error` | Rose notice with the API's `error` text, plus "Try again" |
| Cancel | `POST /api/ask/{turn_id}/cancel` cancels the Analyst's response (or a question still waiting behind the one above). The turn ends as `cancelled` and shows "Cancelled." with "Ask it again". |
| Slow send (> 4 s before the server accepts) | "Still sending…" (the app is always on since 12/3, so no guess at a cause). If the server answers `db_waking`, its own message shows with "Try again". The clock counts from the moment the person pressed send (`sent_at`), on the server too, so a refresh doesn't restart it. |
| `done` | The answer replaces the progress box, along with "Answered in m:ss". If the user scrolled up, a "New answer" button appears instead of jumping. |
| Screen readers | One polite region announces only phase changes and the final result. The clock is readable but never announced. |
| Leaving the page | Polling continues because the dock persists across routes. A refresh, a closed tab or a different finding doesn't stop the answer: the server keeps working, the thread list says "Answering…", and reopening the thread resumes the progress box or shows the answer. The progress footer says "You can leave this page. The answer will be here." |
| `waiting` (a follow-up) | The follow-up's box reads "Sends when the answer above is done." with no clock and no spinner. Its clock starts at `sending`. |

Phase labels are client-side and keyed by `phase`, both current and past tense; `phase_label` is only a fallback for unknown phases. Poll every `ask.poll_ms` (750 ms), or long-poll with `wait`.

## Motion

- Durations are 120ms for color and 180ms for chevrons and sheets, on `cubic-bezier(0.3, 0.46, 0.45, 0.94)`.
- Motion only shows a change of state.
- The single spinner is the only loop.
- Reduced motion sets durations to 0 and makes the spinner a static ring.
- Never use `transition: all`.

## Copy rules

Voice: a sharp Hallmark cost analyst writing to colleagues. Plain, specific, short.

- Sentence case. Buttons are a verb plus an object. Confirmations repeat the verb.
- **Every headline dollar figure is "Estimated"** and carries its period ("2026 season", "2025–26 total") and, when rows carry a basis, its coverage ("30 of 40 SKUs quoted"). Never "a year".
- **Precision matches the evidence.** Headline figures get at most 3 significant digits, and leads carry "~". The tape and rows are exact.
- **Averages say how they're weighted** ("volume-weighted").
- **Write for the testers.** They are merchants, product developers, finance and sourcing people. Short, plain English; don't explain the machinery. Outside the technical disclosures ("The query", "How it was found", Sources), never say SQL, Verifier, Sizer, cohort, peer, lineage, run, rediscovery, gap_to_peer or any column or view name. Say "the data", "checked", "these SKUs", "compared with", "found", "Already known". The answers in Ask are labeled "Analyst"; elsewhere say "the AI" when it matters who did something. Model names appear only in "How it was found".
- **No copy about the interface's own plumbing.** For example "Steps come from the live run" or "Matches a row the team already has". Replace it with a fact the reader can use, or delete it.
- **No lever names as meta** ("Vendor country lever."). The coverage line takes that slot.
- Errors say what happened, what's safe, and what to do. Empty states say what would be there.
- **Punctuation.** No em dashes. En dashes for numeric ranges only. Use the ellipsis character. Curly quotes in UI strings.
- **No** exclamation marks, emoji, greetings, "Great question" or "Here's what I found".
- One disclaimer, under the Ask compose box: "AI answers can be wrong. The pilot team reads the questions asked here to improve Keepsake IQ." (the second sentence is a promise made to testers; no other privacy chrome).

Banned words and phrases, from Automattic's 11/2026 list plus our own.

- **Also banned:** unlock, empower, seamless(ly), delve.
- **AI vocabulary:** leverage (as a verb), utilize, elevate, supercharge, streamline, unleash, harness, transform, revolutionary, game-changing, cutting-edge, robust (outside engineering), comprehensive (of our own output), crucial, pivotal, vibrant, intricate, meticulous, tapestry, landscape (figurative), journey, ecosystem, "experience" (for the app), magic, AI-powered, smart (as a label), effortless, holistic, synergy, myriad, plethora, showcase, highlighting, emphasizing, enhance.
- **Phrases:** "Welcome to…", "Everything you need…", "Not just X, but Y", "It's worth noting…", "Let's dive in", "At its core", "The bottom line", "Here's the thing".
- **Patterns:** negative parallelism, forced triads, restating the heading, hedging stacks, "serves as" in place of "is", runs of same-length sentences.

## Ban list (generic AI-UI patterns)

Any of these in a build is a must-fix.

- **Layout.**
  - No hero sections, centered marketing layouts or welcome banners.
  - No KPI tile walls or hero-metric templates.
  - No card grids where rows belong, and no cards inside cards.
  - No colored side stripes, no radius over 8px, and no pills.
  - No modals for inline tasks. No numbering unless it's a real sequence. No sticky survey bars.
- **Type.**
  - No eyebrows, no uppercase tracked labels, no gray subtitle under every title.
  - No gradient text, no single-word accents.
  - No display serif costume, no mono costume.
  - Nothing under 13px.
- **Color and surface.**
  - No gradients, glows, glass or blur.
  - No sparkle or AI badges, no pulsing dots.
  - No purple on things you can't press.
  - No status color without its word, and no gray-on-gray hierarchy.
  - No shadow on resting cards, no hex outside `tokens.css`.
- **Markers.** No marker that implies state the data doesn't have. Example: the removed "New" dot. Don't add it back without real `last_seen` data.
- **Links.** No link that is invisible at rest. No evidence link that lands above its evidence or leaves its disclosure closed.
- **Icons and imagery.**
  - No emoji. No Unicode glyphs as icons (Sizer operators are math, not icons).
  - No icon on every row, no decorative charts.
  - Never copy or hotlink Hallmark files.
- **Motion.** No fade-up on scroll, no count-ups, no bounce, no shimmer, no typing dots, and no more than one spinner.
- **Data honesty.**
  - No unqualified headline dollars. "Estimated" is always required. Add coverage when `basis` exists, or the data source when it doesn't. No fake precision.
  - No client-side sums or averages of a truncated page; subtotals come from server `totals`. No citations or links the API doesn't send. Sources are plain text.
  - No percent bar, and no Ask step during the wait that the agent didn't record (no timed or placeholder steps). No "Cancel" that promises the server stopped.
  - No "Saved to the Ledger" before the sync. No lead styled as a discovery.
  - No Hallmark data baked into the frontend; it all comes from the API.
- **Copy.** Everything in the copy rules, including plumbing copy, lever-name meta, and instructional copy.

## Accessibility

- WCAG 2.2 AA. A new color pair gets added to the contrast table before it ships.
- **Focus.** `:focus-visible` gives a 2px `#753bbd` ring with a 2px offset. Feed rows show an inset ring on `:focus-within`, because the stretched link covers the row.
- **Keyboard.**
  - Tabs follow WAI-ARIA. Disclosures use native `<details>`. Dispositions are a radio group. Chips use `aria-pressed`.
  - The Ask sheet sets `aria-expanded` on its opener, moves focus to its heading, makes the rest `inert`, closes on Esc, and returns focus.
  - Evidence links move focus to the opened disclosure. From inside the Ask sheet, they close it first and clear `inert`.
  - A skip link leads to the feed.
- **Targets.** At least 24 × 24px everywhere. That includes `.linkbtn` controls ("General question", "Show all 40 rows"), the answer's steps toggle and its scope link. Under `pointer: coarse`, buttons, chips, tabs, role radios, `.linkbtn`, the steps toggle, breadcrumb and answer links reach 44px. Disposition tiles reach 48px.
- **Semantics.**
  - Real tables with `<caption>` and `scope`. Labeled forms.
  - `aria-required` and `aria-invalid` on "why". `aria-current` on the act-year.
  - Spoken labels on Sizer operators. Icon buttons named.
- **Live regions.** One for Ask phase changes, one for the consequence line, `role="alert"` for errors.
- **Reflow and motion.** The page reflows at 320px. Wide tables scroll inside labeled, focusable regions. Reduced motion is respected.

## API fields this design relies on

The frontend renders these and falls back as listed.

| Field | Used by | When it's missing |
|---|---|---|
| Feed `meta` (`drop_label`, `posted_at`, `data_as_of`) | Freshness line | Hide the line. Don't guess dates. |
| Feed `verdicts.mine` | "Your verdict" column, sign-off preload | "Not yet" |
| `ledger` status on items and detail | Ledger column (Already known), sign-off signature line | "Ledger: not in the Ledger yet." |
| `/rows` `columns` metadata (`label`, `kind`, `align`) | SKU table headers and formatting | Raw column names, left-aligned |
| `/rows` `totals` | tfoot subtotals and the coverage line | No tfoot. Never client sums. |
| `/rows` `truncated`, `row_count` | "Showing N of M rows" | Show the count of rows returned |
| Per-row `basis` (quote-grounded findings only) | Basis column, coverage line | No basis column. The evidence line names the data source instead. |
| Ask `steps_url` | "How the Analyst got this answer" | Hide the toggle |

Still open:
- `already_known` has `why_prompt: null`, so the client falls back to "Anything the team should know?".
- Cancel is server-side (`POST /api/ask/{turn_id}/cancel`).

## Implementation notes

- Put content that loads on demand inside a scrolling pane behind a button and a `hidden` region, not a closed `<details>`.
- Grid lists that contain `<pre>` need `grid-template-columns: minmax(0, 1fr)`. Otherwise a long SQL line widens the list past its pane.
- Segoe first, rather than Hallmark's Helvetica/Arial order, is a rendering call a brand reviewer may overturn.
- The 90-second "longer than usual" threshold is a UI choice; the BFF only fixes 150s.
