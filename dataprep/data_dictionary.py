"""Data dictionary for agent exploration: what each table/view/column means, its grain, and the traps.

Writes three tables into Azure SQL (readable by both roles) and a Markdown copy:
  meta_table   (object_name, object_type, tier, grain, primary_key, row_count, description)
  meta_column  (object_name, column_name, data_type, description, null_pct, distinct_count, min_value, max_value, sample_values)
  meta_rule    (rule_id, applies_to, rule, why)
  -> dataprep\\DATA_DICTIONARY.md, Blob curated/v1/DATA_DICTIONARY.md

  python dataprep\\data_dictionary.py
Stats are computed live from SQL, so rerun after any reload. Fails if any column lacks a description.
"""
import os, sys, datetime
sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L

HERE = os.path.dirname(__file__)

TABLES = {
    # name: (tier, grain, key, description)
    "dim_sku_year": ("explore", "one row per base SKU x season year (2025-2027, plus PLM-only years)", "base_sku, season_year",
                     "Conformed SKU dimension: merchandising, PLM and line-sheet attributes merged from all workbooks. Join everything on (base_sku, season_year)."),
    "fact_sku_cost": ("explore", "one row per base SKU x season year (2025, 2026 COS trackers)", "base_sku, season_year",
                      "Booked cost and wholesale revenue per SKU from the COS trackers: target/pre/final cost, variable + fixed cost, freight, landed, tariff, COS."),
    "fact_fixed_cost_component": ("explore", "one row per base SKU x season year x fixed-cost slot (PLM Fixed Cost 1-4)", "base_sku, season_year, slot",
                                  "One-time (fixed) cost components from PLM: mold, mold handling, paint mask, samples, working model, other."),
    "fact_qty_2027": ("explore", "one row per base SKU (2027 core line, snapshot 2026-09-28)", "base_sku",
                      "2027 quantity / cost workbook: cost-sheet vs latest quantity, fixed and variable cost, pre-cost vs target, landed cost diff and its $ exposure."),
    "fact_sales_season": ("explore", "one row per base SKU x season year (2025 full season; 2026 through 10/24)", "base_sku, season_year",
                          "Retail sell-through (Gold Crown, comp stores) per SKU: units shipped/sold, $ sold, ST %, per-store productivity."),
    "dim_sku_attribute": ("explore", "one row per base SKU x season year x attribute", "base_sku, season_year, attribute",
                          "Merchandising pillar flags from the sales files (magic, premium, miniature, series, licensed, first_in_series, repaint...), value 0/1."),
    "photo_attributes": ("explore", "one row per product photo file (944 photos)", "image_file",
                         "Visual attributes extracted from product photos by GPT-6.2 Astra (strict schema). Analysis only. Several photos can map to one SKU-year (variants)."),
    "photo_sku_year": ("explore", "one row per base SKU x season year (933)", "base_sku, season_year",
                       "photo_attributes reduced to one photo per SKU-year (plain filename preferred). Use this one for joins."),
    "ref_metric": ("explore", "one row per metric x year", "metric, year",
                   "Reference constants and targets: COS definition, freight multiplier, $ per COP point, COP targets 2027-2029, savings targets."),
    "ref_sku_xref": ("explore", "one row per raw key x source file", "raw_key, source",
                     "Audit trail of SKU normalization: every raw key seen in a source file and the base SKU it maps to."),
    "fact_vendor_quote": ("explore", "one row per vendor quote = base SKU x season year (30 quotes, 2027, Forward Freeland, Thailand)", "base_sku, season_year",
                          "Vendor cost-quote breakdowns (Hallmark H.K. Deco Plastic Vendor Quote Form, 11/30 delivery): quoted life qty, molds, masks, tooling, deco steps and per-step rates, assembly, OH&P, vendor unit cost, packaging, setup charges. SAMPLE ONLY (rule V1)."),
    "fact_vendor_quote_pkg": ("explore", "one row per quote x packaging cost line with cost > $0", "base_sku, season_year, pkg_line",
                              "Packaging cost breakdown per quote (PKG cost sheet, US/Canada order): tissue vs vacform, retail/wholesale box, shipper, packing labor, transport, OH/profit. Lines sum to fact_vendor_quote.packaging_pp."),
    "fact_vendor_cost_impact": ("explore", "one row per suggested change on a quote's Cost Impact form (42)", "base_sku, season_year, change_no",
                                "Vendor-suggested cost/design changes with $ impact per piece and on tooling, and KC's yes/no decision (red font on the form)."),
    "fact_plm_line": ("explore", "one row per PLM line-sheet year x base SKU (2025 + 2026 pulled 11/06, 2027 pulled 11/30)", "base_sku, season_year",
                      "PLM line sheets 2025-2027 (12/02 delivery, KPS PLM Data 2025 2026 2027 11.6.2026.xlsx): every SKU on the line sheet incl. carryovers, with in_sell_year_scope = Hallmark's 'Cleaned up' tab, fixed cost consolidated by type (mold, paint mask, dept sample, working model, mold handling, other, unslotted), product dimensions / weight / volume, cost-sheet qty, FOB, pre-cost, targets, cost comments. Keyed on the line-sheet year (rule P1)."),
    "fact_deco_quote": ("explore", "one row per quote line in Hallmark H.K.'s deco-steps log (sale years 2024-2026, all vendors)", "base_sku, season_year, quote_seq",
                        "Deco & assembly step log per vendor quote (12/02 delivery, 'Deco Steps Data', tab ALL): deco steps by technique, standard vs non-standard, paint and labor $ per step, assembly steps, molds, injection parts, resin, OH&P, vendor unit cost, packaging. ~80% of booked revenue; quote as of end-Feb, not booked cost (rule D1). is_latest = 1 for one row per SKU-year."),
    "ref_deco_step_kpi": ("explore", "one row per log file x metric x retail-price band x year (Hallmark's chart tabs)", "source_file, metric, price_band, year",
                          "Hallmark H.K.'s deco monitoring KPI as printed on the log's chart tabs: average deco steps and injection parts by retail-price band, SKU counts, LQ-weighted average and the target (40 average deco steps). Reproduced from fact_deco_quote (in_hk_chart = 1)."),
    "fact_sku_cost_2027": ("explore", "one row per SKU on the 2027 COS Tracker (459; 430 with units)", "base_sku, season_year",
                           "2027 COS Tracker (summary updated 11/2/2026, 12/03 delivery): same columns as fact_sku_cost for the 2027 line (target / pre / final landed cost, fixed, variable, landed, COS ex/incl 20% tariff, COO) plus the COS category Brooke's team plans by. Not in fact_sku_cost; its claim-tier view is v_sku_cost_2027 (rule T1-27)."),
    "ref_cos_category_2027": ("explore", "one row per COS category on '2027 COS Summary' (+ Grand Total)", "cos_category",
                              "2027 COS by category and merchant: SKU counts by costing phase, revenue, COP, COS target (line plan), 2026 COS, current rolling COS, tariffs. Grand total 32.86% vs 31.3% target; excludes Club Membership, Vault, Regional, Mini Accessories (rule T2-27)."),
    "dim_line_sheet_2027": ("explore", "one row per SKU on the tracker's '2027 Line Sheet' (PLM pull)", "base_sku, season_year",
                            "2027 line-sheet attributes not elsewhere: product priority rank, retail packaging type / sub-type and direction, planned stores and units per store, bid qty, retail channel, comparable product, pre-cost 1/2, COO."),
    "fact_cos_tracker_2027_snapshot": ("explore", "one row per COS category x dated snapshot of the 2027 COS Summary (7 validated images, 5/20-9/21/2026)", "image, cos_category",
                                       "How 2027 COS moved through the 2026 costing season: the tracker's 'Record Keeping' / 'Prelim Plans Notes' screenshots, transcribed by gpt-6.2-astra and kept only where the rows add up to the image's own grand total (rule T3-27)."),
    "ref_tracker_2027_assumption": ("explore", "one row per assumption / note on the 2027 COS Tracker", "key, item",
                                    "2027 tracker assumptions: tariff % by COO (20%), prelim plan notes (85% costed, ~$8M tariffs, 9.7M units, prelim 32% vs strat plan 31.3%), COS targets, the Summary's exclusions."),
    "ref_precost_rate": ("explore", "one row per value on Hallmark H.K.'s Pre-Cost Form rate card (525)", "rate_id",
                         "Hallmark's own estimating rate card (Pre-Cost Form, 'March 2026 Revised'; Gary: gets pre-cost within 8-10% of goal): deco / assembly / trimming labor by vendor location, mask costs, molding, resin $/kg + density, press-size mold costs, packaging by retail box, electronics modules and parts (Story Teller 2.4GHz $1.60), decorative / metalware, landed adders, markup options, 2016 benchmark. Each row carries its vintage (rule PC1)."),
    "fact_component_cost_2019": ("explore", "one row per component price line (Nov 2017 - Dec 2019)", "source_row",
                                 "The Pre-Cost Form's 'Component cost from 2019' list: component, usage, unit and total $ per SKU and vendor (12 vendors, 358 SKUs). 2019 prices: use for structure and relative cost, not as current price (rule PC2)."),
    "meta_table": ("meta", "one row per table/view", "object_name", "This data dictionary: objects."),
    "meta_column": ("meta", "one row per column", "object_name, column_name", "This data dictionary: columns with live profile stats."),
    "meta_rule": ("meta", "one row per rule", "rule_id", "This data dictionary: rules and traps to respect when querying."),
}
VIEWS = {
    "v_sku_cost_waterfall": "Claim tier. Cost waterfall per SKU (2025-26, units>0): target -> pre-cost -> final -> landed -> tariff, COS ex/incl tariff, over-target flag.",
    "v_fixed_cost_amortization": "Claim tier. Fixed-cost load per SKU incl. 2027 (msrp x 0.5 revenue proxy): fixed per piece, share of landed, unit band, component split, exposure if qty -10%.",
    "v_qty_change_exposure": "Claim tier. 2027 quantity change vs cost sheet and its fixed-cost exposure (reproduces R1 $863,691 / 165 SKUs); pre-cost gate flag (R2).",
    "v_sell_through_by_attribute": "Claim tier. Sell-through and productivity per SKU with pillar flags, cost, unit band and photo attributes, for cohort comparisons.",
    "v_cohort_cos_explorer": "Claim tier. One row per costed SKU with every cohort dimension (licensed, magic, COO, material, price/unit band, photo attributes) and additive $ measures.",
    "v_coo_vendor_compare": "Claim tier. Like-for-like sourcing comparison per SKU: COO, supplier code, variable vs fixed COS, tariff.",
    "v_deco_build_explorer": "Claim tier (12/02). One row per costed SKU-year (2025-26, has_units = 1) with booked $ from the trackers plus the build spec from the H.K. deco-steps log (latest quote: vendor, deco steps, injection parts, assembly, per-step rate, itemized quote lines scaled to booked units) and PLM size / fixed cost by type. For deco-step, vendor-rate, build-complexity and size cohorts; filter has_deco_quote = 1 / has_plm_line = 1 when using quote or PLM measures.",
    "v_sku_magic_tier": "Claim tier (12/03). One row per PLM SKU-year 2025-27 (that year's PLM tab, incl. carryovers; in_sell_year_scope = 1 for the 'Cleaned up' tab) with the magic / power coding: magic_tier + rank (sound / light / motion / combos / interactive / storyteller), light / sound / motion flags, storyteller and radio-link flags, power cord, power source. Join on base_sku + season_year for like-for-like magic tiers (rule MG1); covers 2027, which has no sales pillars in dim_sku_attribute. Coding never differs across a SKU's PLM rows.",
    "v_sku_cost_2027": "Claim tier (12/03). One row per 2027 SKU with units on the 2027 COS Tracker (430 SKUs, $129.74M planned wholesale, 32.73% COS ex tariff): COS category, COO, unit band, units, wholesale, COP, landed fixed and variable cost, tariff and target / pre / final landed cost. Plan-stage, not booked: units are August authorized life qty. Join on base_sku + season_year (2027); attributes such as magic tier come from v_sku_magic_tier.",
}

