"""Vendor quote ETL: 11/30 Forward Freeland (Thailand) 2027 deco-plastic quote workbooks -> Parquet + Azure SQL explore tier.

Source: data\\raw\\Cost Quote Breakdowns Keepsakes Examples\\*.xls (Hallmark Cards (H.K.) Ltd. Deco Plastic Vendor Quote Form,
same 6-sheet template; Blob copy raw/2026-11-30-vendor-quotes/). Writes:
  data\\curated\\fact_vendor_quote.parquet        one row per quote (SKU)
  data\\curated\\fact_vendor_quote_pkg.parquet    one row per quote x packaging cost line (> $0)
  data\\curated\\fact_vendor_cost_impact.parquet  one row per suggested change on the Cost Impact form
  data\\curated\\quote_tieouts.json
and drops + recreates the same three tables in Azure SQL (dbo, explore tier: keepsakes_explorer reads dbo schema-wide;
not granted to keepsakes_reader / keepsakes_verifier). Exit 1 on a parse-consistency or tie-out failure.

  python dataprep\\etl_quotes.py           # parse + load + tie-outs vs dbo.fact_qty_2027 (run after load_sql.py load)
  python dataprep\\etl_quotes.py check     # tie-outs against SQL only
  python dataprep\\data_dictionary.py      # then: meta_* + DATA_DICTIONARY.md
  python dataprep\\etl_quotes.py publish   # then: Parquet + tie-outs + dictionary -> Blob curated/v1
Raw .xls -> Blob: python infra\\scripts\\upload_blob.py raw (RAW_PREFIX maps the folder to raw/2026-11-30-vendor-quotes/).

Parser traps: the Cost Impact form pre-prints both "Yes" and "No"; KC's decision is the one in red font (colour index 10),
so the workbook is opened with formatting_info=True. Six changes carry no red Yes/No; for those kc_decision = 'none' and
kc_decision_inferred reads the row KC signed on (Mold-cost row = Yes, Mask-cost row = No).
"""
import datetime, glob, json, os, re, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "data", "raw", "Cost Quote Breakdowns Keepsakes Examples")
OUT = os.path.join(ROOT, "data", "curated")
SNAPSHOT = "2026-11-30"
SEASON_YEAR = 2027
RED = 10
TABLES = ["fact_vendor_quote", "fact_vendor_quote_pkg", "fact_vendor_cost_impact"]

