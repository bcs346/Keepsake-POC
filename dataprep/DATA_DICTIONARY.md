# Keepsakes pilot data dictionary

Generated 2026-12-03 by `dataprep/data_dictionary.py` from Azure SQL `sqldb-keepsakes-cos` (also queryable in SQL: `meta_table`, `meta_column`, `meta_rule`).

**Tiers.** *explore* = any agent may run read-only SQL over these tables to discover. *claim* = governed views; every $ or COS-point figure shown to Hallmark is recomputed from these. *meta* = this dictionary.

## Rules and traps

| ID | Applies to | Rule | Why |
|---|---|---|---|
| K1 | all | Join on (base_sku, season_year). base_sku alone repeats across years (20 SKUs in both 2025 and 2026 trackers). | Cross-year double counting |
| K2 | fact_sku_cost | Filter has_units = 1 for tracker totals: 2025 $154.31M / 31.75% COS ex-tariff; 2026 $130.99M / 32.35%. | Zero-unit rows are dropped/placeholder SKUs |
| A1 | all ratio columns | Aggregate ratios as SUM(numerator)/SUM(denominator), e.g. SUM(cop_dollars)/SUM(whsl_rev). Never AVG(cos_ex_tariff). | Unweighted averages overweight tiny SKUs |
| A2 | fact_sku_cost, views | COS points on the line = $ / SUM(whsl_rev) x 100. Portfolio $ per COP point = $1.3228M (ref_metric dollars_per_cop_point, 2026 Aug LE gross revenue). | Finance savings base; tracker revenue differs <1% |
| A3 | fact_sku_cost | Landed = (var_cost + fixed_pp) x 1.0515. Fixed $ that hit COS = fixed_total x 1.0515. | Freight applies to fixed too |
| A4 | fact_qty_2027 | 2027 has no tariff and no booked revenue: use msrp x 0.5 x qty_latest as the revenue proxy and say so. | Plan-stage data |
| S1 | fact_sales_season | Sales are retail Gold Crown comp stores, ML-only, excluding warehouse accounts; cost tables are booked wholesale units. Don't mix units across them; use ST % for sales, units for cost. | Grain mismatch (3-4 pt dashboard delta) |
| S2 | fact_sales_season | 2026 is partial (through 10/24, season_complete = 0). State it when comparing to 2025 full-season ST. | ST rises through December |
| C1 | fact_sku_cost | cos_category is always NULL (source errors). Use dim_sku_year.category (sales files, ~68% coverage) and report coverage. | Source column is #REF!/#N/A |
| M1 | photo_* | Photo attributes are model-extracted (confidence 0-1). Use them as cohort signals, not truth; magic truth = magic_flag; licensed and size never come from photos. | Analysis-only licensed images; scale-normalized photos |
| B1 | all | Keepsakes only. Every row is brand Keepsakes; Hallmark Ornaments (HO) is separate and must not be mixed in from documents. | Brand separation rule |
| L1 | licensed_flag, licensor, property | Licensed cost can be flagged, never a recommendation to drop a property; licensed IP changes need licensor approval. | Multi-year licensor guarantees |
| Q1 | fact_qty_2027, v_fixed_cost_amortization | Any run-size change must recompute fixed per piece = fixed_total / new units. | Fixed cost is amortized |
| T1 | explore tier | Exploratory results are labelled exploratory. Any $ or COS-point figure shown to Hallmark must be recomputed by the Sizer from a claim-tier view (v_*); promote useful queries into new views. | Explore freely, claim deterministically |
| T2 | explore tier | Read-only: SELECT only, one statement, TOP/row limits, 30 s timeout. All queries are audited to Log Analytics. | Governance |
| V1 | fact_vendor_quote, fact_vendor_quote_pkg, fact_vendor_cost_impact | 30 Forward Freeland Thailand 2027 deco-plastic quotes: use to ground mechanisms and cite unit rates; never extrapolate across the full line or other vendors/countries. | Sample scope: one vendor, one country, one year, non-magic only; explore tier, no claim-tier view |
| V2 | fact_vendor_quote, fact_qty_2027 | Quote -> tracker: life_qty = qty_cost_sheet; fixed_total = mold + mask + photo sample + working model + mold-shot delivery + KC-approved tooling impacts; var_cost ~= vendor_unit_cost + packaging_pp + KC-approved product impacts. QHT4017 is not in fact_qty_2027; QXI7707's quote (11/11/26) postdates the 9/28 workbook. | Tie-outs in data/curated/quote_tieouts.json; mask/mold impacts hit fixed cost, not var_cost |
| V3 | fact_vendor_cost_impact | KC decision = the red-font Yes/No (kc_decision); the template pre-prints both. Count approvals with kc_decision = 'yes'; kc_decision_inferred covers the 6 unmarked changes and is an inference. | Reading the printed text counts every change as both approved and rejected |
| P1 | fact_plm_line, dim_sku_year, fact_fixed_cost_component | fact_plm_line keys on the line-sheet year (carryovers sit on the year they sell; original_sell_year + carryover_flag say where they came from). dim_sku_year / fact_fixed_cost_component key PLM on original_sell_year (10/30 pull), so a 2027 carryover's PLM values live there under its origin year. For current PLM values (11/06; 2027 11/30), dimensions, cost-sheet qty and fixed cost by type use fact_plm_line; claim views still run on the 10/30 tables. | 2027 line has 50 SKUs absent from dim_sku_year 2027; 2027 refresh changed 18 FOBs and 5 fixed totals (net -$4,174) |
| P2 | fact_plm_line | in_sell_year_scope = Hallmark's 'Cleaned up' tab: excludes carryovers and Amazon sell-off SKUs in 2025/2026 but keeps all rows in 2027, and is not the booked line: 28 (2025) / 16 (2026) carryovers with booked units are outside it and ~6.7% of tracker revenue (QFO, QSB, totes) is on no line sheet. For COS, use fact_sku_cost (has_units = 1); use the scope flag for new-design questions. | Scope != booked line |
| P3 | fact_plm_line, fact_fixed_cost_component | PLM Total Fixed Cost can exceed the 4 Fixed Cost slots (60 / 103 / 37 SKU-years in 2025 / 2026 / 2027): that part is fixed_unslotted. The 7 fixed_* columns sum to fixed_total; fact_fixed_cost_component (4 slots) omits the unslotted part. Fixed Cost 1 isn't always mold: compare by type, never by slot. | Slot-based component sums understate fixed cost |
| D1 | fact_deco_quote | The deco log is H.K.'s quote summary as of end-February, not booked cost: vendor_unit_cost + packaging_pp is within 5c of fact_sku_cost.var_cost on ~70-77% of SKUs and life_qty is the quoted LQ, not booked units. Use it for steps, per-step rates and vendor/mechanism comparisons; take $ and units from the trackers / claim views. | Quote != booked |
| D2 | fact_deco_quote | Filter is_latest = 1 for one row per SKU-year (26 SKUs re-quoted in 2024, 2 in 2025), and join on (base_sku, season_year). Coverage: ~83% (2025) / ~78% (2026) of booked revenue; 2024 has no tracker or sales file. | Re-quotes double count |
| D3 | fact_deco_quote, fact_vendor_quote, ref_deco_step_kpi | Deco $ per step is vendor-specific (2024-26 means: Mona 1.55c, Forward Freeland 1.65c, Right Source 1.97c, Apex 2.32c, Handsome 2.44c, Minimax 2.74c, Jetta 2.81c, Success 3.42c). Use the vendor's own rate, never FF's 1.65c line-wide. Hallmark's target is 40 average deco steps vs ~54 actual (ref_deco_step_kpi). A vendor/COO move is also a tooling, quality and lead-time decision: flag it, don't assume the rate gap alone. | One-vendor rate misprices the line |
| D4 | v_deco_build_explorer, fact_deco_quote, v_cohort_cos_explorer | Complexity check for vendor/country gaps: before claiming a Sri Lanka vs Thailand (or any vendor) cost gap, compare deco steps and injection parts between the two groups. If the costlier group carries materially more steps or parts, the gap is design complexity that moves with the design, not vendor price: match on step_band / parts_band or size only the rate part (per-step rate, OH&P, packaging). | ins-7ef02a203b (retired 12/02): 59 vs 35 steps and 14 vs 7 parts behind a 'factory only' $384K claim |
| T1-27 | fact_sku_cost_2027 | 2027 tracker rows live in fact_sku_cost_2027, not fact_sku_cost, so the 2025-26 claim views and R1-R5 keys are unchanged. Since 12/03 the claim-tier view v_sku_cost_2027 (has_units = 1) serves 2027 cost claims: $129.74M planned wholesale, 32.73% COS ex tariff (38.98% incl 20% tariff). Plan-stage: units are August authorized life qty; 2027 COS is the rolling plan, not booked, so say 'planned'. Quantity-cut and pre-cost-gate (R2) claims still size from v_qty_change_exposure (rule PG1). | Keeps claim views stable; plan != booked |
| T2-27 | ref_cos_category_2027, fact_sku_cost_2027 | The Summary (32.86% vs 31.3% target) covers 429 SKUs; Club Membership, Vault, Regional, Mini Accessories, #N/A and '0' (30 SKUs, $3.39M) are excluded by Hallmark (display kits, KOC Dreambox, reissue, HCE, cruise, employee gift). Filter fact_sku_cost_2027 to the Summary's categories to match it. Category COS targets differ widely (Accessories 64%, Family 21%): compare a category to its own target. | Mixing excluded SKUs or a single target misstates category gaps |
| T3-27 | fact_cos_tracker_2027_snapshot | Snapshots are transcriptions of screenshots (model-read, then kept only if rows sum to the image's grand total). Use them for the trend (31.9% at 55% final on 5/20 -> 33.2% at 85% on 9/21 -> 32.9% on 11/2) and cite the header_text; current values come from ref_cos_category_2027. | Image transcription; two snapshots can share a date |
| PC1 | ref_precost_rate | Hallmark's expected rates (Pre-Cost Form): compare a quote's per-step / per-part rates with the rate for its vendor location (Mona, FF -> 'Sri Lanka/Thailand/Indonesia'; Jetta, Apex, Minimax, Success -> China Tier 1/2; Right Source -> Vietnam). State as_of: labor 3/2026, masks 2020-2022, resin 2/2025, electronics 2/2025 (modules), speakers 2017. The form lands pre-cost within ~8-10% of goal (Gary 12/03); a gap inside that band is noise. | Stale or wrong-location rates create fake gaps |
| PC2 | fact_component_cost_2019 | Component prices are 2017-2019 quotes: use for which components a SKU carries and their relative cost, not for current $ (Gary: 'old, but some of those don't change'). | Vintage |
| MG1 | fact_plm_line, v_sku_magic_tier (magic_tier), photo_*, magic_flag | Compare magic SKUs within the same magic_tier (or rank). Storytellers and linked_interactive pieces carry a radio module (~$1.60) and power cord; comparing them with single-function magic overstates the gap. magic_flag stays the yes/no truth; magic_tier is the level. | Gary 12/03: 'if the agent is looking at magic SKUs equally, one for one, that's wrong' |
| CO1 | coo, coo_code (fact_sku_cost, fact_sku_cost_2027, fact_plm_line, dim_line_sheet_2027, dim_sku_year, v_cohort_cos_explorer, v_coo_vendor_compare) | Country of origin is text like 'Sri Lanka [LK]'; filter on coo_code where present. COO shifts: join a SKU's rows across season years (fact_sku_cost 2025-26, fact_sku_cost_2027, fact_plm_line 2025-27). Vendor -> COO: Mona = LK, Forward Freeland = TH, Jetta / Apex / Minimax / Success = CN, Right Source = VN (+CN), Handsome / Wan Ho = ID. | Brooke 12/03: COO shifts and their cost effect |
| PG1 | v_qty_change_exposure, v_sku_cost_2027, fact_sku_cost_2027, fact_qty_2027 | 'Started above target' / pre-cost above target for 2027 (the pre-cost gate, golden R2) is answered from v_qty_change_exposure: Hallmark's 9/28 Qty COS, 407 SKUs, pre_cost_over_target_flag = 94; 57 of them still above target at vendor landed cost (landed_actual > target_cost). The 11/2 tracker (v_sku_cost_2027, 430 SKUs) counts 98 only because it adds 25 SKUs set after 9/28 (6 above target); on the 405 shared SKUs the two agree exactly. Lead with 94 / 57 and name the 9/28 Qty COS; if you add the tracker view, label it '11/2 plan, 430 SKUs' and compare its landed per unit (cop_dollars / units) with target_cost_landed, never final_cost_landed (a variable cost, not landed). | Two snapshots with different SKU counts; final_cost_landed is not landed |

## Objects

| Object | Type | Tier | Grain | Key | Rows | Description |
|---|---|---|---|---|---|---|
| `dim_line_sheet_2027` | TABLE | explore | one row per SKU on the tracker's '2027 Line Sheet' (PLM pull) | base_sku, season_year | 486 | 2027 line-sheet attributes not elsewhere: product priority rank, retail packaging type / sub-type and direction, planned stores and units per store, bid qty, retail channel, comparable product, pre-cost 1/2, COO. |
| `dim_sku_attribute` | TABLE | explore | one row per base SKU x season year x attribute | base_sku, season_year, attribute | 10,932 | Merchandising pillar flags from the sales files (magic, premium, miniature, series, licensed, first_in_series, repaint...), value 0/1. |
| `dim_sku_year` | TABLE | explore | one row per base SKU x season year (2025-2027, plus PLM-only years) | base_sku, season_year | 1,779 | Conformed SKU dimension: merchandising, PLM and line-sheet attributes merged from all workbooks. Join everything on (base_sku, season_year). |
| `fact_component_cost_2019` | TABLE | explore | one row per component price line (Nov 2017 - Dec 2019) | source_row | 1,282 | The Pre-Cost Form's 'Component cost from 2019' list: component, usage, unit and total $ per SKU and vendor (12 vendors, 358 SKUs). 2019 prices: use for structure and relative cost, not as current price (rule PC2). |
| `fact_cos_tracker_2027_snapshot` | TABLE | explore | one row per COS category x dated snapshot of the 2027 COS Summary (7 validated images, 5/20-9/21/2026) | image, cos_category | 224 | How 2027 COS moved through the 2026 costing season: the tracker's 'Record Keeping' / 'Prelim Plans Notes' screenshots, transcribed by gpt-6.2-astra and kept only where the rows add up to the image's own grand total (rule T3-27). |
| `fact_deco_quote` | TABLE | explore | one row per quote line in Hallmark H.K.'s deco-steps log (sale years 2024-2026, all vendors) | base_sku, season_year, quote_seq | 1,221 | Deco & assembly step log per vendor quote (12/02 delivery, 'Deco Steps Data', tab ALL): deco steps by technique, standard vs non-standard, paint and labor $ per step, assembly steps, molds, injection parts, resin, OH&P, vendor unit cost, packaging. ~80% of booked revenue; quote as of end-Feb, not booked cost (rule D1). is_latest = 1 for one row per SKU-year. |
| `fact_fixed_cost_component` | TABLE | explore | one row per base SKU x season year x fixed-cost slot (PLM Fixed Cost 1-4) | base_sku, season_year, slot | 3,781 | One-time (fixed) cost components from PLM: mold, mold handling, paint mask, samples, working model, other. |
| `fact_plm_line` | TABLE | explore | one row per PLM line-sheet year x base SKU (2025 + 2026 pulled 11/06, 2027 pulled 11/30) | base_sku, season_year | 1,989 | PLM line sheets 2025-2027 (12/02 delivery, KPS PLM Data 2025 2026 2027 11.6.2026.xlsx): every SKU on the line sheet incl. carryovers, with in_sell_year_scope = Hallmark's 'Cleaned up' tab, fixed cost consolidated by type (mold, paint mask, dept sample, working model, mold handling, other, unslotted), product dimensions / weight / volume, cost-sheet qty, FOB, pre-cost, targets, cost comments. Keyed on the line-sheet year (rule P1). |
| `fact_qty_2027` | TABLE | explore | one row per base SKU (2027 core line, snapshot 2026-09-28) | base_sku | 407 | 2027 quantity / cost workbook: cost-sheet vs latest quantity, fixed and variable cost, pre-cost vs target, landed cost diff and its $ exposure. |
| `fact_sales_season` | TABLE | explore | one row per base SKU x season year (2025 full season; 2026 through 10/24) | base_sku, season_year | 912 | Retail sell-through (Gold Crown, comp stores) per SKU: units shipped/sold, $ sold, ST %, per-store productivity. |
| `fact_sku_cost` | TABLE | explore | one row per base SKU x season year (2025, 2026 COS trackers) | base_sku, season_year | 1,309 | Booked cost and wholesale revenue per SKU from the COS trackers: target/pre/final cost, variable + fixed cost, freight, landed, tariff, COS. |
| `fact_sku_cost_2027` | TABLE | explore | one row per SKU on the 2027 COS Tracker (459; 430 with units) | base_sku, season_year | 459 | 2027 COS Tracker (summary updated 11/2/2026, 12/03 delivery): same columns as fact_sku_cost for the 2027 line (target / pre / final landed cost, fixed, variable, landed, COS ex/incl 20% tariff, COO) plus the COS category Brooke's team plans by. Not in fact_sku_cost; its claim-tier view is v_sku_cost_2027 (rule T1-27). |
| `fact_vendor_cost_impact` | TABLE | explore | one row per suggested change on a quote's Cost Impact form (42) | base_sku, season_year, change_no | 42 | Vendor-suggested cost/design changes with $ impact per piece and on tooling, and KC's yes/no decision (red font on the form). |
| `fact_vendor_quote` | TABLE | explore | one row per vendor quote = base SKU x season year (30 quotes, 2027, Forward Freeland, Thailand) | base_sku, season_year | 30 | Vendor cost-quote breakdowns (Hallmark H.K. Deco Plastic Vendor Quote Form, 11/30 delivery): quoted life qty, molds, masks, tooling, deco steps and per-step rates, assembly, OH&P, vendor unit cost, packaging, setup charges. SAMPLE ONLY (rule V1). |
| `fact_vendor_quote_pkg` | TABLE | explore | one row per quote x packaging cost line with cost > $0 | base_sku, season_year, pkg_line | 210 | Packaging cost breakdown per quote (PKG cost sheet, US/Canada order): tissue vs vacform, retail/wholesale box, shipper, packing labor, transport, OH/profit. Lines sum to fact_vendor_quote.packaging_pp. |
| `meta_column` | TABLE | meta | one row per column | object_name, column_name | 0 | This data dictionary: columns with live profile stats. |
| `meta_rule` | TABLE | meta | one row per rule | rule_id | 0 | This data dictionary: rules and traps to respect when querying. |
| `meta_table` | TABLE | meta | one row per table/view | object_name | 0 | This data dictionary: objects. |
| `photo_attributes` | TABLE | explore | one row per product photo file (944 photos) | image_file | 944 | Visual attributes extracted from product photos by GPT-6.2 Astra (strict schema). Analysis only. Several photos can map to one SKU-year (variants). |
| `photo_sku_year` | TABLE | explore | one row per base SKU x season year (933) | base_sku, season_year | 933 | photo_attributes reduced to one photo per SKU-year (plain filename preferred). Use this one for joins. |
| `ref_cos_category_2027` | TABLE | explore | one row per COS category on '2027 COS Summary' (+ Grand Total) | cos_category | 32 | 2027 COS by category and merchant: SKU counts by costing phase, revenue, COP, COS target (line plan), 2026 COS, current rolling COS, tariffs. Grand total 32.86% vs 31.3% target; excludes Club Membership, Vault, Regional, Mini Accessories (rule T2-27). |
| `ref_deco_step_kpi` | TABLE | explore | one row per log file x metric x retail-price band x year (Hallmark's chart tabs) | source_file, metric, price_band, year | 50 | Hallmark H.K.'s deco monitoring KPI as printed on the log's chart tabs: average deco steps and injection parts by retail-price band, SKU counts, LQ-weighted average and the target (40 average deco steps). Reproduced from fact_deco_quote (in_hk_chart = 1). |
| `ref_metric` | TABLE | explore | one row per metric x year | metric, year | 10 | Reference constants and targets: COS definition, freight multiplier, $ per COP point, COP targets 2027-2029, savings targets. |
| `ref_precost_rate` | TABLE | explore | one row per value on Hallmark H.K.'s Pre-Cost Form rate card (525) | rate_id | 525 | Hallmark's own estimating rate card (Pre-Cost Form, 'March 2026 Revised'; Gary: gets pre-cost within 8-10% of goal): deco / assembly / trimming labor by vendor location, mask costs, molding, resin $/kg + density, press-size mold costs, packaging by retail box, electronics modules and parts (Story Teller 2.4GHz $1.60), decorative / metalware, landed adders, markup options, 2016 benchmark. Each row carries its vintage (rule PC1). |
| `ref_sku_xref` | TABLE | explore | one row per raw key x source file | raw_key, source | 4,163 | Audit trail of SKU normalization: every raw key seen in a source file and the base SKU it maps to. |
| `ref_tracker_2027_assumption` | TABLE | explore | one row per assumption / note on the 2027 COS Tracker | key, item | 22 | 2027 tracker assumptions: tariff % by COO (20%), prelim plan notes (85% costed, ~$8M tariffs, 9.7M units, prelim 32% vs strat plan 31.3%), COS targets, the Summary's exclusions. |
| `v_cohort_cos_explorer` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 968 | Claim tier. One row per costed SKU with every cohort dimension (licensed, magic, COO, material, price/unit band, photo attributes) and additive $ measures. |
| `v_coo_vendor_compare` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 968 | Claim tier. Like-for-like sourcing comparison per SKU: COO, supplier code, variable vs fixed COS, tariff. |
| `v_deco_build_explorer` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 968 | Claim tier (12/02). One row per costed SKU-year (2025-26, has_units = 1) with booked $ from the trackers plus the build spec from the H.K. deco-steps log (latest quote: vendor, deco steps, injection parts, assembly, per-step rate, itemized quote lines scaled to booked units) and PLM size / fixed cost by type. For deco-step, vendor-rate, build-complexity and size cohorts; filter has_deco_quote = 1 / has_plm_line = 1 when using quote or PLM measures. |
| `v_fixed_cost_amortization` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 1,375 | Claim tier. Fixed-cost load per SKU incl. 2027 (msrp x 0.5 revenue proxy): fixed per piece, share of landed, unit band, component split, exposure if qty -10%. |
| `v_qty_change_exposure` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 407 | Claim tier. 2027 quantity change vs cost sheet and its fixed-cost exposure (reproduces R1 $863,691 / 165 SKUs); pre-cost gate flag (R2). |
| `v_sell_through_by_attribute` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 912 | Claim tier. Sell-through and productivity per SKU with pillar flags, cost, unit band and photo attributes, for cohort comparisons. |
| `v_sku_cost_2027` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 430 | Claim tier (12/03). One row per 2027 SKU with units on the 2027 COS Tracker (430 SKUs, $129.74M planned wholesale, 32.73% COS ex tariff): COS category, COO, unit band, units, wholesale, COP, landed fixed and variable cost, tariff and target / pre / final landed cost. Plan-stage, not booked: units are August authorized life qty. Join on base_sku + season_year (2027); attributes such as magic tier come from v_sku_magic_tier. |
| `v_sku_cost_waterfall` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 968 | Claim tier. Cost waterfall per SKU (2025-26, units>0): target -> pre-cost -> final -> landed -> tariff, COS ex/incl tariff, over-target flag. |
| `v_sku_magic_tier` | VIEW | claim | one row per SKU-year (see description) | base_sku, season_year | 1,989 | Claim tier (12/03). One row per PLM SKU-year 2025-27 (that year's PLM tab, incl. carryovers; in_sell_year_scope = 1 for the 'Cleaned up' tab) with the magic / power coding: magic_tier + rank (sound / light / motion / combos / interactive / storyteller), light / sound / motion flags, storyteller and radio-link flags, power cord, power source. Join on base_sku + season_year for like-for-like magic tiers (rule MG1); covers 2027, which has no sales pillars in dim_sku_attribute. Coding never differs across a SKU's PLM rows. |

### `dim_line_sheet_2027`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `old_matl_num` | nvarchar | 0% | 486 | 0001QDK2705 / 0001QDK2704 / 0001QDK2703 / 0001QDB2517 / 0001QDB2441 | PLM 11-char material number. |
| `product_line` | nvarchar | 4% | 2 | Core / Non-Core | Core / Non-Core. |
| `collection` | nvarchar | 0% | 34 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | PLM product collection. |
| `priority_rank` | nvarchar | 78% | 1 | A | PLM product priority rank (A, B... as entered). |
| `consumer_title` | nvarchar | 12% | 427 | Force Ghosts™ Star Wars: Return of the Jedi™ / Keepsake Power Cord / "The Tholian Web" Sta | Consumer long title. |
| `display_period` | nvarchar | 0% | 6 | Q3 / Q4 / Q2 / Q1 / Q5 | Initial display period (Q1-Q4). |
| `licensed` | nvarchar | 0% | 2 | Yes / No | Licensed product Yes/No. |
| `lsmt_season` | nvarchar | 100% | 0 |  | LSMT season code. |
| `retails_per_pack` | nvarchar | 100% | 0 |  | Retail units per pack. |
| `features` | nvarchar | 0% | 10 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | PLM Features (magic coding; see fact_plm_line.magic_tier). |
| `comparable_product` | nvarchar | 2% | 339 | No Comp / 0001QSB6269 / 0001QSB6267 / 0001QSB6259 / 0001QSB6257 | Comparable product reference. |
| `gc_qty` | bigint | 0% | 356 | 0 .. 133908 | Gold Crown quantity. |
| `qty_colorway` | bigint | 0% | 350 | 0 .. 142100 | Synced colorway quantity. |
| `target_margin_pct` | float | 0% | 94 | 0 .. 1 | Target estimated margin % (fraction). |
| `target_landed` | float | 0% | 286 | 0 .. 49.9975 | Target landed cost per unit (colorway), $. |
| `target_cosv_pct` | float | 0% | 4 | 0 .. 58 | Target COSV %. |
| `bid_qty` | nvarchar | 100% | 0 |  | Bid quantity. |
| `planned_stores` | bigint | 0% | 1 | 0 .. 0 | Planned number of stores. |
| `planned_units_per_store` | bigint | 0% | 55 | 0 .. 370 | Planned units per store. |
| `pkg_direction` | nvarchar | 9% | 8 | Christmas Tree Ornament / Christmas tree ornament. / Halloween Ornament / header card with | Packaging direction code. |
| `pkg_type` | nvarchar | 7% | 5 | Box / Poly Bag / Not Required / Hang Tag / Program Poly Bag with Hanger | Retail packaging type (Box...). |
| `pkg_type_sub` | nvarchar | 14% | 3 | Keepsake Core / Keepsake Everyday / Keepsake KOC | Retail packaging type sub 1. |
| `pre_cost_1` | float | 0% | 278 | 0 .. 63.58 | PLM Pre-Cost 1 per unit, $. |
| `retail_channel` | nvarchar | 100% | 0 |  | Retail channel. |
| `business` | nvarchar | 0% | 1 | Keepsake Ornaments | Business (Keepsake Ornaments). |
| `coo` | nvarchar | 17% | 7 | Sri Lanka [LK] / Thailand [TH] / Vietnam VNM [VN] / China [CN] / Indonesia [ID] | Country of origin (line sheet). |
| `pre_cost_2` | float | 0% | 22 | 0 .. 7.01 | PLM Pre-Cost 2 per unit, $. |
| `base_sku` | nvarchar | 0% | 486 | QDB2441 / LPR3707 / LPR3699 / LPR3697 / LPR3689 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year 2027. Join on (base_sku, season_year). |
| `source_row` | bigint | 0% | 486 | 4 .. 489 | Excel row on the source tab. |
| `coo_code` | nvarchar | 17% | 7 | LK / TH / VN / CN / ID | 2-letter country of origin from coo (LK, TH, CN, VN, ID, IN). |
| `source_file` | nvarchar | 0% | 1 | 2027 COS Tracker.xlsx | 2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-02 | Tracker summary date (2026-11-02; file saved 11/24). |

### `dim_sku_attribute`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 889 | QFM3911 / QHR1291 / QSB6257 / QSB6259 / QSB6267 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `attribute` | nvarchar | 0% | 12 | series / power_cord / repaint / storytellers / limited_qty | Pillar name: magic, premium, miniature, series, licensed, new_property, first_in_series, storytellers, power_cord, limited_qty, core, repaint. |
| `value` | bigint | 0% | 2 | 0 .. 1 | Pillar flag 0/1. |
| `source` | nvarchar | 0% | 1 | sales_pillar | Where the attribute came from (sales_pillar). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `dim_sku_year`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 1658 | QDB2441 / QFM3911 / QGO0000 / QHE1883 / QHE1913 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 3 | 2025 .. 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `material_no_11` | nvarchar | 26% | 1213 | 0001QDB2441 / 0001QFM3911 / 0001QHE2148 / 0001QHE2149 / 0001QHE2151 | 11-char material number = 4-digit price/sub-line prefix + base SKU. |
| `alpha_basic` | nvarchar | 26% | 1213 | QDB2441 / QFM3911 / QHE1883 / QHE1913 / QHE1924 | Tracker 'Alpha Basic' code. |
| `merchant` | nvarchar | 26% | 9 | Jackson McElroy / Tara Adams / Becca Ayre / Candace Pauly / Taylor Benard | Merchant responsible for the SKU. |
| `design_desc` | nvarchar | 26% | 1066 | 0 / Baby's First Christmas / Chillin' With Friends
Friends / Brass Ornament Hooks / Citize | Product description / name. |
| `quarter` | nvarchar | 26% | 7 | Q3 / Q4 / Q1 / Q2 / Q6 | Set quarter. |
| `msrp` | float | 0% | 81 | 0 .. 219 | Retail price (MSRP), $. |
| `wholesale` | float | 0% | 86 | 0 .. 199.99 | Wholesale price per unit, $ (= MSRP x 0.5 in the trackers). |
| `line_planning_category` | nvarchar | 100% | 0 |  | Line-planning category from the COS tracker. |
| `coo` | nvarchar | 5% | 9 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] /   | Country of origin (tracker, falling back to PLM). |
| `material` | nvarchar | 27% | 14 | Plastic / Metal / Porcelain / Plastic, ABS / Paper | PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage. |
| `power_source` | nvarchar | 25% | 7 | Not Required / Battery / KPSK Power Cord (with adapter DC 5 volt 2.5A) / Adapter DC 5 volt | PLM power source (battery, cord...). |
| `dev_path` | nvarchar | 25% | 6 | 3 Digital Sample / 2 Illustrations Only /   / 1 Physical Sample / No PDD Support | PLM product development path. |
| `sourcing_config` | nvarchar | 25% | 4 | 001 : Primary / 002 : FF / 001 : Asia_RS / 002 : Asia_MONA | PLM sourcing configuration name (vendor setup). |
| `collection_plm` | nvarchar | 25% | 35 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Product collection (PLM / line sheet). |
| `old_matl_num` | nvarchar | 25% | 1339 | 0000QGO0000 / 0001QFM3407 / 0001QFM3406 / 0001QFM3403 / 0001QFM3399 | PLM 'Old Matl Num' (11-char material number). |
| `qty_colorway` | float | 25% | 766 | 0 .. 142100 | PLM synced colorway quantity (dedupe kept the max per SKU-year). |
| `packaging_cost` | float | 31% | 99 | 0 .. 6.73 | PLM packaging cost per unit, $. |
| `materials_cost` | float | 31% | 477 | 0.39 .. 33.71 | PLM materials cost per unit, $. |
| `fob_plm` | float | 31% | 1224 | 0.66 .. 64.3585 | PLM FOB cost per unit, $ (2027 table: FOB per PLM cost sheet). |
| `fixed_total_plm` | float | 31% | 1040 | 0 .. 148360 | PLM total fixed cost, $ (cross-check for fact_sku_cost.fixed_total). |
| `target_cosv_pct` | float | 25% | 4 | 0 .. 58 | PLM target COSV % (fraction). |
| `pre_cost_plm` | float | 25% | 549 | 0 .. 63.58 | PLM Pre-Cost 1 per unit, $. |
| `features` | nvarchar | 2% | 14 | Not Required / Lights and Sound / Sound / Personalization / Light | Line-sheet/PLM features text ('Not Required' = no magic; else light, sound, motion...). |
| `pkg_direction` | nvarchar | 31% | 26 | Christmas tree ornament / Christmas tree ornament. / Halloween Ornament / Christmas Orname | Retail packaging direction / type (line sheet). No box dimensions exist. |
| `pkg_type` | nvarchar | 27% | 6 | Box / Hang Tag / Poly Bag / Not Required / Butterfly Label | Retail packaging direction / type (line sheet). No box dimensions exist. |
| `comp_sku_raw` | nvarchar | 37% | 859 | No Comp / Revamp / 0005QGO1492 / 0005QGO1572 / 0005QGO1582 | Comparable product reference as typed in the line sheet (unnormalized). |
| `licensor_ls` | nvarchar | 57% | 73 | Disney / Warner Bros. / Lucasfilm / Warner Bros / Nintendo | Preliminary licensing direction from the line sheet. |
| `collection` | nvarchar | 26% | 36 | Vault / Personalization / Classic Characters / Holiday / Pop Culture | Product collection (PLM / line sheet). |
| `product_line` | nvarchar | 26% | 4 | Core / Non-Core /   / Hallmark Plus Promotional Product | Product line sub 1 (core/non-core line). |
| `bid_qty` | nvarchar | 100% | 0 |  | Line-sheet bid quantity. |
| `gc_qty` | nvarchar | 26% | 883 | 0 / 1695 / 11056 / 11716 / 12078 | Line-sheet Gold Crown quantity. |
| `category` | nvarchar | 49% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `sub_category` | nvarchar | 49% | 31 | Disney / Warner Brothers / Holiday Series / Sci-Fi / Kids | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `core_noncore` | nvarchar | 49% | 2 | Core / Non-Core | Core vs non-core flag from the sales files. |
| `licensor` | nvarchar | 49% | 56 | Non-Licensed / Disney / Warner Brothers / Lucasfilm / Peanuts | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `property` | nvarchar | 49% | 248 | Non-Licensed / 1014:Peanuts - Characters:TBD / 0431:WB - Harry Potter Movie II Ý12326¨:TBD | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `price_bucket` | nvarchar | 100% | 1 | $40.01-$50 | Price bucket label from the sales files. |
| `supplier_code` | nvarchar | 73% | 23 | MN / FF / RS / JT / HX | Supplier code (2025 sales file only; 22 codes). NULL for 2026. |
| `licensed_flag` | bigint | 2% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 2% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 15 | Not Required / Lights and Sound / Sound / Personalization / Light | Features text or 'Unknown'. |
| `price_band` | nvarchar | 0% | 6 | $20-30 / $30-40 / $15-20 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `carryover_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the same base SKU had units in the prior season year. |
| `brand` | nvarchar | 0% | 1 | Keepsakes | Always 'Keepsakes'. Hallmark Ornaments (HO) is a separate brand and is not in this database. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `fact_component_cost_2019`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `quote_date` | nvarchar | 0% | 185 | 2019-08-27 / 2019-08-05 / 2019-03-26 / 2019-05-16 / 2019-11-27 | Quote date (ISO; carried down from the vendor block). |
| `vendor` | nvarchar | 0% | 12 | Mona / Forward Freeland / Jetta / Lucky / Success | Vendor (Mona, Forward Freeland, Jetta...). |
| `sku_raw` | nvarchar | 0% | 358 | QXR9124 / QXD6431 / QFM3354 / QXI2414 / QGO1774 | SKU as written. |
| `base_sku` | nvarchar | 0% | 358 | QXR9124 / QXD6431 / QFM3354 / QXI2414 / QGO1774 | Canonical 7-char SKU (season year unknown: the list spans 2017-2019 quotes). |
| `component` | nvarchar | 0% | 373 | Adhesive / Hanger / Dia 1.3 x 4.8 mm Hanger / Glitter / Dia 1.0x4.0 mm Silver Hanger | Component (hanger, adhesive, glitter, decal, screw, battery contact...). |
| `usage` | float | 2% | 20 | 0 .. 47 | Pieces per ornament. |
| `scrap_pct` | float | 88% | 4 | 0 .. 0.03 | Scrap allowance (fraction). |
| `total_usd` | float | 2% | 181 | 0 .. 3.10477 | Total $ per ornament = usage x unit. |
| `unit_usd` | float | 4% | 177 | 0 .. 2.8 | $ per component piece. |
| `source_row` | bigint | 0% | 1282 | 3 .. 1294 | Row on 'Component cost from 2019'. |
| `source_file` | nvarchar | 0% | 1 | Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx | Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-03-18 | Form revision date (2026-03-18, 'March 2026 Revised'). |

### `fact_cos_tracker_2027_snapshot`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `segment` | nvarchar | 0% | 3 | Core / Non Core / Total | Core, Non Core or Total. |
| `cos_category` | nvarchar | 0% | 33 | Faith / Disney / Convention / Celebrations / Baby | COS category, or 'Grand Total'. |
| `merchant` | nvarchar | 3% | 4 | McKenzie / Tara / Becca / TBD | Merchant as printed (TBD early in the season). |
| `sku_count` | bigint | 0% | 32 | 1 .. 420 | SKU counts by costing phase at that snapshot. |
| `n_target_or_concept` | bigint | 0% | 18 | 0 .. 123 | SKU counts by costing phase at that snapshot. |
| `n_pre_costed` | bigint | 0% | 14 | 0 .. 60 | SKU counts by costing phase at that snapshot. |
| `n_final` | bigint | 0% | 38 | 0 .. 357 | SKU counts by costing phase at that snapshot. |
| `pct_final` | float | 0% | 51 | 0 .. 1 | Share final-costed (fraction). |
| `whsl_rev` | bigint | 0% | 129 | 0 .. 138225561 | Estimated wholesale revenue, $. |
| `units` | float | 58% | 64 | 400 .. 1.02226e+007 | Units (NULL when the snapshot had no units column). |
| `cop_landed` | bigint | 0% | 167 | 0 .. 45610234 | Cost of product landed, $. |
| `cos_target_line_plan` | float | 0% | 22 | 0.05 .. 0.64 | COS target (line plan). |
| `cos_2026` | float | 43% | 22 | 0 .. 0.61 | 2026 COS (NULL in early snapshots). |
| `cos_rolling` | float | 0% | 41 | 0 .. 4.08 | Rolling 2027 COS ex tariff at the snapshot (fraction). |
| `tariffs_est` | bigint | 0% | 167 | 0 .. 8753153 | Estimated tariffs, $. |
| `cop_plus_tariffs` | float | 2% | 166 | 4750 .. 5.43634e+007 | COP + tariffs, $. |
| `cos_incl_tariff` | float | 0% | 44 | 0 .. 4.84 | COS incl. tariffs (fraction). |
| `as_of` | nvarchar | 0% | 4 | 2026-09-21 / 2026-06-16 / 2026-07-30 / 2026-05-20 | Date printed in the snapshot header ('Updated M.D.YYYY'). Two snapshots can share a date (see header_text). |
| `header_text` | nvarchar | 0% | 6 | Updated 6.16.2026 / Updated 5.20.2026 / Updated 9.21.2026 - pre Peanut Butter Spread / Upd | Header line as printed, e.g. 'Updated 9.21.2026 - pre Peanut Butter Spread' vs '- August Autho Units'. |
| `snapshot_seq` | bigint | 14% | 6 | 2 .. 7 | Order on the 'Record Keeping' tab (pasted top to bottom over time); NULL for the Prelim Plans Notes copy. Seq 1 (5/7) failed validation and is not loaded. |
| `image` | nvarchar | 0% | 7 | image8.png / image7.png / image6.png / image5.png / image3.png | Embedded image name in the workbook (xl/media). |
| `source_tab` | nvarchar | 0% | 2 | Record Keeping / Prelim Plans Notes | Record Keeping or Prelim Plans Notes. |
| `cos_target_ex_tariff_total` | float | 0% | 1 | 0.313 .. 0.313 | Overall COS target printed under the table. |
| `source_file` | nvarchar | 0% | 1 | 2027 COS Tracker.xlsx | 2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-02 | Tracker summary date (2026-11-02; file saved 11/24). |

### `fact_deco_quote`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 1181 | QXD7024 / QXI7461 / QDB2404 / QFM3934 / QFO5304 | Canonical 7-char SKU parsed from the item number (or description when the item cell is blank/garbled). |
| `season_year` | bigint | 0% | 3 | 2024 .. 2026 | Sale year of the log file (2024, 2025, 2026). Join on (base_sku, season_year). |
| `quote_seq` | bigint | 0% | 3 | 1 .. 3 | 1..n_quotes, ordered by quote_date (undated first) then sheet row. |
| `n_quotes` | bigint | 0% | 3 | 1 .. 3 | Quote rows for this SKU in this sale year (re-quotes, vendor switches). |
| `is_latest` | bigint | 0% | 2 | 0 .. 1 | 1 on the last quote per SKU-year. Filter is_latest = 1 for one row per SKU-year (rule D2). |
| `in_hk_chart` | bigint | 0% | 2 | 0 .. 1 | 1 when the SKU is on the log's 'by Deco Step' tab, the population of Hallmark's chart / ref_deco_step_kpi (0 only for QXV1261 2024). |
| `quote_date` | nvarchar | 0% | 579 | 2022-02-17 / 2023-09-06 / 2023-10-12 / 2024-06-13 / 2024-03-13 | Quote date (ISO); NULL when blank/invalid. See quote_date_parse. |
| `quote_date_parse` | nvarchar | 0% | 6 | excel / text_mdy_ambiguous / text_mdy / text_dmy / invalid | excel, text_mdy, text_dmy, text_mdy_ambiguous (day and month both <= 12, read as m/d), invalid, blank, unparsed. |
| `quote_date_raw` | nvarchar | 0% | 621 | 44609 / 45211 / 09/6/2023 / 45364 / 45061 | Date cell as written (Excel serial or text). |
| `item_number_raw` | nvarchar | 0% | 1182 | QXD7024 / QXI7461 / QDB2404 / QFM3934 / QFO5304 | Item number as written (may carry notes, e.g. repaint of M#...). |
| `design_desc` | nvarchar | 0% | 1093 | 0.0 / Big Hero 6 Baymax / Cute Snow Angel / Ghostbusters / Granddaughter | Description on the log. |
| `vendor` | nvarchar | 0% | 13 | Mona / Forward Freeland / Jetta / Right Source MFG LTD. / Apex | Quoting vendor as written on the log (Mona, Forward Freeland, Jetta, Right Source MFG LTD., Apex, Minimax, Success, Handsome (CMI), Wan Ho...). |
| `vendor_code` | nvarchar | 1% | 10 | MN / FF / JT / RS / AP | Supplier code as used in fact_sales_season.supplier_code (MN, FF, JT, RS, AP, MM, SUC, HS, WH, BMA); matches on 381/381 joinable SKU-years. NULL for Lucky / PTLC / DGLC (2024 only). |
| `retail_price_cents` | bigint | 0% | 52 | 499 .. 19999 | Retail price as written on the log, in cents (1999 = $19.99). |
| `retail_price_usd` | float | 0% | 52 | 4.99 .. 199.99 | retail_price_cents / 100, $. |
| `price_band_hk` | nvarchar | 0% | 4 | Above 2000 / 1650 to 2000 / 1250 to 1600 / Below 1000 | Hallmark's chart band: 'Below 1000' (< $10), '1250 to 1600' ($10.00-16.49), '1650 to 2000' ($16.50-20.49), 'Above 2000'. |
| `life_qty` | bigint | 0% | 1032 | 900 .. 201760 | LQ: quantity the quote is based on (not booked units). |
| `n_molds` | bigint | 0% | 16 | 0 .. 18 | Total number of molds. |
| `n_injection_parts` | bigint | 0% | 68 | 0 .. 130 | Number of injection-molded parts. |
| `avg_cycle_time_s` | float | 8% | 92 | 0 .. 240 | Average molding cycle time, seconds. |
| `mold_cost_usd` | float | 0% | 382 | 0 .. 149288 | Total mold cost, $ one-time. |
| `resin_abs_usd_kg` | float | 0% | 28 | 0 .. 23 | Resin price used, $/kg (0 = not used). |
| `resin_hips_usd_kg` | float | 0% | 19 | 0 .. 3.36 | Resin price used, $/kg (0 = not used). |
| `resin_san_usd_kg` | float | 0% | 9 | 0 .. 23 | Resin price used, $/kg (0 = not used). |
| `resin_gpps_usd_kg` | float | 0% | 19 | 0 .. 33 | Resin price used, $/kg (0 = not used). |
| `steps_freehand` | bigint | 0% | 71 | 0 .. 125 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `steps_plate_mask` | bigint | 0% | 74 | 0 .. 165 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `steps_clamp_mask` | bigint | 0% | 66 | 0 .. 117 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `steps_tampo` | bigint | 0% | 62 | 0 .. 121 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `steps_antique` | bigint | 0% | 48 | 0 .. 179 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `steps_hand_paint` | bigint | 0% | 31 | 0 .. 56 | Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals. |
| `deco_steps` | bigint | 0% | 161 | 0 .. 435 | Total decoration steps per piece (= deco_steps_std + deco_steps_nonstd on every row). |
| `deco_steps_x_lq` | bigint | 0% | 1174 | 0 .. 19001117 | deco_steps x life_qty (log column). |
| `deco_steps_std` | bigint | 0% | 150 | 0 .. 365 | Standard / non-standard decoration steps. |
| `deco_steps_nonstd` | bigint | 1% | 52 | 0 .. 235 | Standard / non-standard decoration steps. |
| `resin_pp` | float | 0% | 698 | 0 .. 3.99615 | Resin cost per piece, $. |
| `molding_pp` | float | 0% | 292 | 0 .. 2.46154 | Molding cost per piece, $. |
| `molding_per_shot` | float | 8% | 297 | 0.0168 .. 1.23077 | Molding cost per shot, $. |
| `trimming_pp` | float | 0% | 352 | 0 .. 1.17464 | Trimming cost per piece, $. |
| `paint_pp` | float | 0% | 347 | 0 .. 2.79231 | Paint cost per piece, $. |
| `paint_per_step` | float | 1% | 496 | 0 .. 0.0498575 | Paint cost per deco step, $. |
| `deco_labor_pp` | float | 0% | 792 | 0 .. 9.62821 | Decorating labor per piece, $. |
| `deco_labor_per_step` | float | 1% | 697 | 0 .. 0.078335 | Decorating labor per deco step, $. |
| `deco_cost_per_step` | float | 1% | 538 | 0.00823529 .. 0.0850427 | All-in deco cost per step = paint_per_step + deco_labor_per_step, $ (FF ~$0.0165, Mona ~$0.0155, Jetta ~$0.028; rule D3). |
| `deco_cost_pp` | float | 0% | 687 | 0 .. 10.0897 | paint_pp + deco_labor_pp, $ per piece. |
| `deco_share_of_vuc` | float | 0% | 1054 | 0 .. 0.7184 | deco_cost_pp / vendor_unit_cost (fraction). |
| `deco_labor_std_pp` | float | 0% | 661 | 0 .. 7.89192 | Decorating labor per piece for standard / non-standard steps, $. |
| `deco_labor_per_step_std` | float | 1% | 552 | 0 .. 0.0673077 | Average decorating labor per standard / non-standard step, $ (NULL when the step count is 0: #DIV/0! on the log). |
| `deco_labor_nonstd_pp` | float | 0% | 181 | 0 .. 7.74359 | Decorating labor per piece for standard / non-standard steps, $. |
| `deco_labor_per_step_nonstd` | float | 67% | 126 | 0 .. 0.3 | Average decorating labor per standard / non-standard step, $ (NULL when the step count is 0: #DIV/0! on the log). |
| `assy_steps` | bigint | 0% | 79 | 0 .. 254 | Assembly steps. |
| `assy_steps_std` | bigint | 0% | 63 | 0 .. 122 | Standard / non-standard assembly steps. |
| `assy_steps_nonstd` | bigint | 0% | 48 | 0 .. 198 | Standard / non-standard assembly steps. |
| `assy_labor_pp` | float | 0% | 728 | 0.0294872 .. 3.6141 | Assembly labor per piece, $. |
| `assy_labor_per_step` | float | 9% | 586 | 0.00179487 .. 0.161538 | Assembly labor per step, $ (NULL when no assembly steps). |
| `assy_labor_std_pp` | float | 0% | 374 | 0 .. 3.6141 | Assembly labor per piece for standard / non-standard steps, $. |
| `assy_labor_per_step_std` | float | 10% | 209 | 0 .. 0.161538 | Average assembly labor per standard / non-standard step, $. |
| `assy_labor_nonstd_pp` | float | 0% | 198 | 0 .. 2.277 | Assembly labor per piece for standard / non-standard steps, $. |
| `assy_labor_per_step_nonstd` | float | 35% | 181 | 0 .. 0.0615385 | Average assembly labor per standard / non-standard step, $. |
| `components_pp` | float | 0% | 456 | 0 .. 12.1669 | Components per piece, $. |
| `pcba_pp` | float | 0% | 282 | 0 .. 8.50162 | PCBA (electronics) per piece, $. |
| `pcba_assy_pp` | float | 0% | 253 | 0 .. 4.91062 | PCBA assembly per piece, $. |
| `other_basic_pp` | float | 1% | 25 | -1.17949 .. 6.02564 | total_basic_pp minus the itemized lines, $: cost the log doesn't itemize (flat ~$0.044 on Mona rows, ~$0.40 Jetta). NULL when total_basic_pp is 0. |
| `total_basic_pp` | float | 0% | 1168 | 0 .. 33.0865 | Total basic cost per piece before OH & profit, $. |
| `ohp_pct` | float | 1% | 617 | 0.0192825 .. 0.251878 | Vendor overhead & profit % (fraction). |
| `vendor_unit_cost` | float | 0% | 1177 | 0.3851 .. 38.0495 | Vendor unit cost per piece = total_basic_pp x (1 + ohp_pct), $ (ex packaging, ex tooling). |
| `packaging_pp` | float | 0% | 606 | 0.14359 .. 5.67831 | Packaging cost per piece, $. |
| `source_row` | bigint | 0% | 440 | 3 .. 442 | Excel row on the ALL tab. |
| `source_file` | nvarchar | 0% | 3 | Deco steps - as of FEB 29, 2024  (sale year 2024).xls / Deco steps and injection parts - a | Deco steps log (.xls), Blob raw/2026-12-02-plm-qty-deco/Deco Steps Data/<file>. |
| `snapshot` | nvarchar | 0% | 3 | 2024-02-29 / 2025-02-28 / 2026-02-28 | Log as-of date (2024-02-29, 2025-02-28, 2026-02-28). |

### `fact_fixed_cost_component`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 1200 | QFM3396 / QFM3399 / QFM3403 / QFM3406 / QFM3407 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 9 | 2018 .. 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `component_raw` | nvarchar | 0% | 7 | Mold / Paint Mask / Mold Handling Charge / Department Sample / Working Model | Fixed-cost type as written in PLM. |
| `amount` | float | 0% | 966 | 30 .. 128000 | Fixed-cost component amount, $. |
| `slot` | bigint | 0% | 4 | 1 .. 4 | PLM Fixed Cost slot 1-4. |
| `component` | nvarchar | 0% | 6 | mold / paint_mask / mold_handling / sample / working_model | Normalized component: mold, mold_handling, paint_mask, sample, working_model, other. |
| `source_file` | nvarchar | 0% | 1 | COP KPS PLM Data.xlsx | Hallmark workbook the row came from (lineage). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `fact_plm_line`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 1546 | QGO0000 / QHE1883 / QHE1913 / QHE1924 / QHE1925 | Canonical 7-char SKU. Unique within a line-sheet year. |
| `season_year` | bigint | 0% | 3 | 2025 .. 2027 | Line-sheet (sell) year the row is on: 2025, 2026 or 2027. Carryovers sit on the year they are sold, unlike dim_sku_year / fact_fixed_cost_component which key PLM on original_sell_year (rule P1). |
| `original_sell_year` | bigint | 0% | 11 | 2017 .. 2027 | PLM 'Original Sell Year' (first year the SKU sold). < season_year for carryovers / re-offers. |
| `carryover_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when original_sell_year < season_year (carryover or re-offer on this line sheet). |
| `in_sell_year_scope` | bigint | 0% | 2 | 0 .. 1 | 1 when the SKU is on Hallmark's 'Cleaned up' tab for the year. 2025/2026: original_sell_year = season_year (drops carryovers and Amazon sell-off SKUs); 2027: all 492 rows incl. 64 carryovers (rule P2). |
| `old_matl_num` | nvarchar | 0% | 1546 | 0000QGO0000 / 0001QHE2148 / 0001QHE2149 / 0001QHE2151 / 0001QHE2206 | PLM 'Old Matl Num' (11-char material number = 4-digit prefix + base SKU). |
| `colorway_name` | nvarchar | 0% | 1560 | QHE1883 WB - Harry Potter -Personalization C/O / QHE1913 3D baseball Personalization C/O / | PLM colorway name. |
| `product_name` | nvarchar | 0% | 1560 | QHE1883 WB - Harry Potter -Personalization C/O / QHE1913 3D baseball Personalization C/O / | PLM product name. |
| `design_desc` | nvarchar | 5% | 1387 | My Fur-st Christmas / Baseball Star / Basketball Star / Beer Stein / Football Star | PLM design description. |
| `collection` | nvarchar | 0% | 36 | Classic Characters / Personalization / Holiday / Pop Culture / Vault | PLM product collection (e.g. GC Event, Keepsake Ornament). |
| `dev_path` | nvarchar | 8% | 5 | 3 Digital Sample / 2 Illustrations Only / 1 Physical Sample / No PDD Support / Yes PDD Sup | PLM product development path (illustrations / physical / digital sample...). |
| `material` | nvarchar | 3% | 14 | Plastic / Metal / Porcelain / Plastic, ABS / Paper | PLM basic material (Plastic, Porcelain, Metal...). |
| `features` | nvarchar | 0% | 13 | Not Required / Lights and Sound / Sound / Personalization / Light | PLM features ('Not Required' = no magic; else light, sound, motion...). |
| `magic_tier` | nvarchar | 0% | 16 | none / sound / personalization / sound+light / light | Magic tier for like-for-like comparison (rule MG1): none / personalization / light_grommet / remote_accessory / non_tech_interactive (rank 0); light, sound, motion (1); sound+light, sound+motion, light+motion (2); sound+light+motion (3); interactive, recordable (4); storyteller, linked_interactive (5). |
| `magic_tier_rank` | bigint | 0% | 6 | 0 .. 5 | 0-5 order of magic_tier (more electronics = higher). Compare SKUs within the same tier, never 'magic vs non-magic' alone. |
| `magic_light` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `magic_sound` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `magic_motion` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `storyteller_flag` | bigint | 0% | 2 | 0 .. 1 | 1 for the Storytellers line: item story starts 'Storytellers.' or the name says Storyteller (2.4GHz radio module, $1.60 on the Pre-Cost rate card). 10 of them are coded only 'Lights and Sound' in PLM Features. |
| `radio_link_flag` | bigint | 0% | 2 | 0 .. 1 | 1 for ornaments that link to others in their collection: storyteller + linked_interactive (Haunted Mansion, Pirates: 'Add other ... Collection ornaments' to unlock combined performances). Matches Hallmark's own sales pillar 'STORYTELLERS (orn only)' on 36/36 SKU-years, which counts these collections as storytellers too. |
| `power_cord_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM power source is the KPSK Power Cord. |
| `item_story` | nvarchar | 5% | 412 | Dated. / Not dated. / Miniature. Dated. / Wheels turn. Die-cast metal. Dated. / Porcelain. | PLM product item story text (e.g. 'Dated.', limited-quantity notes). |
| `power_source` | nvarchar | 1% | 7 | Not Required / Battery / KPSK Power Cord (with adapter DC 5 volt 2.5A) / Adapter DC 5 volt | PLM power source. |
| `battery_size` | nvarchar | 5% | 5 | Not Required / LR44 / AAA / LR41 / AA | PLM battery size. |
| `n_batteries` | bigint | 5% | 4 | 0 .. 3 | PLM number of batteries. |
| `display_period` | nvarchar | 0% | 7 | Q3 / Q1 / Q4 / Q2 / Q6 | PLM initial display period (Q1-Q4). |
| `licensed` | nvarchar | 0% | 2 | Yes / No | PLM 'Licensed Product (Property)' Yes/No. |
| `licensing_direction` | nvarchar | 40% | 81 | Disney / Lucasfilm / Warner Bros / Warner Bros. / Peanuts | PLM preliminary licensing direction (licensor). |
| `licensed_property` | nvarchar | 39% | 329 | 1014:Peanuts - Characters:TBD / 1153:Mattel - Barbie:Barbie / 3615:Lucas - Star Wars Class | PLM licensed property: consumer property name. |
| `licensing_embargo` | nvarchar | 100% | 1 | Yes | PLM licensing embargo note (2025/2026 tabs only). |
| `sourcing_config` | nvarchar | 0% | 4 | 001 : Primary / 002 : FF / 001 : Asia_RS / 002 : Asia_MONA | PLM sourcing configuration name (e.g. '001 : Primary'). |
| `coo` | nvarchar | 6% | 6 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | PLM initial country of origin, e.g. 'Sri Lanka [LK]'. |
| `coo_code` | nvarchar | 6% | 6 | LK / TH / CN / VN / ID | 2-letter country of origin from coo ('Sri Lanka [LK]' -> LK): LK, TH, CN, VN, ID, IN. Filter on this rather than the text. |
| `sample_approval_authority` | nvarchar | 19% | 3 | KC 1st - HK Final / KC Only / HK Only | PLM vendor sample approval authority (KC only, HK only, KC 1st - HK final...). |
| `cost_comments` | nvarchar | 60% | 16 | Single source due to Strategic reason / Single source due to Strategic reason. / Single so | PLM cost comments (e.g. single-source reason). |
| `profit_center` | nvarchar | 0% | 14 | RTL KPSK CORE:P00540 / RTL KPSK YEAR ROUND OFFERING:P00541 / RTL KPSK TAILORED OFFERINGS:P | PLM profit center (colorway). |
| `qty_product` | bigint | 0% | 794 | 0 .. 143900 | PLM synced product quantity (all colorways). |
| `qty_colorway` | bigint | 0% | 794 | 0 .. 143900 | PLM synced colorway quantity = the SKU's latest planned quantity (= fact_qty_2027.qty_latest on all 403 shared 2027 SKUs). |
| `qty_cost_sheet` | bigint | 15% | 1188 | 0 .. 166335 | PLM cost-sheet quantity (quantity the cost was quoted on; 2027 = fact_qty_2027.qty_cost_sheet on 375/403). |
| `msrp` | float | 0% | 78 | 0 .. 219 | Current MSRP (colorway), $. |
| `target_whsl_rev` | float | 0% | 1258 | 0 .. 1.89739e+006 | PLM target wholesale revenue (colorway), $ (= qty x MSRP x 0.5). |
| `target_cosv_pct` | float | 0% | 4 | 0 .. 58 | PLM target COSV % (fraction). |
| `target_landed` | float | 0% | 580 | 0 .. 52.7968 | PLM target landed cost per unit (colorway), $. |
| `pre_cost` | float | 0% | 580 | 0 .. 63.58 | PLM Pre-Cost 1 per unit, $ (0 = not yet pre-costed). |
| `fob_cost` | float | 15% | 1344 | 0.66 .. 69.1782 | PLM FOB cost per unit, $. |
| `materials_cost` | float | 15% | 514 | 0.39 .. 33.71 | PLM materials cost per unit, $. |
| `packaging_cost` | float | 15% | 109 | 0 .. 6.73 | PLM packaging cost per unit, $. |
| `fixed_total` | float | 15% | 1103 | 0 .. 148360 | PLM Total Fixed Cost for the SKU-year, $ one-time (= fact_sku_cost.fixed_total on 478/479 2025 and 416/416 2026 shared SKUs). = sum of the 7 fixed_* parts. |
| `fixed_mold` | float | 0% | 458 | 0 .. 128000 | Fixed Cost slots typed 'Mold', $ (Ellie's 'Fixed Tooling Mold Cost (calc)'). |
| `fixed_paint_mask` | float | 0% | 520 | 0 .. 31520 | Fixed Cost slots typed 'Paint Mask', $. |
| `fixed_dept_sample` | float | 0% | 87 | 0 .. 6667 | Fixed Cost slots typed 'Department Sample', $. |
| `fixed_working_model` | float | 0% | 60 | 0 .. 8077 | Fixed Cost slots typed 'Working Model', $. |
| `fixed_mold_handling` | float | 0% | 13 | 0 .. 7500 | Fixed Cost slots typed 'Mold Handling Charge', $. |
| `fixed_other` | float | 0% | 9 | 0 .. 3400 | Fixed Cost slots typed anything else (Printing Set Up Charge, Transportation Cost), $; types in fixed_other_types. |
| `fixed_other_types` | nvarchar | 98% | 3 | Printing Set Up Charge / Transportation Cost / (blank type) | Types summed in fixed_other ('; '-joined). |
| `fixed_unslotted` | float | 0% | 25 | 0 .. 11590 | Total Fixed Cost not shown in the 4 Fixed Cost slots (a 5th+ component the PLM pull omits; typically $300-$900), $ (rule P3). |
| `fixed_per_unit` | float | 34% | 1169 | 0 .. 34.1492 | fixed_total / qty_colorway, $ per unit (0 when there is no fixed cost). |
| `width_in` | float | 0% | 461 | 0 .. 54.3 | PLM product dimension, inches. |
| `height_in` | float | 0% | 439 | 0 .. 118 | PLM product dimension, inches. |
| `depth_in` | float | 0% | 454 | 0 .. 45.24 | PLM product dimension, inches. |
| `volume_in3` | float | 5% | 1312 | 0.0374 .. 150318 | width x height x depth, cubic inches (= Hallmark's 'Total Volume in^3 (calc)'); NULL when a dimension is missing or 0. |
| `net_weight_oz` | float | 0% | 432 | 0 .. 42.3 | PLM product net weight, ounces. |
| `source_sheet` | nvarchar | 0% | 3 | 2026 PLM Line Sheet / 2025 PLM Line Sheet / 2027 PLM Line Sheet 11.30 | Workbook tab the row came from ('<year> PLM Line Sheet'...). |
| `source_row` | bigint | 0% | 826 | 2 .. 827 | Excel row on source_sheet. |
| `source_file` | nvarchar | 0% | 1 | KPS PLM Data 2025 2026 2027 11.6.2026.xlsx | KPS PLM Data 2025 2026 2027 11.6.2026.xlsx (Blob raw/2026-12-02-plm-qty-deco/). |
| `snapshot` | nvarchar | 0% | 2 | 2026-11-06 / 2026-11-30 | PLM pull date: 2026-11-06 (2025, 2026 tabs) or 2026-11-30 (2027 tab). |

### `fact_qty_2027`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 407 | QDB2520 / QDB2519 / QDB2518 / LPR3707 / LPR3699 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `msrp` | float | 0% | 44 | 9.99 .. 199.99 | Retail price (MSRP), $. |
| `target_cos_pct_plm` | float | 0% | 45 | 17 .. 82 | PLM target COSV % for the 2027 SKU (fraction). |
| `creative_status` | nvarchar | 74% | 10 | Tech Pack Ready / Design Approved / Conditional Design Approved / Concept Approved / Pre-P | 2027 creative / sourcing status at snapshot. |
| `sourcing_status` | nvarchar | 16% | 21 | Final DA Sample Received by KC / 1st sample changes required / 1st sample received by KC / | 2027 creative / sourcing status at snapshot. |
| `qty_latest` | bigint | 0% | 322 | 2592 .. 119232 | Latest synced 2027 quantity (colorway). |
| `qty_cost_sheet` | bigint | 0% | 350 | 0 .. 120000 | Quantity assumed on the cost sheet (initial planning assumption). |
| `qty_change` | bigint | 0% | 384 | -34072 .. 85924 | qty_latest - qty_cost_sheet. |
| `qty_change_pct` | float | 7% | 361 | -0.53877 .. 1.41676 | Quantity change % vs cost sheet (fraction; -0.10 = 10% cut). |
| `qty_band` | nvarchar | 0% | 6 | Stable (+/-10%) / Decrease 10-40% / #DIV/0! / Increase 10-40% / Decrease >40% | Workbook quantity-change band label. |
| `fixed_total` | float | 0% | 345 | 0 .. 148135 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `fixed_amortized_pp` | float | 0% | 353 | 0 .. 17.9913 | Amortized fixed cost per unit (workbook), $. |
| `var_cost` | float | 0% | 254 | 0 .. 35.21 | Variable product cost per unit (best cost, excludes fixed), $. |
| `target_cost` | float | 0% | 266 | 1.5588 .. 49.9975 | Per-unit cost at each gate excluding freight/fixed, $ (2027 table: target and pre-cost per unit). |
| `pre_cost` | float | 0% | 267 | 0 .. 63.58 | Per-unit cost at each gate excluding freight/fixed, $ (2027 table: target and pre-cost per unit). |
| `pre_cost_var_to_target` | float | 0% | 93 | 0 .. 15.5824 | Pre-cost minus target per unit, $. |
| `fob_plm` | float | 0% | 380 | 0 .. 52.2995 | PLM FOB cost per unit, $ (2027 table: FOB per PLM cost sheet). |
| `fob_actual` | float | 0% | 380 | 0 .. 52.2995 | Actual FOB per unit (calculated), $. |
| `landed_plm` | float | 0% | 380 | 0 .. 54.993 | Landed per unit at the PLM cost sheet, $. |
| `landed_actual` | float | 0% | 380 | 0 .. 54.993 | Actual landed per unit (calculated), $. |
| `landed_diff_pp` | float | 0% | 339 | -1.2469 .. 7.58718 | Landed cost diff per unit (actual - cost sheet), $. |
| `landed_diff_total` | float | 0% | 339 | -16818.2 .. 59180 | Landed cost diff total based on qty, $. Sum over qty_change_pct < -0.10 = R1 $863,691. |
| `ml_cost_impact` | float | 0% | 380 | -316482 .. 80642.1 | Estimated model-line cost impact, $ (workbook). |
| `excess_var_to_target` | float | 0% | 407 | -505929 .. 85020.3 | Excess cost variance from target, $. |
| `up_to_80_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the SKU is in the set driving 80% of positive exposure. |
| `target_cos` | float | 0% | 45 | 0.17 .. 0.82 | Target COS % (fraction). |
| `landed_cos_plm` | float | 0% | 380 | 0 .. 0.660013 | Landed COS at PLM cost sheet (fraction). |
| `actual_landed_cos` | float | 0% | 380 | 0 .. 0.745511 | Actual landed COS (fraction). |
| `source_file` | nvarchar | 0% | 1 | 2027 Qty COS 9.28.26 1.xlsx | Hallmark workbook the row came from (lineage). |
| `snapshot` | nvarchar | 0% | 1 | 2026-09-28 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `fact_sales_season`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 890 | QFM3911 / QHR1291 / QSB6257 / QSB6259 / QSB6267 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `category` | nvarchar | 0% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `sub_category` | nvarchar | 0% | 31 | Disney / Warner Brothers / Holiday Series / Sci-Fi / Kids | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `core_noncore` | nvarchar | 0% | 2 | Core / Non-Core | Core vs non-core flag from the sales files. |
| `licensor` | nvarchar | 0% | 56 | Non-Licensed / Disney / Warner Brothers / Lucasfilm / Peanuts | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `property` | nvarchar | 0% | 248 | Non-Licensed / 1014:Peanuts - Characters:TBD / 0431:WB - Harry Potter Movie II Ý12326¨:TBD | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `price_bucket` | nvarchar | 100% | 1 | $40.01-$50 | Price bucket label from the sales files. |
| `supplier_code` | nvarchar | 48% | 23 | MN / FF / RS / JT / HX | Supplier code (2025 sales file only; 22 codes). NULL for 2026. |
| `units_shipped` | bigint | 0% | 866 | 0 .. 124400 | Retail units shipped to stores (Gold Crown comp). |
| `units_sold` | bigint | 0% | 883 | 0 .. 84638 | Retail units sold season-to-date. |
| `dollars_sold` | float | 0% | 904 | 0 .. 1.90848e+006 | Retail $ sold season-to-date. |
| `st_pct` | float | 1% | 899 | 0 .. 4.28442 | Sell-through % = units_sold / units_shipped (fraction). 2026 is partial (through 10/24). |
| `dollars_per_store` | float | 0% | 904 | 0 .. 2718.14 | Per-store productivity season-to-date. |
| `units_per_store` | float | 0% | 902 | 0 .. 98.0742 | Per-store productivity season-to-date. |
| `sites_selling` | bigint | 0% | 210 | 0 .. 863 | Number of stores with sales / with shipments. |
| `sites_shipping` | bigint | 0% | 126 | 0 .. 864 | Number of stores with sales / with shipments. |
| `as_of_date` | nvarchar | 0% | 2 | 2025-12-24 / 2026-10-24 | Sales file as-of date (2025-12-24 full season; 2026-10-24 partial). |
| `season_complete` | bigint | 0% | 2 | 0 .. 1 | 1 = full season (2025), 0 = in progress (2026). Don't compare ST across without saying so. |
| `source_file` | nvarchar | 0% | 2 | SKU Sales 2025 Full Season through 12.24.25.xlsx / HOLIDAY 2026 - KEEPSAKES through 10.24. | Hallmark workbook the row came from (lineage). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `fact_sku_cost`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `material_no_11` | nvarchar | 0% | 1213 | 0001QDB2441 / 0001QFM3911 / 0001QHE2148 / 0001QHE2149 / 0001QHE2151 | 11-char material number = 4-digit price/sub-line prefix + base SKU. |
| `alpha_basic` | nvarchar | 0% | 1213 | QDB2441 / QFM3911 / QHE1883 / QHE1913 / QHE1924 | Tracker 'Alpha Basic' code. |
| `merchant` | nvarchar | 0% | 9 | Jackson McElroy / Tara Adams / Becca Ayre / Candace Pauly / Taylor Benard | Merchant responsible for the SKU. |
| `design_desc` | nvarchar | 0% | 1066 | 0 / Baby's First Christmas / Chillin' With Friends
Friends / Brass Ornament Hooks / Citize | Product description / name. |
| `quarter` | nvarchar | 0% | 7 | Q3 / Q4 / Q1 / Q2 / Q6 | Set quarter. |
| `msrp` | float | 0% | 77 | 0 .. 219 | Retail price (MSRP), $. |
| `wholesale` | float | 0% | 82 | 0 .. 199.99 | Wholesale price per unit, $ (= MSRP x 0.5 in the trackers). |
| `in_store` | nvarchar | 100% | 0 |  | Tracker in-store date/flag. |
| `cos_category` | nvarchar | 100% | 0 |  | ALWAYS NULL: the source column is 100% #REF!/#N/A. Use dim_sku_year.category instead. |
| `line_planning_category` | nvarchar | 100% | 0 |  | Line-planning category from the COS tracker. |
| `rsi_gold_crown` | nvarchar | 100% | 0 |  | RSI worksheet Gold Crown flag/value from the tracker. |
| `whsl_rev` | float | 0% | 953 | 0 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `units` | bigint | 0% | 813 | 0 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `gc_whsl` | float | 56% | 423 | 0 .. 1.9907e+006 | Gold Crown wholesale $ / units subset of the booking. |
| `gc_units` | float | 56% | 418 | 0 .. 135500 | Gold Crown wholesale $ / units subset of the booking. |
| `target_cost_landed` | float | 0% | 510 | 0 .. 52.7968 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost), $. 0 = gate not reached. |
| `pre_cost_landed` | float | 0% | 506 | 0 .. 46.66 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost), $. 0 = gate not reached. |
| `final_cost_landed` | float | 0% | 496 | 0 .. 38.54 | Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on every row; excludes fixed cost and freight), $. NOT landed despite the name: never compare it with target_cost_landed / pre_cost_landed; compare landed (per unit) instead (rule PG1). 0 = not final-costed. |
| `target_cost` | bigint | 0% | 2 | 0 .. 1 | 0/1 costing-phase flag from the tracker (1 = the SKU reached that gate: target / pre-cost / final cost). NOT $; the gate $ are target_cost_landed / pre_cost_landed / final_cost_landed. |
| `pre_cost` | bigint | 0% | 2 | 0 .. 1 | 0/1 costing-phase flag from the tracker (1 = the SKU reached that gate: target / pre-cost / final cost). NOT $; the gate $ are target_cost_landed / pre_cost_landed / final_cost_landed. |
| `final_cost` | bigint | 0% | 2 | 0 .. 1 | 0/1 costing-phase flag from the tracker (1 = the SKU reached that gate: target / pre-cost / final cost). NOT $; the gate $ are target_cost_landed / pre_cost_landed / final_cost_landed. |
| `cost_status` | nvarchar | 12% | 3 | FINAL COST / PRE-COST / TARGET COST | Tracker cost status (e.g. final, pre-cost). |
| `fixed_total` | float | 0% | 812 | 0 .. 167990 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `var_cost` | float | 0% | 531 | 0 .. 38.54 | Variable product cost per unit (best cost, excludes fixed), $. |
| `fixed_pp` | float | 0% | 871 | 0 .. 151.882 | Fixed cost per piece = fixed_total / units, $. |
| `best_cost` | float | 0% | 1086 | 0 .. 188.402 | Best product cost per unit incl. fixed per piece, before freight, $. |
| `freight_rate` | float | 0% | 1 | 1.0515 .. 1.0515 | Freight multiplier, 1.0515 on every row. |
| `landed` | float | 0% | 1104 | 0 .. 198.104 | Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $. |
| `cop_dollars` | float | 0% | 968 | 0 .. 1.18996e+006 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `cos_ex_tariff` | float | 0% | 964 | 0 .. 2.49204 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `coo` | nvarchar | 8% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `tariff_pct` | float | 0% | 3 | 0.18 .. 0.2 | Tariff rate (fraction). |
| `tariff_amt` | float | 0% | 964 | 0 .. 226336 | Tariff $ to pay for the SKU-year. |
| `cost_plus_tariff` | float | 0% | 968 | 0 .. 1.4163e+006 | cop_dollars + tariff_amt, $. |
| `cos_incl_tariff` | float | 0% | 966 | 0 .. 2.96603 | Row-level COS % incl. tariff (fraction). Aggregate as SUM(cost_plus_tariff)/SUM(whsl_rev). |
| `base_sku` | nvarchar | 0% | 1213 | QDB2441 / QFM3911 / QHE1883 / QHE1913 / QHE1924 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `source_file` | nvarchar | 0% | 2 | 2025 COS Tracker - Final 1.xlsx / 2026 COS Tracker - Final 1.xlsx | Hallmark workbook the row came from (lineage). |
| `has_units` | bigint | 0% | 2 | 0 .. 1 | 1 when units > 0. Filter has_units = 1 to match tracker totals. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `fact_sku_cost_2027`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `material_no_11` | nvarchar | 0% | 459 | 0001QFM3407 / 0001QFM3403 / 0001QFM3399 / 0001QFM3393 / 0001QDB2517 | 11-char material number = 4-digit price/sub-line prefix + base SKU. |
| `alpha_basic` | nvarchar | 0% | 459 | QDB2441 / LPR3707 / LPR3699 / LPR3697 / LPR3689 | Tracker 'Alpha Basic' code. |
| `merchant` | nvarchar | 0% | 3 | Tara Adams / Becca Ayre / McKenzie Orman | Merchant responsible for the SKU. |
| `design_desc` | nvarchar | 0% | 424 | 0 / Force Ghosts™ Star Wars: Return of the Jedi™ / Keepsake Power Cord / "We're Ready to B | Product description / name. |
| `quarter` | nvarchar | 0% | 6 | Q3 / Q4 / Q2 / Q1 / Q5 | Set quarter. |
| `msrp` | float | 0% | 50 | 0 .. 199.99 | Retail price (MSRP), $. |
| `wholesale` | float | 0% | 53 | 0 .. 99.995 | Wholesale price per unit, $ (= MSRP x 0.5 in the trackers). |
| `in_store` | nvarchar | 100% | 0 |  | Tracker in-store date/flag. |
| `cos_category` | nvarchar | 0% | 36 | Disney / Warner Brothers / Holiday Series / Pop Culture / Sci-Fi | Hallmark COS category the merchants plan by (Disney, Holiday Series, Warner Brothers, Club Membership, Vault...). Filled on the 2027 tracker (the 2025/26 trackers' column is broken, rule C1). |
| `line_planning_category` | nvarchar | 100% | 0 |  | Line-planning category from the COS tracker. |
| `whsl_rev` | float | 0% | 420 | 0 .. 1.75367e+006 | Planned wholesale revenue, $ = wholesale x units. |
| `units` | bigint | 0% | 345 | 0 .. 142300 | Planned 2027 units (August authorized life qty, all retailers). |
| `gc_whsl` | float | 0% | 398 | 0 .. 1.49768e+006 | Gold Crown wholesale $ / units, US & Canada. |
| `gc_units` | bigint | 0% | 356 | 0 .. 133908 | Gold Crown wholesale $ / units, US & Canada. |
| `gc_whsl_us` | float | 0% | 398 | 0 .. 1.44976e+006 | Gold Crown wholesale $ / units, US only. |
| `gc_units_us` | float | 0% | 356 | 0 .. 129623 | Gold Crown wholesale $ / units, US only. |
| `target_cost_landed` | float | 0% | 283 | 0 .. 49.9975 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost on 363/363), $ (0 = gate not reached). |
| `pre_cost_landed` | float | 0% | 274 | 0 .. 63.58 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost on 363/363), $ (0 = gate not reached). |
| `final_cost_landed` | float | 0% | 261 | 0 .. 35.21 | Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on 391/391 final-costed SKUs; excludes fixed and freight), $. NOT landed despite the name: compare landed (= cop_dollars / units) with target_cost_landed (rule PG1). 0 = not final-costed. |
| `target_phase_flag` | bigint | 0% | 2 | 0 .. 1 | 0/1: the SKU reached the target / pre-cost / final-cost gate. Flags, not $. |
| `pre_cost_phase_flag` | bigint | 0% | 2 | 0 .. 1 | 0/1: the SKU reached the target / pre-cost / final-cost gate. Flags, not $. |
| `final_phase_flag` | bigint | 0% | 2 | 0 .. 1 | 0/1: the SKU reached the target / pre-cost / final-cost gate. Flags, not $. |
| `cost_status` | nvarchar | 3% | 3 | FINAL COST / TARGET COST / PRE-COST | Costing phase: FINAL COST, PRE-COST, TARGET COST / concept. |
| `fixed_total` | float | 0% | 356 | 0 .. 148135 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `var_cost` | float | 3% | 289 | 0.3992 .. 35.21 | Variable product cost per unit (best cost, excludes fixed), $. |
| `fixed_pp` | float | 0% | 364 | 0 .. 17.9913 | Fixed cost per piece = fixed_total / units, $. |
| `best_cost` | float | 0% | 432 | 0 .. 48.4266 | Best product cost per unit incl. fixed per piece, before freight, $. |
| `freight_rate` | float | 0% | 1 | 1.0515 .. 1.0515 | Freight multiplier, 1.0515 on every row. |
| `landed` | float | 0% | 435 | 0 .. 50.9206 | Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $. |
| `cop_dollars` | float | 0% | 431 | 0 .. 945940 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `cos_ex_tariff` | float | 0% | 428 | 0 .. 0.922483 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `coo` | nvarchar | 12% | 7 | Sri Lanka [LK] / Thailand [TH] / Vietnam VNM [VN] / China [CN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `tariff_pct` | float | 0% | 1 | 0.2 .. 0.2 | Assumed tariff (20% on every COO). |
| `tariff_amt` | float | 0% | 431 | 0 .. 179922 | Tariff $ to pay for the SKU-year. |
| `cost_plus_tariff` | float | 0% | 431 | 0 .. 1.12586e+006 | cop_dollars + tariff_amt, $. |
| `cos_incl_tariff` | float | 0% | 427 | 0 .. 1.09794 | Row-level COS % incl. tariff (fraction). Aggregate as SUM(cost_plus_tariff)/SUM(whsl_rev). |
| `notes` | nvarchar | 100% | 1 | more complex that LY comp - update MSRP | Merchant (McKenzie) notes column. |
| `target_vs_final_diff` | float | 0% | 413 | -15.2768 .. 6.85767 | Target landed minus final landed per unit, $ (negative = over target). |
| `pre_vs_final_diff` | float | 0% | 416 | -26.5567 .. 13.7535 | Pre-cost landed minus final landed per unit, $. |
| `base_sku` | nvarchar | 0% | 459 | QDB2441 / LPR3707 / LPR3699 / LPR3697 / LPR3689 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year 2027. Join on (base_sku, season_year). |
| `source_row` | bigint | 0% | 459 | 8 .. 466 | Excel row on the source tab. |
| `has_units` | bigint | 0% | 2 | 0 .. 1 | 1 when units > 0. |
| `coo_code` | nvarchar | 12% | 7 | LK / TH / VN / CN / ID | 2-letter country of origin from coo (LK, TH, CN, VN, ID, IN). |
| `source_file` | nvarchar | 0% | 1 | 2027 COS Tracker.xlsx | 2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-02 | Tracker summary date (2026-11-02; file saved 11/24). |

### `fact_vendor_cost_impact`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 22 | QGO3327 / QGO3319 / QHT4017 / QHX3257 / QDB2519 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year the quote is for (2027 for all 30). Join on (base_sku, season_year). |
| `change_no` | bigint | 0% | 4 | 1 .. 4 | Change number on the Cost Impact form. |
| `change_text` | nvarchar | 0% | 37 | Change plastic from Heavy ABS (ABS E7279) to HIPS. Save cost / Remove blush on cheeks (PMS | Suggested change / comment as written by the vendor. |
| `change_category` | nvarchar | 0% | 6 | mold_in_color / deco_or_part_removal / material_swap / deco_process_change / deco_addition | Keyword class: mold_in_color, material_swap, deco_or_part_removal, deco_process_change, deco_addition, assembly_change, other (heuristic). |
| `cost_direction` | nvarchar | 0% | 2 | save / add | save (total impact < 0) or add (> 0). |
| `late_add_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the text says the impact was added later ('Add cost impact on <date>'). |
| `product_impact_pp` | float | 0% | 19 | -0.19 .. 0.25 | Unit (product) cost impact, $ per piece. Hits variable cost. |
| `mold_impact_usd` | float | 0% | 1 | 0 .. 0 | Mold cost impact, $ one-time. |
| `mold_impact_pp` | float | 0% | 1 | 0 .. 0 | Mold cost impact amortized over the quote qty, $ per piece. |
| `mask_impact_usd` | float | 0% | 8 | -560 .. 280 | Mask cost impact, $ one-time (hits fixed cost). |
| `mask_impact_pp` | float | 0% | 13 | -0.0148392 .. 0.028 | Mask cost impact amortized over the quote qty, $ per piece. |
| `total_impact_pp` | float | 0% | 32 | -0.19 .. 0.25 | Total impact per piece incl. amortized tooling, $. |
| `kc_decision` | nvarchar | 0% | 3 | no / yes / none | KC decision from the red-font Yes/No on the form: yes, no, or none (no red mark). The template pre-prints both Yes and No. |
| `kc_decision_inferred` | nvarchar | 0% | 2 | yes / no | kc_decision, or for 'none' the row KC signed on (Mold-cost row = yes, Mask-cost row = no). Consistent with fact_qty_2027.var_cost for all 6 unmarked changes. NULL if unsigned. |
| `kc_decision_basis` | nvarchar | 0% | 2 | red_font / kc_note_row | red_font or kc_note_row (how kc_decision_inferred was set). |
| `kc_note` | nvarchar | 0% | 25 | KC 1/8 / KC-5/21/26 / KC 11/7 / KC 3/5 / KC- 5/19/26 | KC approval note as written ('KC-6/3/26'). |
| `source_file` | nvarchar | 0% | 22 | QGO3327 FF Quote R03_Add cost impact 051326 (KC app'd 052126 / QGO3319 FF Quote R03_ Add c | Vendor quote workbook (.xls) the row came from; Blob raw/2026-11-30-vendor-quotes/<file>. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-30 | Delivery date of the quote files (2026-11-30). |

### `fact_vendor_quote`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 30 | QGO3327 / QGO3319 / QGO3037 / QDB2520 / QDB2519 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year the quote is for (2027 for all 30). Join on (base_sku, season_year). |
| `quote_date` | nvarchar | 0% | 27 | 2026-10-21 / 2026-05-02 / 2026-01-09 / 2025-12-24 / 2025-12-11 | Quote date on the form (ISO date). |
| `revision` | nvarchar | 0% | 4 | Initial / #1 / #2 / #3 | Quote revision on the form ('Initial', '#1', '#2'...). |
| `design_desc` | nvarchar | 0% | 30 | Cute Snow Angel / Cinderella / Christopher Robin, Tabbit & Pooh / Bambi & Thumper - 85th A | Product description / name. |
| `vendor` | nvarchar | 0% | 1 | Forward Freeland | Quoting vendor (Forward Freeland for all 30). |
| `coo` | nvarchar | 0% | 1 | Thailand | Country of origin on the quote (Thailand for all 30). |
| `currency` | nvarchar | 0% | 1 | USD | Quote currency (USD). |
| `hkd_per_usd` | float | 0% | 1 | 7.8 .. 7.8 | HK$ per US$ rate printed on the form (7.8). |
| `promo_quarter` | nvarchar | 0% | 4 | Q3 / Q4 / Q2 / Q1 | Promotion quarter on the form (Q1-Q4). |
| `life_qty` | bigint | 0% | 27 | 5000 .. 70000 | Est. PO / life quantity the tooling is quoted over (= fact_qty_2027.qty_cost_sheet on 29/29 joined SKUs). |
| `n_molds` | bigint | 0% | 2 | 0 .. 1 | Number of molds (tools). |
| `n_injection_parts` | bigint | 0% | 18 | 4 .. 31 | Number of injection-molded parts. |
| `n_cavities` | bigint | 0% | 18 | 4 .. 31 | Total mold cavities (Quote Form 'Total #' row). |
| `avg_cycle_time_s` | float | 0% | 11 | 7 .. 120 | Average molding cycle time, seconds. |
| `mold_cost_usd` | float | 0% | 20 | 0 .. 25200 | Total mold (tooling) cost, $ one-time. 0 when tooling is reused (mold_reused_from). |
| `mold_reused_from` | nvarchar | 97% | 1 | QGO1472 | SKU whose existing mold and mask are reused, from the remarks (e.g. QGO1472); NULL otherwise. |
| `n_masks` | bigint | 0% | 21 | 0 .. 98 | Number of paint masks in the mask quote line. |
| `n_tampo_plates` | bigint | 0% | 20 | 0 .. 118 | Number of tampo plates in the mask quote line. |
| `mask_cost_usd` | float | 0% | 26 | 140 .. 9030 | Total paint-mask + tampo-plate cost, $ one-time. |
| `mask_sets_supplied` | bigint | 0% | 2 | 1 .. 2 | Mask sets the vendor supplies (remarks). |
| `photo_sample_qty` | bigint | 0% | 3 | 0 .. 2 | Photo samples quoted (pcs). |
| `photo_sample_usd` | float | 0% | 8 | 0 .. 1400 | Photo sample charge, $ one-time (part of tracker fixed_total). |
| `working_model_qty` | bigint | 0% | 1 | 0 .. 0 | Working models quoted (pcs). |
| `working_model_usd` | float | 0% | 1 | 0 .. 0 | Working model charge, $ one-time. |
| `mold_shot_delivery_usd` | float | 0% | 2 | 0 .. 375 | Mold-shot delivery charge excluded from the unit cost (remarks; $375 on every quote; included in tracker fixed_total). |
| `setup_charge_per_lot_usd` | float | 0% | 1 | 1500 .. 1500 | Production setup charge per lot when a release is below setup_charge_below_qty ($1,500 on every quote). |
| `setup_charge_below_qty` | bigint | 0% | 1 | 3000 .. 3000 | Lot size under which the per-lot setup charge applies (3,000 pcs). |
| `resin_abs_usd_kg` | float | 0% | 3 | 0 .. 4.58 | Resin price used, $/kg (0 = resin not used). |
| `resin_hips_usd_kg` | float | 0% | 2 | 0 .. 2.75 | Resin price used, $/kg (0 = resin not used). |
| `resin_san_usd_kg` | float | 0% | 2 | 0 .. 4.4 | Resin price used, $/kg (0 = resin not used). |
| `resin_clear_abs_usd_kg` | float | 0% | 2 | 0 .. 4.4 | Resin price used, $/kg (0 = resin not used). |
| `resin_pp` | float | 0% | 28 | 0.058 .. 0.462 | Resin cost per piece, $. |
| `molding_pp` | float | 0% | 13 | 0.04 .. 0.24 | Molding cost per piece, $. |
| `molding_per_shot` | float | 0% | 13 | 0.04 .. 7 | Molding cost per shot, $. |
| `trimming_pp` | float | 0% | 21 | 0.0299 .. 0.232 | Trimming cost per piece, $. |
| `steps_freehand` | bigint | 0% | 18 | 5 .. 33 | Decoration steps by technique (count). |
| `steps_plate_mask` | bigint | 0% | 16 | 0 .. 32 | Decoration steps by technique (count). |
| `steps_clamp_mask` | bigint | 0% | 17 | 0 .. 37 | Decoration steps by technique (count). |
| `steps_tampo` | bigint | 0% | 19 | 0 .. 59 | Decoration steps by technique (count). |
| `steps_antique` | bigint | 0% | 4 | 0 .. 14 | Decoration steps by technique (count). |
| `steps_hand_paint` | bigint | 0% | 1 | 0 .. 0 | Decoration steps by technique (count). |
| `deco_steps` | bigint | 0% | 24 | 17 .. 112 | Total decoration steps per SKU (Data sheet col 'Deco step per sku'). |
| `deco_steps_nonstd` | bigint | 0% | 4 | 0 .. 14 | Non-standard decoration steps. |
| `paint_pp` | float | 0% | 19 | 0.09 .. 0.55 | Paint cost per piece (standard), $. |
| `paint_per_step` | float | 0% | 23 | 0.00375 .. 0.00588235 | Paint cost per deco step, $ (paint_pp / deco_steps). |
| `deco_labor_pp` | float | 0% | 30 | 0.18 .. 1.408 | Decorating labor per piece (standard), $. |
| `deco_labor_per_step` | float | 0% | 29 | 0.0105882 .. 0.0127526 | Decorating labor per deco step, $. |
| `deco_cost_per_step` | float | 0% | 27 | 0.01642 .. 0.0174981 | All-in deco cost per step, $ = paint_per_step + deco_labor_per_step (Thailand mean ~$0.0165). |
| `assy_steps` | bigint | 0% | 19 | 5 .. 37 | Assembly steps (standard + non-standard). |
| `assy_labor_pp` | float | 0% | 28 | 0.0572 .. 0.464 | Assembly labor per piece, $. |
| `assy_labor_per_step` | float | 0% | 30 | 0.0103368 .. 0.0145 | Assembly labor per step, $. |
| `components_pp` | float | 0% | 21 | 0.04 .. 0.97 | Components (adhesive, hanger...) per piece, $. |
| `pcba_pp` | float | 0% | 1 | 0 .. 0 | PCBA (electronics) cost per piece, $ (0: all 30 are non-magic). |
| `pcba_assy_pp` | float | 0% | 1 | 0 .. 0 | PCBA assembly / IC bonding labor per piece, $. |
| `total_basic_pp` | float | 0% | 30 | 0.696 .. 3.84 | Total basic cost per piece before OH & profit, $. |
| `ohp_pct` | float | 0% | 2 | 0.15 .. 0.25 | Vendor overhead & profit % on total basic (fraction; 0.25 on the two 5,000-unit quotes, 0.15 otherwise). |
| `ohp_pp` | float | 0% | 30 | 0.13368 .. 0.96 | Overhead & profit per piece, $. |
| `vendor_unit_cost` | float | 0% | 30 | 0.87 .. 4.8 | Vendor unit cost per piece ex packaging and tooling, $ = total_basic_pp x (1 + ohp_pct). |
| `amortized_tooling_pp` | float | 0% | 30 | 0 .. 5 | Mold cost / life_qty, $ per piece (vendor's amortization). |
| `amortized_mask_pp` | float | 0% | 30 | 0.002 .. 0.931 | Mask cost / life_qty, $ per piece. |
| `packaging_type` | nvarchar | 0% | 2 | Tissue / Vacform 2-pc | Retail packaging insert: 'Tissue' or 'Vacform 2-pc'. |
| `retail_box_no` | nvarchar | 0% | 11 | 34203T / 34208 / 34205S / 34205 / 34207 | Retail box number (Hallmark packaging spec). |
| `packaging_pp` | float | 0% | 20 | 0.33 .. 0.87 | Total packaging cost per piece, $ (= SUM of fact_vendor_quote_pkg.cost_pp). |
| `unit_cost_all_in_pp` | float | 0% | 30 | 1.334 .. 11.281 | Vendor unit cost + amortized tooling + mask + packaging, $ per piece. |
| `n_changes` | bigint | 0% | 5 | 0 .. 4 | Suggested changes on the Cost Impact form. |
| `n_kc_yes` | bigint | 0% | 4 | 0 .. 3 | Changes KC approved / rejected / left unmarked (red-font rule). |
| `n_kc_no` | bigint | 0% | 4 | 0 .. 3 | Changes KC approved / rejected / left unmarked (red-font rule). |
| `n_kc_none` | bigint | 0% | 3 | 0 .. 2 | Changes KC approved / rejected / left unmarked (red-font rule). |
| `kc_approved_product_impact_pp` | float | 0% | 9 | -0.19 .. 0.18 | Sum of product_impact_pp over KC-approved changes, $ per piece. vendor_unit_cost + packaging_pp + this ~= fact_qty_2027.var_cost. |
| `kc_approved_tooling_impact_usd` | float | 0% | 4 | -490 .. 280 | Sum of mold + mask $ impact over KC-approved changes (flows into fixed_total). |
| `tooling_start_date` | nvarchar | 3% | 26 | 2026-10-28 / 2026-05-09 / 2026-01-23 / 2026-01-07 / 2025-12-18 | Development schedule: order confirmation (tooling start) date; NULL when the sheet is missing (QXI7707). |
| `first_shipment_date` | nvarchar | 3% | 15 | 2027-01-13 / 2027-03-17 / 2026-12-16 / 2026-11-25 / 2026-08-05 | Development schedule: 1st lot shipment date. |
| `remarks` | nvarchar | 0% | 6 | 1) Cost excluded mold shot delivery charge of US$ 375. / 2)  / 1) Cost excluded mold shot  | Quote Form remarks, ' | '-joined (setup charge, mask sets, mold reuse...). |
| `source_file` | nvarchar | 0% | 30 | QGO3327 FF Quote R03_Add cost impact 051326 (KC app'd 052126 / QGO3319 FF Quote R03_ Add c | Vendor quote workbook (.xls) the row came from; Blob raw/2026-11-30-vendor-quotes/<file>. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-30 | Delivery date of the quote files (2026-11-30). |

### `fact_vendor_quote_pkg`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `base_sku` | nvarchar | 0% | 30 | QGO3327 / QGO3319 / QGO3037 / QDB2520 / QDB2519 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year the quote is for (2027 for all 30). Join on (base_sku, season_year). |
| `line_no` | bigint | 0% | 8 | 2 .. 14 | Line order on the PKG cost sheet (1-14). |
| `pkg_line` | nvarchar | 0% | 8 | shipper / retail_box / packing_labor / overhead_profit / transport_documentation | Packaging line: polybag, tissue_paper, vacform, pe_pp_microfoam, pu_foam, retail_box, hang_tag, instruction_sheet, wholesale_box, shipper, others, packing_labor, transport_documentation, overhead_profit. |
| `line_group` | nvarchar | 0% | 4 | material / transport / overhead_profit / labor | material, labor, transport or overhead_profit. |
| `line_label` | nvarchar | 0% | 10 | Shipper & Corner Label / Retail Box # / PACKING LABOR / OVERHEAD/ PROFIT / TRANSPORTATION/ | Line label as printed on the sheet. |
| `spec_text` | nvarchar | 43% | 61 | (size: 50 x 30 cm, 5 sheets) / (size: 25 x 30 cm, 4 sheets) / (size: 7.6 x 5.6 x 10.2 cm)  | Size / spec text under the line (e.g. box dimensions, tissue sheets); NULL when blank. |
| `retail_box_no` | nvarchar | 86% | 11 | 34203T / 34208 / 34205S / 34205 / 34207 | Retail box number (retail_box line only). |
| `cost_pp` | float | 0% | 15 | 0.02 .. 0.21 | Line cost per piece, US/Canada order, $. |
| `share_of_pkg` | float | 0% | 83 | 0.0465 .. 0.2414 | cost_pp / total packaging cost (fraction). |
| `pkg_spec_date` | nvarchar | 0% | 28 | 03/12/26 / 05/11/26 / 03/05/2026 / 02/27/26 / 02/26/26 | Packaging specification date the cost is based on (sheet remark, as written). |
| `source_file` | nvarchar | 0% | 30 | QGO3327 FF Quote R03_Add cost impact 051326 (KC app'd 052126 / QGO3319 FF Quote R03_ Add c | Vendor quote workbook (.xls) the row came from; Blob raw/2026-11-30-vendor-quotes/<file>. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-30 | Delivery date of the quote files (2026-11-30). |

### `photo_attributes`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `image_file` | nvarchar | 0% | 944 | 2025_Keepsake_PVs/QDB2455.jpg / 2025_Keepsake_PVs/LPR3735.jpg / 2025_Keepsake_PVs/LPR3732. | Photo path in Blob raw/Keepsake Product Images (year folder/filename). |
| `base_sku` | nvarchar | 0% | 926 | QGO3182 / QGO2816 / QSB6341 / QSB6404 / QSB6454 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `form_factor` | nvarchar | 0% | 9 | figural_character / figural_object_vehicle / scene_diorama / frame_photo / multi_piece_set | Photo: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory. |
| `silhouette_complexity` | bigint | 0% | 5 | 1 .. 5 | Photo: 1 closed simple shape .. 5 many protrusions/thin parts. |
| `deco_color_count` | nvarchar | 0% | 4 | 7-10 / 4-6 / 11+ / 1-3 | Photo: distinct deco colors band 1-3, 4-6, 7-10, 11+. Tracks paint-mask $. |
| `deco_techniques` | nvarchar | 0% | 91 | mold_in_color,masked_detail,tampo_print / masked_detail,tampo_print / spray,masked_detail, | Photo: comma list (mold_in_color, spray, masked_detail, tampo_print, decal, glitter, metallic_foil, wash_antique, flocking, clear_part). |
| `materials_visible` | nvarchar | 0% | 48 | plastic_opaque / plastic_opaque,plastic_clear / plastic_opaque,fabric / porcelain_ceramic, | Photo: comma list of visible materials. PLM material is the source of truth. |
| `part_count_est` | nvarchar | 0% | 4 | 7+ / 4-6 / 2-3 / 1 | Photo: separately molded parts band 1, 2-3, 4-6, 7+. Tracks mold $. |
| `magic_visible` | nvarchar | 0% | 20 | none / light_cue / button / light_cue,button / motion_cue | Photo: visible magic cues (comma list). Precision 0.82 / recall 0.62 vs PLM; use magic_flag for truth. |
| `story_moment` | nvarchar | 0% | 6 | character_portrait / iconic_scene / icon_only / tradition_milestone / personalization | Photo: icon_only, character_portrait, iconic_scene, tradition_milestone, humor, personalization. |
| `date_series_mark` | nvarchar | 0% | 3 | none / year_date / series_mark | Photo: none, year_date, series_mark, both. |
| `fragility_flags` | nvarchar | 0% | 16 | thin_appendage,cantilever / none / thin_appendage / thin_appendage,cantilever,sharp_point  | Photo: comma list (thin_appendage, cantilever, sharp_point, clear_window) -> packaging/breakage risk. |
| `display_readability` | bigint | 0% | 4 | 2 .. 5 | Photo: 1-5 silhouette legibility at tree distance (displayworthiness proxy). |
| `confidence` | float | 0% | 24 | 0.73 .. 0.97 | Photo: model confidence 0-1 (mean 0.87). |
| `evidence` | nvarchar | 0% | 944 | A black circular housing rims the red face insert. Raised we / A bearded figure stands on  | Photo: <=25 words of visible cues behind the less obvious fields. |
| `model` | nvarchar | 0% | 1 | gpt-6.2-astra-2026-11-17 | Photo extraction lineage (model build, deployment, prompt version). |
| `deployment` | nvarchar | 0% | 1 | gpt-6.2-astra | Photo extraction lineage (model build, deployment, prompt version). |
| `prompt_version` | nvarchar | 0% | 1 | photo-v1-2026-11-19 | Photo extraction lineage (model build, deployment, prompt version). |
| `tokens_in` | bigint | 0% | 1 | 1284 .. 1284 | Photo extraction token usage. |
| `tokens_out` | bigint | 0% | 87 | 154 .. 286 | Photo extraction token usage. |
| `magic_visible_any` | bigint | 0% | 2 | 0 .. 1 | Photo: 1 if any magic cue visible. |
| `thumb_256` | nvarchar | 0% | 944 | 256/2025/QDB2455.webp / 256/2025/LPR3735.webp / 256/2025/LPR3732.webp / 256/2025/LPR3725.w | Blob path in container 'thumbs' of the 256 px WebP thumbnail (display only). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `photo_sku_year`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `image_file` | nvarchar | 0% | 933 | 2025_Keepsake_PVs/QDB2455.jpg / 2025_Keepsake_PVs/LPR3735.jpg / 2025_Keepsake_PVs/LPR3732. | Photo path in Blob raw/Keepsake Product Images (year folder/filename). |
| `base_sku` | nvarchar | 0% | 926 | QSB6341 / QSB6404 / QSB6454 / QSB6474 / QXI8205 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `form_factor` | nvarchar | 0% | 9 | figural_character / figural_object_vehicle / scene_diorama / frame_photo / multi_piece_set | Photo: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory. |
| `silhouette_complexity` | bigint | 0% | 5 | 1 .. 5 | Photo: 1 closed simple shape .. 5 many protrusions/thin parts. |
| `deco_color_count` | nvarchar | 0% | 4 | 7-10 / 4-6 / 11+ / 1-3 | Photo: distinct deco colors band 1-3, 4-6, 7-10, 11+. Tracks paint-mask $. |
| `deco_techniques` | nvarchar | 0% | 91 | mold_in_color,masked_detail,tampo_print / masked_detail,tampo_print / spray,masked_detail, | Photo: comma list (mold_in_color, spray, masked_detail, tampo_print, decal, glitter, metallic_foil, wash_antique, flocking, clear_part). |
| `materials_visible` | nvarchar | 0% | 48 | plastic_opaque / plastic_opaque,plastic_clear / plastic_opaque,fabric / porcelain_ceramic, | Photo: comma list of visible materials. PLM material is the source of truth. |
| `part_count_est` | nvarchar | 0% | 4 | 7+ / 4-6 / 2-3 / 1 | Photo: separately molded parts band 1, 2-3, 4-6, 7+. Tracks mold $. |
| `magic_visible` | nvarchar | 0% | 20 | none / light_cue / button / light_cue,button / motion_cue | Photo: visible magic cues (comma list). Precision 0.82 / recall 0.62 vs PLM; use magic_flag for truth. |
| `story_moment` | nvarchar | 0% | 6 | character_portrait / iconic_scene / icon_only / tradition_milestone / personalization | Photo: icon_only, character_portrait, iconic_scene, tradition_milestone, humor, personalization. |
| `date_series_mark` | nvarchar | 0% | 3 | none / year_date / series_mark | Photo: none, year_date, series_mark, both. |
| `fragility_flags` | nvarchar | 0% | 16 | thin_appendage,cantilever / thin_appendage / none / thin_appendage,cantilever,sharp_point  | Photo: comma list (thin_appendage, cantilever, sharp_point, clear_window) -> packaging/breakage risk. |
| `display_readability` | bigint | 0% | 4 | 2 .. 5 | Photo: 1-5 silhouette legibility at tree distance (displayworthiness proxy). |
| `confidence` | float | 0% | 24 | 0.73 .. 0.97 | Photo: model confidence 0-1 (mean 0.87). |
| `evidence` | nvarchar | 0% | 933 | A black circular housing rims the red face insert. Raised we / A bearded figure stands on  | Photo: <=25 words of visible cues behind the less obvious fields. |
| `model` | nvarchar | 0% | 1 | gpt-6.2-astra-2026-11-17 | Photo extraction lineage (model build, deployment, prompt version). |
| `deployment` | nvarchar | 0% | 1 | gpt-6.2-astra | Photo extraction lineage (model build, deployment, prompt version). |
| `prompt_version` | nvarchar | 0% | 1 | photo-v1-2026-11-19 | Photo extraction lineage (model build, deployment, prompt version). |
| `tokens_in` | bigint | 0% | 1 | 1284 .. 1284 | Photo extraction token usage. |
| `tokens_out` | bigint | 0% | 87 | 154 .. 286 | Photo extraction token usage. |
| `magic_visible_any` | bigint | 0% | 2 | 0 .. 1 | Photo: 1 if any magic cue visible. |
| `thumb_256` | nvarchar | 0% | 933 | 256/2025/QDB2455.webp / 256/2025/LPR3735.webp / 256/2025/LPR3732.webp / 256/2025/LPR3725.w | Blob path in container 'thumbs' of the 256 px WebP thumbnail (display only). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `ref_cos_category_2027`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `cos_category` | nvarchar | 0% | 32 | Faith / Disney / Convention / Celebrations / Baby | COS category, or 'Grand Total'. |
| `merchant` | nvarchar | 3% | 3 | McKenzie / Tara / Becca | Merchant owning the category (Tara, McKenzie, Becca). |
| `sku_count` | bigint | 0% | 22 | 1 .. 429 | SKUs in the category. |
| `n_target_or_concept` | bigint | 0% | 7 | 0 .. 30 | SKUs at the target/concept, pre-cost and final-cost phase. |
| `n_pre_costed` | bigint | 0% | 5 | 0 .. 16 | SKUs at the target/concept, pre-cost and final-cost phase. |
| `n_final` | bigint | 0% | 22 | 0 .. 380 | SKUs at the target/concept, pre-cost and final-cost phase. |
| `pct_final` | float | 0% | 15 | 0 .. 1 | Share of SKUs with final cost (fraction). |
| `whsl_rev` | float | 0% | 32 | 0 .. 1.26345e+008 | Estimated wholesale revenue, $. |
| `units` | bigint | 0% | 32 | 0 .. 9856367 | Units. |
| `cop_landed` | float | 0% | 32 | 0 .. 4.15126e+007 | Cost of product landed, $ (ex tariff). |
| `gc_whsl` | float | 0% | 30 | 0 .. 9.78484e+007 | Estimated Gold Crown wholesale $ / units. |
| `gc_units` | float | 0% | 30 | 0 .. 7.57184e+006 | Estimated Gold Crown wholesale $ / units. |
| `cos_target_line_plan` | float | 0% | 32 | 0.0483079 .. 0.635193 | Category COS target from the line plan (fraction). Grand Total 31.3%. |
| `cos_2026` | float | 0% | 30 | 0 .. 0.61 | Category 2026 COS (fraction) as printed on the 2027 Summary. |
| `cos_rolling` | float | 0% | 32 | 0 .. 0.686741 | Current rolling 2027 COS ex tariff (fraction) = cop_landed / whsl_rev. |
| `cos_vs_2026` | float | 0% | 32 | -0.0454943 .. 0.66 | Rolling 2027 COS minus 2026 COS (points as fraction). |
| `tariffs_est` | float | 0% | 32 | 0 .. 7.92513e+006 | Estimated tariffs at 20%, $. |
| `cop_plus_tariffs` | float | 0% | 32 | 0 .. 4.94377e+007 | COP + tariffs, $. |
| `cos_incl_tariff` | float | 0% | 32 | 0 .. 0.817719 | COS including tariffs (fraction). |
| `segment` | nvarchar | 0% | 3 | Core / Non Core / Total | Core, Non Core or Total (band on the Summary). |
| `source_row` | bigint | 0% | 32 | 6 .. 37 | Excel row on the source tab. |
| `as_of` | nvarchar | 0% | 1 | 2026-11-02 | Summary 'Updated' date (2026-11-02). |
| `source_file` | nvarchar | 0% | 1 | 2027 COS Tracker.xlsx | 2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-02 | Tracker summary date (2026-11-02; file saved 11/24). |

### `ref_deco_step_kpi`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `source_file` | nvarchar | 0% | 3 | Deco steps and injection parts - as of FEB 28, 2026  (sale y / Deco steps and injection pa | Deco steps log (.xls) whose chart tab the row came from. |
| `snapshot` | nvarchar | 0% | 3 | 2026-02-28 / 2025-02-28 / 2024-02-29 | Log as-of date. |
| `metric` | nvarchar | 0% | 2 | deco_steps / injection_parts | deco_steps or injection_parts. |
| `price_band` | nvarchar | 0% | 5 | Below 1000 / All / Above 2000 / 1650 to 2000 / 1250 to 1600 | Chart band as printed ('Below 1000', '1250 to 1600', '1650 to 2000', 'Above 2000') or 'All'. |
| `year` | bigint | 0% | 4 | 2023 .. 2026 | Year of the average (each chart shows the file's sale year and the prior year). |
| `avg_value` | float | 10% | 30 | 5.20833 .. 83.8895 | Simple average per SKU. |
| `weighted_avg_value` | float | 90% | 5 | 13.9829 .. 55.9416 | LQ-weighted average (band 'All', current year only). |
| `n_skus` | bigint | 8% | 20 | 16 .. 439 | SKUs counted. |
| `target` | float | 88% | 1 | 40 .. 40 | Hallmark's target (40 average deco steps; band 'All' only). |

### `ref_metric`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `metric` | nvarchar | 0% | 6 | savings_target_dollars / cop_target / cop_all_in_2026_le / freight_multiplier / dollars_pe | Reference metric name. |
| `year` | float | 30% | 4 | 2026 .. 2029 | Year the metric applies to (NULL = all). |
| `value` | float | 10% | 8 | 0.334 .. 2.4e+006 | Metric value (fraction, $ or multiplier; see note). |
| `note` | nvarchar | 0% | 7 | Savings target path / -0.78 pt / COS % = landed cost ex-tariff x units / wholesale revenue | Metric definition / base. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `ref_precost_rate`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `rate_id` | bigint | 0% | 525 | 1 .. 525 | Row id. |
| `rate_group` | nvarchar | 0% | 30 | packaging_by_retail_box / legacy_packaging_2013 / benchmark_2016_by_retail_price / electro | deco_labor_per_step, mask_or_plate_cost, assembly_labor_per_step, trimming_per_part, molding_per_shot, die_cast, vendor_markup_option, packaging_by_retail_box, resin_usd_per_kg(_prior), resin_density, part_weight_factor, mold_cost_per_cavity, mold_cost_per_slide, mold_base_cost, molding_per_shot_by_press, cycle_time, decorative_component, metalware_component, electronics_ic, electronics_speaker, electronics_contact_or_battery, electronics_module_or_part, special_process_per_part, other_component, landed_adder, benchmark_2016_by_retail_price, legacy_* (superseded tables kept for history). |
| `item` | nvarchar | 0% | 332 | 120 ton press (calc. 80-120 t; max mold base 400x500 mm; 182 / 160 ton press (calc. 120-16 | What is priced (technique, component, resin, press size, retail box...). |
| `location` | nvarchar | 91% | 6 | Sri Lanka/Thailand/Indonesia / Vietnam / China Tier 2 / China Tier 1 / Oversea | Vendor location for labor rates: China Tier 1, China Tier 2, Sri Lanka/Thailand/Indonesia, Vietnam (NULL = all). |
| `location_code` | nvarchar | 91% | 4 | CN / LK,TH,ID / VN / LK,TH,ID,VN | COO codes the location covers (CN; LK,TH,ID; VN). |
| `value` | float | 0% | 416 | 0.004 .. 50386 | The rate (see unit). |
| `unit` | nvarchar | 0% | 23 | usd_per_unit / usd_per_piece / usd_per_kg / usd_per_step / g_per_cc | usd_per_step, usd_per_piece, usd_per_part, usd_per_kg, usd_per_shot, fraction... |
| `basis` | nvarchar | 0% | 85 | Packaging cost per unit by retail box # and insert type (201 / Superseded 2013 overseas pa | How the form applies the value. |
| `as_of` | nvarchar | 8% | 11 | 2026-03-18 / 2025-02-13 / 2013-01-01 / 2016-12-31 / 2025-01-23 | Latest 'Revisions' entry that updated this table (e.g. labor 2026-03-18, resin 2025-02-13); NULL when undated. |
| `as_of_label` | nvarchar | 0% | 20 | 2018 pkg cost matrix All / 2013 pkg cost matrix Oversea / 2016 average / Database machine  | Date label printed on the block itself (often stale, e.g. 'Updated 1/7/2020'). |
| `source_tab` | nvarchar | 0% | 3 | Data / Database / Pre-cost | Data, Database or Pre-cost. |
| `source_cell` | nvarchar | 0% | 460 | B10 / A50 / B8 / B9 / D46 | Cell the value came from. |
| `source_file` | nvarchar | 0% | 1 | Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx | Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-03-18 | Form revision date (2026-03-18, 'March 2026 Revised'). |

### `ref_sku_xref`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `raw_key` | nvarchar | 0% | 2764 | 0001QFM3911 / 0001QSB6257 / 0001QSB6259 / 0001QSB6267 / 0001QSB6269 | SKU key exactly as written in the source file. |
| `base_sku` | nvarchar | 0% | 1663 | QFM3911 / QHR1291 / QXI7114 / QXI7121 / QXI7124 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `season_year` | nvarchar | 37% | 3 | 2025 / 2026 / 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `source` | nvarchar | 0% | 6 | COP KPS PLM Data.xlsx / 2025 COS Tracker - Final 1.xlsx / 2026 COS Tracker - Final 1.xlsx  | Source workbook of the raw key. |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `ref_tracker_2027_assumption`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `key` | nvarchar | 0% | 5 | tariff_pct_scenario_low / tariff_pct / prelim_plan_note / cos_target / summary_exclusions | tariff_pct, prelim_plan_note, cos_target, summary_exclusions. |
| `item` | nvarchar | 27% | 9 | China [CN] / Average / Indonesia [ID] / India [IN] / Sri Lanka [LK] | COO for tariff_pct; ex/incl_tariff for cos_target. |
| `value` | float | 27% | 4 | 0.1 .. 0.368 | Numeric value (fraction) where applicable. |
| `note` | nvarchar | 0% | 9 | Tariff % tab (assumptions as of 2.11.2026); 2026 current 0.2 / Tariff % tab: lower-tariff  | Text as written in the tracker. |
| `coo_code` | nvarchar | 45% | 6 | VN / TH / LK / IN / ID | 2-letter country of origin from coo (LK, TH, CN, VN, ID, IN). |
| `source_file` | nvarchar | 0% | 1 | 2027 COS Tracker.xlsx | 2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-02 | Tracker summary date (2026-11-02; file saved 11/24). |

### `v_cohort_cos_explorer`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 951 | QSB6341 / QSB6404 / QSB6454 / QSB6474 / QXI7114 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `category` | nvarchar | 8% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `licensed_flag` | bigint | 0% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | Features text or 'Unknown'. |
| `coo` | nvarchar | 0% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `material` | nvarchar | 13% | 11 | Plastic / Metal / Plastic, ABS / Porcelain / Ceramic | PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage. |
| `price_band` | nvarchar | 0% | 6 | $20-30 / $30-40 / $15-20 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `carryover_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the same base SKU had units in the prior season year. |
| `dev_path` | nvarchar | 12% | 5 | 3 Digital Sample / 2 Illustrations Only / 1 Physical Sample /   / No PDD Support | PLM product development path. |
| `unit_band` | varchar | 0% | 5 | 10-20K / 20-40K / 5-10K / 40K+ / <5K | Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units). |
| `units` | bigint | 0% | 812 | 300 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `whsl_rev` | float | 0% | 952 | 1350 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `cop_dollars` | float | 0% | 968 | 0 .. 1.18996e+006 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `variable_landed` | float | 0% | 964 | 0 .. 1.10614e+006 | var_cost x units x freight, $. |
| `fixed_landed` | float | 0% | 778 | 0 .. 176641 | fixed_total x 1.0515 freight, $. |
| `tariff_amt` | float | 0% | 964 | 0 .. 226336 | Tariff $ to pay for the SKU-year. |
| `cost_plus_tariff` | float | 0% | 968 | 0 .. 1.4163e+006 | cop_dollars + tariff_amt, $. |
| `units_shipped` | bigint | 8% | 852 | 0 .. 124400 | Retail units shipped to stores (Gold Crown comp). |
| `units_sold` | bigint | 8% | 867 | 0 .. 84638 | Retail units sold season-to-date. |
| `st_pct` | float | 9% | 885 | 0 .. 4.28442 | Sell-through % = units_sold / units_shipped (fraction). 2026 is partial (through 10/24). |
| `season_complete` | bigint | 8% | 2 | 0 .. 1 | 1 = full season (2025), 0 = in progress (2026). Don't compare ST across without saying so. |
| `photo_form_factor` | nvarchar | 8% | 9 | figural_character / figural_object_vehicle / scene_diorama / multi_piece_set / frame_photo | From photo_sku_year.form_factor: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory. |
| `photo_silhouette_complexity` | bigint | 8% | 5 | 1 .. 5 | From photo_sku_year.silhouette_complexity: 1 closed simple shape .. 5 many protrusions/thin parts. |
| `photo_deco_color_count` | nvarchar | 8% | 4 | 7-10 / 4-6 / 11+ / 1-3 | From photo_sku_year.deco_color_count: distinct deco colors band 1-3, 4-6, 7-10, 11+. Tracks paint-mask $. |
| `photo_deco_techniques` | nvarchar | 8% | 91 | mold_in_color,masked_detail,tampo_print / masked_detail,tampo_print / spray,masked_detail, | From photo_sku_year.deco_techniques: comma list (mold_in_color, spray, masked_detail, tampo_print, decal, glitter, metallic_foil, wash_antique, flocking, clear_part). |
| `photo_part_count_est` | nvarchar | 8% | 4 | 7+ / 4-6 / 2-3 / 1 | From photo_sku_year.part_count_est: separately molded parts band 1, 2-3, 4-6, 7+. Tracks mold $. |
| `photo_magic_visible` | bigint | 8% | 2 | 0 .. 1 | From photo_sku_year.magic_visible_any: 1 if any magic cue visible. |
| `photo_story_moment` | nvarchar | 8% | 6 | character_portrait / iconic_scene / icon_only / tradition_milestone / personalization | From photo_sku_year.story_moment: icon_only, character_portrait, iconic_scene, tradition_milestone, humor, personalization. |
| `photo_display_readability` | bigint | 8% | 3 | 3 .. 5 | From photo_sku_year.display_readability: 1-5 silhouette legibility at tree distance (displayworthiness proxy). |
| `photo_confidence` | float | 8% | 21 | 0.75 .. 0.95 | From photo_sku_year.confidence: model confidence 0-1 (mean 0.87). |
| `thumb_256` | nvarchar | 8% | 889 | 256/2025/QDB2455.webp / 256/2025/LPR3735.webp / 256/2025/LPR3732.webp / 256/2025/LPR3725.w | Blob path in container 'thumbs' of the 256 px WebP thumbnail (display only). |

### `v_coo_vendor_compare`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 951 | QSB6341 / QSB6404 / QSB6454 / QSB6474 / QXI7114 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `coo` | nvarchar | 1% | 7 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `supplier_code` | nvarchar | 52% | 22 | MN / FF / RS / JT / HX | Supplier code (2025 sales file only; 22 codes). NULL for 2026. |
| `sourcing_config` | nvarchar | 12% | 2 | 001 : Primary / 002 : FF | PLM sourcing configuration name (vendor setup). |
| `price_band` | nvarchar | 0% | 6 | $20-30 / $30-40 / $15-20 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | Features text or 'Unknown'. |
| `magic_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `licensed_flag` | bigint | 0% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `material` | nvarchar | 13% | 11 | Plastic / Metal / Plastic, ABS / Porcelain / Ceramic | PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage. |
| `units` | bigint | 0% | 812 | 300 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `whsl_rev` | float | 0% | 952 | 1350 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `var_cost` | float | 0% | 478 | 0 .. 38.54 | Variable product cost per unit (best cost, excludes fixed), $. |
| `fixed_pp` | float | 0% | 871 | 0 .. 151.882 | Fixed cost per piece = fixed_total / units, $. |
| `landed` | float | 0% | 958 | 0 .. 198.104 | Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $. |
| `tariff_pct` | float | 0% | 3 | 0.18 .. 0.2 | Tariff rate (fraction). |
| `variable_cos` | float | 0% | 842 | 0 .. 1.12698 | Per-unit variable / fixed cost incl. freight over wholesale (fraction). |
| `fixed_cos` | float | 0% | 872 | 0 .. 2.00898 | Per-unit variable / fixed cost incl. freight over wholesale (fraction). |
| `cos_ex_tariff` | float | 0% | 964 | 0 .. 2.49204 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `cos_incl_tariff` | float | 0% | 966 | 0 .. 2.96603 | Row-level COS % incl. tariff (fraction). Aggregate as SUM(cost_plus_tariff)/SUM(whsl_rev). |

### `v_deco_build_explorer`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 951 | QSB6341 / QSB6404 / QSB6454 / QSB6474 / QXI7114 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `category` | nvarchar | 8% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `licensed_flag` | bigint | 0% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | Features text or 'Unknown'. |
| `coo` | nvarchar | 0% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `material` | nvarchar | 13% | 11 | Plastic / Metal / Plastic, ABS / Porcelain / Ceramic | PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage. |
| `price_band` | nvarchar | 0% | 6 | $20-30 / $30-40 / $15-20 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `carryover_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the same base SKU had units in the prior season year. |
| `dev_path` | nvarchar | 12% | 5 | 3 Digital Sample / 2 Illustrations Only / 1 Physical Sample /   / No PDD Support | PLM product development path. |
| `unit_band` | varchar | 0% | 5 | 10-20K / 20-40K / 5-10K / 40K+ / <5K | Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units). |
| `p_series` | bigint | 0% | 2 | 0 .. 1 | 1 when the sales file flags the SKU as part of a series (dim_sku_attribute), else 0. |
| `units` | bigint | 0% | 812 | 300 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `whsl_rev` | float | 0% | 952 | 1350 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `cop_dollars` | float | 0% | 968 | 0 .. 1.18996e+006 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `variable_landed` | float | 0% | 964 | 0 .. 1.10614e+006 | var_cost x units x freight, $. |
| `fixed_landed` | float | 0% | 778 | 0 .. 176641 | fixed_total x 1.0515 freight, $. |
| `has_deco_quote` | int | 0% | 2 | 0 .. 1 | 1 when the SKU-year has a latest quote in fact_deco_quote (~83% of 2025 / ~78% of 2026 revenue). Quote-based measures are NULL otherwise; the Sizer adds has_deco_quote = 1 to both groups for quote measures. |
| `vendor` | nvarchar | 23% | 9 | Mona / Forward Freeland / Right Source MFG LTD. / Jetta / Minimax | Quoting vendor from the deco-steps log (Mona = Sri Lanka, Forward Freeland = Thailand, Jetta / Apex / Minimax / Success = China, Right Source = Vietnam + China, Handsome / Wan Ho = Indonesia). |
| `vendor_code` | nvarchar | 23% | 9 | MN / FF / RS / JT / MM | Vendor code (= fact_sales_season.supplier_code: MN, FF, JT, AP, MM, SUC, RS, HS, WH). |
| `price_band_hk` | nvarchar | 23% | 4 | Above 2000 / 1650 to 2000 / 1250 to 1600 / Below 1000 | H.K.'s retail price band label from the deco log (Hallmark's KPI chart bands). |
| `deco_steps` | bigint | 23% | 140 | 0 .. 365 | Total deco steps per piece on the latest quote. |
| `deco_steps_nonstd` | bigint | 23% | 44 | 0 .. 235 | Non-standard deco steps per piece. |
| `n_injection_parts` | bigint | 23% | 60 | 1 .. 130 | Injection-molded parts per piece (build complexity). |
| `n_molds` | bigint | 23% | 13 | 0 .. 13 | Molds quoted. |
| `assy_steps` | bigint | 23% | 70 | 0 .. 135 | Assembly steps per piece. |
| `ohp_pct` | float | 23% | 396 | 0.0684274 .. 0.251878 | Vendor overhead and profit on total basic cost (fraction). |
| `deco_rate` | float | 23% | 352 | 0.0115842 .. 0.0850427 | All-in deco $ per step on the quote (paint + labor). Flat per vendor; a vendor tariff, not a complexity measure. |
| `step_band` | varchar | 23% | 7 | <30 / 30-39 / 40-49 / 50-64 / 65-79 | deco_steps band: <30, 30-39, 40-49, 50-64, 65-79, 80-119, 120+. |
| `parts_band` | varchar | 23% | 5 | 6-10 / 11-15 / 21+ / 16-20 / <6 | n_injection_parts band: <6, 6-10, 11-15, 16-20, 21+. |
| `deco_step_units` | float | 23% | 745 | 0 .. 1.58957e+007 | deco_steps x booked units (denominator for deco $ per step). |
| `part_units` | float | 23% | 710 | 5000 .. 4.20768e+006 | n_injection_parts x booked units. |
| `deco_landed` | float | 23% | 749 | 257.407 .. 275522 | Quoted deco $ per piece x booked units x freight, $ (quote rate, booked volume; rule D1). |
| `paint_landed` | float | 23% | 679 | 0 .. 105300 | Quoted paint $ per piece x booked units x freight, $. |
| `deco_labor_landed` | float | 23% | 735 | 0 .. 195275 | Quoted deco labor $ per piece x booked units x freight, $. |
| `assy_landed` | float | 23% | 747 | 178.671 .. 122694 | Quoted assembly labor $ per piece x booked units x freight, $. |
| `molding_landed` | float | 23% | 750 | 158.684 .. 154746 | Quoted resin + molding + trimming $ per piece x booked units x freight, $ (NULL without a quote). |
| `components_landed` | float | 23% | 740 | 172.614 .. 283851 | Quoted components + PCBA + PCBA assembly $ per piece x booked units x freight, $ (NULL without a quote). |
| `quote_pkg_landed` | float | 23% | 747 | 199.869 .. 72381.3 | Quoted packaging $ per piece x booked units x freight, $. |
| `quote_ohp_landed` | float | 23% | 749 | 204.714 .. 121736 | Quoted overhead and profit $ per piece (vendor unit cost - total basic) x booked units x freight, $. |
| `quote_var_landed` | float | 23% | 750 | 1223.44 .. 1.00569e+006 | Quoted vendor unit cost + packaging x booked units x freight, $ (compare with variable_landed: quote vs booked). |
| `quote_ties_booked` | int | 23% | 2 | 0 .. 1 | 1 when quoted unit cost + packaging is within 10% of the tracker var_cost; 0 when the quote and booked cost diverge. |
| `has_plm_line` | int | 0% | 2 | 0 .. 1 | 1 when the SKU-year is on the PLM line sheet (fact_plm_line, line-sheet year). |
| `volume_in3` | float | 8% | 818 | 0.125 .. 1044 | PLM product volume (W x H x D, in3). NULL when any dimension is outside 0.1-12.5 in (a few rows are in mm). |
| `volume_band` | varchar | 8% | 5 | 15-30 / 8-15 / <8 / 30-60 / 60+ | volume_in3 band: <8, 8-15, 15-30, 30-60, 60+. |
| `weight_oz` | float | 8% | 377 | 0.03 .. 42.3 | PLM net weight, oz (NULL when 0 or missing). |
| `fx_mold_landed` | float | 8% | 343 | 0 .. 130854 | PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $. |
| `fx_paint_mask_landed` | float | 8% | 411 | 0 .. 24500 | PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $. |
| `fx_sample_landed` | float | 8% | 71 | 0 .. 7010.35 | PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $. |
| `fx_working_model_landed` | float | 8% | 48 | 0 .. 8492.97 | PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $. |
| `fx_mold_handling_landed` | float | 8% | 7 | 0 .. 7886.25 | PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $. |
| `fx_other_landed` | float | 8% | 26 | 0 .. 12186.9 | PLM fixed_other + fixed_unslotted (the part beyond the 4 PLM slots) x freight, $. |
| `units_shipped` | bigint | 8% | 852 | 0 .. 124400 | Retail units shipped to stores (Gold Crown comp). |
| `units_sold` | bigint | 8% | 867 | 0 .. 84638 | Retail units sold season-to-date. |
| `st_pct` | float | 9% | 885 | 0 .. 4.28442 | Sell-through % = units_sold / units_shipped (fraction). 2026 is partial (through 10/24). |
| `season_complete` | bigint | 8% | 2 | 0 .. 1 | 1 = full season (2025), 0 = in progress (2026). Don't compare ST across without saying so. |
| `photo_form_factor` | nvarchar | 8% | 9 | figural_character / figural_object_vehicle / scene_diorama / multi_piece_set / frame_photo | From photo_sku_year.form_factor: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory. |
| `assy_step_units` | float | 23% | 669 | 0 .. 1.05192e+007 | assy_steps x booked units (denominator for assembly $ per step; Sizer measure assy_per_step). |
| `quote_basic_landed` | float | 23% | 750 | 818.858 .. 811571 | Quoted total basic cost (before OH & profit) x booked units x freight, $ (denominator for the OH&P markup; Sizer measure ohp_rate). |