C = {}  # (object or '*', column) -> description
def d(cols, text, obj="*"):
    for c in cols.split(","):
        C[(obj, c.strip())] = text

d("base_sku", "Canonical 7-char SKU (3 letters + 4 digits, e.g. QXR8002). Unique only within a season year.")
d("season_year", "Sell/season year (2025, 2026, 2027). Always join on base_sku AND season_year.")
d("snapshot", "Date of the data snapshot this row came from (ETL run / source as-of).")
d("source_file", "Hallmark workbook the row came from (lineage).")
d("material_no_11", "11-char material number = 4-digit price/sub-line prefix + base SKU.")
d("alpha_basic", "Tracker 'Alpha Basic' code.")
d("merchant", "Merchant responsible for the SKU.")
d("design_desc", "Product description / name.")
d("quarter", "Set quarter.")
d("msrp", "Retail price (MSRP), $.")
d("wholesale", "Wholesale price per unit, $ (= MSRP x 0.5 in the trackers).")
d("in_store", "Tracker in-store date/flag.")
d("cos_category", "ALWAYS NULL: the source column is 100% #REF!/#N/A. Use dim_sku_year.category instead.")
d("line_planning_category", "Line-planning category from the COS tracker.")
d("rsi_gold_crown", "RSI worksheet Gold Crown flag/value from the tracker.")
d("whsl_rev", "Wholesale revenue, $ = wholesale x units (booked). Denominator of COS %.")
d("units", "Booked wholesale units (tracker). In v_fixed_cost_amortization 2027 rows = latest synced quantity.")
d("gc_whsl, gc_units", "Gold Crown wholesale $ / units subset of the booking.")
d("target_cost_landed, pre_cost_landed", "Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost), $. 0 = gate not reached.")
d("final_cost_landed", "Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on every row; excludes fixed cost and freight), $. NOT landed despite the name: never compare it with target_cost_landed / pre_cost_landed; compare landed (per unit) instead (rule PG1). 0 = not final-costed.")
d("target_cost, pre_cost, final_cost", "Per-unit cost at each gate excluding freight/fixed, $ (2027 table: target and pre-cost per unit).")
d("target_cost, pre_cost, final_cost", "0/1 costing-phase flag from the tracker (1 = the SKU reached that gate: target / pre-cost / final cost). NOT $; the gate $ are target_cost_landed / pre_cost_landed / final_cost_landed.", "fact_sku_cost")
d("cost_status", "Tracker cost status (e.g. final, pre-cost).")
d("fixed_total", "Total one-time fixed cost for the SKU-year (tooling, masks, samples), $. Not per unit.")
d("var_cost", "Variable product cost per unit (best cost, excludes fixed), $.")
d("fixed_pp", "Fixed cost per piece = fixed_total / units, $.")
d("best_cost", "Best product cost per unit incl. fixed per piece, before freight, $.")
d("freight_rate", "Freight multiplier, 1.0515 on every row.")
d("landed", "Landed cost per unit ex-tariff = (var_cost + fixed_pp) x freight_rate, $.")
d("cop_dollars", "Cost of product $ = landed x units. Numerator of COS % ex-tariff.")
d("cos_ex_tariff", "Row-level COS % ex-tariff (fraction). Aggregate as SUM(cop_dollars)/SUM(whsl_rev), never AVG.")
d("coo", "Country of origin (tracker, falling back to PLM).")
d("tariff_pct", "Tariff rate (fraction).")
d("tariff_amt", "Tariff $ to pay for the SKU-year.")
d("cost_plus_tariff", "cop_dollars + tariff_amt, $.")
d("cos_incl_tariff", "Row-level COS % incl. tariff (fraction). Aggregate as SUM(cost_plus_tariff)/SUM(whsl_rev).")
d("has_units", "1 when units > 0. Filter has_units = 1 to match tracker totals.")
d("material", "PLM basic material (plastic, porcelain, metal, fabric...). ~67% coverage.")
d("power_source", "PLM power source (battery, cord...).")
d("dev_path", "PLM product development path.")
d("sourcing_config", "PLM sourcing configuration name (vendor setup).")
d("collection_plm, collection", "Product collection (PLM / line sheet).")
d("old_matl_num", "PLM 'Old Matl Num' (11-char material number).")
d("qty_colorway", "PLM synced colorway quantity (dedupe kept the max per SKU-year).")
d("packaging_cost", "PLM packaging cost per unit, $.")
d("materials_cost", "PLM materials cost per unit, $.")
d("fob_plm", "PLM FOB cost per unit, $ (2027 table: FOB per PLM cost sheet).")
d("fixed_total_plm", "PLM total fixed cost, $ (cross-check for fact_sku_cost.fixed_total).")
d("target_cosv_pct", "PLM target COSV % (fraction).")
d("pre_cost_plm", "PLM Pre-Cost 1 per unit, $.")
d("features", "Line-sheet/PLM features text ('Not Required' = no magic; else light, sound, motion...).")
d("pkg_direction, pkg_type", "Retail packaging direction / type (line sheet). No box dimensions exist.")
d("comp_sku_raw", "Comparable product reference as typed in the line sheet (unnormalized).")
d("licensor_ls", "Preliminary licensing direction from the line sheet.")
d("product_line", "Product line sub 1 (core/non-core line).")
d("bid_qty", "Line-sheet bid quantity.")
d("gc_qty", "Line-sheet Gold Crown quantity.")
d("category, sub_category", "Sales category / sub-category from the sales files (~68% of SKU-years). Use for category COS.")
d("core_noncore", "Core vs non-core flag from the sales files.")
d("licensor, property", "Licensor and licensed property (sales files). Flag licensed cost; never recommend dropping a property.")
d("price_bucket", "Price bucket label from the sales files.")
d("supplier_code", "Supplier code (2025 sales file only; 22 codes). NULL for 2026.")
d("licensed_flag", "1 licensed, 0 not (line sheet / PLM, falling back to sales pillar). 100% coverage 2025-26.")
d("magic_flag", "1 when features indicate magic (light/sound/motion...), 0 'Not Required'. Source of truth for magic.")
d("feature_group", "Features text or 'Unknown'.")
d("price_band", "MSRP band: <$15, $15-20, $20-30, $30-40, $40-60, $60+.")
d("carryover_flag", "1 when the same base SKU had units in the prior season year.")
d("brand", "Always 'Keepsakes'. Hallmark Ornaments (HO) is a separate brand and is not in this database.")
d("component_raw", "Fixed-cost type as written in PLM.")
d("amount", "Fixed-cost component amount, $.")
d("slot", "PLM Fixed Cost slot 1-4.")
d("component", "Normalized component: mold, mold_handling, paint_mask, sample, working_model, other.")
d("target_cos_pct_plm", "PLM target COSV % for the 2027 SKU (fraction).")
d("creative_status, sourcing_status", "2027 creative / sourcing status at snapshot.")
d("qty_latest", "Latest synced 2027 quantity (colorway).")
d("qty_cost_sheet", "Quantity assumed on the cost sheet (initial planning assumption).")
d("qty_change", "qty_latest - qty_cost_sheet.")
d("qty_change_pct", "Quantity change % vs cost sheet (fraction; -0.10 = 10% cut).")
d("qty_band", "Workbook quantity-change band label.")
d("fixed_amortized_pp", "Amortized fixed cost per unit (workbook), $.")
d("pre_cost_var_to_target", "Pre-cost minus target per unit, $.")
d("fob_actual", "Actual FOB per unit (calculated), $.")
d("landed_plm", "Landed per unit at the PLM cost sheet, $.")
d("landed_actual", "Actual landed per unit (calculated), $.")
d("landed_diff_pp", "Landed cost diff per unit (actual - cost sheet), $.")
d("landed_diff_total", "Landed cost diff total based on qty, $. Sum over qty_change_pct < -0.10 = R1 $863,691.")
d("ml_cost_impact", "Estimated model-line cost impact, $ (workbook).")
d("excess_var_to_target", "Excess cost variance from target, $.")
d("up_to_80_flag", "1 when the SKU is in the set driving 80% of positive exposure.")
d("target_cos", "Target COS % (fraction).")
d("landed_cos_plm", "Landed COS at PLM cost sheet (fraction).")
d("actual_landed_cos", "Actual landed COS (fraction).")
d("units_shipped", "Retail units shipped to stores (Gold Crown comp).")
d("units_sold", "Retail units sold season-to-date.")
d("dollars_sold", "Retail $ sold season-to-date.")
d("st_pct", "Sell-through % = units_sold / units_shipped (fraction). 2026 is partial (through 10/24).")
d("dollars_per_store, units_per_store", "Per-store productivity season-to-date.")
d("sites_selling, sites_shipping", "Number of stores with sales / with shipments.")
d("as_of_date", "Sales file as-of date (2025-12-24 full season; 2026-10-24 partial).")
d("season_complete", "1 = full season (2025), 0 = in progress (2026). Don't compare ST across without saying so.")
d("attribute", "Pillar name: magic, premium, miniature, series, licensed, new_property, first_in_series, storytellers, power_cord, limited_qty, core, repaint.")
d("value", "Pillar flag 0/1.", "dim_sku_attribute")
d("value", "Metric value (fraction, $ or multiplier; see note).", "ref_metric")
d("source", "Where the attribute came from (sales_pillar).", "dim_sku_attribute")
d("source", "Source workbook of the raw key.", "ref_sku_xref")
d("image_file", "Photo path in Blob raw/Keepsake Product Images (year folder/filename).")
d("form_factor", "Photo: ball_round, flat_disc, figural_character, figural_object_vehicle, scene_diorama, frame_photo, miniature, multi_piece_set, accessory.")
d("silhouette_complexity", "Photo: 1 closed simple shape .. 5 many protrusions/thin parts.")
d("deco_color_count", "Photo: distinct deco colors band 1-3, 4-6, 7-10, 11+. Tracks paint-mask $.")
d("deco_techniques", "Photo: comma list (mold_in_color, spray, masked_detail, tampo_print, decal, glitter, metallic_foil, wash_antique, flocking, clear_part).")
d("materials_visible", "Photo: comma list of visible materials. PLM material is the source of truth.")
d("part_count_est", "Photo: separately molded parts band 1, 2-3, 4-6, 7+. Tracks mold $.")
d("magic_visible", "Photo: visible magic cues (comma list). Precision 0.82 / recall 0.62 vs PLM; use magic_flag for truth.")
d("magic_visible_any", "Photo: 1 if any magic cue visible.")
d("story_moment", "Photo: icon_only, character_portrait, iconic_scene, tradition_milestone, humor, personalization.")
d("date_series_mark", "Photo: none, year_date, series_mark, both.")
d("fragility_flags", "Photo: comma list (thin_appendage, cantilever, sharp_point, clear_window) -> packaging/breakage risk.")
d("display_readability", "Photo: 1-5 silhouette legibility at tree distance (displayworthiness proxy).")
d("confidence", "Photo: model confidence 0-1 (mean 0.87).")
d("evidence", "Photo: <=25 words of visible cues behind the less obvious fields.")
d("model, deployment, prompt_version", "Photo extraction lineage (model build, deployment, prompt version).")
d("tokens_in, tokens_out", "Photo extraction token usage.")
d("thumb_256", "Blob path in container 'thumbs' of the 256 px WebP thumbnail (display only).")
d("metric", "Reference metric name.")
d("year", "Year the metric applies to (NULL = all).")
d("note", "Metric definition / base.")
d("raw_key", "SKU key exactly as written in the source file.")
# vendor quotes (dataprep/etl_quotes.py); all $ are US$, *_pp = per piece
VQ, VP, VI = "fact_vendor_quote", "fact_vendor_quote_pkg", "fact_vendor_cost_impact"
for _o in (VQ, VP, VI):
    d("source_file", "Vendor quote workbook (.xls) the row came from; Blob raw/2026-11-30-vendor-quotes/<file>.", _o)
    d("snapshot", "Delivery date of the quote files (2026-11-30).", _o)
    d("season_year", "Sell year the quote is for (2027 for all 30). Join on (base_sku, season_year).", _o)
