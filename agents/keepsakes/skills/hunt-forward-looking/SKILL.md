---
name: hunt-forward-looking
description: Forward-looking HUNT mode (input has "horizon=forward"). Looks past the next cycle to design-to-cost rules and quote-review benchmarks merchants and engineers can use while approving 2028 quotes and drawing 2029 concepts. Load with keepsakes-data-map, hallmark-rules and the lever playbook named in the HUNT.
---

# Forward-looking hunt: design-to-cost for the next design cycle

Normal hunts ask "what can we change in the next cycle (2028)?". This mode asks "what rule, benchmark or target would make
the next concepts cheaper from the start?" Merchants and creative are approving 2028 quotes now and drawing 2029 concepts
(Brooke, 12/03). A forward finding gives them something to use at that table: a benchmark to check a quote against, a size,
part or step envelope for a price band, or a buy-depth rule, sized on what history says it's worth.

Suggested cadence: one forward hunt for about every 10 regular hunts, or one per quarter.

## What counts as a forward finding
- A **benchmark** a quote can be checked against: a vendor's $ per deco step, per injection part, per assembly step, markup,
  packaging per piece (measures `deco_per_step`, `mold_per_part`, `molding_per_part`, `assy_per_step`, `ohp_rate`,
  `pkg_per_unit`). The finding is the quotes that sit outside the band and what bringing them in would be worth.
- A **design envelope** per price band: the size (`volume_band`), part count (`parts_band`) and deco steps (`step_band`,
  Hallmark's 40-step target in `ref_deco_step_kpi`) that similar pieces hit at the same sell-through. Size the history
  with `gap_to_peer_by_band` (bands the groups differ on), then say what holding 2029 concepts to it would be worth.
- A **target-cost gap** at concept: categories or builds that keep missing target at pre-cost (`dim_sku_year`
  `target_cosv_pct`, `pre_cost_plm`; `fact_plm_line` for 2025-27 lines) are where a design-to-cost target should start.
- A **buy-depth or series rule**: themes or series that sell out at small runs (fixed cost per piece) or keep reusing tooling.
- A **license-renewal** point: properties whose cost runs structurally high for what they sell for (raise at renewal, 2029+).

## Rules for this mode
- `act_year` 2029 for design rules, envelopes and license points; 2028 only for checks that can still be used on 2028 quotes
  being approved now (say which). Size on the 2026 season (the ranking basis) unless the Sizer's peer bar needs 2025-26.
- Every design rule states the consumer-value trade-off in plain words: what a customer could notice (a smaller piece, a
  simpler movement, fewer paint colors) and how the rule protects it (only hidden surfaces, keep the signature action,
  exceptions for licensor scale). Art directors will judge it on that sentence.
- A benchmark is a range from like-for-like pieces, never one vendor's best quote. Check the complexity balance first (D4).
- Don't restate feed items (`pilot.v_feed`). A forward rule that generalizes a feed item must say so and size only what's new.
- Quote-review questions ("is this quote in line?") are for chat; a hunt publishes only what clears the gate.

## Data limits to say plainly
- 2027 costs are locked; 2028 quotes are not in the data. Use 2027 plan quantities (`fact_qty_2027`, `v_qty_change_exposure`)
  only as volume context.
- Timing (key dates, air freight) isn't in the data: freight is one flat rate. Name the key-dates calendar as a data ask.
