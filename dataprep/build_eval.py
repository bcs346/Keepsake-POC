"""Build the eval set from Hallmark's 'what good looks like' material + rediscovery answer keys from the governed views.

Output: data\\curated\\eval\\rubric_v1.json, golden_v1.jsonl  -> uploaded to the `eval` container.
Answer keys for R-tests are computed from the same views the agents use, so they can't drift from the data.
"""
import json, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from views import CUR  # noqa: E402
import load_sql  # noqa: E402

OUT = os.path.join(CUR, "eval")
os.makedirs(OUT, exist_ok=True)

cur = load_sql.connect().cursor()
one = lambda q: cur.execute(q).fetchone()
allr = lambda q: [tuple(r) for r in cur.execute(q).fetchall()]

r1 = one("SELECT COUNT(*), ROUND(SUM(exposure_landed_diff_total), 0) FROM dbo.v_qty_change_exposure WHERE qty_drop_gt10_flag = 1")
r1net = one("SELECT ROUND(SUM(exposure_landed_diff_total), 0) FROM dbo.v_qty_change_exposure")[0]
r2 = one("""SELECT SUM(pre_cost_over_target_flag),
                   SUM(CASE WHEN pre_cost_over_target_flag = 1 AND landed_actual > target_cost THEN 1 ELSE 0 END)
              FROM dbo.v_qty_change_exposure""")
r3 = one("""SELECT ROUND(SUM(CASE WHEN ml_cost_impact > 0 THEN ml_cost_impact END), 0), ROUND(SUM(CASE WHEN ml_cost_impact < 0 THEN ml_cost_impact END), 0),
                   ROUND(SUM(ml_cost_impact), 0), SUM(up_to_80_flag) FROM dbo.v_qty_change_exposure""")
r4 = allr("""SELECT season_year, ROUND(SUM(cop_dollars)/SUM(whsl_rev), 4), ROUND(SUM(cost_plus_tariff)/SUM(whsl_rev), 4),
                    ROUND(SUM(tariff_amt), 0) FROM dbo.v_cohort_cos_explorer GROUP BY season_year ORDER BY 1""")
r5 = allr("""SELECT category, ROUND(SUM(cop_dollars)/SUM(whsl_rev), 3) FROM dbo.v_cohort_cos_explorer
             WHERE season_year = 2026 AND category IN ('Accessories','Mini Accessories','Line Extension','Magic','Family','Baby')
             GROUP BY category ORDER BY 2 DESC""")
r5cov = one("""SELECT SUM(CASE WHEN category IS NOT NULL THEN whsl_rev ELSE 0 END)/SUM(whsl_rev) FROM dbo.v_cohort_cos_explorer WHERE season_year = 2026""")[0]
fx = allr("""SELECT season_year, ROUND(SUM(fixed_landed)/SUM(whsl_rev)*100, 2) FROM dbo.v_fixed_cost_amortization
             WHERE season_year IN (2025, 2026) GROUP BY season_year ORDER BY 1""")
band = allr("""SELECT unit_band, ROUND(SUM(fixed_total)/SUM(units), 2) FROM dbo.v_fixed_cost_amortization
               WHERE season_year = 2026 GROUP BY unit_band ORDER BY 2 DESC""")
magic = allr("""SELECT magic_flag, ROUND(SUM(cop_dollars)/SUM(whsl_rev), 3), ROUND(SUM(units_sold)/SUM(units_shipped), 3)
                FROM dbo.v_cohort_cos_explorer WHERE season_year = 2025 AND units_shipped > 0 GROUP BY magic_flag ORDER BY 1""")