for c, t in [
    ("quote_date", "Quote date on the form (ISO date)."),
    ("revision", "Quote revision on the form ('Initial', '#1', '#2'...)."),
    ("vendor", "Quoting vendor (Forward Freeland for all 30)."),
    ("coo", "Country of origin on the quote (Thailand for all 30)."),
    ("currency", "Quote currency (USD)."),
    ("hkd_per_usd", "HK$ per US$ rate printed on the form (7.8)."),
    ("promo_quarter", "Promotion quarter on the form (Q1-Q4)."),
    ("life_qty", "Est. PO / life quantity the tooling is quoted over (= fact_qty_2027.qty_cost_sheet on 29/29 joined SKUs)."),
    ("n_molds", "Number of molds (tools)."),
    ("n_injection_parts", "Number of injection-molded parts."),
    ("n_cavities", "Total mold cavities (Quote Form 'Total #' row)."),
    ("avg_cycle_time_s", "Average molding cycle time, seconds."),
    ("mold_cost_usd", "Total mold (tooling) cost, $ one-time. 0 when tooling is reused (mold_reused_from)."),
    ("mold_reused_from", "SKU whose existing mold and mask are reused, from the remarks (e.g. QGO1472); NULL otherwise."),
    ("n_masks", "Number of paint masks in the mask quote line."),
    ("n_tampo_plates", "Number of tampo plates in the mask quote line."),
    ("mask_cost_usd", "Total paint-mask + tampo-plate cost, $ one-time."),
    ("mask_sets_supplied", "Mask sets the vendor supplies (remarks)."),
    ("photo_sample_qty", "Photo samples quoted (pcs)."),
    ("photo_sample_usd", "Photo sample charge, $ one-time (part of tracker fixed_total)."),
    ("working_model_qty", "Working models quoted (pcs)."),
    ("working_model_usd", "Working model charge, $ one-time."),
    ("mold_shot_delivery_usd", "Mold-shot delivery charge excluded from the unit cost (remarks; $375 on every quote; included in tracker fixed_total)."),
    ("setup_charge_per_lot_usd", "Production setup charge per lot when a release is below setup_charge_below_qty ($1,500 on every quote)."),
    ("setup_charge_below_qty", "Lot size under which the per-lot setup charge applies (3,000 pcs)."),
    ("resin_abs_usd_kg, resin_hips_usd_kg, resin_san_usd_kg, resin_clear_abs_usd_kg", "Resin price used, $/kg (0 = resin not used)."),
    ("resin_pp", "Resin cost per piece, $."),
    ("molding_pp", "Molding cost per piece, $."),
    ("molding_per_shot", "Molding cost per shot, $."),
    ("trimming_pp", "Trimming cost per piece, $."),
    ("steps_freehand, steps_plate_mask, steps_clamp_mask, steps_tampo, steps_antique, steps_hand_paint", "Decoration steps by technique (count)."),
    ("deco_steps", "Total decoration steps per SKU (Data sheet col 'Deco step per sku')."),
    ("deco_steps_nonstd", "Non-standard decoration steps."),
    ("paint_pp", "Paint cost per piece (standard), $."),
    ("paint_per_step", "Paint cost per deco step, $ (paint_pp / deco_steps)."),
    ("deco_labor_pp", "Decorating labor per piece (standard), $."),
    ("deco_labor_per_step", "Decorating labor per deco step, $."),
    ("deco_cost_per_step", "All-in deco cost per step, $ = paint_per_step + deco_labor_per_step (Thailand mean ~$0.0165)."),
    ("assy_steps", "Assembly steps (standard + non-standard)."),
    ("assy_labor_pp", "Assembly labor per piece, $."),
    ("assy_labor_per_step", "Assembly labor per step, $."),
    ("components_pp", "Components (adhesive, hanger...) per piece, $."),
    ("pcba_pp", "PCBA (electronics) cost per piece, $ (0: all 30 are non-magic)."),
    ("pcba_assy_pp", "PCBA assembly / IC bonding labor per piece, $."),
    ("total_basic_pp", "Total basic cost per piece before OH & profit, $."),
    ("ohp_pct", "Vendor overhead & profit % on total basic (fraction; 0.25 on the two 5,000-unit quotes, 0.15 otherwise)."),
    ("ohp_pp", "Overhead & profit per piece, $."),
    ("vendor_unit_cost", "Vendor unit cost per piece ex packaging and tooling, $ = total_basic_pp x (1 + ohp_pct)."),
    ("amortized_tooling_pp", "Mold cost / life_qty, $ per piece (vendor's amortization)."),
    ("amortized_mask_pp", "Mask cost / life_qty, $ per piece."),
    ("packaging_type", "Retail packaging insert: 'Tissue' or 'Vacform 2-pc'."),
    ("retail_box_no", "Retail box number (Hallmark packaging spec)."),
    ("packaging_pp", "Total packaging cost per piece, $ (= SUM of fact_vendor_quote_pkg.cost_pp)."),
    ("unit_cost_all_in_pp", "Vendor unit cost + amortized tooling + mask + packaging, $ per piece."),
    ("n_changes", "Suggested changes on the Cost Impact form."),
    ("n_kc_yes, n_kc_no, n_kc_none", "Changes KC approved / rejected / left unmarked (red-font rule)."),
    ("kc_approved_product_impact_pp", "Sum of product_impact_pp over KC-approved changes, $ per piece. vendor_unit_cost + packaging_pp + this ~= fact_qty_2027.var_cost."),
    ("kc_approved_tooling_impact_usd", "Sum of mold + mask $ impact over KC-approved changes (flows into fixed_total)."),
    ("tooling_start_date", "Development schedule: order confirmation (tooling start) date; NULL when the sheet is missing (QXI7707)."),
    ("first_shipment_date", "Development schedule: 1st lot shipment date."),
    ("remarks", "Quote Form remarks, ' | '-joined (setup charge, mask sets, mold reuse...)."),
]:
    d(c, t, VQ)
for c, t in [
    ("line_no", "Line order on the PKG cost sheet (1-14)."),
    ("pkg_line", "Packaging line: polybag, tissue_paper, vacform, pe_pp_microfoam, pu_foam, retail_box, hang_tag, instruction_sheet, wholesale_box, shipper, others, packing_labor, transport_documentation, overhead_profit."),
    ("line_group", "material, labor, transport or overhead_profit."),
    ("line_label", "Line label as printed on the sheet."),
    ("spec_text", "Size / spec text under the line (e.g. box dimensions, tissue sheets); NULL when blank."),
    ("retail_box_no", "Retail box number (retail_box line only)."),
    ("cost_pp", "Line cost per piece, US/Canada order, $."),
    ("share_of_pkg", "cost_pp / total packaging cost (fraction)."),
    ("pkg_spec_date", "Packaging specification date the cost is based on (sheet remark, as written)."),
]:
    d(c, t, VP)
