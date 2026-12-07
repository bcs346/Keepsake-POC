---
name: lever-vendor-country
description: Playbook for the vendor / country-of-origin allocation lever (Sri Lanka, Thailand, China, Vietnam, Indonesia) for the 2028 line, where vendor allocation hasn't happened yet. Use when hunting COS gaps between sourcing countries or vendors at the same build, price and run size.
---

# Lever: vendor / country allocation (act on 2028+)

2027 is allocated and locked; 2028 vendor allocation is still open (Gary 11/23), and multi-year moves are 2029+.
Volume runs through very few vendors: in 2025 Sri Lanka was one supplier (MN, 171 SKUs) and Thailand mostly Forward
Freeland (FF, 134 SKUs); China had 16. supplier_code is blank for 2026-27, so treat country as the vendor proxy, or take
the quoting vendor for 2024-26 from `fact_deco_quote.vendor_code` (= supplier_code on 381/381 joinable SKU-years).

## Already known (rediscover or build on; never resubmit)
- **R6** volume moving out of China; "costs higher outside China". **H4** Vietnam cost rose as volume moved in.
- **In the feed (don't re-slice; check `pilot.insights`)**: not yet verified: `ins-cc03550f66` licensed $20-30 Sri Lanka variable gap
  (~$261K a season, part from bigger sculpts), `ins-1b51790e22` licensed $30-40 Sri Lanka, `ins-d611527895` Sri Lanka
  licensed tooling (~$143K, narrowed to pieces outside the bigger-sculpts discovery), `ins-f77b60b646` licensed vs
  non-licensed tooling within Thailand (~$108K in 2026, run size + parts matched), `ins-029659a5db` Mona OH&P markup
  17.5% vs 15.4% (~$185K a season); discovery `ins-9a5207b63b` Mona flat quote charge (~$177K a season).
  **Retired 12/02:** `ins-7ef02a203b` (non-licensed $20-30, $384K): its Sri Lanka SKUs had 59 vs 35 deco steps
  and 14 vs 7 parts, so the gap was build complexity, not vendor price. The Sri Lanka vs Thailand family is covered: only
  come back with a different mechanism that is explicitly not additive.
- Tariff (outside the KPI): ~20% Sri Lanka, China, Vietnam vs ~19% Thailand. Claim-tier freight is a flat 1.0515 (A3),
  so origin freight differences are invisible; say so.

## Complexity check (rule D4; the Verifier enforces it)
Before any vendor / country cost gap, compare the two groups' deco steps, injection parts and weight (`v_deco_build_explorer`,
or the balance table `what_if` returns for the peer methods). If the costlier group is the more complex build (steps > ~20%
or parts > ~25% higher), the gap moves with the design. Then either:
- size like for like with `gap_to_peer_by_band`, band_cols `step_band` or `parts_band` (plus `unit_band` if run sizes
  differ, `volume_band` if sizes do); the Sizer benchmarks each band against same-band peers and reports coverage; or
- size only the rate with a measure that holds the build constant: `deco_per_step`, `assy_per_step`, `mold_per_part`,
  `molding_per_part`, `ohp_rate` / `quote_ohp_per_unit`, `pkg_per_unit`, `components_per_unit` (magic electronics).
Otherwise the Verifier returns COMPLEXITY_MISMATCH.

Hallmark's own location rates (`ref_precost_rate`, Pre-Cost Form, PC1) show what H.K. expects each location to charge:
deco 1.65c / step SL/TH/ID vs 2.79c China Tier 1, 1.67-2.31c Tier 2, 1.44-2.3c Vietnam; assembly 1.08c vs 2.12c / 1.81c /
1.12c; trimming 0.71c vs 1.49c / 1.18c / 0.53c a part; masks cost more outside China ($50 a plate mask SL/TH/ID vs $23 China
T1); molds carry +20% VAT/dev in China, +7.5% VAT in Sri Lanka. A gap that matches the card is structural (location rates);
one above it is a negotiation question. `fact_sku_cost_2027.coo` / `coo_code` gives the 2027 COO per SKU (CO1).

## Open hypotheses (confirm, size or kill)
- **VC2 Vietnam.** 2027 plan non-licensed non-magic plastic ~$3.31 vs ~$1.97 variable/unit in Thailand. Check like-for-like
  (steps, parts) and whether Vietnam is a capacity hedge rather than a cost choice.
- **VC3 China deco labor rate (H6).** Jetta labor ~2.3c/step vs FF ~1.2c at equal paint/step; Jetta vs FF `deco_per_step`
  gap ~$306K (2026). Match feature_group (Jetta is light-and-sound / interactive magic) and say what the 2028 action is
  (rate benchmark in China quotes; dual-quote named concepts). Minimax is mostly metal: don't benchmark it against plastic.
- **VC4 Sri Lanka non-deco stack (H9).** Mona is cheaper per step; its gap vs FF sits in resin/molding (heavier parts),
  OH&P, packaging and `other_basic_pp` (~$0.044/pc flat). The OH&P rate step and the flat charge are published (above);
  what's left is molding and packaging: compare `molding_per_part` and `pkg_per_unit` on matched `parts_band` /
  `volume_band`. Frame as a rate-card negotiation in place (no factory move); say it overlaps the published Sri Lanka
  items and isn't additive.
- **VC5 assembly rate.** `assy_per_step` by vendor on matched `feature_group`: a vendor charging more per assembly step for
  the same kind of build is a 2028 rate-card ask (Minimax vs Wan Ho was an idea, `ins-e6e10d913f`, retired 12/03 at ~$83K in 2026; come back only with 2027 quotes or a wider cohort).

## How to find something non-obvious
1. Read `pilot.insights` first.
2. Compare like with like: same licensed_flag, magic_flag, material, price_band, feature_group, and step / parts band;
   check 2025 and 2026 separately.
3. Ground the mechanism in itemized quote lines (`fact_deco_quote`, all vendors 2024-26, rules D1-D4): per-step rate,
   deco labor, assembly, molding, OH&P, packaging. The 30 FF 2027 quotes (V1) add masks, packaging and KC decisions.
4. Size on `v_deco_build_explorer` (or `v_cohort_cos_explorer` for COS / variable): cohort = one vendor or coo plus your
   like-for-like filters; peer_filters = the same filters with the other vendor. Use `gap_to_peer_by_band` when the
   balance table shows the groups differ in run size, size or build, and plain `gap_to_peer` only when they don't. Prefer a
   rate measure when the claim is about price, not build. One price band per proposal.
   Use `share` < 1 when only part of the volume can move (FF capacity, licensor-approved vendors), and say why.
5. Don't add a variable gap to a fixed gap in one number; say they are separate measures.

## Rules that bite
`resource_vendor` raises SUPPLIER_LOAD: say how much volume would move to FF and the concentration risk. Licensed SKUs
need `licensed_note` (licensor factory approval + lead time; often 2029). `act_year` 2028 for allocating new 2028
concepts, 2029 for moving existing licensed programs. Propose dual-quoting or allocation, never dropping a property.

## Good `verify_check` (the check that would verify it)
"MN (Sri Lanka) quotes in the H.K. Deco Plastic Vendor Quote Form for the N named 2028 $20-30 plastic concepts, compared
line by line (deco $/step, labor, OH&P) with FF." Not "ask vendors".

## Data asks that unlock more
FF and MN 2028 capacity; 2027 deco log (sale year 2027, due end-Feb 2027); supplier_code for 2027; landed freight by
origin; 2028 tariff outlook by country. (Closed 12/02: Sri Lanka / China / Vietnam quote lines in the same template are
in `fact_deco_quote`.)
