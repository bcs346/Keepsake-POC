---
name: lever-deco-material
description: Playbook for deco steps, paint/labor rates, masks, materials and packaging, grounded in Hallmark H.K.'s line-wide deco-steps log (all vendors, 2024-26), the 30 Forward Freeland vendor quote lines and KC's yes/no history on suggested cost changes. Use when hunting design-to-cost changes for 2028 concepts (deco steps vs Hallmark's 40-step target, vendor deco rates, mold-in-color, glitter, masks, vacform vs tissue, small-run surcharges).
---

# Lever: deco, material and packaging (design-to-cost for 2028)

Two evidence sources, both explore tier. **`fact_deco_quote`** = H.K.'s deco-steps log: every vendor, 2024-26, ~80% of
booked revenue (rules D1-D3: it's the end-Feb quote, filter `is_latest = 1`, use each vendor's own rate). The 30 FF
Thailand 2027 quotes (`fact_vendor_quote*`, rule V1) add masks, packaging lines and KC's yes/no decisions; cite rows,
never scale them. Line-wide $ must come from the claim tier (`v_cohort_cos_explorer`).

## What the deco log shows (`fact_deco_quote`, `ref_deco_step_kpi`; exploratory figures)
- **Hallmark's own KPI: target 40 average deco steps; actual 56.6 (2024), 55.1 (2025), 53.8 (2026)** (`ref_deco_step_kpi`,
  reproduced exactly from the log). Steps rise with price band (2026: <$10 27, $10-16 31, $16.50-20 41, >$20 68).
- **Rate per step is vendor-specific** (2025-26, booked-unit weighted): Mona 1.55c, FF 1.65c, Right Source 2.0c, Handsome
  2.3c, Apex 2.2c, Minimax 2.4c, Wan Ho 2.6c, Jetta 2.8c, Success 3.1c. Deco is ~35% of Mona's and ~42% of FF's vendor unit cost.
- **Steps per SKU by vendor**: Jetta ~99 and Apex ~116 (magic / premium China product), Mona ~55, FF ~49, RS ~44, Handsome ~22.
- **Size of the prize (exploratory, not a claim)**: steps above 40 cost ~$3.4M landed in 2025 and ~$2.5M in 2026 at each
  vendor's own rate, but about half of that is $20+ magic where steps are the product, and 40 is a line average: use
  same-band peers (DM0). Rate gap to Mona's 1.55c: Jetta ~$410K (2025), ~$335K (2026); FF ~$164K / ~$126K. A vendor move
  is also tooling, quality, tariff and lead time: flag, don't assume the rate gap.
- Assembly: Minimax ~32 steps / $0.93 pc, Mona ~23 / $0.26, FF ~17 / $0.20; Jetta and Handsome log assembly as $ without steps.

## What the FF quotes show (`fact_vendor_quote`, `_pkg`, `fact_vendor_cost_impact`; sample, V1)
- **Deco is linear in steps:** ~1.64-1.75c per step all-in on every quote (~0.48c paint + ~1.20c labor), whatever the
  technique (freehand, plate mask, clamp mask, tampo). Steps avg ~51 (17 on QHX3257/QHX3259, 112 on QHT4017). Deco is
  ~44% of vendor unit cost (avg ~$1.95). Masks: $140 (QHX3259) to $9,030 (QXI7707: 59 tampo steps, 118 tampo plates).
  FF's 2024-26 log rate (1.64-1.67c) matches.
- **Small-run surcharges:** OH&P 25% on the two 5,000-unit quotes (QHT4017, QMP4181) vs 15% on the other 28; every quote
  adds $1,500 per production lot released below 3,000 pcs.
- **Packaging:** Tissue on 21 quotes (avg ~$0.42/pc) vs Vacform 2-pc on 9 (~$0.58) at the same ~$1.95 unit cost.
- **Mold reuse:** QMP4181 reuses QGO1472's mold: $0 mold, $420 masks.