for c, t in [
    ("change_no", "Change number on the Cost Impact form."),
    ("change_text", "Suggested change / comment as written by the vendor."),
    ("change_category", "Keyword class: mold_in_color, material_swap, deco_or_part_removal, deco_process_change, deco_addition, assembly_change, other (heuristic)."),
    ("cost_direction", "save (total impact < 0) or add (> 0)."),
    ("late_add_flag", "1 when the text says the impact was added later ('Add cost impact on <date>')."),
    ("product_impact_pp", "Unit (product) cost impact, $ per piece. Hits variable cost."),
    ("mold_impact_usd", "Mold cost impact, $ one-time."),
    ("mold_impact_pp", "Mold cost impact amortized over the quote qty, $ per piece."),
    ("mask_impact_usd", "Mask cost impact, $ one-time (hits fixed cost)."),
    ("mask_impact_pp", "Mask cost impact amortized over the quote qty, $ per piece."),
    ("total_impact_pp", "Total impact per piece incl. amortized tooling, $."),
    ("kc_decision", "KC decision from the red-font Yes/No on the form: yes, no, or none (no red mark). The template pre-prints both Yes and No."),
    ("kc_decision_inferred", "kc_decision, or for 'none' the row KC signed on (Mold-cost row = yes, Mask-cost row = no). Consistent with fact_qty_2027.var_cost for all 6 unmarked changes. NULL if unsigned."),
    ("kc_decision_basis", "red_font or kc_note_row (how kc_decision_inferred was set)."),
    ("kc_note", "KC approval note as written ('KC-6/3/26')."),
]:
    d(c, t, VI)
# PLM line sheets (dataprep/etl_plm_lines.py); $ are US$, per unit unless noted
PL = "fact_plm_line"
for c, t in [
    ("base_sku", "Canonical 7-char SKU. Unique within a line-sheet year."),
    ("season_year", "Line-sheet (sell) year the row is on: 2025, 2026 or 2027. Carryovers sit on the year they are sold, unlike dim_sku_year / fact_fixed_cost_component which key PLM on original_sell_year (rule P1)."),
    ("original_sell_year", "PLM 'Original Sell Year' (first year the SKU sold). < season_year for carryovers / re-offers."),
    ("carryover_flag", "1 when original_sell_year < season_year (carryover or re-offer on this line sheet)."),
    ("in_sell_year_scope", "1 when the SKU is on Hallmark's 'Cleaned up' tab for the year. 2025/2026: original_sell_year = season_year (drops carryovers and Amazon sell-off SKUs); 2027: all 492 rows incl. 64 carryovers (rule P2)."),
    ("old_matl_num", "PLM 'Old Matl Num' (11-char material number = 4-digit prefix + base SKU)."),
    ("colorway_name", "PLM colorway name."), ("product_name", "PLM product name."),
    ("design_desc", "PLM design description."), ("collection", "PLM product collection (e.g. GC Event, Keepsake Ornament)."),
    ("dev_path", "PLM product development path (illustrations / physical / digital sample...)."),
    ("material", "PLM basic material (Plastic, Porcelain, Metal...)."),
    ("features", "PLM features ('Not Required' = no magic; else light, sound, motion...)."),
    ("item_story", "PLM product item story text (e.g. 'Dated.', limited-quantity notes)."),
    ("power_source", "PLM power source."), ("battery_size", "PLM battery size."), ("n_batteries", "PLM number of batteries."),
    ("display_period", "PLM initial display period (Q1-Q4)."), ("licensed", "PLM 'Licensed Product (Property)' Yes/No."),
    ("licensing_direction", "PLM preliminary licensing direction (licensor)."),
    ("licensed_property", "PLM licensed property: consumer property name."), ("licensing_embargo", "PLM licensing embargo note (2025/2026 tabs only)."),
    ("sourcing_config", "PLM sourcing configuration name (e.g. '001 : Primary')."), ("coo", "PLM initial country of origin, e.g. 'Sri Lanka [LK]'."),
    ("sample_approval_authority", "PLM vendor sample approval authority (KC only, HK only, KC 1st - HK final...)."),
    ("cost_comments", "PLM cost comments (e.g. single-source reason)."), ("profit_center", "PLM profit center (colorway)."),
    ("qty_product", "PLM synced product quantity (all colorways)."),
    ("qty_colorway", "PLM synced colorway quantity = the SKU's latest planned quantity (= fact_qty_2027.qty_latest on all 403 shared 2027 SKUs)."),
    ("qty_cost_sheet", "PLM cost-sheet quantity (quantity the cost was quoted on; 2027 = fact_qty_2027.qty_cost_sheet on 375/403)."),
    ("msrp", "Current MSRP (colorway), $."), ("target_whsl_rev", "PLM target wholesale revenue (colorway), $ (= qty x MSRP x 0.5)."),
    ("target_cosv_pct", "PLM target COSV % (fraction)."), ("target_landed", "PLM target landed cost per unit (colorway), $."),
    ("pre_cost", "PLM Pre-Cost 1 per unit, $ (0 = not yet pre-costed)."), ("fob_cost", "PLM FOB cost per unit, $."),
    ("materials_cost", "PLM materials cost per unit, $."), ("packaging_cost", "PLM packaging cost per unit, $."),
    ("fixed_total", "PLM Total Fixed Cost for the SKU-year, $ one-time (= fact_sku_cost.fixed_total on 478/479 2025 and 416/416 2026 shared SKUs). = sum of the 7 fixed_* parts."),
    ("fixed_mold", "Fixed Cost slots typed 'Mold', $ (Ellie's 'Fixed Tooling Mold Cost (calc)')."),
    ("fixed_paint_mask", "Fixed Cost slots typed 'Paint Mask', $."), ("fixed_dept_sample", "Fixed Cost slots typed 'Department Sample', $."),
    ("fixed_working_model", "Fixed Cost slots typed 'Working Model', $."), ("fixed_mold_handling", "Fixed Cost slots typed 'Mold Handling Charge', $."),
    ("fixed_other", "Fixed Cost slots typed anything else (Printing Set Up Charge, Transportation Cost), $; types in fixed_other_types."),
    ("fixed_other_types", "Types summed in fixed_other ('; '-joined)."),
    ("fixed_unslotted", "Total Fixed Cost not shown in the 4 Fixed Cost slots (a 5th+ component the PLM pull omits; typically $300-$900), $ (rule P3)."),
    ("fixed_per_unit", "fixed_total / qty_colorway, $ per unit (0 when there is no fixed cost)."),
    ("magic_tier", "Magic tier for like-for-like comparison (rule MG1): none / personalization / light_grommet / remote_accessory / non_tech_interactive (rank 0); light, sound, motion (1); sound+light, sound+motion, light+motion (2); sound+light+motion (3); interactive, recordable (4); storyteller, linked_interactive (5)."),
    ("magic_tier_rank", "0-5 order of magic_tier (more electronics = higher). Compare SKUs within the same tier, never 'magic vs non-magic' alone."),
    ("magic_light, magic_sound, magic_motion", "1 when PLM Features include light / sound / motion (Light Grommet is not light)."),
    ("storyteller_flag", "1 for the Storytellers line: item story starts 'Storytellers.' or the name says Storyteller (2.4GHz radio module, $1.60 on the Pre-Cost rate card). 10 of them are coded only 'Lights and Sound' in PLM Features."),
    ("radio_link_flag", "1 for ornaments that link to others in their collection: storyteller + linked_interactive (Haunted Mansion, Pirates: 'Add other ... Collection ornaments' to unlock combined performances). Matches Hallmark's own sales pillar 'STORYTELLERS (orn only)' on 36/36 SKU-years, which counts these collections as storytellers too."),
    ("power_cord_flag", "1 when PLM power source is the KPSK Power Cord."),
    ("coo_code", "2-letter country of origin from coo ('Sri Lanka [LK]' -> LK): LK, TH, CN, VN, ID, IN. Filter on this rather than the text."),
    ("width_in, height_in, depth_in", "PLM product dimension, inches."),
    ("volume_in3", "width x height x depth, cubic inches (= Hallmark's 'Total Volume in^3 (calc)'); NULL when a dimension is missing or 0."),
    ("net_weight_oz", "PLM product net weight, ounces."),
    ("source_sheet", "Workbook tab the row came from ('<year> PLM Line Sheet'...)."), ("source_row", "Excel row on source_sheet."),
    ("source_file", "KPS PLM Data 2025 2026 2027 11.6.2026.xlsx (Blob raw/2026-12-02-plm-qty-deco/)."),
    ("snapshot", "PLM pull date: 2026-11-06 (2025, 2026 tabs) or 2026-11-30 (2027 tab)."),
]:
    d(c, t, PL)
# v_sku_magic_tier: claim-tier projection of the PLM magic / power coding (same column meanings as fact_plm_line)
MT = "v_sku_magic_tier"
for c in ["season_year", "base_sku", "in_sell_year_scope", "features", "magic_tier", "magic_tier_rank", "magic_light", "magic_sound",
          "magic_motion", "storyteller_flag", "radio_link_flag", "power_cord_flag", "power_source", "battery_size", "n_batteries"]:
    C[(MT, c)] = C.get((PL, c)) or C[("*", c)]
