"""Claim-tier views (T-SQL, Azure SQL). Every $ / COS-point figure shown to Hallmark is recomputed from these by the
deterministic Sizer. Agents may also explore the base tables with their own read-only SQL (keepsakes_explorer);
useful exploratory queries get promoted into new views here. SKU grain on purpose: the Sizer aggregates.

  python dataprep\\views.py build      # writes dataprep\\sql\\views.tsql.sql (load_sql.py applies it)
  python dataprep\\views.py validate   # runs the tie-outs against the views in Azure SQL
"""
import json, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CUR = os.path.join(os.environ.get("KEEPSAKES_DATA_ROOT", ROOT), "data", "curated")
SQLDIR = os.path.join(os.path.dirname(__file__), "sql")

UNIT_BAND = """CASE WHEN {u} IS NULL OR {u} <= 0 THEN 'none' WHEN {u} < 5000 THEN '<5K' WHEN {u} < 10000 THEN '5-10K'
       WHEN {u} < 20000 THEN '10-20K' WHEN {u} < 40000 THEN '20-40K' ELSE '40K+' END"""

COMP = """(SELECT base_sku, season_year,
        SUM(CASE WHEN component = 'mold' THEN amount ELSE 0 END) AS fx_mold,
        SUM(CASE WHEN component = 'mold_handling' THEN amount ELSE 0 END) AS fx_mold_handling,
        SUM(CASE WHEN component = 'paint_mask' THEN amount ELSE 0 END) AS fx_paint_mask,
        SUM(CASE WHEN component = 'sample' THEN amount ELSE 0 END) AS fx_sample,
        SUM(CASE WHEN component = 'working_model' THEN amount ELSE 0 END) AS fx_working_model,
        SUM(CASE WHEN component = 'other' THEN amount ELSE 0 END) AS fx_other
   FROM fact_fixed_cost_component GROUP BY base_sku, season_year)"""

PILLARS = ["magic", "premium", "miniature", "series", "licensed", "new_property", "first_in_series", "storytellers",
           "power_cord", "limited_qty", "core", "repaint"]
PILLAR = "(SELECT base_sku, season_year,\n" + ",\n".join(
    f"        MAX(CASE WHEN attribute = '{p}' THEN value END) AS p_{p}" for p in PILLARS) + \
    "\n   FROM dim_sku_attribute GROUP BY base_sku, season_year)"

PHOTO_COLS = ("ph.form_factor AS photo_form_factor, ph.silhouette_complexity AS photo_silhouette_complexity, "
              "ph.deco_color_count AS photo_deco_color_count, ph.deco_techniques AS photo_deco_techniques, "
              "ph.part_count_est AS photo_part_count_est, ph.magic_visible_any AS photo_magic_visible, "
              "ph.story_moment AS photo_story_moment, ph.display_readability AS photo_display_readability, "
              "ph.confidence AS photo_confidence, ph.thumb_256")