# Data sheet row 2 is the template's pre-flattened summary; (column, expected header in row 1)
DATA = {
    "quote_date": (0, "Date"), "base_sku": (1, "SKU#"), "design_desc": (2, "Description"), "vendor": (3, "Supplier"),
    "life_qty": (5, "LQ"), "n_molds": (6, "Total # of mold"), "n_injection_parts": (7, "# of injection parts"),
    "avg_cycle_time_s": (8, "Ave. cycle time (seconds)"), "mold_cost_usd": (9, "Total mold cost (US$)"),
    "resin_abs_usd_kg": (10, "ABS"), "resin_hips_usd_kg": (11, "HIPS"), "resin_san_usd_kg": (12, "SAN"),
    "resin_clear_abs_usd_kg": (13, "Clear ABS 920"),
    "steps_freehand": (14, "Free Hand"), "steps_plate_mask": (15, "Plate Mask"), "steps_clamp_mask": (16, "Clamp Mask"),
    "steps_tampo": (17, "Tampo"), "steps_antique": (18, "Antique"), "steps_hand_paint": (19, "Hand Paint"),
    "deco_steps": (20, "Deco step per sku"), "resin_pp": (22, "Total resin"), "molding_pp": (23, "Molding"),
    "molding_per_shot": (24, "Molding per shot"), "trimming_pp": (25, "Trimming"), "paint_pp": (26, "Paint"),
    "paint_per_step": (27, "Paint per step"), "deco_labor_pp": (28, "Deco Labor"),
    "deco_labor_per_step": (29, "Deco Labor per step"), "deco_cost_per_step": (30, "Overall Deco cost per step"),
    "assy_labor_pp": (31, "Assy Labor"), "assy_steps": (32, "Assy steps"), "components_pp": (33, "Components"),
    "pcba_pp": (34, "PCBA cost"), "pcba_assy_pp": (35, "PCBA Assy"), "total_basic_pp": (36, "Total basic"),
    "ohp_pct": (37, "OH & Profit %"), "vendor_unit_cost": (38, "Vendor unit cost"),
    "assy_labor_per_step": (41, "Assy Labor / Step"), "packaging_pp": (42, "Packaging Cost"),
    "deco_steps_nonstd": (46, "Deco steps (non-standard)"), "retail_box_no": (55, "Retail box #"),
    "packaging_type": (56, "Tissue/1pc Vac/2pcs Vac"),
}
# Quote Form cells: name -> ((row, col) of label, label prefix, (row, col) of value)
QF = {
    "revision": ((3, 15), "Rev# / Date", (3, 19)), "promo_quarter": ((4, 15), "Promo Date", (4, 19)),
    "coo": ((5, 0), "C/O", (5, 2)), "life_qty_form": ((5, 15), "Est. PO/Life Qty", (5, 19)),
    "hkd_per_usd": ((5, 7), "HK$/US$", (5, 9)), "n_cavities": ((34, 0), "Total #", (34, 21)),
    "mold_cost_form": ((36, 24), "Total US$", (36, 26)), "mask_label": ((50, 0), "Total Mask", (50, 0)),
    "mask_cost_usd": ((50, 0), "Total Mask", (51, 9)), "working_model_qty": ((55, 0), "Working Model", (55, 3)),
    "working_model_usd": ((55, 0), "Working Model", (55, 11)), "photo_sample_qty": ((56, 0), "Photo Sample", (56, 3)),
    "photo_sample_usd": ((56, 0), "Photo Sample", (56, 11)), "total_basic_form": ((66, 13), "Total basic", (66, 21)),
    "ohp_pct_form": ((67, 13), "OH & Profit", (67, 15)), "ohp_pp": ((67, 13), "OH & Profit", (67, 21)),
    "vendor_unit_cost_form": ((68, 13), "Vendor Unit Cost", (68, 21)),
    "amortized_tooling_pp": ((70, 17), "Amortised tooling", (70, 21)), "amortized_mask_pp": ((71, 17), "Amortised Mask", (71, 21)),
    "packaging_form": ((74, 17), "Packaging cost", (74, 21)), "unit_cost_all_in_pp": ((76, 17), "Unit cost+ tooling", (76, 21)),
}
# PKG cost sheet: (row, label col, label prefix, line key, group); US$ per unit in col 8, spec text on the next row
PKG = [(11, 1, "Polybag", "polybag", "material"), (13, 1, "Tissue paper", "tissue_paper", "material"),
       (15, 1, "Vacform", "vacform", "material"), (17, 1, "PE or PP microfoam", "pe_pp_microfoam", "material"),
       (19, 1, "PU foam", "pu_foam", "material"), (21, 1, "Retail Box", "retail_box", "material"),
       (23, 1, "Hang Tag", "hang_tag", "material"), (25, 1, "Instruction Sheet", "instruction_sheet", "material"),
       (27, 1, "Wholesale Box", "wholesale_box", "material"), (29, 1, "Shipper", "shipper", "material"),
       (31, 1, "Others", "others", "material"), (34, 0, "PACKING LABOR", "packing_labor", "labor"),
       (36, 0, "TRANSPORTATION", "transport_documentation", "transport"),
       (38, 0, "OVERHEAD", "overhead_profit", "overhead_profit")]
PKG_TOTAL = (40, 0, "TOTAL PACKAGING COST")


class TemplateError(Exception):
    pass


def num(v):
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def txt(v):
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def expect(sheet, r, c, prefix, fname):
    got = txt(sheet.cell_value(r, c)) if r < sheet.nrows and c < sheet.ncols else None
    if not got or not got.upper().startswith(prefix.upper()):
        raise TemplateError(f"{fname}: {sheet.name}!R{r + 1}C{c + 1} expected '{prefix}', got {got!r}")