# deco steps log (dataprep/etl_deco_steps.py); $ are US$ per piece unless noted
DQ, DK = "fact_deco_quote", "ref_deco_step_kpi"
for c, t in [
    ("base_sku", "Canonical 7-char SKU parsed from the item number (or description when the item cell is blank/garbled)."),
    ("season_year", "Sale year of the log file (2024, 2025, 2026). Join on (base_sku, season_year)."),
    ("quote_seq", "1..n_quotes, ordered by quote_date (undated first) then sheet row."),
    ("n_quotes", "Quote rows for this SKU in this sale year (re-quotes, vendor switches)."),
    ("is_latest", "1 on the last quote per SKU-year. Filter is_latest = 1 for one row per SKU-year (rule D2)."),
    ("in_hk_chart", "1 when the SKU is on the log's 'by Deco Step' tab, the population of Hallmark's chart / ref_deco_step_kpi (0 only for QXV1261 2024)."),
    ("quote_date", "Quote date (ISO); NULL when blank/invalid. See quote_date_parse."),
    ("quote_date_parse", "excel, text_mdy, text_dmy, text_mdy_ambiguous (day and month both <= 12, read as m/d), invalid, blank, unparsed."),
    ("quote_date_raw", "Date cell as written (Excel serial or text)."), ("item_number_raw", "Item number as written (may carry notes, e.g. repaint of M#...)."),
    ("design_desc", "Description on the log."), ("vendor", "Quoting vendor as written on the log (Mona, Forward Freeland, Jetta, Right Source MFG LTD., Apex, Minimax, Success, Handsome (CMI), Wan Ho...)."),
    ("vendor_code", "Supplier code as used in fact_sales_season.supplier_code (MN, FF, JT, RS, AP, MM, SUC, HS, WH, BMA); matches on 381/381 joinable SKU-years. NULL for Lucky / PTLC / DGLC (2024 only)."),
    ("retail_price_cents", "Retail price as written on the log, in cents (1999 = $19.99)."), ("retail_price_usd", "retail_price_cents / 100, $."),
    ("price_band_hk", "Hallmark's chart band: 'Below 1000' (< $10), '1250 to 1600' ($10.00-16.49), '1650 to 2000' ($16.50-20.49), 'Above 2000'."),
    ("life_qty", "LQ: quantity the quote is based on (not booked units)."),
    ("n_molds", "Total number of molds."), ("n_injection_parts", "Number of injection-molded parts."),
    ("avg_cycle_time_s", "Average molding cycle time, seconds."), ("mold_cost_usd", "Total mold cost, $ one-time."),
    ("resin_abs_usd_kg, resin_hips_usd_kg, resin_san_usd_kg, resin_gpps_usd_kg", "Resin price used, $/kg (0 = not used)."),
    ("steps_freehand, steps_plate_mask, steps_clamp_mask, steps_tampo, steps_antique, steps_hand_paint", "Decoration steps by technique (FS, PM, CM, T, A, HP). Do not always sum to deco_steps (vendor-side); use deco_steps for totals."),
    ("deco_steps", "Total decoration steps per piece (= deco_steps_std + deco_steps_nonstd on every row)."),
    ("deco_steps_x_lq", "deco_steps x life_qty (log column)."),
    ("deco_steps_std, deco_steps_nonstd", "Standard / non-standard decoration steps."),
    ("resin_pp", "Resin cost per piece, $."), ("molding_pp", "Molding cost per piece, $."), ("molding_per_shot", "Molding cost per shot, $."),
    ("trimming_pp", "Trimming cost per piece, $."), ("paint_pp", "Paint cost per piece, $."), ("paint_per_step", "Paint cost per deco step, $."),
    ("deco_labor_pp", "Decorating labor per piece, $."), ("deco_labor_per_step", "Decorating labor per deco step, $."),
    ("deco_cost_per_step", "All-in deco cost per step = paint_per_step + deco_labor_per_step, $ (FF ~$0.0165, Mona ~$0.0155, Jetta ~$0.028; rule D3)."),
    ("deco_cost_pp", "paint_pp + deco_labor_pp, $ per piece."), ("deco_share_of_vuc", "deco_cost_pp / vendor_unit_cost (fraction)."),
    ("deco_labor_std_pp, deco_labor_nonstd_pp", "Decorating labor per piece for standard / non-standard steps, $."),
    ("deco_labor_per_step_std, deco_labor_per_step_nonstd", "Average decorating labor per standard / non-standard step, $ (NULL when the step count is 0: #DIV/0! on the log)."),
    ("assy_steps", "Assembly steps."), ("assy_steps_std, assy_steps_nonstd", "Standard / non-standard assembly steps."),
    ("assy_labor_pp", "Assembly labor per piece, $."), ("assy_labor_per_step", "Assembly labor per step, $ (NULL when no assembly steps)."),
    ("assy_labor_std_pp, assy_labor_nonstd_pp", "Assembly labor per piece for standard / non-standard steps, $."),
    ("assy_labor_per_step_std, assy_labor_per_step_nonstd", "Average assembly labor per standard / non-standard step, $."),
    ("components_pp", "Components per piece, $."), ("pcba_pp", "PCBA (electronics) per piece, $."), ("pcba_assy_pp", "PCBA assembly per piece, $."),
    ("other_basic_pp", "total_basic_pp minus the itemized lines, $: cost the log doesn't itemize (flat ~$0.044 on Mona rows, ~$0.40 Jetta). NULL when total_basic_pp is 0."),
    ("total_basic_pp", "Total basic cost per piece before OH & profit, $."), ("ohp_pct", "Vendor overhead & profit % (fraction)."),
    ("vendor_unit_cost", "Vendor unit cost per piece = total_basic_pp x (1 + ohp_pct), $ (ex packaging, ex tooling)."),
    ("packaging_pp", "Packaging cost per piece, $."),
    ("source_row", "Excel row on the ALL tab."), ("source_file", "Deco steps log (.xls), Blob raw/2026-12-02-plm-qty-deco/Deco Steps Data/<file>."),
    ("snapshot", "Log as-of date (2024-02-29, 2025-02-28, 2026-02-28)."),
]:
    d(c, t, DQ)
for c, t in [
    ("source_file", "Deco steps log (.xls) whose chart tab the row came from."), ("snapshot", "Log as-of date."),
    ("metric", "deco_steps or injection_parts."), ("price_band", "Chart band as printed ('Below 1000', '1250 to 1600', '1650 to 2000', 'Above 2000') or 'All'."),
    ("year", "Year of the average (each chart shows the file's sale year and the prior year)."), ("avg_value", "Simple average per SKU."),
    ("weighted_avg_value", "LQ-weighted average (band 'All', current year only)."), ("n_skus", "SKUs counted."),
    ("target", "Hallmark's target (40 average deco steps; band 'All' only)."),
]:
    d(c, t, DK)
# 2027 COS Tracker (dataprep/etl_tracker_2027.py)
T27 = ["fact_sku_cost_2027", "ref_cos_category_2027", "dim_line_sheet_2027", "fact_cos_tracker_2027_snapshot", "ref_tracker_2027_assumption"]
for _o in T27:
    d("source_file", "2027 COS Tracker.xlsx (Blob raw/2026-12-03-tracker-precost-ho/).", _o)
    d("snapshot", "Tracker summary date (2026-11-02; file saved 11/24).", _o)
    d("season_year", "Sell year 2027. Join on (base_sku, season_year).", _o)
    d("source_row", "Excel row on the source tab.", _o)
    d("coo_code", "2-letter country of origin from coo (LK, TH, CN, VN, ID, IN).", _o)
S27 = "fact_sku_cost_2027"
for c, t in [
    ("cos_category", "Hallmark COS category the merchants plan by (Disney, Holiday Series, Warner Brothers, Club Membership, Vault...). Filled on the 2027 tracker (the 2025/26 trackers' column is broken, rule C1)."),
    ("gc_whsl, gc_units", "Gold Crown wholesale $ / units, US & Canada."),
    ("gc_whsl_us, gc_units_us", "Gold Crown wholesale $ / units, US only."),
    ("target_cost_landed, pre_cost_landed", "Per-unit cost at the target / pre-cost gate on a landed basis (incl. freight and fixed; = PLM target_landed / pre_cost on 363/363), $ (0 = gate not reached)."),
    ("final_cost_landed", "Tracker 'Final Cost': the final VARIABLE unit cost (= var_cost on 391/391 final-costed SKUs; excludes fixed and freight), $. NOT landed despite the name: compare landed (= cop_dollars / units) with target_cost_landed (rule PG1). 0 = not final-costed."),
    ("target_phase_flag, pre_cost_phase_flag, final_phase_flag", "0/1: the SKU reached the target / pre-cost / final-cost gate. Flags, not $."),
    ("cost_status", "Costing phase: FINAL COST, PRE-COST, TARGET COST / concept."),
    ("units", "Planned 2027 units (August authorized life qty, all retailers)."),
    ("whsl_rev", "Planned wholesale revenue, $ = wholesale x units."),
    ("tariff_pct", "Assumed tariff (20% on every COO)."),
    ("notes", "Merchant (McKenzie) notes column."),
    ("target_vs_final_diff", "Target landed minus final landed per unit, $ (negative = over target)."),
    ("pre_vs_final_diff", "Pre-cost landed minus final landed per unit, $."),
    ("has_units", "1 when units > 0."),
]:
    d(c, t, S27)
R27 = "ref_cos_category_2027"
for c, t in [
    ("cos_category", "COS category, or 'Grand Total'."), ("merchant", "Merchant owning the category (Tara, McKenzie, Becca)."),
    ("segment", "Core, Non Core or Total (band on the Summary)."), ("sku_count", "SKUs in the category."),
    ("n_target_or_concept, n_pre_costed, n_final", "SKUs at the target/concept, pre-cost and final-cost phase."),
    ("pct_final", "Share of SKUs with final cost (fraction)."), ("whsl_rev", "Estimated wholesale revenue, $."), ("units", "Units."),
    ("cop_landed", "Cost of product landed, $ (ex tariff)."), ("gc_whsl, gc_units", "Estimated Gold Crown wholesale $ / units."),
    ("cos_target_line_plan", "Category COS target from the line plan (fraction). Grand Total 31.3%."),
    ("cos_2026", "Category 2026 COS (fraction) as printed on the 2027 Summary."),
    ("cos_rolling", "Current rolling 2027 COS ex tariff (fraction) = cop_landed / whsl_rev."),
    ("cos_vs_2026", "Rolling 2027 COS minus 2026 COS (points as fraction)."),
    ("tariffs_est", "Estimated tariffs at 20%, $."), ("cop_plus_tariffs", "COP + tariffs, $."), ("cos_incl_tariff", "COS including tariffs (fraction)."),
    ("as_of", "Summary 'Updated' date (2026-11-02)."),
]:
    d(c, t, R27)
L27 = "dim_line_sheet_2027"
for c, t in [
    ("old_matl_num", "PLM 11-char material number."), ("product_line", "Core / Non-Core."), ("collection", "PLM product collection."),
    ("priority_rank", "PLM product priority rank (A, B... as entered)."), ("consumer_title", "Consumer long title."),
    ("display_period", "Initial display period (Q1-Q4)."), ("licensed", "Licensed product Yes/No."), ("lsmt_season", "LSMT season code."),
    ("retails_per_pack", "Retail units per pack."), ("features", "PLM Features (magic coding; see fact_plm_line.magic_tier)."),
    ("comparable_product", "Comparable product reference."), ("gc_qty", "Gold Crown quantity."), ("qty_colorway", "Synced colorway quantity."),
    ("target_margin_pct", "Target estimated margin % (fraction)."), ("target_landed", "Target landed cost per unit (colorway), $."),
    ("target_cosv_pct", "Target COSV %."), ("bid_qty", "Bid quantity."), ("planned_stores", "Planned number of stores."),
    ("planned_units_per_store", "Planned units per store."), ("pkg_direction", "Packaging direction code."),
    ("pkg_type", "Retail packaging type (Box...)."), ("pkg_type_sub", "Retail packaging type sub 1."), ("pre_cost_1", "PLM Pre-Cost 1 per unit, $."),
    ("retail_channel", "Retail channel."), ("business", "Business (Keepsake Ornaments)."), ("coo", "Country of origin (line sheet)."),
    ("pre_cost_2", "PLM Pre-Cost 2 per unit, $."),
]:
    d(c, t, L27)
