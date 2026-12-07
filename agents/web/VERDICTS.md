# Verdicts: what we ask testers, and why

## Form B (12/3, updated 12/4, current)

Hallmark testers asked for an "Outside my expertise" option, fewer questions, prompts that don't lead, and no "How sure
are you?". Form B was picked from three options. The 12/4 review of the form kept the
design and fixed the mechanics: every choice, Outside included, saves only with Save verdict; nothing about the Ledger shows
before a choice unless a person put the item there; an edit after a save says "Unsaved changes. Last saved: …"; the
feasibility question is Agree / Disagree / Unsure.

| Ask | Answers | Feeds |
|---|---|---|
| What should happen with it? | Pursue it · Need more data · Already known · Drop it · Outside my expertise ("You're passing on this one. That's useful too.") | The Ledger tab, the trace pass/fail, and the label for golden eval cases. Outside gets no pass/fail and is left out of calibration |
| The box, required on the four calls ("A sentence or two is enough.") | Pursue and Drop: "What's the main reason for your choice?" · Need more data: "What would help you decide?" · Already known: "What did your team already know?" | The triage workbook. Need more data becomes the Data Ask as written; Already known feeds `known.json` triage |
| Do any of these apply? (optional, under "Optional details") | The compared SKUs aren't really alike · The dollar math or data looks off · A licensor, vendor or timing rule blocks it · Hurts design or collector value · Safe for design and collector value | One fix each: lever skills and Sizer cohort checks; Sizer/SQL; hard rules and act-year locks; the Reviewer's art-director lens and the quality/price-value rule. "Safe" gives positive examples, not only vetoes. "Something else" was dropped 12/4: it added nothing after the note |
| Proposed feasibility N/10 (optional, under "Optional details") | Agree · Disagree · Unsure, nothing preselected; Disagree opens "What would you put it at, and why? (optional)" without moving focus | Calibrating the feasibility score. Briefly (app version r38) it was Harder / About right / Easier; those rows still read, Harder and Easier as Disagree |
| Who should look at this? (only after Outside, optional) | Merchant · Procurement · Engineering · Art director · Finance; pick any number (12/4) | Which roles each lever really needs |
| What did we miss? (once per drop, below the list) | Free text | The next hunt's priorities |

One-list redesign (12/3, wording 12/4): already-known items ask about the page's own number: "The tool's figure: $864K for
165 SKUs, 2027 season. Does that match your records?" (Yes, it's right / No, it's off / Not sure). Yes and No need a note
("What did you check it against?", "What's off? Give the right figure if you know it."); Not sure's note is optional ("What
would help you check?"). The line above reads "Check whether this matches what your team tracks." That's the check those items
exist for: does the Sizer match what Hallmark already knows. With no single figure the question falls back to "Does this match
what your team already knows?". We store the feasibility score they saw, since scores can change between drops.

Why:
- **The opt-out matters most.** Without "Outside my expertise", people pick "Need more data" to be polite. That fills the Data Asks tab and logs a false pass. Pew finds people settle on safe middle answers when there's no "don't know".
- **Neutral prompts.** "Who at Hallmark should own it?" assumed a Pursue; "Where is it tracked?" read like an audit. Owners are Ledger work for the pilot leads.
- **One tag row, after the box.** Two chip rows made people label the same thing twice. At 30-60 verdicts a round the counts are too thin to read anyway. Chips shown before free text steer it (Pew).
- **Design and collector value get a direct say.** The tags carry it ("Hurts / Safe for design and collector value"). The line above the form was "Comment on the part you know. Design and collector value matter just as much as the numbers."; since 12/4 it's "Give us your read on this one." (shorter, and it doesn't lead).
- **Cut:** "How sure are you?", "What would make you change your mind?", the per-call reason chips, and "Which part is off?".
- **Kept required:** the box on the four real calls. The research leans optional, but each tester sees only a few items, so we keep their words.

