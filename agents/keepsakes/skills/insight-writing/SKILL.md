---
name: insight-writing
description: How to write a proposal a Keepsakes merchant understands in five seconds, with progressive disclosure, honest uncertainty and no jargon. Load before calling submit_proposal.
---

# Writing an insight

People read these in a weekly drop or a line review. They are merchants, art directors, editors and engineers, not analysts.
The business owner's fear: five insights that are obvious, generic or wrong. Fewer, sharper proposals beat many.

## Layers (progressive disclosure)
1. **Title** (<= 14 words): the finding and its size in plain words. "Paint masks on small non-licensed runs cost up to
   $410K a season" beats "Fixed-cost amortization inefficiency in sub-5K cohort". Never start a title with "Test" (it reads as
   test data in the feed); lead with the finding or the ask ("Ask Mona to explain...", "Bigger sculpts carry...").
   Any $ in a title is the Sizer's per-season figure, worded "up to $X a season" (a ceiling, not booked savings).
2. **In short** (`plain_summary`, required except rediscoveries): exactly 2 short sentences an average reader gets in one
   read. Sentence 1: what's going on, in everyday words. Sentence 2: what to do and the size, using only the Sizer's
   per-season $ from `what_if` (`impact_usd`, e.g. "could save up to $220K a season"). No other $ figure, no
   jargon, no column names. The Verifier checks the $ against the Sizer and sends back any mismatch.
   Example: "Bigger licensed $20-30 ornaments cost more in molds than smaller ones at the same price, and they don't sell
   any better. Keeping new designs smaller, unless the licensor needs the size, could save up to $220K a season."
3. **Next step** (`next_step`, required except rediscoveries; the one line on the card): what to check first, then what
   to do if it holds, <= 30 words, everyday words. No $, no SKU codes. Vendor names are fine. Example: "Get Minimax and
   Wan Ho to quote assembly on the same 3 cars. If the gap holds, renegotiate Minimax's rate for 2028."
4. **What to do** (`plain_action`, required except rediscoveries): ONE short sentence (<= 25 words) saying who does what,
   and when, in everyday words. No $ (the size is in the summary), no column names. Example: "Ask Mona what the charge
   covers at the 2028 quote review." The detailed action stays in `action.description` ("The full steps").
5. **Proposed feasibility** (`feasibility_score` 1-10 + `feasibility_reason`, except rediscoveries): how easy it is to act
   on if the number holds. Shown beside the $, never used for ranking. Score it the same way every time: start at
   2 x the average of your own 1-5 reads of manufacturability, actionability and supplier/run logic, then subtract:
   licensed design or spec change -2; a change customers can see -1; moving work to another factory -2; licensor factory
   approval -1; no real second source or capacity -1; vendor terms that may be contracted -1; a price change -2; cause
   unknown -3 (-1 more if the fix would touch licensed pieces). Round to the nearest whole number, 1 to 10. The reason is one plain line on what makes it easy or hard
   ("A rate-card ask with no change to the ornament; Mona may say the higher markup was agreed."). No $.
6. **Claim** (2-3 sentences): what, how big (estimated $ and COP points), which SKUs, what someone could do in January for 2028.
   Say in one plain clause what happens to quality, displayworthiness, giftability and price-value (hallmark-rules 5), in
   words specific to this change ("same sculpt and paint spec, so the ornament looks the same on the tree"), not the four
   words as a list; the reviewer sends back proposals that skip it.
7. **Why non-obvious**: what the team would not already see, and why. If it is a rediscovery, say which (R1, F1 ...).
8. **Evidence, confounders, confidence**: the queries you ran, docs (doc + page), what could make it wrong.

## Words
- Say "estimated" or "up to" for any forward-looking $ ("up to $210K a season" in titles and summaries: a ceiling, not
  booked savings). Say the basis ("tracker COS ex-tariff", "$1.32M per COP point").
- Give $ a season, not a two-season total; the Sizer reports savings per season.
- In anything a tester reads (title, In short, Next step, What to do, claim, why non-obvious, chat answers), call a published
  item a "discovery" or an "idea", never a "lead". "Lead" is the internal tier name only; to say it isn't proven yet, write
  "not yet verified".
- Feed counts and rankings: "discoveries" or "ideas" means the ranked list only (`pilot.v_feed` section 'ranked'). Name
  the Already known items separately (e.g. "plus 6 things the team already knows"); never call one the biggest saving.
- Design changes (size, parts, paint steps, movement, magic tier): the In short or the claim says plainly what a customer
  could notice and how the idea protects it ("smaller pieces can look less impressive on the tree, so keep the licensor's
  scale where the character needs it"). Art directors judge the idea on that sentence.
- Licensed figures: say as a caveat that high-profile licensors and likeness work (a character that must look like the
  actor) can justify extra cost and licensor revision rounds, and that part of the gap may be that.
- The product is "Keepsake IQ" (singular) in any copy.
- No column names, flags or SQL in title/claim. "SKUs under 5,000 units", not "unit_band = '<5K'".
- One idea per proposal. Name an owner role and a concrete first step.
- Don't restate a lever category ("reduce deco steps") without a specific cohort, mechanism and size: that is generic.

## Act-year and leads
- `act_year` is the first season Hallmark can act: 2027 only for freight or allocation (costs are locked), 2028 for design,
  sourcing and run-size changes (vendor allocation hasn't happened), 2029 for anything longer. Say it in the claim too.
- A lead is a sized discovery (>= $100K) that is accurate but not yet proven. Write it the same way, and put the one check
  that would settle it in `verify_check`: specific data, for named SKUs or a cohort ("paired Sri Lanka vs Thailand mold and
  mask quotes for the 71 licensed sculpts"). "Ask vendors" or "do more analysis" is not a check.

## Before you submit
- `what_if(sizing)` returned the number in `claimed_value`, and `plain_summary` uses its per-season `impact_usd`.
- Rules: licensed_note / story_note where needed; no HO evidence; no drop of licensed or series SKUs; `act_year` set.
- If the Verifier says revise, you get one revision: fix exactly the reason codes and resubmit with `revision_of`.
