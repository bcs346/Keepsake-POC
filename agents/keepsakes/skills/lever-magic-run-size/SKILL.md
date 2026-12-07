---
name: lever-magic-run-size
description: Playbook for lever 2, magic (light/sound/motion) x run size, and where technology earns its cost. Use when hunting in magic, feature groups, sell-through vs cost, or tech-vs-story trade-offs.
---

# Lever 2: magic x run size

## Known (rediscover)
- **F2** (2025 full season): magic SKUs run ~40.9% COS vs ~27.9% non-magic. Nuance: magic still earns more gross margin $
  per SKU. The answer is *which tech at what run size*, never "less magic".
- **R5** category COS 2026: Accessories ~63%, Mini Accessories ~48%, Line Extension ~46%, Magic ~40%, Family ~22%, Baby ~20%.

## Hypotheses
- **H5** Does sell-through fall with run size? 2025: 84/81/83/86% across bands (possible selection bias: big runs are proven).
- **H4** Did Vietnam variable cost rise as volume moved in? Non-tech $20-30 variable COS 16.4% -> 29.1% (n 11 -> 23).
- **H3** Is pre-cost biased high? Actual FOB median 3.7-5.5% below pre-cost; Thailand -9.7%.
- Feature group x unit band: which tech (light only / sound / motion / light+sound) is affordable below which run size?
  The Stay Puft pattern: light + sound, no motion, $30-34, 90-95% sell-through.

## Rules that bite here
- **Magic is tiers, not one category (Gary 12/03).** Compare magic only within the same tier: sound; light; light and
  sound; light, sound and motion; Tech Interactive; and storytellers (`p_storytellers` on `v_sell_through_by_attribute`),
  which carry a wireless radio (~$1.60) and talk to each other. Power matters too: battery vs power cord (PLM
  `fact_plm_line.features` and `power_source`). Match `feature_group` on both sides (or band on `feature_group` with
  `gap_to_peer_by_band`), and match storyteller status on both sides (`p_storytellers` on `v_sell_through_by_attribute`;
  it isn't a band column and isn't on `v_deco_build_explorer`); say the tier in the claim. Comparing storytellers or an animatronic piece with
  general magic is wrong (the Harry Potter / Lord of the Rings idea was restated 12/03 on storyteller-only peers).
- **Story first, technology second.** Any proposal to change or remove tech needs a `story_note`: how the story moment
  survives (e.g., light+sound delivers the same moment as motion). Without it the Verifier sends it back.
- Use magic_flag/feature_group as truth; photo magic cues are signals only.
- **Tier from PLM (12/03):** `fact_plm_line.magic_tier` / `magic_tier_rank` / `radio_link_flag` (2025-27, incl. 2027 which has
  no sales pillar). 10 Storytellers are coded only 'Lights and Sound' in Features, and the Haunted Mansion / Pirates
  collections (`linked_interactive`) link like storytellers; Hallmark's storyteller pillar = radio_link_flag on 36/36.
  Claim-tier copy: `v_sku_magic_tier` (join on base_sku + season_year); the Sizer / Verifier read it for tier like-for-like.
- **What the tech costs (Pre-Cost Form, `ref_precost_rate` rate_group `electronics_module_or_part`, `as_of` 2/2025):** sound
  module $0.84, sound + 1 LED $1.00, sound + 2 LEDs $1.13, Story Teller 2.4GHz $1.60, magic-cord modules $1.05-1.60, Sankyo
  movement $1.13-1.60, motors $1.10-1.30, LEDs $0.03-0.05, power adaptor $2.28-3.56, + $1,000 IC masking per SKU. Use these
  to explain a tier gap; size it from the claim tier.
- Compare ST % (not units) and say when 2026 is partial.
- Licensed magic: licensor approval + lead time in `licensed_note`.

## Sizing
- Tech cost on a cohort: `gap_to_peer` against a like-for-like peer, not an assumed %. On `v_deco_build_explorer`, compare
  feature groups within one price_band and licensed status (e.g. light-and-sound vs motion-and-sound), with measure
  `variable_per_unit` or `assy_per_unit`; the quote lines (components_landed covers components + PCBA, assy_landed the
  assembly) show the mechanism. Jetta is mostly light-and-sound / Tech Interactive magic: match feature_group.
- `variable_cost_cut` with an assumed % is scored evidence 2 and sent back.
- Bring a cohort to a target COS: `cos_gap_to_target` (target = peer cohort's COS, justified).
- In the feed (not yet verified): `ins-84c20e2634` (simpler motion builds, 16-20K units). Retired 11/30: `ins-3d3fdb4c73` (76% from two
  non-core line-extension SKUs): check concentration before submitting.