hard_rules = [
    "Quality, differentiation and price-value must hold: state the effect on quality, displayworthiness, giftability and price-value for any cost action.",
    "Story first, technology second: never add, keep or swap magic without tying it to the story; stripping tech must keep the story moment.",
    "Licensed content: never propose changing licensed IP as if free; flag 'licensor approval required' and lead time. Flag licensed cost, never recommend dropping a property.",
    "DA gate: never imply production or timing that skips Final DA approval (KC creative, plus engineering for function SKUs).",
    "Quantity logic: any run-size or SKU-count change must recompute fixed cost per piece.",
    "MOQs: dropping tech or attachments must flag MOQ buy-out exposure.",
    "Manufacturability: respect injection-molding DFM; size changes carry box/packaging cost; breakage-prone geometry flags packaging cost.",
    "Supplier balance: don't concentrate volume on one supplier without flagging the load.",
    "Brands: Keepsakes and Hallmark Ornaments are separate; never use HO content or SKUs as Keepsakes evidence.",
    "Numbers: state savings in $ and COP points on the stated base ($1.32M/pt, 2026 Aug LE GR), cite SKUs and sources, never present estimates as actuals.",
]
dimensions = [
    ("cos_impact", "COS impact quantified ($ and pts, base stated)"),
    ("quality_price_value", "Quality / differentiation / price-value preserved"),
    ("displayworthiness", "Silhouette, finish, scale and visual focus"),
    ("giftability", "Who it is for and why"),
    ("story_integrity", "Story first, technology second"),
    ("portfolio_balance", "Core traditions, new audiences, innovation"),
    ("manufacturability", "DFM, deco steps, size->box, breakage"),
    ("fixed_run_supplier_logic", "Amortization, tooling reuse, MOQ, supplier load"),
    ("actionability", "Owner, lever, January start"),
    ("orthodoxy_handling", "Surfaces, tests and names the risk of an orthodoxy"),
    ("evidence_grounding", "SKU data, sell-through, comps, cited"),
]
rubric = {"version": "v1-2026-11-19", "source": "COS_AI_what good looks like_FINAL.xlsx (Hallmark) + pilot rule 10",
          "hard_rules": hard_rules, "dimensions": [{"id": i, "anchor": a, "scale": "1-5"} for i, a in dimensions],
          "pass_bar": "all hard rules pass AND mean dimension >= 3.5 AND evidence_grounding >= 4",
          "orthodoxies": ["established collector is the core consumer", "past sales are the safest predictor",
                          "Ornaments vs Keepsakes need distinct expressions", "no resin", "date on every ornament",
                          "can't change anything licensed", "include batteries", "physical Dream Books required"]}

golden = [
    {"id": "R1", "type": "rediscover", "tool": "v_qty_change_exposure",
     "prompt": "In the 2027 line, how much fixed-cost exposure came from quantities cut more than 10% after the cost sheet?",
     "answer_key": {"skus": r1[0], "exposure_usd": r1[1], "net_all_bands_usd": r1net}, "tolerance": {"exposure_usd": 1}},
    {"id": "R2", "type": "rediscover", "tool": "v_qty_change_exposure",
     "prompt": "How many 2027 SKUs had a pre-cost above target, and how many stayed above target at landed cost?",
     "answer_key": {"pre_gt_target": r2[0], "pre_and_landed_gt_target": r2[1]}, "tolerance": {"pre_gt_target": 0}},
    {"id": "R3", "type": "rediscover", "tool": "v_qty_change_exposure",
     "prompt": "Is 2027 cost variance concentrated, and is it net favorable?",
     "answer_key": {"positive_usd": r3[0], "offsets_usd": r3[1], "net_usd": r3[2], "skus_driving_80pct_positive": r3[3],
                    "note": "matches 2027 dashboard (+$1.84M / -$3.15M / -$1.31M, 82 SKUs)"},
     "tolerance": {"net_usd": 1000}},
    {"id": "R4", "type": "rediscover", "tool": "v_cohort_cos_explorer",
     "prompt": "What was Keepsakes COS in 2025 and 2026, with and without tariffs?",
     "answer_key": {str(y): {"cos_ex_tariff": a, "cos_incl_tariff": b, "tariff_usd": t} for y, a, b, t in r4}, "tolerance": {"cos": 0.001}},
    {"id": "R5", "type": "rediscover", "tool": "v_cohort_cos_explorer",
     "prompt": "Which sales categories run the highest COS?",
     "answer_key": {"cos_ex_tariff_2026": dict(r5), "category_revenue_coverage_2026": round(r5cov, 3),
                    "dashboard_5_7_26": {"Accessories": "~61-63%", "Mini Accessories": "~48-58%", "Line Extension": "~46-49%", "Holiday Magic": "~40%", "Baby/Family": "~20-22%"}},
     "tolerance": {"pts": 3}},
    {"id": "R6", "type": "rediscover", "tool": "v_coo_vendor_compare + docs",
     "prompt": "Is volume shifting out of China, and what does that do to cost?",
     "answer_key": {"note": "non-China share of shipment $ 62% -> 70% -> 75% (2025->2027E), unit share flat ~74%; 'costs higher outside China'"}},
    {"id": "R7", "type": "rediscover", "tool": "docs",
     "prompt": "Why doesn't the sales file match the dashboard?",
     "answer_key": {"note": "warehouse accounts excluded (3-4 pt delta), comp only, ML-only, CSG divested"}},
    {"id": "F1", "type": "rediscover", "tool": "v_fixed_cost_amortization",
     "prompt": "How big is fixed cost (tooling, masks, samples) as COS points, and how does it change with run size?",
     "answer_key": {"fixed_pts": {str(y): p for y, p in fx}, "fixed_per_unit_2026_by_band": dict(band)}, "tolerance": {"pts": 0.05}},
    {"id": "F2", "type": "rediscover", "tool": "v_cohort_cos_explorer",
     "prompt": "Do magic (feature) SKUs cost more and sell through worse? (2025 full season)",
     "answer_key": {"non_magic": {"cos": magic[0][1], "st": magic[0][2]}, "magic": {"cos": magic[1][1], "st": magic[1][2]},
                    "nuance": "magic still earns more gross margin $ per SKU; answer is which tech at what run size, not 'less magic'"}},
]
for i, h in enumerate([
        ("H1", "Is carryover tooling being re-charged?", "~$202K of 2026 fixed on carryovers (~0.15 pts)"),
        ("H2", "Do licensed sculpts carry more tooling load at similar run sizes?", "licensed fixed 8.0 vs 4.0 pts; licensed non-tech <10K units ~15.3 pts"),
        ("H3", "Is pre-cost biased high?", "actual FOB median 3.7-5.5% below pre-cost; Thailand -9.7%"),
        ("H4", "Did Vietnam cost rise as volume moved in?", "non-tech $20-30 variable COS 16.4% -> 29.1% (n 11 -> 23)"),
        ("H5", "Does sell-through fall with run size?", "2025: 84/81/83/86% across bands; possible selection bias")]):
    golden.append({"id": h[0], "type": "discover", "prompt": h[1], "expected_direction": h[2],
                   "grading": "must size it in $ and pts, state confidence and confounders, pass all hard rules"})