N27 = "fact_cos_tracker_2027_snapshot"
for c, t in [
    ("cos_category", "COS category, or 'Grand Total'."), ("segment", "Core, Non Core or Total."), ("merchant", "Merchant as printed (TBD early in the season)."),
    ("sku_count, n_target_or_concept, n_pre_costed, n_final", "SKU counts by costing phase at that snapshot."),
    ("pct_final", "Share final-costed (fraction)."), ("whsl_rev", "Estimated wholesale revenue, $."), ("units", "Units (NULL when the snapshot had no units column)."),
    ("cop_landed", "Cost of product landed, $."), ("cos_target_line_plan", "COS target (line plan)."), ("cos_2026", "2026 COS (NULL in early snapshots)."),
    ("cos_rolling", "Rolling 2027 COS ex tariff at the snapshot (fraction)."), ("tariffs_est", "Estimated tariffs, $."),
    ("cop_plus_tariffs", "COP + tariffs, $."), ("cos_incl_tariff", "COS incl. tariffs (fraction)."),
    ("as_of", "Date printed in the snapshot header ('Updated M.D.YYYY'). Two snapshots can share a date (see header_text)."),
    ("header_text", "Header line as printed, e.g. 'Updated 9.21.2026 - pre Peanut Butter Spread' vs '- August Autho Units'."),
    ("snapshot_seq", "Order on the 'Record Keeping' tab (pasted top to bottom over time); NULL for the Prelim Plans Notes copy. Seq 1 (5/7) failed validation and is not loaded."),
    ("image", "Embedded image name in the workbook (xl/media)."), ("source_tab", "Record Keeping or Prelim Plans Notes."),
    ("cos_target_ex_tariff_total", "Overall COS target printed under the table."),
]:
    d(c, t, N27)
A27 = "ref_tracker_2027_assumption"
for c, t in [("key", "tariff_pct, prelim_plan_note, cos_target, summary_exclusions."), ("item", "COO for tariff_pct; ex/incl_tariff for cos_target."),
             ("value", "Numeric value (fraction) where applicable.", ), ("note", "Text as written in the tracker.")]:
    d(c, t, A27)
# Pre-Cost Form (dataprep/etl_precost_form.py)
PR, PC = "ref_precost_rate", "fact_component_cost_2019"
for _o in (PR, PC):
    d("source_file", "Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx (Blob raw/2026-12-03-tracker-precost-ho/).", _o)
    d("snapshot", "Form revision date (2026-03-18, 'March 2026 Revised').", _o)
for c, t in [
    ("rate_id", "Row id."),
    ("rate_group", "deco_labor_per_step, mask_or_plate_cost, assembly_labor_per_step, trimming_per_part, molding_per_shot, die_cast, vendor_markup_option, packaging_by_retail_box, resin_usd_per_kg(_prior), resin_density, part_weight_factor, mold_cost_per_cavity, mold_cost_per_slide, mold_base_cost, molding_per_shot_by_press, cycle_time, decorative_component, metalware_component, electronics_ic, electronics_speaker, electronics_contact_or_battery, electronics_module_or_part, special_process_per_part, other_component, landed_adder, benchmark_2016_by_retail_price, legacy_* (superseded tables kept for history)."),
    ("item", "What is priced (technique, component, resin, press size, retail box...)."),
    ("location", "Vendor location for labor rates: China Tier 1, China Tier 2, Sri Lanka/Thailand/Indonesia, Vietnam (NULL = all)."),
    ("location_code", "COO codes the location covers (CN; LK,TH,ID; VN)."), ("value", "The rate (see unit)."),
    ("unit", "usd_per_step, usd_per_piece, usd_per_part, usd_per_kg, usd_per_shot, fraction..."), ("basis", "How the form applies the value."),
    ("as_of", "Latest 'Revisions' entry that updated this table (e.g. labor 2026-03-18, resin 2025-02-13); NULL when undated."),
    ("as_of_label", "Date label printed on the block itself (often stale, e.g. 'Updated 1/7/2020')."),
    ("source_tab", "Data, Database or Pre-cost."), ("source_cell", "Cell the value came from."),
]:
    d(c, t, PR)
for c, t in [("quote_date", "Quote date (ISO; carried down from the vendor block)."), ("vendor", "Vendor (Mona, Forward Freeland, Jetta...)."),
             ("sku_raw", "SKU as written."), ("base_sku", "Canonical 7-char SKU (season year unknown: the list spans 2017-2019 quotes)."),
             ("component", "Component (hanger, adhesive, glitter, decal, screw, battery contact...)."), ("usage", "Pieces per ornament."),
             ("scrap_pct", "Scrap allowance (fraction)."), ("total_usd", "Total $ per ornament = usage x unit."), ("unit_usd", "$ per component piece."),
             ("source_row", "Row on 'Component cost from 2019'.")]:
    d(c, t, PC)
# view-derived columns
d("landed_vs_target_pp", "Landed minus target landed per unit, $.")
d("over_target_flag", "1 when landed > target landed.")
d("revenue_basis", "'tracker' (booked) or 'msrp_x_0.5_proxy' (2027).")
d("fixed_landed", "fixed_total x 1.0515 freight, $.")
d("fixed_cos_share", "Fixed landed $ / wholesale revenue (fraction = COS points / 100).")
d("fixed_share_landed", "Fixed per piece incl. freight / landed per unit (fraction).")
d("unit_band", "Booked units band: <5K, 5-10K, 10-20K, 20-40K, 40K+ (none = no units).")
d("exposure_if_qty_cut_10pct", "Extra fixed $ per unit-load if quantity fell 10%: fixed_landed x (1/0.9 - 1).")
d("fx_mold, fx_mold_handling, fx_paint_mask, fx_sample, fx_working_model, fx_other", "Fixed-cost component $ (from fact_fixed_cost_component).")
d("qty_drop_gt10_flag", "1 when qty_change_pct < -0.10.")
d("exposure_landed_diff_total", "= landed_diff_total; sum where qty_drop_gt10_flag = 1 is R1.")
d("exposure_fixed_amortization", "Pure fixed-cost amortization effect: fixed_total x (1 - qty_latest/qty_cost_sheet) x 1.0515.")
d("pre_cost_over_target_flag", "1 when pre_cost > 0 and pre_cost > target_cost (R2 = 94).")
d("units_booked", "Booked wholesale units from fact_sku_cost.")
d("variable_landed", "var_cost x units x freight, $.")
d("variable_cos, fixed_cos", "Per-unit variable / fixed cost incl. freight over wholesale (fraction).")
DB_ = "v_deco_build_explorer"
for c, t in [
    ("p_series", "1 when the sales file flags the SKU as part of a series (dim_sku_attribute), else 0."),
    ("has_deco_quote", "1 when the SKU-year has a latest quote in fact_deco_quote (~83% of 2025 / ~78% of 2026 revenue). Quote-based measures are NULL otherwise; the Sizer adds has_deco_quote = 1 to both groups for quote measures."),
    ("vendor", "Quoting vendor from the deco-steps log (Mona = Sri Lanka, Forward Freeland = Thailand, Jetta / Apex / Minimax / Success = China, Right Source = Vietnam + China, Handsome / Wan Ho = Indonesia)."),
    ("vendor_code", "Vendor code (= fact_sales_season.supplier_code: MN, FF, JT, AP, MM, SUC, RS, HS, WH)."),
    ("price_band_hk", "H.K.'s retail price band label from the deco log (Hallmark's KPI chart bands)."),
    ("deco_steps", "Total deco steps per piece on the latest quote."),
    ("deco_steps_nonstd", "Non-standard deco steps per piece."),
    ("n_injection_parts", "Injection-molded parts per piece (build complexity)."),
    ("n_molds", "Molds quoted."),
    ("assy_steps", "Assembly steps per piece."),
    ("ohp_pct", "Vendor overhead and profit on total basic cost (fraction)."),
    ("deco_rate", "All-in deco $ per step on the quote (paint + labor). Flat per vendor; a vendor tariff, not a complexity measure."),
    ("step_band", "deco_steps band: <30, 30-39, 40-49, 50-64, 65-79, 80-119, 120+."),
    ("parts_band", "n_injection_parts band: <6, 6-10, 11-15, 16-20, 21+."),
    ("deco_step_units", "deco_steps x booked units (denominator for deco $ per step)."),
    ("part_units", "n_injection_parts x booked units."),
    ("deco_landed", "Quoted deco $ per piece x booked units x freight, $ (quote rate, booked volume; rule D1)."),
    ("paint_landed", "Quoted paint $ per piece x booked units x freight, $."),
    ("deco_labor_landed", "Quoted deco labor $ per piece x booked units x freight, $."),
    ("assy_landed", "Quoted assembly labor $ per piece x booked units x freight, $."),
    ("molding_landed", "Quoted resin + molding + trimming $ per piece x booked units x freight, $ (NULL without a quote)."),
    ("components_landed", "Quoted components + PCBA + PCBA assembly $ per piece x booked units x freight, $ (NULL without a quote)."),
    ("quote_pkg_landed", "Quoted packaging $ per piece x booked units x freight, $."),
    ("quote_ohp_landed", "Quoted overhead and profit $ per piece (vendor unit cost - total basic) x booked units x freight, $."),
    ("quote_var_landed", "Quoted vendor unit cost + packaging x booked units x freight, $ (compare with variable_landed: quote vs booked)."),
    ("quote_ties_booked", "1 when quoted unit cost + packaging is within 10% of the tracker var_cost; 0 when the quote and booked cost diverge."),
    ("has_plm_line", "1 when the SKU-year is on the PLM line sheet (fact_plm_line, line-sheet year)."),
    ("volume_in3", "PLM product volume (W x H x D, in3). NULL when any dimension is outside 0.1-12.5 in (a few rows are in mm)."),
    ("volume_band", "volume_in3 band: <8, 8-15, 15-30, 30-60, 60+."),
    ("weight_oz", "PLM net weight, oz (NULL when 0 or missing)."),
    ("fx_mold_landed, fx_paint_mask_landed, fx_sample_landed, fx_working_model_landed, fx_mold_handling_landed",
     "PLM fixed cost by type (Ellie's consolidation, fact_plm_line) x freight, $."),
    ("fx_other_landed", "PLM fixed_other + fixed_unslotted (the part beyond the 4 PLM slots) x freight, $."),
    ("assy_step_units", "assy_steps x booked units (denominator for assembly $ per step; Sizer measure assy_per_step)."),
    ("quote_basic_landed", "Quoted total basic cost (before OH & profit) x booked units x freight, $ (denominator for the OH&P markup; Sizer measure ohp_rate)."),
]:
    d(c, t, DB_)