### `v_fixed_cost_amortization`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 3 | 2025 .. 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 1354 | QXI1233 / QSB6454 / QXI7124 / QXI8205 / QXI8202 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `design_desc` | nvarchar | 30% | 902 | 0 / Baby's First Christmas / A Year of Disney Magic
Disney Mickey Mouse / Aang
Avatar: The | Product description / name. |
| `licensed_flag` | bigint | 2% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 2% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 13 | Not Required / Lights and Sound / Sound / Light / Unknown | Features text or 'Unknown'. |
| `coo` | nvarchar | 3% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `material` | nvarchar | 12% | 14 | Plastic / Metal / Plastic, ABS / Porcelain / Wood | PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage. |
| `carryover_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the same base SKU had units in the prior season year. |
| `dev_path` | nvarchar | 11% | 6 | 3 Digital Sample / 2 Illustrations Only / 1 Physical Sample /   / No PDD Support | PLM product development path. |
| `revenue_basis` | varchar | 0% | 2 | tracker / msrp_x_0.5_proxy | 'tracker' (booked) or 'msrp_x_0.5_proxy' (2027). |
| `units` | bigint | 0% | 1019 | 300 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `whsl_rev` | float | 0% | 1321 | 1350 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `fixed_total` | float | 0% | 1095 | 0 .. 167990 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `fixed_pp` | float | 0% | 1222 | 0 .. 151.882 | Fixed cost per piece = fixed_total / units, $. |
| `fixed_landed` | float | 0% | 1095 | 0 .. 176641 | fixed_total x 1.0515 freight, $. |
| `fixed_cos_share` | float | 0% | 1224 | 0 .. 2.00898 | Fixed landed $ / wholesale revenue (fraction = COS points / 100). |
| `fixed_share_landed` | float | 2% | 1224 | 0 .. 0.806159 | Fixed per piece incl. freight / landed per unit (fraction). |
| `landed` | float | 0% | 1334 | 0 .. 198.104 | Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $. |
| `cos_ex_tariff` | float | 0% | 1343 | 0 .. 2.49204 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `unit_band` | varchar | 0% | 5 | 10-20K / 20-40K / 5-10K / 40K+ / <5K | Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units). |
| `exposure_if_qty_cut_10pct` | float | 0% | 1095 | 0 .. 19626.8 | Extra fixed $ per unit-load if quantity fell 10%: fixed_landed x (1/0.9 - 1). |
| `fx_mold` | float | 18% | 433 | 0 .. 128000 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `fx_mold_handling` | float | 18% | 11 | 0 .. 11113 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `fx_paint_mask` | float | 18% | 503 | 0 .. 23300 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `fx_sample` | float | 18% | 84 | 0 .. 6667 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `fx_working_model` | float | 18% | 57 | 0 .. 8077 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `fx_other` | float | 18% | 7 | 0 .. 900 | Fixed-cost component $ (from fact_fixed_cost_component). |
| `source_file` | nvarchar | 0% | 3 | 2025 COS Tracker - Final 1.xlsx / 2026 COS Tracker - Final 1.xlsx / 2027 Qty COS 9.28.26 1 | Hallmark workbook the row came from (lineage). |

### `v_qty_change_exposure`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 407 | QDB2520 / QDB2519 / QDB2518 / LPR3707 / LPR3699 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `design_desc` | nvarchar | 100% | 0 |  | Product description / name. |
| `licensed_flag` | bigint | 8% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 8% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Unknown / Lights and Sound / Sound / Light | Features text or 'Unknown'. |
| `coo` | nvarchar | 9% | 6 | Sri Lanka [LK] / Thailand [TH] / Vietnam VNM [VN] / China [CN] /   | Country of origin (tracker, falling back to PLM). |
| `msrp` | float | 0% | 44 | 9.99 .. 199.99 | Retail price (MSRP), $. |
| `qty_cost_sheet` | bigint | 0% | 350 | 0 .. 120000 | Quantity assumed on the cost sheet (initial planning assumption). |
| `qty_latest` | bigint | 0% | 322 | 2592 .. 119232 | Latest synced 2027 quantity (colorway). |
| `qty_change` | bigint | 0% | 384 | -34072 .. 85924 | qty_latest - qty_cost_sheet. |
| `qty_change_pct` | float | 7% | 361 | -0.53877 .. 1.41676 | Quantity change % vs cost sheet (fraction; -0.10 = 10% cut). |
| `qty_band` | nvarchar | 0% | 6 | Stable (+/-10%) / Decrease 10-40% / #DIV/0! / Increase 10-40% / Decrease >40% | Workbook quantity-change band label. |
| `qty_drop_gt10_flag` | int | 0% | 2 | 0 .. 1 | 1 when qty_change_pct < -0.10. |
| `fixed_total` | float | 0% | 345 | 0 .. 148135 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `var_cost` | float | 0% | 254 | 0 .. 35.21 | Variable product cost per unit (best cost, excludes fixed), $. |
| `target_cost` | float | 0% | 266 | 1.5588 .. 49.9975 | Per-unit cost at each gate excluding freight/fixed, $ (2027 table: target and pre-cost per unit). |
| `pre_cost` | float | 0% | 267 | 0 .. 63.58 | Per-unit cost at each gate excluding freight/fixed, $ (2027 table: target and pre-cost per unit). |
| `fob_plm` | float | 0% | 380 | 0 .. 52.2995 | PLM FOB cost per unit, $ (2027 table: FOB per PLM cost sheet). |
| `fob_actual` | float | 0% | 380 | 0 .. 52.2995 | Actual FOB per unit (calculated), $. |
| `landed_plm` | float | 0% | 380 | 0 .. 54.993 | Landed per unit at the PLM cost sheet, $. |
| `landed_actual` | float | 0% | 380 | 0 .. 54.993 | Actual landed per unit (calculated), $. |
| `exposure_landed_diff_total` | float | 0% | 339 | -16818.2 .. 59180 | = landed_diff_total; sum where qty_drop_gt10_flag = 1 is R1. |
| `exposure_fixed_amortization` | float | 7% | 339 | -16818.2 .. 59180 | Pure fixed-cost amortization effect: fixed_total x (1 - qty_latest/qty_cost_sheet) x 1.0515. |
| `pre_cost_over_target_flag` | int | 0% | 2 | 0 .. 1 | 1 when pre_cost > 0 and pre_cost > target_cost (R2 = 94). |
| `ml_cost_impact` | float | 0% | 380 | -316482 .. 80642.1 | Estimated model-line cost impact, $ (workbook). |
| `up_to_80_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when the SKU is in the set driving 80% of positive exposure. |
| `target_cos` | float | 0% | 45 | 0.17 .. 0.82 | Target COS % (fraction). |
| `actual_landed_cos` | float | 0% | 380 | 0 .. 0.745511 | Actual landed COS (fraction). |
| `creative_status` | nvarchar | 74% | 10 | Tech Pack Ready / Design Approved / Conditional Design Approved / Concept Approved / Pre-P | 2027 creative / sourcing status at snapshot. |
| `sourcing_status` | nvarchar | 16% | 21 | Final DA Sample Received by KC / 1st sample changes required / 1st sample received by KC / | 2027 creative / sourcing status at snapshot. |
| `source_file` | nvarchar | 0% | 1 | 2027 Qty COS 9.28.26 1.xlsx | Hallmark workbook the row came from (lineage). |
| `snapshot` | nvarchar | 0% | 1 | 2026-09-28 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `v_sell_through_by_attribute`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 890 | QFM3911 / QHR1291 / QSB6257 / QSB6259 / QSB6267 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `design_desc` | nvarchar | 1% | 840 | 0 / Brass Ornament Hooks / Gold Ornament Stand / Keepsake Power Cord / Miniature Brass Orn | Product description / name. |
| `category` | nvarchar | 0% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `sub_category` | nvarchar | 0% | 31 | Disney / Warner Brothers / Holiday Series / Sci-Fi / Kids | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `licensed_flag` | bigint | 0% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 1% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | Features text or 'Unknown'. |
| `coo` | nvarchar | 1% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `price_band` | nvarchar | 1% | 6 | $20-30 / $30-40 / $15-20 / $40-60 / <$15 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `licensor` | nvarchar | 0% | 56 | Non-Licensed / Disney / Warner Brothers / Lucasfilm / Peanuts | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `property` | nvarchar | 0% | 248 | Non-Licensed / 1014:Peanuts - Characters:TBD / 0431:WB - Harry Potter Movie II Ý12326¨:TBD | Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property. |
| `p_magic` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'magic' (0/1). |
| `p_premium` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'premium' (0/1). |
| `p_miniature` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'miniature' (0/1). |
| `p_series` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'series' (0/1). |
| `p_licensed` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'licensed' (0/1). |
| `p_new_property` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'new_property' (0/1). |
| `p_first_in_series` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'first_in_series' (0/1). |
| `p_storytellers` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'storytellers' (0/1). |
| `p_power_cord` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'power_cord' (0/1). |
| `p_limited_qty` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'limited_qty' (0/1). |
| `p_core` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'core' (0/1). |
| `p_repaint` | bigint | 0% | 2 | 0 .. 1 | Sales-file pillar flag 'repaint' (0/1). |
| `units_shipped` | bigint | 0% | 866 | 0 .. 124400 | Retail units shipped to stores (Gold Crown comp). |
| `units_sold` | bigint | 0% | 883 | 0 .. 84638 | Retail units sold season-to-date. |
| `dollars_sold` | float | 0% | 904 | 0 .. 1.90848e+006 | Retail $ sold season-to-date. |
| `st_pct` | float | 1% | 899 | 0 .. 4.28442 | Sell-through % = units_sold / units_shipped (fraction). 2026 is partial (through 10/24). |
| `dollars_per_store` | float | 0% | 904 | 0 .. 2718.14 | Per-store productivity season-to-date. |
| `units_per_store` | float | 0% | 902 | 0 .. 98.0742 | Per-store productivity season-to-date. |
| `sites_selling` | bigint | 0% | 210 | 0 .. 863 | Number of stores with sales / with shipments. |
| `sites_shipping` | bigint | 0% | 126 | 0 .. 864 | Number of stores with sales / with shipments. |
| `season_complete` | bigint | 0% | 2 | 0 .. 1 | 1 = full season (2025), 0 = in progress (2026). Don't compare ST across without saying so. |
| `as_of_date` | nvarchar | 0% | 2 | 2025-12-24 / 2026-10-24 | Sales file as-of date (2025-12-24 full season; 2026-10-24 partial). |
| `units_booked` | bigint | 1% | 763 | 0 .. 170496 | Booked wholesale units from fact_sku_cost. |
| `whsl_rev` | float | 1% | 879 | 0 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `cop_dollars` | float | 1% | 889 | 0 .. 1.18996e+006 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `cos_ex_tariff` | float | 1% | 886 | 0 .. 2.49204 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `fixed_total` | float | 1% | 738 | 0 .. 167990 | Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit. |
| `unit_band` | varchar | 0% | 6 | 10-20K / 20-40K / 5-10K / 40K+ / none | Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units). |
| `photo_form_factor` | nvarchar | 4% | 9 | figural_character / figural_object_vehicle / scene_diorama / multi_piece_set / frame_photo | From photo_sku_year.form_factor: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory. |
| `photo_silhouette_complexity` | bigint | 4% | 5 | 1 .. 5 | From photo_sku_year.silhouette_complexity: 1 closed simple shape .. 5 many protrusions/thin parts. |
| `photo_deco_color_count` | nvarchar | 4% | 4 | 7-10 / 4-6 / 11+ / 1-3 | From photo_sku_year.deco_color_count: distinct deco colors band 1-3, 4-6, 7-10, 11+. Tracks paint-mask $. |
| `photo_deco_techniques` | nvarchar | 4% | 91 | mold_in_color,masked_detail,tampo_print / masked_detail,tampo_print / spray,masked_detail, | From photo_sku_year.deco_techniques: comma list (mold_in_color, spray, masked_detail, tampo_print, decal, glitter, metallic_foil, wash_antique, flocking, clear_part). |
| `photo_part_count_est` | nvarchar | 4% | 4 | 7+ / 4-6 / 2-3 / 1 | From photo_sku_year.part_count_est: separately molded parts band 1, 2-3, 4-6, 7+. Tracks mold $. |
| `photo_magic_visible` | bigint | 4% | 2 | 0 .. 1 | From photo_sku_year.magic_visible_any: 1 if any magic cue visible. |
| `photo_story_moment` | nvarchar | 4% | 6 | character_portrait / iconic_scene / icon_only / tradition_milestone / humor | From photo_sku_year.story_moment: icon_only, character_portrait, iconic_scene, tradition_milestone, humor, personalization. |
| `photo_display_readability` | bigint | 4% | 4 | 2 .. 5 | From photo_sku_year.display_readability: 1-5 silhouette legibility at tree distance (displayworthiness proxy). |
| `photo_confidence` | float | 4% | 23 | 0.75 .. 0.97 | From photo_sku_year.confidence: model confidence 0-1 (mean 0.87). |
| `thumb_256` | nvarchar | 4% | 875 | 256/2025/QFM3911.webp / 256/2025/LPR3735.webp / 256/2025/LPR3732.webp / 256/2025/LPR3725.w | Blob path in container 'thumbs' of the 256 px WebP thumbnail (display only). |
| `source_file` | nvarchar | 0% | 2 | SKU Sales 2025 Full Season through 12.24.25.xlsx / HOLIDAY 2026 - KEEPSAKES through 10.24. | Hallmark workbook the row came from (lineage). |