## Hallmark's expected rates (Pre-Cost Form, `ref_precost_rate`, rule PC1)
The card merchants price concepts with (lands within ~8-10% of goal). Deco $/step by technique and location (SL/TH/ID
1.65c for plate mask, clamp mask, tampo and freehand, wash 1.83c; China Tier 1 2.79c; China Tier 2 1.67-2.31c; Vietnam
1.44-2.3c), plate / clamp mask and tampo plate $ per piece ($50 / $75 / $90 SL/TH/ID vs $23 / $36 / $35 China T1), assembly
1.08c / step SL/TH/ID, glitter $0.04 and flocking $0.08 a part, packaging by retail box (tissue vs 1-pc vs 2-pc vacform).
Compare quotes with it: Mona's logged 1.55c is under the card, FF's 1.65c on it; a vendor or SKU far above its location's card
rate is a question for H.K., and a 2028 concept can be priced step by step on the card before it is quoted (say "per the
Pre-Cost Form, as of 3/2026").

## KC's yes/no history (don't re-propose rejected ideas without new evidence)
- **Material swaps: 0 of 6 approved** (5 no, 1 unmarked): Heavy ABS -> HIPS (-$0.16/pc, QHX3257/QHX3259), parts to plastic.
- **Mold-in-color: 5 yes / 8 no / 4 unmarked.** Saves ~1.2-1.4c per freehand step dropped (6 steps ~$0.07, 14 ~$0.19). Yes on
  secondary or hidden parts (dress bottoms, QXD6827 transparent, QGO3037); no on hero color (QHT4017, Bambi head QXD6809).
- **Deco/part removal: 6 yes / 5 no.** Yes: base glitter, blush, color under the feet (QGO3319/QGO3327). No: removing a
  wreath, the base, a metallic-gold accent (QDB2519). Additions that serve the story (eyelashes, candy-apple red) get yes.
- Read: KC protects what the customer sees and approves cutting what they don't. That is the design-to-cost rule to test.

## Open hypotheses (confirm, size or kill)
- **DM0 Steps above same-band peers (H7), not above 40.** Hallmark's 40 is a line average already charted by band (R8);
  capping each SKU at 40 is obvious or misleading (about half of the $3.4M "above 40" is $20+ magic, where steps are the
  product). Benchmark against peers in the same price_band, licensed_flag, magic_flag and material, and ask which steps
  KC would approve cutting (hidden / secondary parts, R9). First read: licensed $20-30 non-magic plastic, 65+ step SKUs
  pay ~$0.7/pc more deco and ~$3.6K more masks per SKU than <=40-step peers and sold through lower in 2025 (~79% vs ~81%);
  non-licensed $20-30 reverses (high-step SKUs sold better), so never pool licensed and non-licensed.
- **DM1 Vendor deco rate (H6).** Per-step rates are flat within a vendor. Jetta ~2.8c vs FF 1.65c on the same work (labor
  ~2.3c vs ~1.2c, paint equal): `deco_per_step` gap Jetta vs FF ~$306K (2026). Jetta is mostly light-and-sound /
  interactive magic and Minimax mostly metal: match feature_group / material or the peer isn't like-for-like. Novelty:
  the rates are in Hallmark's own log, so the action must be specific (a 2028 deco-rate benchmark in China quotes, or
  dual-quoting named 2028 concepts), not "China costs more".
- **DM2 Hidden deco.** Steps on bottoms, backs and secondary parts are the KC-approvable cut. Quantify the steps per SKU
  from the quotes; find the line cohort where the same pattern applies.
- **DM3 Vacform vs tissue** (+$0.16/pc). pkg type isn't a column; `pkg_per_unit` on v_deco_build_explorer sizes packaging
  cost gaps, but the type split stays a data ask.
- **DM4 Small-run OH&P/setup.** Only 10 of 539 non-magic plastic SKU-years ran under 5K units in 2025-26; likely < $100K. Check the count before spending calls.

## Sizing (claim view `v_deco_build_explorer`)
- `gap_to_peer` with measure `deco_per_unit` (deco $ per piece) or `mask_per_unit` (paint masks): cohort = the high-step
  group (e.g. step_band in ('65-79','80-119')), peer = same price_band, licensed_flag, magic_flag, material with
  step_band '30-39' or '40-49'. `share` < 1 = the part KC would approve (justify it from R9 / the FF quotes). Size deco
  (variable) and masks (fixed) as separate numbers, never add them silently.
- `gap_to_peer` with measure `deco_per_step` = a pure vendor-rate gap at the cohort's own steps (DM1).
- The Sizer restricts quote measures to SKUs with a quote (has_deco_quote = 1) and returns a balance table; check that
  cohort and peer match on parts and price per unit before you submit.
- Pitfalls: quote vs booked (D1: quote_ties_booked = 0 rows dilute the mechanism; say how many); 2026 sell-through is
  partial; series SKUs need the same finish edition to edition; licensed style guides; no 2027 deco log until end-Feb 2027,
  so act_year 2028.

## Rules and framing
`act_year` 2028 (design). Say the effect on displayworthiness and price-value; licensed SKUs need `licensed_note`
(style-guide approval + lead time); DA gate applies. Good `verify_check`: "FF requote of the N named 2028 concepts with
secondary-part colors molded in and base glitter removed, step counts before/after."

## Data asks
pkg type per SKU for 2027-28; the reason behind each KC "no" (kc_note holds only the decision date); the 2027 deco log
(end-Feb 2027). (Closed 12/02: deco step counts for Sri Lanka/China SKUs are in `fact_deco_quote`; step-band cohorts are
sizable in `v_deco_build_explorer`.)
