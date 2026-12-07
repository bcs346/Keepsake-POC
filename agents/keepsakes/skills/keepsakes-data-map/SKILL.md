---
name: keepsakes-data-map
description: Where the Keepsakes cost, quantity, sales, photo and strategy data lives, the traps that produce plausible wrong numbers, and how to size a claim so the Verifier can recompute it. Load before writing SQL or sizing anything.
---

# Keepsakes data map

## Two tiers
- **Explore (free SQL, `sql_query`)**: every `dbo` table and view. Read-only, one SELECT per call, 30 s, 2,000 rows
  (use `save_as` to get up to 20,000 rows as CSV for `python_run`). Results are exploratory.
- **Claim (the 8 sizing `v_*` views; `v_sku_magic_tier` is a lookup the Sizer joins)**: every $ or COS-point figure you propose is recomputed by the Verifier's Sizer from one of
  these views with a whitelisted method. If you can't express a claim against a `v_*` view, it can't ship.

`sql_describe()` lists objects + rules; `sql_describe("v_cohort_cos_explorer")` lists columns with null %, ranges, samples.

## Grain and keys
- Join on **(base_sku, season_year)** always (K1). base_sku repeats across years.
- Seasons: 2025 full (COS tracker + full-season sales), 2026 (COS tracker; sales **partial through 10/24**, S2),
  2027 plan (`fact_qty_2027` / `v_qty_change_exposure`, snapshot 9/28/26; no booked revenue, no tariff).
- Tracker totals: filter `has_units = 1` (K2). 2025 $154.31M / 31.75% COS ex-tariff; 2026 $130.99M / 32.35%.

