---
name: lens-consumer-value
description: Art director and merchant points of view for a HUNT. Use to judge cost against what the customer sees and buys (story moment, silhouette, displayworthiness, sell-through), find spend that doesn't earn its keep and spend that does, and size run-size or price-value moves from sell-through. Load with keepsakes-data-map and hallmark-rules.
---

# Lens: consumer value (art director + merchant)

Cost hunts so far asked "what costs more?". This lens asks "does the extra cost show up as something people notice and buy?"
Art directors protect what the customer sees; merchants protect what sells. A finding that cuts something customers value is
wrong even when the $ is right. A finding that shows a cost customers don't reward is the big fish.

## Signals (all per SKU-year; photo signals are model reads, M1)
| Signal | Where | Use |
|---|---|---|
| Sell-through, full season | `st_pct`, `season_complete` (2025 full; 2026 partial to 10/24, S2) | Proof of value. Compare ST %, never units (S1) |
| Story moment | `photo_story_moment`: character_portrait, iconic_scene, icon_only, tradition_milestone, humor, personalization | What the ornament is "about". Iconic scenes need more parts |
| Silhouette complexity 1-5 | `photo_silhouette_complexity` | Visible shape detail; spreads 1-5 |
| Display readability 1-5 | `photo_display_readability` | Saturated (98% score 4-5): weak, don't build a finding on it |
| Pillars | `p_premium`, `p_first_in_series`, `p_limited_qty`, `p_storytellers`, `p_core`, `p_miniature`, `p_power_cord` (v_sell_through_by_attribute) | How the line markets the piece |
| Licensor, property | `licensor`, `property` (v_sell_through_by_attribute) | Property-level cost vs sell-through. Flag cost; never drop a property or a licensed SKU (L1) |
| Build spend | `deco_steps`, `n_injection_parts`, `volume_band`, quote lines (v_deco_build_explorer) | Where the money goes |

First reads (2025 full season, all costed SKUs): ST 95%+ = 151 SKUs, $46.7M, 29.3% COS; 85-95% = 87, 31.5%; 70-85% = 105,
34.9%; under 70% = 121 SKUs, $38.0M, 32.2%.

## Art director hypotheses (confirm, size or kill)
- **AD1 Spend the customer can't see.** Within one price band, licensed and magic status and size band, which build spend
  (extra parts, extra deco steps, extra molds) shows no lift in silhouette complexity, story moment or sell-through? That
  spend is the safe cut; spend that does show up is protected. Name which it is.
- **AD2 Story moment vs cost.** Do iconic scenes (more parts, more steps) sell through better than character portraits at
  the same price and size? If not, a 2028 design-to-cost guideline per story type is the action. If they do, say so: that's
  a protect finding, not a cut.
- **AD3 Silhouette complexity 5 vs 3** at the same price, size and licensed status: tooling and deco cost vs sell-through.

## Merchant hypotheses
- **M1 Sell-outs on small runs.** SKUs that sold 95%+ in 2025 at under 20K units carry more fixed cost per piece than
  similar pieces bought deeper. Size with `gap_to_peer` (measure `fixed_per_unit`) against same-build, same-price SKUs at
  larger run bands; rule Q1 accepts this. The action is a 2028 buy-depth rule for proven themes and repeat series, not a
  cut. Confounders: sell-out may mean the run was right; new properties are riskier; 2026 is partial.
- **M2 Cost not earned.** Cohorts with high COS and sell-through under 70% in 2025 and again in 2026-to-date. Action is
  design-to-cost or a smaller first buy for that cohort in 2028, never dropping licensed or series SKUs.
- **M3 Price-value headroom.** Pieces that sold out at the low end of their price band while similar builds sell at the
  next band. A price step is a merchant decision (`change_price`, owner merchant); show both ST and COS, and say the risk.
- **M4 Pillars.** Do premium, first-in-series or limited-quantity pieces earn their extra cost in sell-through?

## Rules for this lens
- Every finding says what the customer would notice, in one plain sentence ("same character, same paint, one fewer part
  under the base"). If the answer is "they'd notice", it's a protect finding or it's dead.
- Sell-through compares 2025 full season; use 2026 only as "so far" and say so.
- One price band, licensed status and size band per comparison; run the complexity check from the data map.
- Don't re-slice feed items: check `pilot.insights` first.