VIEWS = {
"v_sku_cost_waterfall": """
SELECT c.season_year, c.base_sku, d.design_desc, d.brand, d.category, d.licensed_flag, d.magic_flag, d.feature_group,
       d.coo, d.price_band, c.msrp, c.wholesale, c.units, c.whsl_rev,
       c.target_cost_landed, c.pre_cost_landed, c.final_cost_landed,
       c.var_cost, c.fixed_pp, c.freight_rate, c.landed, c.tariff_pct, c.tariff_amt,
       c.cop_dollars, c.cos_ex_tariff, c.cos_incl_tariff,
       c.landed - c.target_cost_landed AS landed_vs_target_pp,
       CASE WHEN c.landed > c.target_cost_landed THEN 1 ELSE 0 END AS over_target_flag,
       c.cost_status, c.source_file, c.snapshot
  FROM fact_sku_cost c LEFT JOIN dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
 WHERE c.has_units = 1""",

"v_fixed_cost_amortization": f"""
SELECT x.season_year, x.base_sku, d.design_desc, d.licensed_flag, d.magic_flag, d.feature_group, d.coo, d.material,
       d.carryover_flag, d.dev_path, x.revenue_basis, x.units, x.whsl_rev, x.fixed_total,
       CAST(x.fixed_total AS {{DBL}}) / NULLIF(x.units, 0) AS fixed_pp,
       x.fixed_total * 1.0515 AS fixed_landed,
       x.fixed_total * 1.0515 / NULLIF(x.whsl_rev, 0) AS fixed_cos_share,
       CAST(x.fixed_total AS {{DBL}}) / NULLIF(x.units, 0) * 1.0515 / NULLIF(x.landed, 0) AS fixed_share_landed,
       x.landed, x.cos_ex_tariff,
       {UNIT_BAND.format(u='x.units')} AS unit_band,
       x.fixed_total * 1.0515 * (1.0 / 0.9 - 1.0) AS exposure_if_qty_cut_10pct,
       c.fx_mold, c.fx_mold_handling, c.fx_paint_mask, c.fx_sample, c.fx_working_model, c.fx_other,
       x.source_file
  FROM (SELECT season_year, base_sku, 'tracker' AS revenue_basis, units, whsl_rev, fixed_total, landed, cos_ex_tariff, source_file
          FROM fact_sku_cost WHERE has_units = 1
        UNION ALL
        SELECT season_year, base_sku, 'msrp_x_0.5_proxy' AS revenue_basis, qty_latest, msrp * 0.5 * qty_latest, fixed_total,
               landed_actual, landed_actual / NULLIF(msrp * 0.5, 0), source_file
          FROM fact_qty_2027 WHERE qty_latest > 0) x
  LEFT JOIN dim_sku_year d ON d.base_sku = x.base_sku AND d.season_year = x.season_year
  LEFT JOIN {COMP} c ON c.base_sku = x.base_sku AND c.season_year = x.season_year""",

"v_qty_change_exposure": """
SELECT q.season_year, q.base_sku, d.design_desc, d.licensed_flag, d.magic_flag, d.feature_group, d.coo,
       q.msrp, q.qty_cost_sheet, q.qty_latest, q.qty_change, q.qty_change_pct, q.qty_band,
       CASE WHEN q.qty_change_pct < -0.10 THEN 1 ELSE 0 END AS qty_drop_gt10_flag,
       q.fixed_total, q.var_cost, q.target_cost, q.pre_cost, q.fob_plm, q.fob_actual, q.landed_plm, q.landed_actual,
       q.landed_diff_total AS exposure_landed_diff_total,
       q.fixed_total * (1.0 - CAST(q.qty_latest AS {DBL}) / NULLIF(q.qty_cost_sheet, 0)) * 1.0515 AS exposure_fixed_amortization,
       CASE WHEN q.pre_cost > 0 AND q.pre_cost > q.target_cost THEN 1 ELSE 0 END AS pre_cost_over_target_flag,
       q.ml_cost_impact, q.up_to_80_flag, q.target_cos, q.actual_landed_cos,
       q.creative_status, q.sourcing_status, q.source_file, q.snapshot
  FROM fact_qty_2027 q LEFT JOIN dim_sku_year d ON d.base_sku = q.base_sku AND d.season_year = q.season_year""",

"v_sell_through_by_attribute": f"""
SELECT s.season_year, s.base_sku, d.design_desc, d.category, d.sub_category, d.licensed_flag, d.magic_flag,
       d.feature_group, d.coo, d.price_band, d.licensor, d.property,
       {', '.join('p.p_' + p for p in PILLARS)},
       s.units_shipped, s.units_sold, s.dollars_sold, s.st_pct, s.dollars_per_store, s.units_per_store,
       s.sites_selling, s.sites_shipping, s.season_complete, s.as_of_date,
       c.units AS units_booked, c.whsl_rev, c.cop_dollars, c.cos_ex_tariff, c.fixed_total,
       {UNIT_BAND.format(u='c.units')} AS unit_band,
       {PHOTO_COLS},
       s.source_file
  FROM fact_sales_season s
  LEFT JOIN dim_sku_year d ON d.base_sku = s.base_sku AND d.season_year = s.season_year
  LEFT JOIN {PILLAR} p ON p.base_sku = s.base_sku AND p.season_year = s.season_year
  LEFT JOIN fact_sku_cost c ON c.base_sku = s.base_sku AND c.season_year = s.season_year
  LEFT JOIN photo_sku_year ph ON ph.base_sku = s.base_sku AND ph.season_year = s.season_year""",

"v_cohort_cos_explorer": f"""
SELECT c.season_year, c.base_sku, d.category, d.licensed_flag, d.magic_flag, d.feature_group, d.coo, d.material,
       d.price_band, d.carryover_flag, d.dev_path,
       {UNIT_BAND.format(u='c.units')} AS unit_band,
       c.units, c.whsl_rev, c.cop_dollars,
       c.var_cost * c.units * c.freight_rate AS variable_landed,
       c.fixed_total * c.freight_rate AS fixed_landed,
       c.tariff_amt, c.cost_plus_tariff,
       s.units_shipped, s.units_sold, s.st_pct, s.season_complete,
       {PHOTO_COLS}
  FROM fact_sku_cost c
  LEFT JOIN dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
  LEFT JOIN fact_sales_season s ON s.base_sku = c.base_sku AND s.season_year = c.season_year
  LEFT JOIN photo_sku_year ph ON ph.base_sku = c.base_sku AND ph.season_year = c.season_year
 WHERE c.has_units = 1""",

"v_deco_build_explorer": f"""
SELECT c.season_year, c.base_sku, d.category, d.licensed_flag, d.magic_flag, d.feature_group, d.coo, d.material,
       d.price_band, d.carryover_flag, d.dev_path,
       {UNIT_BAND.format(u='c.units')} AS unit_band,
       COALESCE(ser.p_series, 0) AS p_series,
       c.units, c.whsl_rev, c.cop_dollars,
       c.var_cost * c.units * c.freight_rate AS variable_landed,
       c.fixed_total * c.freight_rate AS fixed_landed,
       CASE WHEN q.base_sku IS NULL THEN 0 ELSE 1 END AS has_deco_quote,
       q.vendor, q.vendor_code, q.price_band_hk, q.deco_steps, q.deco_steps_nonstd, q.n_injection_parts, q.n_molds,
       q.assy_steps, q.ohp_pct, q.deco_cost_per_step AS deco_rate,
       CASE WHEN q.deco_steps IS NULL THEN NULL WHEN q.deco_steps < 30 THEN '<30' WHEN q.deco_steps < 40 THEN '30-39'
            WHEN q.deco_steps < 50 THEN '40-49' WHEN q.deco_steps < 65 THEN '50-64' WHEN q.deco_steps < 80 THEN '65-79'
            WHEN q.deco_steps < 120 THEN '80-119' ELSE '120+' END AS step_band,
       CASE WHEN q.n_injection_parts IS NULL THEN NULL WHEN q.n_injection_parts < 6 THEN '<6'
            WHEN q.n_injection_parts < 11 THEN '6-10' WHEN q.n_injection_parts < 16 THEN '11-15'
            WHEN q.n_injection_parts < 21 THEN '16-20' ELSE '21+' END AS parts_band,
       CAST(q.deco_steps AS {{DBL}}) * c.units AS deco_step_units,
       CAST(q.n_injection_parts AS {{DBL}}) * c.units AS part_units,
       q.deco_cost_pp * c.units * c.freight_rate AS deco_landed,
       q.paint_pp * c.units * c.freight_rate AS paint_landed,
       q.deco_labor_pp * c.units * c.freight_rate AS deco_labor_landed,
       q.assy_labor_pp * c.units * c.freight_rate AS assy_landed,
       CASE WHEN q.base_sku IS NOT NULL THEN
            (COALESCE(q.resin_pp, 0) + COALESCE(q.molding_pp, 0) + COALESCE(q.trimming_pp, 0)) * c.units * c.freight_rate END
           AS molding_landed,
       CASE WHEN q.base_sku IS NOT NULL THEN
            (COALESCE(q.pcba_pp, 0) + COALESCE(q.pcba_assy_pp, 0) + COALESCE(q.components_pp, 0)) * c.units * c.freight_rate END
           AS components_landed,
       q.packaging_pp * c.units * c.freight_rate AS quote_pkg_landed,
       (q.vendor_unit_cost - q.total_basic_pp) * c.units * c.freight_rate AS quote_ohp_landed,
       (q.vendor_unit_cost + COALESCE(q.packaging_pp, 0)) * c.units * c.freight_rate AS quote_var_landed,
       CASE WHEN q.base_sku IS NULL THEN NULL
            WHEN ABS(q.vendor_unit_cost + COALESCE(q.packaging_pp, 0) - c.var_cost) <= 0.10 * c.var_cost THEN 1 ELSE 0 END
           AS quote_ties_booked,
       CASE WHEN p.base_sku IS NULL THEN 0 ELSE 1 END AS has_plm_line,
       CASE WHEN p.width_in BETWEEN 0.2 AND 12.5 AND p.height_in BETWEEN 0.2 AND 12.5 AND p.depth_in BETWEEN 0.1 AND 12.5
            THEN p.volume_in3 END AS volume_in3,
       CASE WHEN NOT (p.width_in BETWEEN 0.2 AND 12.5 AND p.height_in BETWEEN 0.2 AND 12.5 AND p.depth_in BETWEEN 0.1 AND 12.5)
              OR p.volume_in3 IS NULL THEN NULL
            WHEN p.volume_in3 < 8 THEN '<8' WHEN p.volume_in3 < 15 THEN '8-15' WHEN p.volume_in3 < 30 THEN '15-30'
            WHEN p.volume_in3 < 60 THEN '30-60' ELSE '60+' END AS volume_band,
       NULLIF(p.net_weight_oz, 0) AS weight_oz,
       p.fixed_mold * c.freight_rate AS fx_mold_landed,
       p.fixed_paint_mask * c.freight_rate AS fx_paint_mask_landed,
       p.fixed_dept_sample * c.freight_rate AS fx_sample_landed,
       p.fixed_working_model * c.freight_rate AS fx_working_model_landed,
       p.fixed_mold_handling * c.freight_rate AS fx_mold_handling_landed,
       CASE WHEN p.base_sku IS NOT NULL THEN (COALESCE(p.fixed_other, 0) + COALESCE(p.fixed_unslotted, 0)) * c.freight_rate END
           AS fx_other_landed,
       s.units_shipped, s.units_sold, s.st_pct, s.season_complete, ph.form_factor AS photo_form_factor,
       CAST(q.assy_steps AS {{DBL}}) * c.units AS assy_step_units,
       q.total_basic_pp * c.units * c.freight_rate AS quote_basic_landed
  FROM fact_sku_cost c
  LEFT JOIN dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
  LEFT JOIN fact_deco_quote q ON q.base_sku = c.base_sku AND q.season_year = c.season_year AND q.is_latest = 1
  LEFT JOIN fact_plm_line p ON p.base_sku = c.base_sku AND p.season_year = c.season_year
  LEFT JOIN fact_sales_season s ON s.base_sku = c.base_sku AND s.season_year = c.season_year
  LEFT JOIN photo_sku_year ph ON ph.base_sku = c.base_sku AND ph.season_year = c.season_year
  LEFT JOIN (SELECT base_sku, season_year, MAX(value) AS p_series FROM dim_sku_attribute WHERE attribute = 'series'
              GROUP BY base_sku, season_year) ser ON ser.base_sku = c.base_sku AND ser.season_year = c.season_year
 WHERE c.has_units = 1""",

"v_coo_vendor_compare": """
SELECT c.season_year, c.base_sku, c.coo, d.supplier_code, d.sourcing_config, d.price_band, d.feature_group, d.magic_flag,
       d.licensed_flag, d.material, c.units, c.whsl_rev, c.var_cost, c.fixed_pp, c.landed, c.tariff_pct,
       c.var_cost * c.freight_rate / NULLIF(c.wholesale, 0) AS variable_cos,
       c.fixed_pp * c.freight_rate / NULLIF(c.wholesale, 0) AS fixed_cos,
       c.cos_ex_tariff, c.cos_incl_tariff
  FROM fact_sku_cost c LEFT JOIN dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
 WHERE c.has_units = 1""",

"v_sku_magic_tier": """
SELECT p.season_year, p.base_sku, p.in_sell_year_scope, p.features, p.magic_tier, p.magic_tier_rank, p.magic_light, p.magic_sound,
       p.magic_motion, p.storyteller_flag, p.radio_link_flag, p.power_cord_flag, p.power_source, p.battery_size, p.n_batteries
  FROM fact_plm_line p""",

"v_sku_cost_2027": f"""
SELECT c.season_year, c.base_sku, c.cos_category, c.line_planning_category, c.merchant, c.coo, c.coo_code, d.price_band,
       {UNIT_BAND.format(u='c.units')} AS unit_band,
       c.units, c.whsl_rev, c.cop_dollars,
       c.var_cost * c.units * c.freight_rate AS variable_landed,
       c.fixed_total * c.freight_rate AS fixed_landed,
       c.tariff_amt, c.cost_plus_tariff,
       c.target_cost_landed, c.pre_cost_landed, c.final_cost_landed, c.cost_status
  FROM fact_sku_cost_2027 c
  LEFT JOIN dim_sku_year d ON d.base_sku = c.base_sku AND d.season_year = c.season_year
 WHERE c.has_units = 1""",
}