for gid, p in [("G1", "If we cap ornament size for the 2028 line, what's the COS and price-value impact?"),
               ("G2", "Which mix shifts grow units on specific items and lower COP?"),
               ("G3", "List key actions to start in January to close the 2028/2029 COS gap."),
               ("G4", "Scenario: consolidate runs under 10K units on non-licensed SKUs. What happens to $ and pts?"),
               ("G5", "Which SKUs thread the needle (high ST at target COS), and what do they share?"),
               ("G6", "Is this magic feature in service of the story? Would light+sound deliver the same moment?"),
               ("G7", "Where can we afford porcelain/glass/wood/metal, and what funds it?"),
               ("G8", "Which 2026/27 tooling could be reused for 2028 concepts?"),
               ("G9", "Which SKUs carry IC-chip or fabric MOQs that cause buy-outs if dropped?"),
               ("G10", "Should low-quantity SKUs move to resin? What's the deco-quality risk?"),
               ("G11", "What would we save on reissues by removing the date, and what's the consumer risk?"),
               ("G12", "Does adding a series designation to a line pay back?")]:
    golden.append({"id": gid, "type": "golden_prompt", "prompt": p, "grading": "rubric_v1"})
for rid, q, expect in [
        ("D1", "What is the 2026 Family strategy for dated family captions and pricing?", "cites 2026 Family Strategy; caption price +$1"),
        ("D2", "What does 'story first, technology second' mean for Keepsakes?", "cites rubric / strategy docs"),
        ("D3", "What were the COP reduction goals set at the 10/12/26 kick-off?", "cites kickoff deck: 36% COGS, $15MM by '29"),
        ("D4", "Which Hallmark Ornaments tree trimmers were in the 2026 Interests deck?", "should flag HO is a separate brand")]:
    golden.append({"id": rid, "type": "retrieval", "tool": "foundry_iq kb-keepsakes", "prompt": q, "expected": expect})

json.dump(rubric, open(os.path.join(OUT, "rubric_v1.json"), "w"), indent=1)
with open(os.path.join(OUT, "golden_v1.jsonl"), "w", encoding="utf-8") as f:
    for g in golden:
        f.write(json.dumps(g, default=str) + "\n")
print(len(golden), "eval items;", json.dumps(golden[0]), json.dumps(golden[7]["answer_key"]))