### `v_sku_cost_2027`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 1 | 2027 .. 2027 | Sell year 2027. Join on (base_sku, season_year). |
| `base_sku` | nvarchar | 0% | 430 | QDB2518 / LPR3707 / LPR3699 / LPR3697 / LPR3689 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `cos_category` | nvarchar | 0% | 34 | Disney / Warner Brothers / Holiday Series / Pop Culture / Sci-Fi | Hallmark COS category the merchants plan by (Disney, Holiday Series, Warner Brothers, Club Membership, Vault...). Filled on the 2027 tracker (the 2025/26 trackers' column is broken, rule C1). |
| `line_planning_category` | nvarchar | 100% | 0 |  | Line-planning category from the COS tracker. |
| `merchant` | nvarchar | 0% | 3 | Tara Adams / Becca Ayre / McKenzie Orman | Merchant responsible for the SKU. |
| `coo` | nvarchar | 8% | 6 | Sri Lanka [LK] / Thailand [TH] / Vietnam VNM [VN] / China [CN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `coo_code` | nvarchar | 8% | 6 | LK / TH / VN / CN / ID | 2-letter country of origin from coo (LK, TH, CN, VN, ID, IN). |
| `price_band` | nvarchar | 1% | 6 | $20-30 / $15-20 / $30-40 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `unit_band` | varchar | 0% | 5 | 10-20K / 20-40K / 40K+ / 5-10K / <5K | Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units). |
| `units` | bigint | 0% | 344 | 432 .. 142300 | Planned 2027 units (August authorized life qty, all retailers). |
| `whsl_rev` | float | 0% | 419 | 2995 .. 1.75367e+006 | Planned wholesale revenue, $ = wholesale x units. |
| `cop_dollars` | float | 0% | 430 | 1497.5 .. 945940 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `variable_landed` | float | 0% | 427 | 1574.62 .. 857311 | var_cost x units x freight, $. |
| `fixed_landed` | float | 0% | 354 | 0 .. 155764 | fixed_total x 1.0515 freight, $. |
| `tariff_amt` | float | 0% | 430 | 299.5 .. 179922 | Tariff $ to pay for the SKU-year. |
| `cost_plus_tariff` | float | 0% | 430 | 1797 .. 1.12586e+006 | cop_dollars + tariff_amt, $. |
| `target_cost_landed` | float | 0% | 278 | 0.3992 .. 49.9975 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost on 363/363), $ (0 = gate not reached). |
| `pre_cost_landed` | float | 0% | 272 | 0 .. 55.52 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost on 363/363), $ (0 = gate not reached). |
| `final_cost_landed` | float | 0% | 259 | 0 .. 32.04 | Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on 391/391 final-costed SKUs; excludes fixed and freight), $. NOT landed despite the name: compare landed (= cop_dollars / units) with target_cost_landed (rule PG1). 0 = not final-costed. |
| `cost_status` | nvarchar | 0% | 3 | FINAL COST / TARGET COST / PRE-COST | Costing phase: FINAL COST, PRE-COST, TARGET COST / concept. |

