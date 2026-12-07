---
name: lever-carryover-mix
description: Playbook for carryover vs new SKUs, sculpt reuse (repaints, colorways, reused molds) and line mix (price bands, categories, licensed vs non-licensed) for the 2028 line. Use when hunting COS in what the line is made of rather than how each SKU is built.
---

# Lever: carryover, sculpt reuse and line mix (act on 2028+)

## Already known or closed (rediscover briefly; don't resubmit)
- **H1 carryover re-charge: closed below $100K.** 2026 has 17 costed carryovers ($94.6K fixed, 0.07 pts), 2027 has 4
  ($0 fixed). QXI8202 alone carried $42K of 2026 fixed on 2,326 units; that is a Finance reconciliation, not a lever.
- **R5** category COS, **F2** magic vs non-magic, **R1** late quantity cuts: in the feed already.
- Gary's generic levers include "tooling reuse (colorways, 10% modifications)": restating it is generic. Size a cohort.
- Rejected on 11/30: "digital-sample dev path doubles tooling" (dev path follows sculpt complexity) and "non-licensed
  series carry extra tooling" (series picked by name search). Don't resubmit either without a new control.

## What's still open
- **CM1 Sculpt reuse is rare and falling.** Sales-file repaints (`v_sell_through_by_attribute.p_repaint`): 19 in 2025,
  0 in 2026 (flag gap or real; check). Non-licensed non-magic 2025 repaints vs new sculpts: $15-20 fixed ~$0.06 vs
  ~$0.27/unit, COS ~21% vs ~30%, sell-through ~89% vs ~92%; $20-30 fixed ~$0.15 vs ~$0.47, COS ~22% vs ~26%, ST ~93%
  vs ~90%. Corroboration in tooling: non-magic plastic $15-30 SKUs with no new mold (`fx_mold = 0`, not carryover) fell from
  15 (2025) to 8 (2026); fixed ~$0.10 vs ~$0.48/unit non-licensed, ~$0.06-0.26 vs ~$1.12-1.14 licensed, no ST penalty.
  Quote proof of the mechanism: QMP4181 reuses QGO1472's mold ($0 mold, $420 masks). Molds are ~$5.3M of ~$7.3M 2027
  fixed. The question for 2028: which new sculpts could be a repaint of a proven sculpt without hurting the story?
- **CM2 Small re-runs of carryovers.** 2026 carryovers ran ~49.7% COS vs ~32.2% new; 13 of 17 are magic (Mini
  Accessories, Heroes) at 1-9K units. Is the re-run itself the problem (FF quotes add $1,500/lot below 3,000 pcs and 25%
  OH&P at 5K) or just magic mix? Likely small; kill fast if < $100K.
- **CM3 Price-band mix.** 2025 COS climbs from ~28% ($20-30) to ~41% ($40-60) and ~46% ($60+); $30-40 rose ~32% -> ~37%
  in 2026. Separate magic mix (F2) from band before claiming a mix shift; a mix lever names which concepts move band.

## How to find something non-obvious
1. Define cohorts by things known before costing (p_repaint, p_series, licensed, magic, price band), not by `fx_mold = 0`
   alone (that's an outcome; use it as corroboration).
2. Compare like with like: same licensed, magic, price band, and season (2026 sell-through is partial, S2).
3. Size with `gap_to_peer`: measure `cos` on `v_sell_through_by_attribute` (has p_repaint, p_series, cop_dollars) or
   `fixed_per_unit` on `v_fixed_cost_amortization` (has fx_mold, carryover_flag, fixed_landed). `share` = the part of the
   cohort that could realistically reuse a sculpt, derived from history (e.g. the 2025 reuse rate), never assumed.
4. Name the concepts: give 3-5 2026/2027 new sculpts that look like proven sculpts (same form factor, series family).

## Rules that bite
Series: reuse a series sculpt only if collectors still get a new piece; never drop series. Licensed: repaints need
licensor approval (`licensed_note`). `rebalance_mix`/`reduce_fixed_cost`, `act_year` 2028. Quality and giftability must
hold (rule 5). Good `verify_check`: "art-director review of the N named 2028 concepts that could reuse an existing sculpt,
plus FF quotes with mold_reused_from."

## Data asks
2026 repaint/colorway flags; a sculpt-family or mold ID per SKU across years; 2028 concept list with price band.
