---
name: lever-fixed-cost
description: Playbook for lever 1, fixed-cost amortization (tooling, molds, paint masks, samples, working models spread over run quantity). Use when hunting COS opportunities in fixed cost, run quantity, tooling reuse or late quantity cuts.
---

# Lever 1: fixed-cost amortization

Fixed one-time cost is ~6.1-6.3 COS points a year (F1). Per-piece fixed falls from ~$4.37 (<5K units) to ~$0.25 (40K+) in
2026. Gary's levers here: run quantity, tooling reuse (colorways, 10% modifications), molds, masks, samples.

## Already known to Hallmark (rediscover these first; they earn trust)
- **R1** 2027: 165 SKUs with quantity cut >10% after the cost sheet, ~$863,691 fixed-cost exposure (`v_qty_change_exposure`,
  `qty_drop_gt10_flag = 1`, cohort_sum `exposure_landed_diff_total`).
- **F1** fixed pts 6.14 (2025) / 6.30 (2026); fixed $/unit by unit_band.
- **R2/R3** pre-cost above target (94 SKUs, 57 still above at landed cost; `v_qty_change_exposure`, 9/28 Qty COS, not the 11/2 tracker's 98 of 430, PG1) and the 2027 variance mix (net favorable -$1.31M, 82 SKUs drive 80% of increases).

## Pilot hypotheses (not yet known to Hallmark: confirm, size, or kill)
- **H1** Is carryover tooling being re-charged? ~$202K of 2026 fixed sits on carryovers (~0.15 pts). Check carryover_flag
  with fx_mold > 0; compare to new SKUs; confounders: repaint masks, new samples legitimately needed.
- **H2** Do licensed sculpts carry more tooling at similar run sizes? Licensed fixed ~8.0 vs ~4.0 pts; licensed non-tech
  <10K units ~15.3 pts. Lever is *flag the cost / plan run sizes / reuse tooling*, never drop the property.
- Component mix: which fx_* component drives the small-run penalty (molds vs masks vs samples)? Masks scale with deco colors
  (photo_deco_color_count) and deco steps (`fact_deco_quote`); molds with part count (photo_part_count_est,
  `fact_deco_quote.n_injection_parts`). Tie these to fixed $ for a non-obvious cut. Compare components **by type** from
  `fact_plm_line` (fixed_mold, fixed_paint_mask, fixed_dept_sample, fixed_working_model, fixed_mold_handling, fixed_other,
  fixed_unslotted), never by PLM slot: Fixed Cost 1 isn't always mold (P3).
- **Size.** Moved to the `lever-size-build` playbook (size, weight, parts, assembly on `v_deco_build_explorer`). Raw
  "big sculpts cost $22.8K mold" is confounded by price ($34 vs $18-22 MSRP) and by a few PLM rows in mm: compare within
  one price band, on the view's guarded volume.
- In the feed: `ins-d611527895` (Sri Lanka fixed tooling on licensed sculpts) and `ins-f77b60b646` (licensed Thailand
  sculpts ~2x tooling per piece of non-licensed). Don't re-slice them. `fixed_unslotted` is only $25-84K a year: a
  data-hygiene note, never a finding. Department samples total ~$280-290K landed a year line-wide, so a slice won't clear $100K.
- Fixed by type on the claim tier: `gap_to_peer` with measure `mold_per_unit` / `mask_per_unit` on `v_deco_build_explorer`
  (PLM consolidated types, covered SKUs only). Masks scale with deco steps, molds with parts: match step / parts bands.
- Timing: quantities cut after the cost sheet are pure exposure. Which merch groups / dev_paths cut late most often?
  The 11/30 PLM pull (`fact_plm_line`, 2027) is newer than `fact_qty_2027` (9/28): compare qty_colorway and qty_cost_sheet
  for further drift, and note QDB2518-2520 and QFM3393 have left the 2027 line sheet.

## How to find something non-obvious
1. Rediscover R1 and F1 quickly (2-4 queries) so the run is anchored.
2. Segment fixed $ by unit_band x licensed x magic x carryover x dev_path x photo attributes. Look for cohorts whose fixed
   share is far above peers *at the same run size*. That residual is the opportunity, not "small runs cost more" (obvious).
3. Name the mechanism (e.g., "4+ paint masks on <5K-unit non-licensed SKUs") and an action an owner can start in January
   for 2028 (mask reuse, colorway reuse, sample-round cut, quantity commitment before costing).
4. Size with `gap_to_peer` (measure fixed_per_unit, peer = same run band and licensed status without the mechanism) on
   `v_cohort_cos_explorer`, or `cohort_sum` for exposure. Use `fixed_cost_cut` only with a % derived from data. Check with `what_if`.
5. Fixed $ per SKU sits in v_cohort_cos_explorer.fixed_landed; part counts, deco colors and form factor (photo_*) let you
   compare like with like. Explain the mechanism in plain words a merchant and an engineer both accept.