### `v_sku_cost_waterfall`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 2 | 2025 .. 2026 | Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year. |
| `base_sku` | nvarchar | 0% | 951 | QSB6341 / QSB6404 / QSB6454 / QSB6474 / QXI7114 | Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year. |
| `design_desc` | nvarchar | 0% | 902 | 0 / Baby's First Christmas / A Year of Disney Magic
Disney Mickey Mouse / Aang
Avatar: The | Product description / name. |
| `brand` | nvarchar | 0% | 1 | Keepsakes | Always 'Keepsakes'. Hallmark Ornaments (HO) is a separate brand and is not in this database. |
| `category` | nvarchar | 8% | 31 | Holiday / Classic Characters / Pop Culture / Kids / Sci-Fi | Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS. |
| `licensed_flag` | bigint | 0% | 2 | 0 .. 1 | 1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26. |
| `magic_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic. |
| `feature_group` | nvarchar | 0% | 11 | Not Required / Lights and Sound / Sound / Light / Tech Interactive | Features text or 'Unknown'. |
| `coo` | nvarchar | 0% | 8 | Sri Lanka [LK] / Thailand [TH] / China [CN] / Vietnam VNM [VN] / Indonesia [ID] | Country of origin (tracker, falling back to PLM). |
| `price_band` | nvarchar | 0% | 6 | $20-30 / $30-40 / $15-20 / <$15 / $40-60 | MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+. |
| `msrp` | float | 0% | 73 | 0 .. 219 | Retail price (MSRP), $. |
| `wholesale` | float | 0% | 76 | 2 .. 199.99 | Wholesale price per unit, $ (= MSRP x 0.5 in the trackers). |
| `units` | bigint | 0% | 812 | 300 .. 170496 | Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity. |
| `whsl_rev` | float | 0% | 952 | 1350 .. 2.73296e+006 | Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %. |
| `target_cost_landed` | float | 0% | 488 | 0 .. 52.7968 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost), $. 0 = gate not reached. |
| `pre_cost_landed` | float | 0% | 482 | 0 .. 46.66 | Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost), $. 0 = gate not reached. |
| `final_cost_landed` | float | 0% | 473 | 0 .. 38.54 | Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on every row; excludes fixed cost and freight), $. NOT landed despite the name: never compare it with target_cost_landed / pre_cost_landed; compare landed (per unit) instead (rule PG1). 0 = not final-costed. |
| `var_cost` | float | 0% | 478 | 0 .. 38.54 | Variable product cost per unit (best cost, excludes fixed), $. |
| `fixed_pp` | float | 0% | 871 | 0 .. 151.882 | Fixed cost per piece = fixed_total / units, $. |
| `freight_rate` | float | 0% | 1 | 1.0515 .. 1.0515 | Freight multiplier, 1.0515 on every row. |
| `landed` | float | 0% | 958 | 0 .. 198.104 | Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $. |
| `tariff_pct` | float | 0% | 3 | 0.18 .. 0.2 | Tariff rate (fraction). |
| `tariff_amt` | float | 0% | 964 | 0 .. 226336 | Tariff $ to pay for the SKU-year. |
| `cop_dollars` | float | 0% | 968 | 0 .. 1.18996e+006 | Cost of product $ = landed x units. Numerator of COS % ex-tariff. |
| `cos_ex_tariff` | float | 0% | 964 | 0 .. 2.49204 | Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG. |
| `cos_incl_tariff` | float | 0% | 966 | 0 .. 2.96603 | Row-level COS % incl. tariff (fraction). Aggregate as SUM(cost_plus_tariff)/SUM(whsl_rev). |
| `landed_vs_target_pp` | float | 0% | 958 | -22.4532 .. 155.177 | Landed minus target landed per unit, $. |
| `over_target_flag` | int | 0% | 2 | 0 .. 1 | 1 when landed > target landed. |
| `cost_status` | nvarchar | 0% | 3 | FINAL COST / TARGET COST / PRE-COST | Tracker cost status (e.g. final, pre-cost). |
| `source_file` | nvarchar | 0% | 2 | 2025 COS Tracker - Final 1.xlsx / 2026 COS Tracker - Final 1.xlsx | Hallmark workbook the row came from (lineage). |
| `snapshot` | nvarchar | 0% | 1 | 2026-11-19 | Date of the data snapshot this row came from (ETL run / source as-of). |

### `v_sku_magic_tier`

| Column | Type | Null % | Distinct | Range / top values | Description |
|---|---|---|---|---|---|
| `season_year` | bigint | 0% | 3 | 2025 .. 2027 | Line-sheet (sell) year the row is on: 2025, 2026 or 2027. Carryovers sit on the year they are sold, unlike dim_sku_year / fact_fixed_cost_component which key PLM on original_sell_year (rule P1). |
| `base_sku` | nvarchar | 0% | 1546 | QGO0000 / QHE1883 / QHE1913 / QHE1924 / QHE1925 | Canonical 7-char SKU. Unique within a line-sheet year. |
| `in_sell_year_scope` | bigint | 0% | 2 | 0 .. 1 | 1 when the SKU is on Hallmark's 'Cleaned up' tab for the year. 2025/2026: original_sell_year = season_year (drops carryovers and Amazon sell-off SKUs); 2027: all 492 rows incl. 64 carryovers (rule P2). |
| `features` | nvarchar | 0% | 13 | Not Required / Lights and Sound / Sound / Personalization / Light | PLM features ('Not Required' = no magic; else light, sound, motion...). |
| `magic_tier` | nvarchar | 0% | 16 | none / sound / personalization / sound+light / light | Magic tier for like-for-like comparison (rule MG1): none / personalization / light_grommet / remote_accessory / non_tech_interactive (rank 0); light, sound, motion (1); sound+light, sound+motion, light+motion (2); sound+light+motion (3); interactive, recordable (4); storyteller, linked_interactive (5). |
| `magic_tier_rank` | bigint | 0% | 6 | 0 .. 5 | 0-5 order of magic_tier (more electronics = higher). Compare SKUs within the same tier, never 'magic vs non-magic' alone. |
| `magic_light` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `magic_sound` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `magic_motion` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM Features include light / sound / motion (Light Grommet is not light). |
| `storyteller_flag` | bigint | 0% | 2 | 0 .. 1 | 1 for the Storytellers line: item story starts 'Storytellers.' or the name says Storyteller (2.4GHz radio module, $1.60 on the Pre-Cost rate card). 10 of them are coded only 'Lights and Sound' in PLM Features. |
| `radio_link_flag` | bigint | 0% | 2 | 0 .. 1 | 1 for ornaments that link to others in their collection: storyteller + linked_interactive (Haunted Mansion, Pirates: 'Add other ... Collection ornaments' to unlock combined performances). Matches Hallmark's own sales pillar 'STORYTELLERS (orn only)' on 36/36 SKU-years, which counts these collections as storytellers too. |
| `power_cord_flag` | bigint | 0% | 2 | 0 .. 1 | 1 when PLM power source is the KPSK Power Cord. |
| `power_source` | nvarchar | 1% | 7 | Not Required / Battery / KPSK Power Cord (with adapter DC 5 volt 2.5A) / Adapter DC 5 volt | PLM power source. |
| `battery_size` | nvarchar | 5% | 5 | Not Required / LR44 / AAA / LR41 / AA | PLM battery size. |
| `n_batteries` | bigint | 5% | 4 | 0 .. 3 | PLM number of batteries. |