At this volume the value is in reading each comment and tagging what went wrong, not in counting (Husain and Shankar: https://hamel.dev/blog/posts/evals-faq/).

## 12/2 form (superseded)
Goal: get the most useful signal from busy merchants, procurement, engineering and art directors, for two uses. The
agents' evals (golden sets, traps, a failure list), and the Ledger (what to pursue, what data is missing). Without
adding friction.

## What changed

| Before | Now | Why |
|---|---|---|
| A "Give your verdict" button on every feed row | Verdicts only inside the discovery or lead. The feed shows your call read-only and "Open a discovery to give your verdict.", then "Your verdicts: 2 of 9. Open one to add yours." | People read the evidence before they judge it. |
| "Already known" preselected on rediscoveries | Nothing preselected | Defaults and AI suggestions anchor the answer [6][7] |
| Chips mixed "math checks out / math is off" into reasons | New one-tap "Which part is off, if any?": The data used, The dollar estimate, The reasoning, Not doable in practice, Nothing, it holds up | Pinpointed errors beat an overall score for finding failure modes [8][9]. Order follows how the agents build a finding, so the first problem is easy to spot [1]. "Holds up" separates "checked, fine" from "skipped". |
| "Why?" prompts, required only for Drop | One required, concrete question per call: "Who at Hallmark should own it, and what's the first step?", "What would you need to see to decide?", "Where is it tracked?", "What's the main reason, in a few words?" Chip headings match the call ("What data is missing?", "Why drop it?") | Specific, actionable prompts get specific, actionable feedback [4]. The Need-more-data answer becomes the Ledger's Data Ask as written. |
| Nothing | Optional one line on Pursue and Drop: "What would make you drop it?" / "What would make it worth a look?" | Imagining the other outcome surfaces more reasons [3]. Tells us the weakest link, or the missing check, in the tester's words. |
| Nothing | Optional "How sure are you?" Sure / Not sure | Annotator confidence improves models trained on the labels [5]; finer scales bunch at the top [5b]. We use it to pick golden cases and second reviewers. |
| Fixed chip order | Stable per-tester shuffle, "Something else" last | Option order shifts answers [2]. Each person still sees the same order every time. |
| Roles: Merchant, Product development, Finance, Sourcing, Other | Merchant, Procurement, Engineering, Art director, Finance (added 12/3), Other (type your role) | Generalized from the pilot roster's titles. "Other" keeps the person's words. |

Kept on purpose: the four calls (they map to Ledger tabs and are already a concrete action choice, which beats
agree/disagree or quality scales [1][2]); everything except the main box optional and revealed after the call [10][11].

The main box is required on every call (12/2). The research leans toward optional text to keep completion high
[10], but each tester sees only a few insights, so a verdict without their words is worth little. To keep the cost down
the box asks one concrete question per call and needs only a few words; the change-your-mind line stays optional.

## Considered and left out

- 1-5 quality, accuracy or helpfulness scales. People drift to the middle and read the points differently [1].
- A separate "would you act on this?" question. "Pursue it" already is that. Better: later check whether pursued findings booked savings (the Ledger's `savings_usd`).
- Hiding the AI's confidence until after the verdict. Research supports it [6][7], but the confidence is part of what testers are judging, and hiding it would change the detail page for every reader. Revisit if verdicts track the AI's confidence too closely.
- Required multi-sentence text. Longer open questions are skipped more [10].

## How it lands

- `pilot.feedback` gets `issues` (JSON ids), `confidence`, `change_mind`, `role_other` (`agents/sql/pilot_v4.sql`, no new grants).
- Every verdict still carries `insight_id`, `proposal_id`, `run_id`, `trace_id`, and the trace annotation adds `issues` and `tester_confidence` tags.
- Triage export: new columns "What's off", "Would change their mind", "Tester sure?". Eval drafts carry the issue ids and confidence, never free text.
- Ledger sync: unchanged logic; roles show the tester's own words for Other.

## Gaps

No 2022-2026 study tests "what would change your mind?" wording or "would you act?" questions on AI output directly;
those choices rest on [3][4] and practitioner guidance. [4] and [5b] were read via abstracts. Revisit the chip lists
after the first round: the free text is where new failure types show up first [1][12].

## Sources

1. Husain and Shankar, *LLM evals FAQ* (binary calls over scales, error analysis, first error in the chain). https://hamel.dev/blog/posts/evals-faq/
2. Pew Research Center, *Writing survey questions* (closed vs open lists, agree/disagree bias, option order). https://www.pewresearch.org/writing-survey-questions/
3. Klein, *Performing a project premortem*, HBR 2007 (prospective hindsight). https://hbr.org/2007/09/performing-a-project-premortem
4. Krause et al., *Critique style guide*, CHI 2017 (specific, actionable, justified feedback). https://dl.acm.org/doi/10.1145/3025453.3025883
5. Annotator confidence as a training signal (2023). https://arxiv.org/abs/2311.05265 · 5b. Confidence ratings cluster at the top (2023). https://arxiv.org/abs/2308.07179
6. LLM-suggested labels shift human annotations (2025). https://arxiv.org/abs/2507.15821
7. Buçinca et al., *To trust or to think*, CSCW 2021 (cognitive forcing reduces over-reliance). https://arxiv.org/abs/2102.09692
8. Freitag et al., *Experts, errors, and context* (MQM error marking vs overall scores), 2021. https://arxiv.org/abs/2104.14478
9. Wu et al., *Fine-grained human feedback*, 2023. https://arxiv.org/abs/2306.01693
10. Pew Research Center, *Why some open-ended questions have higher nonresponse* (2021). https://www.pewresearch.org/decoded/2021/10/14/why-do-some-open-ended-survey-questions-result-in-higher-item-nonresponse-rates-than-others/
11. Nielsen Norman Group, *Progressive disclosure*. https://www.nngroup.com/articles/progressive-disclosure/
12. Shankar et al., *Who validates the validators?* (criteria drift), 2024. https://arxiv.org/abs/2404.12272