## Traps (each one has produced wrong answers before)
| Trap | Rule |
|---|---|
| Four candidate COS KPIs (32.4 / 37 / 38.4 / 31.5%) | Default KPI = **tracker COS ex-tariff** (2026 32.35%). Say which basis you use. |
| Averaging ratios | SUM(num)/SUM(den), never AVG(cos_ex_tariff) (A1). |
| Freight on fixed | Landed = (var_cost + fixed_pp) x 1.0515; fixed $ that hit COS = fixed_total x 1.0515 (A3). Per-ornament fixed cost by run size is quoted before freight (fixed_pp, the tracker's figure) unless the question asks for landed cost. |
| Air freight / timing | Freight is one flat rate (1.0515) on every SKU-year, so air freight and expedite charges from a missed ocean ship date (Gary 12/03: "we eat it at the end") are not in the data, and there's no key-dates calendar. Say so; don't size timing costs. Tooling and ship dates exist only on the 30 Forward Freeland 2027 quotes (`quote_date`, `tooling_start_date`, `first_shipment_date`, `n_changes`; sample, V1; `fact_deco_quote.quote_date` has quote dates only) and late adds in `fact_vendor_cost_impact.late_add_flag`. |
| Magic tiers | Magic isn't one category (Gary 12/03): sound / light / light and sound / light, sound and motion / Tech Interactive (`feature_group`; values are plural, e.g. 'Lights and Sound', 'Lights Sound and Motion'), battery vs power cord (`fact_plm_line.power_source`; `p_power_cord` on `v_sell_through_by_attribute`), and storytellers (`p_storytellers` on `v_sell_through_by_attribute`, a ~$1.60 radio). Match `feature_group` on both sides (or band on `feature_group`) and match storyteller status on both sides (`p_storytellers` is not a band column); never compare storytellers or animatronic pieces against general magic. For 2027 (no sales file) and any explore query use `fact_plm_line.magic_tier` / `magic_tier_rank` / `radio_link_flag` (MG1; claim-tier copy for sizing and the Verifier: `v_sku_magic_tier`, one row per PLM SKU-year 2025-27, join on base_sku + season_year): 37 Storytellers + 27 linked Haunted Mansion / Pirates pieces = Hallmark's storyteller pillar 36/36; 10 Storytellers are coded only 'Lights and Sound' in PLM, so feature_group alone misses them. |
| Country of origin | `coo` text ('Sri Lanka [LK]') on fact_sku_cost, fact_sku_cost_2027, fact_plm_line, dim_line_sheet_2027, dim_sku_year and the claim views; `coo_code` (LK, TH, CN, VN, ID) on the newer tables (CO1). COO shifts = the same base_sku across season years. |
| Pre-cost rates | `ref_precost_rate` is Hallmark's own rate card (Pre-Cost Form): pick the vendor's location row (Mona / FF = Sri Lanka/Thailand/Indonesia) and state `as_of` (labor 3/2026; masks 2020-22; electronics 2/2025; speakers 2017). Pre-cost lands within ~8-10% of goal (Gary): a gap inside that is noise (PC1). |
| 2027 tracker | `fact_sku_cost_2027` is the 2027 plan per SKU (not in fact_sku_cost, T1-27); its claim-tier view is **`v_sku_cost_2027`** (430 SKUs with units: COS category, COO, unit band, units, wholesale, COP, landed fixed/variable, target/pre/final landed). 2027 figures are planned, not booked. Its Summary excludes Club Membership, Vault, Regional, Mini Accessories (T2-27). |
| Pre-cost above target (R2) | "How many 2027 SKUs started / had a pre-cost above target, and how many stayed above at landed cost?" is Hallmark's pre-cost gate: answer from **`v_qty_change_exposure`** (9/28 Qty COS, 407 SKUs): `pre_cost_over_target_flag` = **94**, of which **57** still have `landed_actual > target_cost` (PG1). Lead with 94 / 57 and name the 9/28 Qty COS. `v_sku_cost_2027` (11/2 tracker, 430 SKUs) counts 98 only because 25 SKUs were set after 9/28; the 405 shared SKUs agree exactly. If you add it, label it "11/2 plan, 430 SKUs" and use landed per unit (cop_dollars / units), never `final_cost_landed`. |
| Final cost is not landed | `final_cost_landed` (tracker "Final Cost") = `var_cost`: variable unit cost without fixed or freight. Compare `landed` (per unit; on `v_sku_cost_2027` cop_dollars / units) with `target_cost_landed`, never final_cost_landed (PG1). Target and pre-cost are landed. |
| Licensed premium | High-profile licensors (Disney and others) sometimes get extra spend on purpose, and likeness work (a character that must look like the actor, e.g. Gandalf) costs more in sculpting and licensor revision rounds (Gary 12/03). Licensed-figure findings say so as a caveat and compare licensed with licensed. |
| Size and freight | Ornaments ship by container, which fills by space, not weight: a smaller piece and box save freight only through more units per container. Freight is a flat rate in the data and there's no carton or box cube and no container cost (ornament `volume_in3` exists), so don't size freight savings from size; name it as a data ask. |
| COS points | $ / 1,322,800 = COP points on the finance base (A2, 2026 Aug LE gross revenue). |
| 2027 revenue | msrp x 0.5 x qty_latest is a proxy; say so (A4). |
| Sales vs cost units | Sales are retail comp-store sell-through; cost tables are booked wholesale units. Compare ST %, not units (S1). |
| 2026 sell-through | Partial season. Don't compare to 2025 full season without saying so (S2). |
| Category | dim_sku_year.category covers ~68% of SKUs / 97.6% of 2026 revenue; report coverage (C1). |
| Photo attributes | Model-extracted cohort signals (confidence 0-1), not truth; magic truth = magic_flag (M1). |
| Run-size changes | Recompute fixed per piece = fixed_total / new units (Q1). |
| Deco rate | Vendor-specific and flat within a vendor (booked-weighted 2025-26): Mona 1.55c, FF 1.65c, Right Source 2.0c, Apex 2.2c, Handsome 2.3c, Minimax 2.4c, Wan Ho 2.6c, Jetta 2.8c, Success 3.1c per step. Never apply FF's 1.65c line-wide (D3). |
| Deco log is a quote | `fact_deco_quote` LQ is the quoted qty and vendor_unit_cost the end-Feb quote; booked $ and units come from the trackers (D1). Filter is_latest = 1 (D2). |
| Build complexity | A vendor or country cost gap where the costlier group has more deco steps or injection parts is design complexity, not vendor price (D4). Check before claiming; the Verifier returns COMPLEXITY_MISMATCH. |
| Vendor mix | Minimax non-magic is mostly die-cast metal; Jetta is mostly light-and-sound / interactive magic. Never compare them with Mona / FF plastic without matching material and feature_group. |
| Deco KPI table | `ref_deco_step_kpi` files repeat the prior year (2024 and 2025 appear twice): filter one file per year, never sum. |
| PLM year | `fact_plm_line.season_year` = line-sheet year; dim_sku_year / fact_fixed_cost_component key PLM on the original sell year, so carryovers differ (P1). in_sell_year_scope is not the booked line (P2). |
| PLM dimensions | A few rows are in mm (QXI7961, QXM9502). `v_deco_build_explorer.volume_in3` is NULL when any dimension is outside 0.1-12.5 in; use it, not raw fact_plm_line volume. Mona's resin $/kg fields look like placeholders: compare resin_pp, not resin prices. |
| Fixed by slot | Fixed Cost 1 isn't always mold, and Total Fixed Cost can exceed the 4 slots (fixed_unslotted, only $25-84K a year). Compare by type from `fact_plm_line` (P3). |

## Claim-tier views (key columns)
- `v_cohort_cos_explorer`: one row per costed SKU-year. Cohort dims: category, licensed_flag, magic_flag, feature_group,
  coo, material, price_band, carryover_flag, dev_path, unit_band, photo_*; measures: units, whsl_rev, cop_dollars,
  variable_landed, fixed_landed, tariff_amt, st_pct.
- `v_fixed_cost_amortization`: fixed per SKU incl. 2027 (revenue_basis tells tracker vs proxy): fixed_total, fixed_landed,
  fixed_pp, fixed_cos_share, unit_band, fx_mold / fx_paint_mask / fx_sample / fx_working_model / fx_other, carryover_flag.
- `v_qty_change_exposure` (2027): qty_cost_sheet, qty_latest, qty_change_pct, qty_drop_gt10_flag,
  exposure_landed_diff_total, pre_cost_over_target_flag, ml_cost_impact, up_to_80_flag.
- `v_sell_through_by_attribute`: st_pct, units_sold, dollars_per_store, p_* pillar flags (p_series, p_premium...), licensor,
  property, unit_band, photo_*.
- `v_sku_cost_waterfall`: target -> pre -> final -> landed -> tariff; over_target_flag, landed_vs_target_pp.
- `v_coo_vendor_compare`: coo, supplier_code, variable_cos, fixed_cos, tariff_pct.
- **`v_sku_cost_2027`** (12/03; 2027 COS Tracker plan, 430 SKUs with units): `cos_category`, `line_planning_category`, `merchant`,
  `coo`, `coo_code`, `price_band`, `unit_band`; measures units, whsl_rev, cop_dollars, variable_landed, fixed_landed, tariff_amt,
  cost_plus_tariff; `target_cost_landed` / `pre_cost_landed` (landed) and `final_cost_landed` (variable only, not landed; PG1), `cost_status`. Planned, not
  booked: say "planned". Pre-cost-gate (R2) and quantity-cut questions use `v_qty_change_exposure`, not this view.
- **`v_deco_build_explorer`** (12/02; 2025-26 costed SKU-years, booked $ from the trackers + build spec): cohort dims of
  v_cohort_cos_explorer plus `vendor`, `vendor_code`, `deco_steps`, `step_band` (<30, 30-39, 40-49, 50-64, 65-79, 80-119, 120+),
  `n_injection_parts`, `parts_band` (<6, 6-10, 11-15, 16-20, 21+), `assy_steps`, `deco_rate`, `ohp_pct`, `p_series`,
  `volume_in3`, `volume_band` (<8, 8-15, 15-30, 30-60, 60+), `weight_oz`, `quote_ties_booked`, `has_deco_quote`, `has_plm_line`;
  measures: units, whsl_rev, cop_dollars, variable_landed, fixed_landed, quote lines x booked units (deco_landed, paint_landed,
  deco_labor_landed, assy_landed, molding_landed, components_landed, quote_pkg_landed, quote_ohp_landed, quote_var_landed),
  deco_step_units, PLM fixed by type (fx_mold_landed, fx_paint_mask_landed, fx_sample_landed, fx_working_model_landed,
  fx_mold_handling_landed, fx_other_landed), st_pct. Quote and PLM columns are NULL without a quote / line-sheet row
  (~17-22% of revenue): the Sizer restricts both groups to covered SKUs for quote / PLM measures.

## Vendor quotes (explore tier only; sample, rule V1)
30 Forward Freeland (Thailand) 2027 deco-plastic quotes, keyed on (base_sku, season_year = 2027); 29 join `fact_qty_2027`
(QHT4017 doesn't), all 30 join `dim_sku_year`. No `v_*` view: cite rows as evidence, size claims from the claim tier.
- `fact_vendor_quote`: one row per quote. life_qty, molds/cavities, mold_cost_usd, mask_cost_usd, deco steps by technique,
  paint / labor / all-in deco $ per step, assembly, ohp_pct, vendor_unit_cost, amortized tooling/mask, packaging_type, setup charges.
- `fact_vendor_quote_pkg`: packaging lines per quote (tissue vs vacform, boxes, labor, OH/profit); sums to packaging_pp.
- `fact_vendor_cost_impact`: 42 suggested changes, $ impact per piece and on tooling, `kc_decision` yes/no/none (red font).
- Ties to the tracker (V2): life_qty = qty_cost_sheet; var_cost ~= vendor_unit_cost + packaging_pp + KC-approved product impacts.
  Use them to show a mechanism or cite a Thailand rate, never to scale a saving to the line or to other vendors/countries.

## 12/02 sources (explore tier only; no `v_*` view yet)
- `fact_deco_quote` (rules D1-D3): Hallmark H.K.'s deco & assembly step log, **every vendor**, sale years 2024-2026
  (1,221 quote rows; filter `is_latest = 1` for one row per SKU-year). Same columns as `fact_vendor_quote` (deco steps
  by technique, std / non-std, paint + labor $ per step, assembly, molds, injection parts, resin, OH&P, vendor_unit_cost,
  packaging) plus `vendor_code` (= `fact_sales_season.supplier_code`) and `price_band_hk`. Covers ~83% (2025) / ~78% (2026)
  of booked revenue, so it is line-wide, not a sample, but it is the **quote as of end-Feb, not booked cost**: steps and
  per-step rates from here, $ and units from the trackers / claim views. Vendor -> COO: Mona = Sri Lanka, Forward Freeland =
  Thailand, Jetta / Apex / Minimax / Success = China, Right Source = Vietnam (+ China), Handsome / Wan Ho = Indonesia.
- `ref_deco_step_kpi`: Hallmark's own deco KPI from the log's chart tabs: average deco steps (and injection parts) by
  retail-price band, **target 40 average steps** vs 56.6 (2024), 55.1 (2025), 53.8 (2026).
- `fact_plm_line` (rules P1-P3): PLM line sheets 2025 / 2026 (pulled 11/06) and 2027 (pulled **11/30**, newer than
  `dim_sku_year` and `fact_qty_2027`), one row per line-sheet year x SKU incl. carryovers. Adds what nothing else has:
  product **width / height / depth (in), net weight (oz), volume_in3**; cost-sheet qty; cost comments; fixed cost
  consolidated **by type** (fixed_mold, fixed_paint_mask, fixed_dept_sample, fixed_working_model, fixed_mold_handling,
  fixed_other, fixed_unslotted: the 7 sum to fixed_total); `in_sell_year_scope` (Hallmark's "Cleaned up" tab).
  Keyed on the line-sheet year, unlike dim_sku_year (P1). 2027 changes vs the 9/28-10/30 data: 18 FOBs, 5 fixed totals,
  and QDB2518 / QDB2519 / QDB2520 / QFM3393 are no longer on the 2027 line sheet.
- None of the three tables is a `v_*` view; `v_deco_build_explorer` carries their per-SKU spec and quote lines (latest quote,
  PLM line-sheet year) next to booked $, so deco-step, vendor-rate, build and size cohorts can now be sized.

## 12/03 sources (explore tier unless noted; cite rows, size from the claim tier: 2027 cost claims from `v_sku_cost_2027`)
- `fact_sku_cost_2027` (459 SKUs, 430 with units): the **2027 COS Tracker** (summary 11/2/2026), same columns as
  fact_sku_cost + **`cos_category`** (Hallmark's planning categories: Disney, Holiday Series, Warner Brothers...), COO /
  `coo_code`, 0/1 costing-phase flags, target-vs-final diff. 2027 plan: $129.74M wholesale, 32.73% COS ex tariff.
- `ref_cos_category_2027`: 2027 COS by category vs **its own line-plan target** (grand total 32.86% vs 31.3%; Holiday Magic
  48% vs 44%, Disney 38% vs 32%, Accessories 69% vs 64%) and vs 2026. `fact_cos_tracker_2027_snapshot`: how that moved
  through 2026 (5/20 31.9% at 55% final -> 9/21 33.2% at 85% -> 11/2 32.9%; one 9/21 copy is 'pre Peanut Butter Spread').
  `ref_tracker_2027_assumption`: tariffs (20%, 10% scenario), plan notes. `dim_line_sheet_2027`: priority rank, retail
  packaging type, planned stores / units per store.
- `ref_precost_rate` (525 values) + `fact_component_cost_2019` (1,282 lines): Hallmark H.K.'s **Pre-Cost Form**, the
  tool merchants price concepts with. Expected deco $/step by technique and location (SL/TH/ID 1.65c, China Tier 1 2.79c,
  Tier 2 1.67-2.31c, Vietnam 1.44-2.3c), assembly $/step (SL/TH/ID 1.08c, China T1 2.12c), trimming, masks ($50 a plate
  mask in SL/TH/ID vs $23 China T1), molding, resin $/kg + density, press-size mold costs, packaging by retail box,
  electronics (sound module $0.84, Story Teller 2.4GHz $1.60, LEDs, motors, adaptors), glitter $0.04 / flocking $0.08 a
  part, landed adders (KC freight 4.5%, China mold VAT+dev 20%, SL mold VAT 7.5%), markup 15-22%. Compare a vendor's
  actual quote (fact_deco_quote, fact_vendor_quote) with this card for its location: Mona quotes 1.55c vs the card's 1.65c.
  For 2028 concepts (merchants are approving 2028 quotes now, Brooke 12/03) price the build on the card and say so.
- Foundry IQ also has the tracker's notes (finance vs merch vs line plan, the 30.5% ex-tariff target chat), the Pre-Cost
  Form's method tabs + revision log, and the Nov 17 Keepsakes/HO insights doc (protect storytelling; avoid "peanut-butter"
  savings across the line; 10K-unit trigger). Numbers still come from SQL.

## The feed (`pilot.v_feed`): what testers see
One row per live item. `section` = 'ranked' (the ranked list of ideas, `feed_rank` 1..N by `up_to_usd_season`, the card's
"Up to $X a season") or 'already_known' (a separate collapsed section of things the team already knows: no rank, no "up
to" figure; `already_known_figure` is context such as an exposure, not a saving). Counts ("how many discoveries"),
rankings and "biggest" use section = 'ranked' only; say the Already known count separately. Ideas with the same
`group_id` are the same money (`pilot.insight_groups`): don't add them; `overlap_note` says what else to count once.
Don't rank on `pilot.insights.impact_usd`: some rows store a two-season total.
**Proposed feasibility** (`feasibility_score` 1-10, `feasibility_reason`): how easy an idea is to act on if its number
holds. Shown next to the $, never used for ranking. Every idea is scored the same way: start at 2 x the average of the
1-5 scores for manufacturability, actionability and supplier/run logic (the independent reviewer's for the ideas live
on 12/03; the Analyst's own reads for newer ones), then subtract for what
makes it harder: a licensed design or spec change -2; a change customers can see -1; moving work to another factory -2;
licensor factory approval -1; no real second source or capacity -1; vendor terms that may be contracted -1; a price change
-2; cause unknown -3 (-1 more if the fix touches licensed pieces). Round, keep 1-10. When asked, explain it this way and
show the idea's own reason; say it's the tool's proposal, not calibrated yet against Hallmark's past cost-reduction work.

## Sizing a claim (the `sizing` object)
`{"method": ..., "cohort": {"view": "<v_*>", "season_year": [2026], "filters": [{"col": "...", "op": "=", "value": ...}]},
  "params": {...}, "claimed_value": <your number>}`

| method | params | value |
|---|---|---|
| cohort_sum | column | SUM(column) over the cohort ($ if the column is $) |
| cohort_count | - | number of SKU-years |
| ratio | numerator, denominator | SUM(num)/SUM(den) |
| fixed_cost_cut | pct (0-1) | pct x fixed landed $ of the cohort (tooling reuse, sample/mask cuts, SKU consolidation) |
| variable_cost_cut | pct (0-1) | pct x variable landed $ (material, deco, components) |
| per_unit_cut | usd_per_unit | usd x units x 1.0515 (e.g., steps cut x the vendor's own $/step from `fact_deco_quote`: Mona ~$0.0155, FF ~$0.0165, Jetta ~$0.028) |
| cos_gap_to_target | target_cos (0-1) | cohort COP $ above target COS x revenue |
| **gap_to_peer** | measure, peer_filters, share (0-1) | the cohort's $ above a peer benchmark the Sizer computes itself (same view + years; the two groups must not overlap). **Preferred for discoveries**: data-grounded, no assumed % |
| **gap_to_peer_by_band** | measure, peer_filters, band_cols (1-3), min_peer (>= 3, default 3), share | like-for-like gap_to_peer: each season x band is benchmarked only against peers in the same band, and the signed gaps are added. Bands with fewer than min_peer peers are left out and the coverage is reported. **Use it whenever the two groups differ in run size, size or build** |

gap_to_peer measures: `cos`, `fixed_per_unit`, `variable_per_unit` (any cost view); on `v_deco_build_explorer` also
`deco_per_step` (pure vendor-rate gap: the cohort's deco $ minus its own steps at the peer's rate), `deco_per_unit`,
`assy_per_unit`, `molding_per_unit`, `quote_ohp_per_unit`, `pkg_per_unit`, `mold_per_unit`, `mask_per_unit`, and the
**rate measures** that hold the build constant by construction: `mold_per_part` and `molding_per_part` ($ per injection part
per piece), `assy_per_step` (assembly $ per assembly step), `ohp_rate` (the vendor's OH&P markup on total basic cost, e.g.
0.175 vs 0.15) and `components_per_unit` (PCBA + components $ per piece). `assy_per_step` and `ohp_rate` need the 12/03 view
update; if the Sizer answers WRONG_VIEW, use `assy_per_unit` on matched step bands or `quote_ohp_per_unit` until it lands.
gap_to_peer_by_band band_cols (season_year is always a band): `unit_band`, `step_band`, `parts_band`, `volume_band`,
`price_band`, `licensed_flag`, `magic_flag`, `p_series`, `carryover_flag`, `material`, `feature_group`, `category`,
`photo_form_factor`. Build and size bands live on `v_deco_build_explorer`. Pick the bands that explain the difference
the balance table shows (run size: `unit_band`; build: `parts_band` or `step_band`; size: `volume_band`), at most 3. If
coverage drops below about half the cohort or most bands have no peer, use coarser bands or a rate measure instead.
Example: licensed vs non-licensed Thailand fixed cost per piece, matched on `unit_band` + `parts_band`, fell from ~$416K to
~$139K a season once licensed pieces' extra parts were matched (`ins-f77b60b646`).
For both peer methods the Sizer also returns a **balance table** (cohort vs peer deco steps, parts, weight, rate, price per
unit, licensed / magic / series share; for by_band, over matched bands only and reweighted to the cohort's units) that
the reviewer sees. A like-for-like table is what earns evidence 5.
Savings sized over several season_years are reported **per season** (impact_usd = total / seasons); quote $ a season.

Ops: = != < <= > >= in, not in (list), between ([lo, hi]), is null, is not null, like.
**Always call `what_if(sizing)` first**: it returns the Sizer's exact number. Put its `computed_value` in `claimed_value`
(for a multi-season sizing that is the total), and quote `impact_usd` (per season) in the title and claim.
Savings methods give $ and COP points; a discovery must be sized in $ (>= $100K to be material; aim for >= $250K).

## What the independent reviewer rejects (learned from real runs)
- Savings from an **assumed %** ("an 8% quote reduction"). Use `gap_to_peer` against a like-for-like peer cohort, or derive
  the % from an observed gap and say how. `share` < 1 is fine when you justify it (e.g., only half the gap is reachable).
- **Selecting the cohort on the outcome** (e.g., "SKUs with mold quotes >= $20K are expensive"). Define cohorts by things
  known before costing (licensed, size, part count, material, COO, run band, dev_path), then show the cost gap.
- **Confounding with licensed mix**: compare licensed with licensed and non-licensed with non-licensed (H2 is known).
- Exposure presented as savings (R1-style exposure is not recoverable cash).
- Small prizes (< 0.1 pt) built on speculative mechanisms. Aggregate a mechanism across the line when it truly applies.
- A vendor/country gap that is really a more complex build (retired 12/02: a $384K Sri Lanka claim whose SKUs had 59 vs 35
  deco steps and 14 vs 7 parts). Check the balance table, then size with `gap_to_peer_by_band` or a rate measure.
- Re-slicing a published finding (same SKUs, same cost bucket): the Verifier shows the overlap to the reviewer.