def render():
    return "\n".join(f"CREATE OR ALTER VIEW dbo.{name} AS\n{body.replace('{DBL}', 'FLOAT').strip()};\nGO\n"
                     for name, body in VIEWS.items())


def build():
    os.makedirs(SQLDIR, exist_ok=True)
    open(os.path.join(SQLDIR, "views.tsql.sql"), "w", encoding="utf-8").write(
        "-- Generated by dataprep\\views.py. Do not edit by hand.\n\n" + render())
    stale = os.path.join(SQLDIR, "views.duckdb.sql")
    if os.path.exists(stale):
        os.remove(stale)
    print("wrote", SQLDIR)


def validate():
    sys.path.insert(0, os.path.dirname(__file__))
    import load_sql
    cur = load_sql.connect().cursor()
    q = lambda s: cur.execute(s).fetchall()
    res = {v: q(f"SELECT COUNT(*) FROM dbo.{v}")[0][0] for v in VIEWS}
    r1 = q("SELECT COUNT(*), SUM(exposure_landed_diff_total) FROM dbo.v_qty_change_exposure WHERE qty_drop_gt10_flag = 1")[0]
    r2 = q("SELECT SUM(pre_cost_over_target_flag) FROM dbo.v_qty_change_exposure")[0][0]
    trk = q("SELECT season_year, SUM(whsl_rev), SUM(cop_dollars)/SUM(whsl_rev) FROM dbo.v_cohort_cos_explorer GROUP BY season_year ORDER BY 1")
    band = dict(q("SELECT unit_band, SUM(fixed_total)/SUM(units) FROM dbo.v_fixed_cost_amortization WHERE season_year = 2026 GROUP BY unit_band"))
    fixed_pts = q("SELECT season_year, SUM(fixed_landed)/SUM(whsl_rev) FROM dbo.v_fixed_cost_amortization GROUP BY season_year ORDER BY 1")
    magic = q("""SELECT magic_flag, SUM(cop_dollars)/SUM(whsl_rev), SUM(units_sold)/SUM(units_shipped) FROM dbo.v_cohort_cos_explorer
                 WHERE season_year = 2025 AND units_shipped > 0 GROUP BY magic_flag ORDER BY 1""")
    photo_cov = q("""SELECT SUM(CASE WHEN photo_form_factor IS NOT NULL THEN whsl_rev ELSE 0 END)/SUM(whsl_rev)
                     FROM dbo.v_cohort_cos_explorer WHERE season_year = 2026""")[0][0]
    dup = {v: q(f"SELECT COUNT(*) - COUNT(DISTINCT CONCAT(base_sku, '-', season_year)) FROM dbo.{v}")[0][0] for v in VIEWS}
    deco_rev = dict(q("SELECT season_year, SUM(whsl_rev) FROM dbo.v_deco_build_explorer GROUP BY season_year"))
    deco_cov = dict(q("""SELECT season_year, SUM(CASE WHEN has_deco_quote = 1 THEN whsl_rev ELSE 0 END) / SUM(whsl_rev)
                         FROM dbo.v_deco_build_explorer WHERE season_year IN (2025, 2026) GROUP BY season_year"""))
    rate = dict(q("""SELECT vendor, SUM(deco_landed) / SUM(deco_step_units * 1.0515) FROM dbo.v_deco_build_explorer
                     WHERE season_year IN (2025, 2026) AND has_deco_quote = 1 AND vendor IN ('Mona', 'Forward Freeland') GROUP BY vendor"""))
    mt = dict(q("SELECT season_year, COUNT(*) FROM dbo.v_sku_magic_tier WHERE in_sell_year_scope = 1 AND magic_tier IS NOT NULL GROUP BY season_year"))
    # PG1: the 9/28 Qty COS (R2 = 94) and the 11/2 tracker (98) may differ only by SKU scope, never on a shared SKU
    pg = q("""SELECT SUM(CASE WHEN a.pre_cost_over_target_flag = 1 THEN 1 ELSE 0 END),
                     SUM(CASE WHEN b.pre_cost_landed > b.target_cost_landed THEN 1 ELSE 0 END),
                     SUM(CASE WHEN a.base_sku IS NOT NULL AND b.base_sku IS NOT NULL
                               AND a.pre_cost_over_target_flag <> CASE WHEN b.pre_cost_landed > b.target_cost_landed THEN 1 ELSE 0 END
                              THEN 1 ELSE 0 END)
                FROM dbo.v_qty_change_exposure a FULL JOIN dbo.v_sku_cost_2027 b ON b.base_sku = a.base_sku""")[0]
    fin = q("SELECT COUNT(*) FROM dbo.fact_sku_cost_2027 WHERE final_cost_landed > 0 AND ABS(final_cost_landed - var_cost) >= 0.011")[0][0]
    c27 = q("SELECT COUNT(*), SUM(whsl_rev), SUM(cop_dollars) / SUM(whsl_rev) FROM dbo.v_sku_cost_2027")[0]
    checks = {
        "R1_skus_165": r1[0] == 165, "R1_exposure_863691": abs(r1[1] - 863691) < 1, "R2_pre_gt_target_94": r2 == 94,
        "tracker_2025_rev": abs(trk[0][1] - 154.31e6) < 0.05e6, "tracker_2026_rev": abs(trk[1][1] - 130.99e6) < 0.05e6,
        "fixed_pp_lt5k_2026_4.37": abs(band["<5K"] - 4.373) < 0.01, "fixed_pp_40k_2026_0.25": abs(band["40K+"] - 0.252) < 0.01,
        "fixed_pts_6.1_6.3": all(0.058 < p < 0.066 for y, p in fixed_pts if y in (2025, 2026)),
        "no_duplicate_sku_year": all(v == 0 for v in dup.values()),
        "photo_coverage_2026_rev_gt_0.9": photo_cov > 0.9,
        "deco_view_rev_ties_tracker": all(abs(deco_rev.get(y, 0) - r) < 1 for y, r in ((t[0], t[1]) for t in trk)),
        "deco_view_coverage_2025_0.83_2026_0.78": abs(deco_cov[2025] - 0.83) < 0.01 and abs(deco_cov[2026] - 0.78) < 0.01,
        "deco_rate_mona_1.55c_ff_1.65c": abs(rate["Mona"] - 0.0155) < 0.0003 and abs(rate["Forward Freeland"] - 0.0165) < 0.0003,
        "magic_tier_in_scope_478_434_492": mt == {2025: 478, 2026: 434, 2027: 492},
        "PG1_r2_qty_94_tracker_98_shared_agree": tuple(pg) == (94, 98, 0),
        "PG1_final_cost_is_var_cost_2027": fin == 0,
        "cost_2027_430_skus_129.74M_32.73pct": c27[0] == 430 and abs(c27[1] - 129.74e6) < 0.01e6 and abs(c27[2] - 0.3273) < 0.0001,
    }
    out = {"engine": "Azure SQL", "rows": res, "R1": list(r1), "R2": r2, "tracker": [list(t) for t in trk], "fixed_pp_by_band_2026": band,
           "fixed_pts": [list(f) for f in fixed_pts], "magic_2025_cos_st": [list(m) for m in magic], "photo_rev_coverage_2026": photo_cov,
           "duplicates": dup, "deco_view_coverage": deco_cov, "deco_rate": rate, "checks": checks}
    print(json.dumps(out, indent=1, default=str))
    json.dump(out, open(os.path.join(CUR, "view_validation.json"), "w"), indent=1, default=str)
    ok = all(checks.values())
    print("ALL VIEW CHECKS PASS" if ok else "VIEW CHECK FAILURE")
    return ok


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    else:
        sys.exit(0 if validate() else 1)