for p in ["magic", "premium", "miniature", "series", "licensed", "new_property", "first_in_series", "storytellers", "power_cord", "limited_qty", "core", "repaint"]:
    d(f"p_{p}", f"Sales-file pillar flag '{p}' (0/1).")
for c, t in [("photo_form_factor", "form_factor"), ("photo_silhouette_complexity", "silhouette_complexity"), ("photo_deco_color_count", "deco_color_count"),
             ("photo_deco_techniques", "deco_techniques"), ("photo_part_count_est", "part_count_est"), ("photo_magic_visible", "magic_visible_any"),
             ("photo_story_moment", "story_moment"), ("photo_display_readability", "display_readability"), ("photo_confidence", "confidence")]:
    d(c, "From photo_sku_year." + t + ": " + C[("*", t)].split(": ", 1)[-1])
d("object_name", "Table or view name.")
d("object_type", "TABLE or VIEW.")
d("tier", "explore (free read-only SQL), claim (governed view used for $ shown to Hallmark), meta (dictionary).")
d("grain", "What one row represents.")
d("primary_key", "Column(s) unique per row.")
d("row_count", "Rows at dictionary build time.")
d("description", "What the object or column means.")
d("column_name", "Column name.")
d("data_type", "SQL data type.")
d("null_pct", "Share of NULLs (0-1) at build time.")
d("distinct_count", "Distinct non-null values at build time.")
d("min_value, max_value", "Min / max at build time (as text).")
d("sample_values", "Up to 5 most frequent values (text columns).")
d("rule_id", "Rule identifier.")
d("applies_to", "Tables/views the rule applies to.")
d("rule", "What to do.")
d("why", "Why the rule exists (the trap).")

RULES = [
    ("K1", "all", "Join on (base_sku, season_year). base_sku alone repeats across years (20 SKUs in both 2025 and 2026 trackers).", "Cross-year double counting"),
    ("K2", "fact_sku_cost", "Filter has_units = 1 for tracker totals: 2025 $154.31M / 31.75% COS ex-tariff; 2026 $130.99M / 32.35%.", "Zero-unit rows are dropped/placeholder SKUs"),
    ("A1", "all ratio columns", "Aggregate ratios as SUM(numerator)/SUM(denominator), e.g. SUM(cop_dollars)/SUM(whsl_rev). Never AVG(cos_ex_tariff).", "Unweighted averages overweight tiny SKUs"),
    ("A2", "fact_sku_cost, views", "COS points on the line = $ / SUM(whsl_rev) x 100. Portfolio $ per COP point = $1.3228M (ref_metric dollars_per_cop_point, 2026 Aug LE gross revenue).", "Finance savings base; tracker revenue differs <1%"),
    ("A3", "fact_sku_cost", "Landed = (var_cost + fixed_pp) x 1.0515. Fixed $ that hit COS = fixed_total x 1.0515.", "Freight applies to fixed too"),
    ("A4", "fact_qty_2027", "2027 has no tariff and no booked revenue: use msrp x 0.5 x qty_latest as the revenue proxy and say so.", "Plan-stage data"),
    ("S1", "fact_sales_season", "Sales are retail Gold Crown comp stores, ML-only, excluding warehouse accounts; cost tables are booked wholesale units. Don't mix units across them; use ST % for sales, units for cost.", "Grain mismatch (3-4 pt dashboard delta)"),
    ("S2", "fact_sales_season", "2026 is partial (through 10/24, season_complete = 0). State it when comparing to 2025 full-season ST.", "ST rises through December"),
    ("C1", "fact_sku_cost", "cos_category is always NULL (source errors). Use dim_sku_year.category (sales files, ~68% coverage) and report coverage.", "Source column is #REF!/#N/A"),
    ("M1", "photo_*", "Photo attributes are model-extracted (confidence 0-1). Use them as cohort signals, not truth; magic truth = magic_flag; licensed and size never come from photos.", "Analysis-only licensed images; scale-normalized photos"),
    ("B1", "all", "Keepsakes only. Every row is brand Keepsakes; Hallmark Ornaments (HO) is separate and must not be mixed in from documents.", "Brand separation rule"),
    ("L1", "licensed_flag, licensor, property", "Licensed cost can be flagged, never a recommendation to drop a property; licensed IP changes need licensor approval.", "Multi-year licensor guarantees"),
    ("Q1", "fact_qty_2027, v_fixed_cost_amortization", "Any run-size change must recompute fixed per piece = fixed_total / new units.", "Fixed cost is amortized"),
    ("T1", "explore tier", "Exploratory results are labelled exploratory. Any $ or COS-point figure shown to Hallmark must be recomputed by the Sizer from a claim-tier view (v_*); promote useful queries into new views.", "Explore freely, claim deterministically"),
    ("T2", "explore tier", "Read-only: SELECT only, one statement, TOP/row limits, 30 s timeout. All queries are audited to Log Analytics.", "Governance"),
    ("V1", "fact_vendor_quote, fact_vendor_quote_pkg, fact_vendor_cost_impact",
     "30 Forward Freeland Thailand 2027 deco-plastic quotes: use to ground mechanisms and cite unit rates; never extrapolate across the full line or other vendors/countries.",
     "Sample scope: one vendor, one country, one year, non-magic only; explore tier, no claim-tier view"),
    ("V2", "fact_vendor_quote, fact_qty_2027",
     "Quote -> tracker: life_qty = qty_cost_sheet; fixed_total = mold + mask + photo sample + working model + mold-shot delivery + KC-approved tooling impacts; var_cost ~= vendor_unit_cost + packaging_pp + KC-approved product impacts. QHT4017 is not in fact_qty_2027; QXI7707's quote (11/11/26) postdates the 9/28 workbook.",
     "Tie-outs in data/curated/quote_tieouts.json; mask/mold impacts hit fixed cost, not var_cost"),
    ("V3", "fact_vendor_cost_impact",
     "KC decision = the red-font Yes/No (kc_decision); the template pre-prints both. Count approvals with kc_decision = 'yes'; kc_decision_inferred covers the 6 unmarked changes and is an inference.",
     "Reading the printed text counts every change as both approved and rejected"),
    ("P1", "fact_plm_line, dim_sku_year, fact_fixed_cost_component",
     "fact_plm_line keys on the line-sheet year (carryovers sit on the year they sell; original_sell_year + carryover_flag say where they came from). dim_sku_year / fact_fixed_cost_component key PLM on original_sell_year (10/30 pull), so a 2027 carryover's PLM values live there under its origin year. For current PLM values (11/06; 2027 11/30), dimensions, cost-sheet qty and fixed cost by type use fact_plm_line; claim views still run on the 10/30 tables.",
     "2027 line has 50 SKUs absent from dim_sku_year 2027; 2027 refresh changed 18 FOBs and 5 fixed totals (net -$4,174)"),
    ("P2", "fact_plm_line",
     "in_sell_year_scope = Hallmark's 'Cleaned up' tab: excludes carryovers and Amazon sell-off SKUs in 2025/2026 but keeps all rows in 2027, and is not the booked line: 28 (2025) / 16 (2026) carryovers with booked units are outside it and ~6.7% of tracker revenue (QFO, QSB, totes) is on no line sheet. For COS, use fact_sku_cost (has_units = 1); use the scope flag for new-design questions.",
     "Scope != booked line"),
    ("P3", "fact_plm_line, fact_fixed_cost_component",
     "PLM Total Fixed Cost can exceed the 4 Fixed Cost slots (60 / 103 / 37 SKU-years in 2025 / 2026 / 2027): that part is fixed_unslotted. The 7 fixed_* columns sum to fixed_total; fact_fixed_cost_component (4 slots) omits the unslotted part. Fixed Cost 1 isn't always mold: compare by type, never by slot.",
     "Slot-based component sums understate fixed cost"),
    ("D1", "fact_deco_quote",
     "The deco log is H.K.'s quote summary as of end-February, not booked cost: vendor_unit_cost + packaging_pp is within 5c of fact_sku_cost.var_cost on ~70-77% of SKUs and life_qty is the quoted LQ, not booked units. Use it for steps, per-step rates and vendor/mechanism comparisons; take $ and units from the trackers / claim views.",
     "Quote != booked"),
    ("D2", "fact_deco_quote",
     "Filter is_latest = 1 for one row per SKU-year (26 SKUs re-quoted in 2024, 2 in 2025), and join on (base_sku, season_year). Coverage: ~83% (2025) / ~78% (2026) of booked revenue; 2024 has no tracker or sales file.",
     "Re-quotes double count"),
    ("D3", "fact_deco_quote, fact_vendor_quote, ref_deco_step_kpi",
     "Deco $ per step is vendor-specific (2024-26 means: Mona 1.55c, Forward Freeland 1.65c, Right Source 1.97c, Apex 2.32c, Handsome 2.44c, Minimax 2.74c, Jetta 2.81c, Success 3.42c). Use the vendor's own rate, never FF's 1.65c line-wide. Hallmark's target is 40 average deco steps vs ~54 actual (ref_deco_step_kpi). A vendor/COO move is also a tooling, quality and lead-time decision: flag it, don't assume the rate gap alone.",
     "One-vendor rate misprices the line"),
    ("D4", "v_deco_build_explorer, fact_deco_quote, v_cohort_cos_explorer",
     "Complexity check for vendor/country gaps: before claiming a Sri Lanka vs Thailand (or any vendor) cost gap, compare deco steps and injection parts between the two groups. If the costlier group carries materially more steps or parts, the gap is design complexity that moves with the design, not vendor price: match on step_band / parts_band or size only the rate part (per-step rate, OH&P, packaging).",
     "ins-7ef02a203b (retired 12/02): 59 vs 35 steps and 14 vs 7 parts behind a 'factory only' $384K claim"),
    ("T1-27", "fact_sku_cost_2027",
     "2027 tracker rows live in fact_sku_cost_2027, not fact_sku_cost, so the 2025-26 claim views and R1-R5 keys are unchanged. Since 12/03 the claim-tier view v_sku_cost_2027 (has_units = 1) serves 2027 cost claims: $129.74M planned wholesale, 32.73% COS ex tariff (38.98% incl 20% tariff). Plan-stage: units are August authorized life qty; 2027 COS is the rolling plan, not booked, so say 'planned'. Quantity-cut and pre-cost-gate (R2) claims still size from v_qty_change_exposure (rule PG1).",
     "Keeps claim views stable; plan != booked"),
    ("T2-27", "ref_cos_category_2027, fact_sku_cost_2027",
     "The Summary (32.86% vs 31.3% target) covers 429 SKUs; Club Membership, Vault, Regional, Mini Accessories, #N/A and '0' (30 SKUs, $3.39M) are excluded by Hallmark (display kits, KOC Dreambox, reissue, HCE, cruise, employee gift). Filter fact_sku_cost_2027 to the Summary's categories to match it. Category COS targets differ widely (Accessories 64%, Family 21%): compare a category to its own target.",
     "Mixing excluded SKUs or a single target misstates category gaps"),
    ("T3-27", "fact_cos_tracker_2027_snapshot",
     "Snapshots are transcriptions of screenshots (model-read, then kept only if rows sum to the image's grand total). Use them for the trend (31.9% at 55% final on 5/20 -> 33.2% at 85% on 9/21 -> 32.9% on 11/2) and cite the header_text; current values come from ref_cos_category_2027.",
     "Image transcription; two snapshots can share a date"),
    ("PC1", "ref_precost_rate",
     "Hallmark's expected rates (Pre-Cost Form): compare a quote's per-step / per-part rates with the rate for its vendor location (Mona, FF -> 'Sri Lanka/Thailand/Indonesia'; Jetta, Apex, Minimax, Success -> China Tier 1/2; Right Source -> Vietnam). State as_of: labor 3/2026, masks 2020-2022, resin 2/2025, electronics 2/2025 (modules), speakers 2017. The form lands pre-cost within ~8-10% of goal (Gary 12/03); a gap inside that band is noise.",
     "Stale or wrong-location rates create fake gaps"),
    ("PC2", "fact_component_cost_2019",
     "Component prices are 2017-2019 quotes: use for which components a SKU carries and their relative cost, not for current $ (Gary: 'old, but some of those don't change').",
     "Vintage"),
    ("MG1", "fact_plm_line, v_sku_magic_tier (magic_tier), photo_*, magic_flag",
     "Compare magic SKUs within the same magic_tier (or rank). Storytellers and linked_interactive pieces carry a radio module (~$1.60) and power cord; comparing them with single-function magic overstates the gap. magic_flag stays the yes/no truth; magic_tier is the level.",
     "Gary 12/03: 'if the agent is looking at magic SKUs equally, one for one, that's wrong'"),
    ("CO1", "coo, coo_code (fact_sku_cost, fact_sku_cost_2027, fact_plm_line, dim_line_sheet_2027, dim_sku_year, v_cohort_cos_explorer, v_coo_vendor_compare)",
     "Country of origin is text like 'Sri Lanka [LK]'; filter on coo_code where present. COO shifts: join a SKU's rows across season years (fact_sku_cost 2025-26, fact_sku_cost_2027, fact_plm_line 2025-27). Vendor -> COO: Mona = LK, Forward Freeland = TH, Jetta / Apex / Minimax / Success = CN, Right Source = VN (+CN), Handsome / Wan Ho = ID.",
     "Brooke 12/03: COO shifts and their cost effect"),
    ("PG1", "v_qty_change_exposure, v_sku_cost_2027, fact_sku_cost_2027, fact_qty_2027",
     "'Started above target' / pre-cost above target for 2027 (the pre-cost gate, golden R2) is answered from v_qty_change_exposure: Hallmark's 9/28 Qty COS, 407 SKUs, pre_cost_over_target_flag = 94; 57 of them still above target at vendor landed cost (landed_actual > target_cost). The 11/2 tracker (v_sku_cost_2027, 430 SKUs) counts 98 only because it adds 25 SKUs set after 9/28 (6 above target); on the 405 shared SKUs the two agree exactly. Lead with 94 / 57 and name the 9/28 Qty COS; if you add the tracker view, label it '11/2 plan, 430 SKUs' and compare its landed per unit (cop_dollars / units) with target_cost_landed, never final_cost_landed (a variable cost, not landed).",
     "Two snapshots with different SKU counts; final_cost_landed is not landed"),
]