def box_no(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else txt(v)


def xl_date(v, wb):
    return xlrd_mod().xldate_as_datetime(v, wb.datemode).date().isoformat() if isinstance(v, float) and v > 0 else None


def xlrd_mod():
    import xlrd
    return xlrd


def is_red(wb, sheet, r, c):
    return wb.font_list[wb.xf_list[sheet.cell_xf_index(r, c)].font_index].colour_index == RED


def change_category(t):
    s = t.lower()
    if "mold in" in s:
        return "mold_in_color"
    if re.search(r"\bfrom\b.*\bto\b.*(hips|tpr|abs)|change plastic|in plastic( part)?\b", s):
        return "material_swap"
    if "remov" in s:
        return "deco_or_part_removal"
    if re.search(r"insert slot|screw", s):
        return "assembly_change"
    if s.startswith("add"):
        return "deco_addition"
    if s.startswith("change"):
        return "deco_process_change"
    return "other"


def parse_impacts(wb, fname, sku):
    ci = wb.sheet_by_name("Cost Impact form")
    expect(ci, 7, 2, "Suggested", fname); expect(ci, 7, 12, "Approval", fname)
    starts = [r for r in range(8, ci.nrows) if isinstance(ci.cell_value(r, 1), float) and ci.cell_value(r, 1) > 0]
    rows = []
    for i, r0 in enumerate(starts):
        r1 = starts[i + 1] if i + 1 < len(starts) else ci.nrows
        text = txt(" ".join(str(ci.cell_value(r, 2)) for r in range(r0, r1)))
        if not text:
            continue  # unused template slot
        for k, lab in enumerate(["Product Cost", "Mold Cost", "Mask Cost", "Total Impact"], 1):
            expect(ci, r0 + k, 7, lab, fname)
        red, note, note_off = set(), None, None
        for r in range(r0, r1):
            v = txt(ci.cell_value(r, 12))
            if v in ("Yes", "No") and is_red(wb, ci, r, 12):
                red.add(v.lower())
            n = txt(ci.cell_value(r, 13))
            if n and n.upper().startswith("KC"):
                note, note_off = n, r - r0
        if len(red) > 1:
            raise TemplateError(f"{fname}: change {int(ci.cell_value(r0, 1))} has both Yes and No in red")
        decision = red.pop() if red else "none"
        inferred, basis = decision, "red_font"
        if decision == "none":
            inferred = {1: "yes", 2: "yes", 3: "no"}.get(note_off)
            basis = "kc_note_row" if inferred else None
        g = lambda k, c: num(ci.cell_value(r0 + k, c)) or 0.0
        total = g(4, 11)
        word = "save" if re.search(r"save cost", text, re.I) else ("add" if re.search(r"add cost\.", text, re.I) else None)
        rows.append({
            "base_sku": sku, "season_year": SEASON_YEAR, "change_no": int(ci.cell_value(r0, 1)), "change_text": text,
            "change_category": change_category(text),
            "cost_direction": "save" if total < 0 else ("add" if total > 0 else word),
            "late_add_flag": int(bool(re.search(r"add(ed)? cost impact on", text, re.I))),
            "product_impact_pp": g(1, 11) or g(1, 10), "mold_impact_usd": g(2, 10), "mold_impact_pp": g(2, 11),
            "mask_impact_usd": g(3, 10), "mask_impact_pp": g(3, 11), "total_impact_pp": total,
            "kc_decision": decision, "kc_decision_inferred": inferred, "kc_decision_basis": basis, "kc_note": note,
        })
    return rows


def parse_pkg(wb, fname, sku):
    p = wb.sheet_by_name("PKG cost")
    expect(p, 0, 0, "PACKAGING COST BREAKDOWN", fname); expect(p, *PKG_TOTAL, fname)
    rem = " ".join(str(p.cell_value(r, 2)) for r in range(54, p.nrows))
    m = re.search(r"SPECIFICATION MODIFIED DATE (\d{1,2}/\d{1,2}/\d{2,4})", rem)
    rows, total = [], num(p.cell_value(PKG_TOTAL[0], 8)) or 0.0
    for i, (r, c, lab, key, grp) in enumerate(PKG, 1):
        expect(p, r, c, lab, fname)
        cost = num(p.cell_value(r, 8)) or 0.0
        if cost <= 0:
            continue
        spec = txt(p.cell_value(r + 1, 1)) if grp == "material" else None
        if spec and not re.search(r"[1-9]", spec):
            spec = None  # blank template size
        label = txt(p.cell_value(r, c))
        rows.append({"base_sku": sku, "season_year": SEASON_YEAR, "line_no": i, "pkg_line": key, "line_group": grp,
                     "line_label": label, "spec_text": spec,
                     "retail_box_no": box_no(p.cell_value(r, 3)) if key == "retail_box" else None,
                     "cost_pp": round(cost, 4), "share_of_pkg": round(cost / total, 4) if total else None,
                     "pkg_spec_date": m.group(1) if m else None})
    s = sum(x["cost_pp"] for x in rows)
    if abs(s - total) > 0.005:
        raise TemplateError(f"{fname}: packaging lines {s:.3f} != total {total:.3f}")
    return rows, total


def pkg_type(v):
    s = (txt(v) or "").lower()
    if "vac" in s:
        n = re.search(r"(\d)\s*(pc|piece)", s)
        return f"Vacform {n.group(1)}-pc" if n else "Vacform"
    return "Tissue" if "tissue" in s else (txt(v) or None)


def parse_file(path):
    xlrd = xlrd_mod()
    fname = os.path.basename(path)
    wb = xlrd.open_workbook(path, formatting_info=True)
    d, q = wb.sheet_by_name("Data"), wb.sheet_by_name("Quote Form")
    expect(q, 1, 7, "Deco Plastic Vendor Quote Form", fname)
    rec = {}
    for k, (c, h) in DATA.items():
        expect(d, 0 if c <= 5 else 1, c, h, fname)  # cols A-F have their header in row 1, the rest in row 2
        v = d.cell_value(2, c)
        rec[k] = txt(v) if k in ("base_sku", "design_desc", "vendor", "packaging_type") else num(v)
    rec["quote_date"] = xl_date(d.cell_value(2, 0), wb)
    rec["retail_box_no"] = box_no(d.cell_value(2, 55))
    rec["packaging_type"] = pkg_type(rec["packaging_type"])
    for k, ((lr, lc), lab, (vr, vc)) in QF.items():
        expect(q, lr, lc, lab, fname)
        v = q.cell_value(vr, vc)
        rec[k] = txt(v) if k in ("revision", "promo_quarter", "coo", "mask_label", "hkd_per_usd") else (num(v) or 0.0)
    sku = rec["base_sku"]
    # internal consistency between the Data summary row and the printed form
    for a, b, tol in [("life_qty", "life_qty_form", 0.5), ("mold_cost_usd", "mold_cost_form", 0.5),
                      ("vendor_unit_cost", "vendor_unit_cost_form", 1e-4), ("ohp_pct", "ohp_pct_form", 1e-6),
                      ("total_basic_pp", "total_basic_form", 1e-4), ("packaging_pp", "packaging_form", 1e-4)]:
        if abs((rec[a] or 0) - (rec.pop(b) or 0)) > tol:
            raise TemplateError(f"{fname}: Data.{a} != Quote Form value")
    if abs(rec["total_basic_pp"] * (1 + rec["ohp_pct"]) - rec["vendor_unit_cost"]) > 1e-3:
        raise TemplateError(f"{fname}: total_basic x (1 + OH&P) != vendor unit cost")
    rec["hkd_per_usd"] = num((rec["hkd_per_usd"] or "").lstrip("@"))
    m = re.search(r"Mask \((\d+)\).*Plate \((\d+)\)", rec.pop("mask_label") or "")
    rec["n_masks"], rec["n_tampo_plates"] = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    remarks = [txt(q.cell_value(r, 0)) for r in range(80, q.nrows) if txt(q.cell_value(r, 0))]
    rtxt = " ".join(remarks)
    g = lambda pat: re.search(pat, rtxt, re.I)
    m = g(r"mold shot delivery charge of US\$\s*([\d,]+)")
    rec["mold_shot_delivery_usd"] = num(m.group(1)) if m else 0.0
    m = g(r"set up charge USD\s*([\d,]+) per lot if quantity .*?less than ([\d,]+)")
    rec["setup_charge_per_lot_usd"], rec["setup_charge_below_qty"] = (num(m.group(1)), num(m.group(2))) if m else (None, None)
    m = g(r"(\d+) Set of mask")
    rec["mask_sets_supplied"] = int(m.group(1)) if m else None
    m = g(r"Use mold and mask same as (Q[A-Z]{2}\d{4})")
    rec["mold_reused_from"] = m.group(1) if m else None
    rec["remarks"] = " | ".join(remarks) or None
    rec["tooling_start_date"] = rec["first_shipment_date"] = None
    if "development schedule" in wb.sheet_names():
        s = wb.sheet_by_name("development schedule")
        for r in range(s.nrows):
            lab = (txt(s.cell_value(r, 1)) or "").lower()
            if lab.startswith("order confirmation"):
                rec["tooling_start_date"] = xl_date(s.cell_value(r, 3), wb)
            elif lab == "1st lot shipment":
                rec["first_shipment_date"] = xl_date(s.cell_value(r, 3), wb)
    pkg, pkg_total = parse_pkg(wb, fname, sku)
    if abs(pkg_total - rec["packaging_pp"]) > 1e-4:
        raise TemplateError(f"{fname}: PKG cost total != Data packaging cost")
    imp = parse_impacts(wb, fname, sku)
    yes = [x for x in imp if x["kc_decision"] == "yes"]
    rec.update({
        "season_year": SEASON_YEAR, "currency": "USD", "n_changes": len(imp),
        "n_kc_yes": len(yes), "n_kc_no": sum(x["kc_decision"] == "no" for x in imp),
        "n_kc_none": sum(x["kc_decision"] == "none" for x in imp),
        "kc_approved_product_impact_pp": round(sum(x["product_impact_pp"] for x in yes), 4),
        "kc_approved_tooling_impact_usd": round(sum(x["mold_impact_usd"] + x["mask_impact_usd"] for x in yes), 2),
        "source_file": fname, "snapshot": SNAPSHOT,
    })
    for x in pkg + imp:
        x["source_file"], x["snapshot"] = fname, SNAPSHOT
    return rec, pkg, imp


QUOTE_COLS = ["base_sku", "season_year", "quote_date", "revision", "design_desc", "vendor", "coo", "currency", "hkd_per_usd",
              "promo_quarter", "life_qty", "n_molds", "n_injection_parts", "n_cavities", "avg_cycle_time_s", "mold_cost_usd",
              "mold_reused_from", "n_masks", "n_tampo_plates", "mask_cost_usd", "mask_sets_supplied", "photo_sample_qty",
              "photo_sample_usd", "working_model_qty", "working_model_usd", "mold_shot_delivery_usd",
              "setup_charge_per_lot_usd", "setup_charge_below_qty", "resin_abs_usd_kg", "resin_hips_usd_kg",
              "resin_san_usd_kg", "resin_clear_abs_usd_kg", "resin_pp", "molding_pp", "molding_per_shot", "trimming_pp",
              "steps_freehand", "steps_plate_mask", "steps_clamp_mask", "steps_tampo", "steps_antique", "steps_hand_paint",
              "deco_steps", "deco_steps_nonstd", "paint_pp", "paint_per_step", "deco_labor_pp", "deco_labor_per_step",
              "deco_cost_per_step", "assy_steps", "assy_labor_pp", "assy_labor_per_step", "components_pp", "pcba_pp",
              "pcba_assy_pp", "total_basic_pp", "ohp_pct", "ohp_pp", "vendor_unit_cost", "amortized_tooling_pp",
              "amortized_mask_pp", "packaging_type", "retail_box_no", "packaging_pp", "unit_cost_all_in_pp",
              "n_changes", "n_kc_yes", "n_kc_no", "n_kc_none", "kc_approved_product_impact_pp",
              "kc_approved_tooling_impact_usd", "tooling_start_date", "first_shipment_date", "remarks", "source_file", "snapshot"]
INT_COLS = ["season_year", "life_qty", "n_molds", "n_injection_parts", "n_cavities", "n_masks", "n_tampo_plates",
            "mask_sets_supplied", "photo_sample_qty", "working_model_qty", "setup_charge_below_qty", "steps_freehand",
            "steps_plate_mask", "steps_clamp_mask", "steps_tampo", "steps_antique", "steps_hand_paint", "deco_steps",
            "deco_steps_nonstd", "assy_steps", "n_changes", "n_kc_yes", "n_kc_no", "n_kc_none", "change_no", "line_no",
            "late_add_flag"]


def build():
    files = sorted(glob.glob(os.path.join(SRC, "*.xls")))
    quotes, pkgs, imps, errors = [], [], [], []
    for f in files:
        try:
            r, p, i = parse_file(f)
            quotes.append(r); pkgs += p; imps += i
        except TemplateError as e:
            errors.append(str(e))
    if errors:
        print("PARSE FAILURES:", *errors, sep="\n  ")
        return None
    dfs = {"fact_vendor_quote": pd.DataFrame(quotes)[QUOTE_COLS], "fact_vendor_quote_pkg": pd.DataFrame(pkgs),
           "fact_vendor_cost_impact": pd.DataFrame(imps)}
    if dfs["fact_vendor_quote"]["base_sku"].duplicated().any():
        print("DUPLICATE SKU in quotes"); return None
    for name, df in dfs.items():
        for c in INT_COLS:
            if c in df:
                df[c] = df[c].round().astype("Int64")
        df.to_parquet(os.path.join(OUT, f"{name}.parquet"), index=False)
        print(f"wrote {name}: {len(df)} rows")
    return dfs


def load():
    con = L.connect(); cur = con.cursor()
    for t in TABLES:
        L.load_table(cur, t); con.commit()
    return con


def tieouts(cur):
    q = pd.DataFrame.from_records([tuple(r) for r in cur.execute("""
        SELECT q.base_sku, q.life_qty, q.mold_cost_usd, q.mask_cost_usd, q.photo_sample_usd, q.working_model_usd,
               q.mold_shot_delivery_usd, q.kc_approved_tooling_impact_usd, q.vendor_unit_cost, q.packaging_pp,
               q.kc_approved_product_impact_pp,
               (SELECT COALESCE(SUM(i.product_impact_pp), 0) FROM dbo.fact_vendor_cost_impact i WHERE i.base_sku = q.base_sku
                  AND i.season_year = q.season_year AND i.kc_decision_inferred = 'yes') AS inferred_product_impact_pp,
               f.qty_cost_sheet, f.qty_latest, f.fixed_total, f.var_cost,
               CASE WHEN d.base_sku IS NULL THEN 0 ELSE 1 END AS in_dim_sku_year
        FROM dbo.fact_vendor_quote q
        LEFT JOIN dbo.fact_qty_2027 f ON f.base_sku = q.base_sku AND f.season_year = q.season_year
        LEFT JOIN dbo.dim_sku_year d ON d.base_sku = q.base_sku AND d.season_year = q.season_year""").fetchall()],
        columns=["base_sku", "life_qty", "mold", "mask", "photo", "wm", "delivery", "tool_imp", "vuc", "pkg", "appr", "appr_inf",
                 "qty_cost_sheet", "qty_latest", "fixed_total", "var_cost", "in_dim"])
    j = q[q["qty_cost_sheet"].notna()].copy()
    j["fixed_gap"] = j["fixed_total"] - (j["mold"] + j["mask"])
    j["fixed_recon_gap"] = j["fixed_total"] - (j["mold"] + j["mask"] + j["photo"] + j["wm"] + j["delivery"] + j["tool_imp"])
    j["var_gap"] = (j["vuc"] + j["pkg"] + j["appr"]) - j["var_cost"]
    j["var_gap_inf"] = (j["vuc"] + j["pkg"] + j["appr_inf"]) - j["var_cost"]
    j["qty_ratio"] = j["qty_latest"] / j["qty_cost_sheet"]
    eps = 1e-6
    t = {
        "quotes": len(q), "in_dim_sku_year_2027": int(q["in_dim"].sum()), "joined_fact_qty_2027": len(j),
        "not_in_fact_qty_2027": sorted(set(q["base_sku"]) - set(j["base_sku"])),
        "qty_eq_qty_cost_sheet": int((j["life_qty"] == j["qty_cost_sheet"]).sum()),
        "mold_mask_within_1500": int((j["fixed_gap"].abs() <= 1500 + eps).sum()),
        "fixed_reconciled_within_1usd": int((j["fixed_recon_gap"].abs() <= 1 + eps).sum()),
        "fixed_reconciled_misses": {r.base_sku: round(r.fixed_recon_gap, 2) for r in j.itertuples() if abs(r.fixed_recon_gap) > 1 + eps},
        "var_within_1c": int((j["var_gap"].abs() <= 0.01 + eps).sum()),
        "var_within_3c": int((j["var_gap"].abs() <= 0.03 + eps).sum()),
        "var_misses_1c": {r.base_sku: round(r.var_gap, 4) for r in j.itertuples() if abs(r.var_gap) > 0.01 + eps},
        "var_within_1c_inferred_decisions": int((j["var_gap_inf"].abs() <= 0.01 + eps).sum()),
        "var_misses_1c_inferred": {r.base_sku: round(r.var_gap_inf, 4) for r in j.itertuples() if abs(r.var_gap_inf) > 0.01 + eps},
        "qty_latest_over_quote_median": round(float(j["qty_ratio"].median()), 3),
        "qty_latest_below_0_8x": int((j["qty_ratio"] < 0.8).sum()),
    }
    checks = {
        "all_quotes_in_sku_master": t["in_dim_sku_year_2027"] == t["quotes"],
        "joined_ge_29": t["joined_fact_qty_2027"] >= 29,
        "qty_all_joined": t["qty_eq_qty_cost_sheet"] == t["joined_fact_qty_2027"],
        "mold_mask_1500_ge_27": t["mold_mask_within_1500"] >= 27,
        "fixed_reconciled_ge_joined_minus_1": t["fixed_reconciled_within_1usd"] >= t["joined_fact_qty_2027"] - 1,
        "var_1c_ge_21": t["var_within_1c"] >= 21,
        "var_3c_ge_27": t["var_within_3c"] >= 27,
    }
    t["checks"], t["pass"] = checks, all(checks.values())
    s = pd.DataFrame.from_records([tuple(r) for r in cur.execute("""SELECT kc_decision, kc_decision_inferred, COUNT(*)
        FROM dbo.fact_vendor_cost_impact GROUP BY kc_decision, kc_decision_inferred""").fetchall()], columns=["d", "i", "n"])
    t["kc_decisions"] = {f"{r.d}/{r.i}": int(r.n) for r in s.itertuples()}
    return t


def publish():
    """Copy the 3 Parquet files, quote_tieouts.json and the regenerated DATA_DICTIONARY.md to Blob curated/v1 (sandbox snapshot)."""
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("curated")
    paths = [os.path.join(OUT, f"{t}.parquet") for t in TABLES] + [os.path.join(OUT, "quote_tieouts.json"),
                                                                     os.path.join(os.path.dirname(__file__), "DATA_DICTIONARY.md")]
    for p in paths:
        with open(p, "rb") as f:
            cc.upload_blob(f"v1/{os.path.basename(p)}", f, overwrite=True, metadata={"snapshot": SNAPSHOT})
        print("curated/v1/" + os.path.basename(p))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "publish":
        publish(); sys.exit(0)
    if len(sys.argv) < 2 or sys.argv[1] != "check":
        if build() is None:
            sys.exit(1)
        con = load()
    else:
        con = L.connect()
    t = tieouts(con.cursor())
    t["run_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(t, open(os.path.join(OUT, "quote_tieouts.json"), "w"), indent=1)
    print(json.dumps(t, indent=1))
    sys.exit(0 if t["pass"] else 1)