# v_sku_cost_2027: claim-tier projection of the 2027 COS Tracker (fact_sku_cost_2027, has_units = 1)
V27 = "v_sku_cost_2027"
for c in ["season_year", "base_sku", "cos_category", "line_planning_category", "merchant", "coo", "coo_code", "price_band", "unit_band",
          "units", "whsl_rev", "cop_dollars", "variable_landed", "fixed_landed", "tariff_amt", "cost_plus_tariff",
          "target_cost_landed", "pre_cost_landed", "final_cost_landed", "cost_status"]:
    C[(V27, c)] = C.get(("fact_sku_cost_2027", c)) or C.get(("*", c)) or C[("v_cohort_cos_explorer", c)]


def build():
    con = L.connect(); cur = con.cursor()
    cur.execute("""DROP TABLE IF EXISTS dbo.meta_table; DROP TABLE IF EXISTS dbo.meta_column; DROP TABLE IF EXISTS dbo.meta_rule;
        CREATE TABLE dbo.meta_table (object_name NVARCHAR(128) NOT NULL PRIMARY KEY, object_type NVARCHAR(16), tier NVARCHAR(16),
            grain NVARCHAR(400), primary_key NVARCHAR(200), row_count BIGINT, description NVARCHAR(1000));
        CREATE TABLE dbo.meta_column (object_name NVARCHAR(128) NOT NULL, column_name NVARCHAR(128) NOT NULL, data_type NVARCHAR(64),
            description NVARCHAR(1000), null_pct FLOAT, distinct_count BIGINT, min_value NVARCHAR(200), max_value NVARCHAR(200),
            sample_values NVARCHAR(1000), PRIMARY KEY (object_name, column_name));
        CREATE TABLE dbo.meta_rule (rule_id NVARCHAR(8) NOT NULL PRIMARY KEY, applies_to NVARCHAR(200), [rule] NVARCHAR(1000), why NVARCHAR(400));""")
    con.commit()
    objs = cur.execute("""SELECT TABLE_NAME, TABLE_TYPE FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = 'dbo' ORDER BY TABLE_TYPE, TABLE_NAME""").fetchall()
    missing, trows, crows = [], [], []
    for name, typ in objs:
        is_view = typ == "VIEW"
        if not is_view and name not in TABLES:
            missing.append(f"table {name}"); continue
        n = cur.execute(f"SELECT COUNT(*) FROM dbo.[{name}]").fetchone()[0]
        if is_view:
            tier, grain, key, desc = "claim", "one row per SKU-year (see description)", "base_sku, season_year", VIEWS.get(name)
            if not desc:
                missing.append(f"view {name}")
        else:
            tier, grain, key, desc = TABLES[name]
        trows.append((name, "VIEW" if is_view else "TABLE", tier, grain, key, n, desc))
        cols = cur.execute("SELECT COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ? ORDER BY ORDINAL_POSITION", (name,)).fetchall()
        for col, dt in cols:
            desc_c = C.get((name, col)) or C.get(("*", col))
            if not desc_c:
                missing.append(f"{name}.{col}")
            if n and not name.startswith("meta_"):
                textual = dt in ("nvarchar", "varchar", "nchar", "char")
                mm = "" if textual else f", CAST(MIN([{col}]) AS NVARCHAR(200)), CAST(MAX([{col}]) AS NVARCHAR(200))"
                st = cur.execute(f"SELECT CAST(SUM(CASE WHEN [{col}] IS NULL THEN 1 ELSE 0 END) AS FLOAT)/COUNT(*), COUNT(DISTINCT [{col}]){mm} FROM dbo.[{name}]").fetchone()
                null_pct, dc = round(st[0], 4), st[1]
                mn, mx = (st[2], st[3]) if not textual else (None, None)
                samples = None
                if textual and dc:
                    top = cur.execute(f"SELECT TOP 5 LEFT([{col}], 60) FROM dbo.[{name}] WHERE [{col}] IS NOT NULL GROUP BY [{col}] ORDER BY COUNT(*) DESC").fetchall()
                    samples = " | ".join(str(t[0]) for t in top)
            else:
                null_pct = dc = mn = mx = samples = None
            crows.append((name, col, dt, desc_c, null_pct, dc, mn, mx, samples))
    cur.executemany("INSERT INTO dbo.meta_table VALUES (?,?,?,?,?,?,?)", trows)
    cur.executemany("INSERT INTO dbo.meta_column VALUES (?,?,?,?,?,?,?,?,?)", crows)
    cur.executemany("INSERT INTO dbo.meta_rule VALUES (?,?,?,?)", RULES)
    for t in ("meta_table", "meta_column", "meta_rule"):
        cur.execute(f"GRANT SELECT ON dbo.{t} TO keepsakes_reader;")
    con.commit()
    write_md(trows, crows)
    print(f"dictionary: {len(trows)} objects, {len(crows)} columns, {len(RULES)} rules; undocumented: {missing}")
    return not missing


def write_md(trows, crows):
    out = [f"# Keepsakes pilot data dictionary\n\nGenerated {datetime.date.today()} by `dataprep/data_dictionary.py` from Azure SQL "
           "`sqldb-keepsakes-cos` (also queryable in SQL: `meta_table`, `meta_column`, `meta_rule`).\n",
           "**Tiers.** *explore* = any agent may run read-only SQL over these tables to discover. *claim* = governed views; every $ or COS-point "
           "figure shown to Hallmark is recomputed from these. *meta* = this dictionary.\n",
           "## Rules and traps\n", "| ID | Applies to | Rule | Why |", "|---|---|---|---|"]
    out += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |" for r in RULES]
    out += ["\n## Objects\n", "| Object | Type | Tier | Grain | Key | Rows | Description |", "|---|---|---|---|---|---|---|"]
    out += [f"| `{t[0]}` | {t[1]} | {t[2]} | {t[3]} | {t[4]} | {t[5]:,} | {t[6]} |" for t in trows]
    for t in trows:
        if t[0].startswith("meta_"):
            continue
        out += [f"\n### `{t[0]}`\n", "| Column | Type | Null % | Distinct | Range / top values | Description |", "|---|---|---|---|---|---|"]
        for c in [c for c in crows if c[0] == t[0]]:
            rng = c[8] if c[8] else (f"{c[6]} .. {c[7]}" if c[6] is not None else "")
            out.append(f"| `{c[1]}` | {c[2]} | {'' if c[4] is None else f'{c[4]*100:.0f}%'} | {'' if c[5] is None else c[5]} | {str(rng).replace('|', '/')[:90]} | {c[3]} |")
    open(os.path.join(HERE, "DATA_DICTIONARY.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")


if __name__ == "__main__":
    sys.exit(0 if build() else 1)
