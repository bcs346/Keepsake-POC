"""Pre-Cost Form ETL (12/03 delivery): Hallmark H.K.'s costing tool -> reference rate card + component history in Azure SQL.

Source: data\\raw\\Keepsake COS AI Data Docs 2026-12-03\\Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx
(Blob raw/2026-12-03-tracker-precost-ho/). Hallmark's team prices every concept with it and lands pre-cost within
8-10% of goal; tabs 'Data', 'Database' and 'Component cost from 2019' break components down to the penny. The front tabs
('Pre-cost', 'Parts Separation', 'Cost Summary', 'Cost Summary (2)', 'BPR', 'Cost Saving', 'Quote analysis', 'Tool Plan 0',
'Summary') are a blank SKU template (+ one worked example); they go to Foundry IQ as the method, with 'Revisions'.
Writes:
  ref_precost_rate          one row per rate-card value: rate_group, item, location, value, unit, vintage (as_of / as_of_label),
                            source_tab + source_cell (every lookup block on 'Data', 'Database' and the constants hard-coded in
                            'Pre-cost' formulas: electronics modules, special processes, landed adders)
  fact_component_cost_2019  one row per component price line (Nov 2017 - Dec 2019, 12 vendors)
  data\\curated\\precost_tieouts.json
Explore tier only. Exit 1 when a block's labels move (template drift) or a tie-out fails.

  set KEEPSAKES_DATA_ROOT=<folder holding data\\>
  python dataprep\\etl_precost_form.py           # parse + load + tie-outs
  python dataprep\\etl_precost_form.py check
  python dataprep\\etl_precost_form.py publish
Vintage trap: block labels say 'Updated 1/7/2020' / '6/15/17' but the 'Revisions' log shows later updates (labor rate and
packaging 3/18/2026, resin + IC 2/13/2025, SL VAT / mold / freight-duty 1/23/2025). Each row keeps the block label
(as_of_label) and the latest relevant revision (as_of).
"""
import datetime, json, os, re, sys, warnings
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import load_sql as L  # noqa: E402

warnings.filterwarnings("ignore", module="openpyxl")
DELIVERY = "Keepsake COS AI Data Docs 2026-12-03"
FNAME = "Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx"
SRC = os.path.join(L.DATA_ROOT, "data", "raw", DELIVERY, FNAME)
OUT = L.CUR
SNAPSHOT = "2026-03-18"  # 'Pre-cost'!A1 'March 2026 Revised'; last 'Revisions' entry
TABLES = ["ref_precost_rate", "fact_component_cost_2019"]
LOC = {64: "China Tier 1", 65: "China Tier 2", 66: "Sri Lanka/Thailand/Indonesia", 67: "Vietnam"}
LOC_CODE = {"China Tier 1": "CN", "China Tier 2": "CN", "Sri Lanka/Thailand/Indonesia": "LK,TH,ID", "Vietnam": "VN",
            "China": "CN", "Oversea": "LK,TH,ID,VN"}


class TemplateError(Exception):
    pass


def norm(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()


def expect(ws, cell, prefix):
    got = norm(ws[cell].value)
    if not got.lower().startswith(prefix.lower()):
        raise TemplateError(f"{ws.title}!{cell}: expected '{prefix}', got {got!r}")


def f(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


class Rows(list):
    def add(self, group, item, value, unit, basis, tab, cell, as_of, label, location=None):
        self.append({"rate_group": group, "item": norm(item) or None, "location": location, "location_code": LOC_CODE.get(location),
                     "value": value, "unit": unit, "basis": basis, "as_of": as_of, "as_of_label": label,
                     "source_tab": tab, "source_cell": cell})


def labor(d, R):
    """'Data'!J63:AD67 labor/process rate card by vendor location (Pre-cost picks the row by 'Vendor location')."""
    expect(d, "J62", "Updated 1/7/2020"); expect(d, "J63", "Deco Rate")
    cols = [("K", "Plate Mask", "deco_labor_per_step", "usd_per_step"), ("L", "Clamp Mask", "deco_labor_per_step", "usd_per_step"),
            ("M", "Tampo", "deco_labor_per_step", "usd_per_step"), ("N", "Free Hand", "deco_labor_per_step", "usd_per_step"),
            ("O", "Wash", "deco_labor_per_step", "usd_per_step"),
            ("P", "PM cost", "mask_or_plate_cost", "usd_per_piece"), ("Q", "CM cost", "mask_or_plate_cost", "usd_per_piece"),
            ("R", "Tampo cost", "mask_or_plate_cost", "usd_per_piece"),
            ("S", "Assembly", "assembly_labor_per_step", "usd_per_step"), ("T", "Trimming", "trimming_per_part", "usd_per_part")]
    for c, lab, grp, unit in cols:
        expect(d, f"{c}63", lab)
        for r, loc in LOC.items():
            expect(d, f"J{r}", loc.split("/")[0])
            v = f(d[f"{c}{r}"].value)
            if v is not None:
                basis = {"deco_labor_per_step": "Deco labor + paint per decoration step of this technique (Pre-cost: steps x rate)",
                         "mask_or_plate_cost": "Tooling $ per mask / plate piece (Pre-cost: plate-mask steps x 2 pieces x rate; tampo plates x rate)",
                         "assembly_labor_per_step": "Assembly labor per assembly step",
                         "trimming_per_part": "Trimming labor per plastic part"}[grp]
                as_of = "2026-03-18"
                if grp == "mask_or_plate_cost":
                    as_of = "2022-08-04" if loc.startswith("Sri Lanka") else "2020-01-07"
                R.add(grp, lab, v, unit, basis, "Data", f"{c}{r}", as_of,
                      "Updated 1/7/2020 (labor rate revised 3/18/2026; SL/TH/ID spraying-mask cost 8/4/2022)", loc)
    v = f(d["U66"].value)
    if v is not None:
        R.add("molding_per_shot", "Molding (Sri Lanka/Thailand/Indonesia, all molds)", v, "usd_per_shot",
              "Molding cost per shot used for every mold in SL/TH/ID; China and Vietnam use the machine-size table (Database)",
              "Data", "U66", "2026-03-18", "Updated 1/7/2020", "Sri Lanka/Thailand/Indonesia")
    expect(d, "J68", "Vendor location"); expect(d, "J72", "Die-cast")
    for c, lab, unit in [("K", "Die-cast trimming", "usd_per_part"), ("L", "Ransburg", "usd_per_step"), ("M", "1\"X1\"", "usd_per_part"),
                         ("N", "Molding", "usd_per_shot"), ("O", "88ton (hr)", "usd_per_hour")]:
        R.add("die_cast", lab, f(d[f"{c}73"].value), unit, "Die-cast process rate (die-cast SKUs only)", "Data", f"{c}73",
              "2020-01-07", "Updated 1/7/2020")
    expect(d, "J25", "Rate US$")
    for r in (26, 27):
        loc = norm(d[f"J{r}"].value)
        R.add("legacy_labor_2017", "Assemble", f(d[f"L{r}"].value), "usd_per_step", "Superseded rate table (6/15/17); kept for history",
              "Data", f"L{r}", "2017-06-15", "Updated 6/15/17", loc)
        R.add("legacy_labor_2017", "Trim", f(d[f"M{r}"].value), "usd_per_part", "Superseded rate table (6/15/17); kept for history",
              "Data", f"M{r}", "2017-06-15", "Updated 6/15/17", loc)


def markup(d, R):
    expect(d, "K32", "Markup %")
    sel = int(f(d["K38"].value) or 1)
    for i, r in enumerate(range(33, 38), 1):
        R.add("vendor_markup_option", f"Option {i}" + (" (selected in this copy)" if i == sel else ""), f(d[f"K{r}"].value), "fraction",
              "Vendor overhead & profit mark-up on total basic; the form offers these options (16% added 12/2020, 24% removed)",
              "Data", f"K{r}", "2020-12-16", "Markup % options")


def packaging(d, R):
    expect(d, "D2", "Packaging cost"); expect(d, "E3", "Tissue"); expect(d, "F3", "1 pc vac"); expect(d, "G3", "2 pc vac"); expect(d, "H3", "KC Freight")
    esc = f"2018 matrix x 1.05 x {f(d['I1'].value)} + {f(d['I2'].value)} (sheet escalators)"
    for r in range(4, 25):
        box = norm(d[f"D{r}"].value)
        if not box:
            continue
        for c, lab in [("E", "Tissue"), ("F", "1-pc vacform"), ("G", "2-pc vacform"), ("H", "KC freight")]:
            R.add("packaging_by_retail_box", f"Retail box {box} - {lab}", f(d[f"{c}{r}"].value), "usd_per_unit",
                  f"Packaging cost per unit by retail box # and insert type ({esc}); packaging revised 3/18/2026",
                  "Data", f"{c}{r}", "2026-03-18", "2018 pkg cost matrix All")
    expect(d, "Q2", "2013 pkg cost matrix")
    for r in range(4, 24):
        box = norm(d[f"P{r}"].value)
        if box:
            for c, lab in [("Q", "Tissue"), ("R", "1-pc vacform"), ("S", "2-pc vacform"), ("T", "KC freight")]:
                R.add("legacy_packaging_2013", f"Retail box {box} - {lab}", f(d[f"{c}{r}"].value), "usd_per_unit",
                      "Superseded 2013 overseas packaging matrix; kept for history", "Data", f"{c}{r}", "2013-01-01", "2013 pkg cost matrix Oversea")


def resin(d, db, R):
    expect(db, "A4", "Resins"); expect(db, "B5", "cost per kg"); expect(db, "D5", "Density")
    for r in range(8, 27):
        name = norm(db[f"A{r}"].value)
        if not name or name.startswith("Selected"):
            continue
        R.add("resin_usd_per_kg", name, f(db[f"B{r}"].value), "usd_per_kg",
              "Resin price, weighted average among suppliers (revised 2/13/2025); Pre-cost: part grams x $/kg / 1000",
              "Database", f"B{r}", "2025-02-13", "Database resins (current)")
        if f(db[f"C{r}"].value) is not None:
            R.add("resin_usd_per_kg_prior", name, f(db[f"C{r}"].value), "usd_per_kg", "Previous resin price ('cost compared with last update')",
                  "Database", f"C{r}", None, "Database resins (prior update)")
        if f(db[f"F{r}"].value) is not None:
            R.add("resin_density", name, f(db[f"F{r}"].value), "g_per_cc", "Average density (min-max on the sheet)", "Database", f"F{r}", None, "Database resins")
    expect(d, "A2", "Resin")
    for r in range(3, 11):
        name = norm(d[f"A{r}"].value)
        if name:
            R.add("legacy_resin_2013", name, f(d[f"B{r}"].value), "usd_per_kg", "Superseded 5/2013 resin price list; kept for history",
                  "Data", f"B{r}", "2013-05-01", "Data resin cost per kg 2013")
    expect(db, "J7", "Ribs/Bosses"); expect(db, "J13", "Fine Details")
    for c, lab in [("8", "Ribs/Bosses: None"), ("9", "Ribs/Bosses: Yes")]:
        R.add("part_weight_factor", lab, f(db[f"K{c}"].value), "multiplier", "Part-weight multiplier for ribs/bosses", "Database", f"K{c}", None, "Database")
    for c, lab in [("14", "Fine details: None"), ("15", "Fine details: Yes")]:
        R.add("part_weight_factor", lab, f(db[f"K{c}"].value), "multiplier", "Multiplier for fine details", "Database", f"K{c}", None, "Database")


def machines(db, R):
    expect(db, "A56", "Machine Size"); expect(db, "J58", "Machine Size"); expect(db, "K58", "US$/cav"); expect(db, "N58", "Molding cost")
    for r in range(59, 70):
        ton = f(db[f"J{r}"].value)
        if ton is None:
            continue
        lab = f"{int(ton)} ton press (calc. {int(f(db[f'A{r}'].value))}-{int(f(db[f'B{r}'].value))} t; max mold base {norm(db[f'E{r}'].value)}x{norm(db[f'F{r}'].value)} mm; {norm(db[f'G{r}'].value)} g plastic)"
        for c, grp, unit, basis in [("K", "mold_cost_per_cavity", "usd_per_cavity", "Mold cost per cavity by press size"),
                                    ("L", "mold_cost_per_slide", "usd_per_slide", "Mold cost per slide by press size"),
                                    ("M", "mold_base_cost", "usd_per_mold_base", "Mold base cost by press size"),
                                    ("N", "molding_per_shot_by_press", "usd_per_shot", "Molding cost per shot by press size (China/Vietnam)"),
                                    ("O", "cycle_time", "seconds", "Estimated cycle time by press size")]:
            v = f(db[f"{c}{r}"].value)
            if v is not None:
                R.add(grp, lab, v, unit, basis + " (tooling +5% non-Vietnam from 3/2021)", "Database", f"{c}{r}", "2025-01-23",
                      "Database machine size (mold cost revised 1/23/2025)")


def decorative(db, R):
    expect(db, "A73", "Decorative"); expect(db, "A86", "Metalware")
    for r in list(range(74, 86)) + list(range(87, 94)):
        name = norm(db[f"A{r}"].value)
        if name and name != "None":
            grp = "decorative_component" if r < 86 else "metalware_component"
            R.add(grp, name, f(db[f"B{r}"].value), "usd_per_piece", "Unit price per piece (Pre-cost 'Components/Special processes')",
                  "Database", f"B{r}", "2023-03-03", "Database decorative / metalware (component cost revised 3/3/2023)")


def ics(d, R):
    expect(d, "A43", "IC cost"); expect(d, "B44", "Updated 2/13/2025")
    vendor = None
    for r in range(45, 77):
        vendor = norm(d[f"B{r}"].value) or vendor
        part = norm(d[f"C{r}"].value)
        if not part or part == "None":
            continue
        R.add("electronics_ic", f"{vendor or 'SONIX'} {part}", f(d[f"D{r}"].value), "usd_per_piece",
              f"Sound IC price (previous {f(d[f'E{r}'].value)})", "Data", f"D{r}", "2025-02-13", "Updated 2/13/2025")
    expect(d, "J80", "Speaker"); expect(d, "M80", "Contact Plate")
    for r in range(82, 94):
        if norm(d[f"J{r}"].value):
            R.add("electronics_speaker", norm(d[f"J{r}"].value), f(d[f"K{r}"].value), "usd_per_piece",
                  f"Speaker price = list {f(d[f'L{r}'].value)} x {f(d['K80'].value)}", "Data", f"K{r}", "2017-06-15", "Speaker (updated 6/15/17)")
    for r in range(82, 86):
        if norm(d[f"M{r}"].value):
            R.add("electronics_contact_or_battery", norm(d[f"M{r}"].value), f(d[f"N{r}"].value), "usd_per_piece",
                  "Battery contact plate by battery type", "Data", f"N{r}", "2017-06-15", "Contact Plate (updated 6/15/17)")


def benchmark(d, R):
    expect(d, "H43", "2016 average"); expect(d, "I43", "LQ"); expect(d, "N43", "Landed cost")
    for r in range(44, 55):
        band = norm(d[f"H{r}"].value)
        for c, lab, unit in [("I", "Life qty", "units"), ("J", "Part qty - 1", "parts"), ("K", "Mold qty", "molds"),
                             ("L", "Deco ops", "steps"), ("M", "Packaging cost (2013)", "usd_per_unit"), ("N", "Landed cost", "usd_per_unit")]:
            R.add("benchmark_2016_by_retail_price", f"{band} - {lab}", f(d[f"{c}{r}"].value), unit,
                  "Average SKU by retail price point (cents) in 2016; the form's 'Benchmarking sku' (BPR tab)", "Data", f"{c}{r}", "2016-12-31", "2016 average")


CONST = re.compile(r"IF\(\w+\d+\s*=\s*TRUE\s*,\s*([\d.]+)\s*,\s*0\)|^=([\d.]+)\*\(Data!", re.I)


def precost_constants(p, pf, R):
    """Electronics module / component prices hard-coded in 'Pre-cost' formulas (F/G and H/I columns, rows 4-26)."""
    expect(p, "A1", "March 2026 Revised"); expect(p, "F3", "Electronic/functional")
    for lc, vc in (("F", "G"), ("H", "I")):
        for r in range(4, 27):
            lab = norm(p[f"{lc}{r}"].value)
            fm = pf[f"{vc}{r}"].value
            if not lab or not isinstance(fm, str):
                continue
            m = CONST.search(fm.replace(" ", ""))
            if m:
                v = float(m.group(1) or m.group(2))
                per = "per piece (x count - 1 on the sheet)" if m.group(2) else "per unit when ticked"
                R.add("electronics_module_or_part", lab, v, "usd_per_piece", f"Electronics price hard-coded in the Pre-cost formula, {per}",
                      "Pre-cost", f"{vc}{r}", "2025-02-13", "March 2026 Revised (IC cost revised 2/13/2025)")
    if isinstance(pf["G25"].value, str) and "0.01" in pf["G25"].value:
        R.add("electronics_module_or_part", "Electronic assembly (per step)", 0.01, "usd_per_step", "Pre-cost: electronic assembly steps x 0.01",
              "Pre-cost", "G25", "2025-02-13", "March 2026 Revised")
    expect(p, "F29", "Components/Special processes")
    for r in range(30, 34):
        lab, v = norm(p[f"F{r}"].value), p[f"G{r}"].value
        R.add("special_process_per_part", lab, f(v), "usd_per_part", "Special process price per part (Nil = not offered)" if f(v) is None else
              "Special process price per part", "Pre-cost", f"G{r}", "2023-03-03", "March 2026 Revised")
    expect(p, "A52", "Other Components")
    for r in range(53, 56):
        lab = norm(p[f"A{r}"].value)
        hk = f(p[f"C{r}"].value)
        if lab and hk is not None:
            R.add("other_component", lab, round(hk / 7.75, 5), "usd_per_piece", f"HK${hk} / 7.75 per piece", "Pre-cost", f"C{r}", "2023-03-03", "March 2026 Revised")
    adders = [("D45", r"\*1\.05", 0.05, "Mold cost inflation (+5% except Vietnam, from 3/2021)", "fraction_of_mold_cost"),
              ("D46", r"\*0\.2", 0.20, "China only: VAT + engineering development cost on molds", "fraction_of_mold_cost"),
              ("D47", r"\*0\.075", 0.075, "Sri Lanka: VAT on molds", "fraction_of_mold_cost"),
              ("D51", r"1000", 1000.0, "IC masking charge when the SKU has electronics", "usd_per_sku"),
              ("I40", r"\*1\.03", 0.03, "Component scrap allowance", "fraction_of_component_cost"),
              ("G43", r"\*0\.1", 0.10, "Mark-up on expensive components (> US$1.00)", "fraction"),
              ("I46", r"\*0\.045", 0.045, "KC freight = 4.5% of COP", "fraction_of_cop"),
              ("I47", r"\*0\.65/100", 0.0065, "Duty / bank charge = 0.65% of COP", "fraction_of_cop"),
              ("I48", r"\*0\.053", 0.053, "Festival-item duty 5.3% on product + packaging (non-festive items)", "fraction"),
              ("D53", r"/7\.75", 7.75, "HK$ per US$ used for local components", "hkd_per_usd")]
    for cell, pat, v, lab, unit in adders:
        fm = pf[cell].value
        if not (isinstance(fm, str) and re.search(pat, fm.replace(" ", ""))):
            raise TemplateError(f"Pre-cost!{cell}: formula no longer contains {pat}: {fm!r}")
        R.add("landed_adder", lab, v, unit, f"Constant in Pre-cost formula {fm}", "Pre-cost", cell, "2025-01-23",
              "March 2026 Revised (SL VAT / mold / freight-duty revised 1/23/2025)")
    expect(p, "A50", "Add $2000-$4500 for working models")
    R.add("landed_adder", "Working model (if required), low", 2000.0, "usd_per_sku", "Pre-cost A50 note: add $2,000-4,500 for working models",
          "Pre-cost", "A50", None, "March 2026 Revised")
    R.add("landed_adder", "Working model (if required), high", 4500.0, "usd_per_sku", "Pre-cost A50 note", "Pre-cost", "A50", None, "March 2026 Revised")


def components(wb):
    ws = wb["Component cost from 2019"]
    expect(ws, "A1", "Component Cost of 2019"); expect(ws, "D2", "Component"); expect(ws, "H2", "Unit Price")
    out, date = [], None
    for i, r in enumerate(ws.iter_rows(min_row=3, values_only=True), start=3):
        d0, vendor, sku, comp, usage, scrap, total, unit = r[:8]
        if isinstance(d0, datetime.datetime):
            date = d0.date().isoformat()
        elif isinstance(d0, str) and re.match(r"'?\d{1,2}/\d{1,2}/\d{4}", d0.strip()):
            dd, mm, yy = re.findall(r"\d+", d0)
            date = datetime.date(int(yy), int(mm), int(dd)).isoformat()
        if not norm(comp):
            continue
        m = re.search(r"([A-Z]{3})\s?(\d{4})", str(sku or "").upper())
        out.append({"quote_date": date, "vendor": norm(vendor) or None, "sku_raw": norm(sku) or None,
                    "base_sku": m.group(1) + m.group(2) if m else None, "component": re.sub(r"^\d+\)\s*", "", norm(comp)),
                    "usage": f(usage), "scrap_pct": f(scrap), "total_usd": f(total), "unit_usd": f(unit), "source_row": i})
    return pd.DataFrame(out)


def build():
    import openpyxl
    wb = openpyxl.load_workbook(SRC, data_only=True); wf = openpyxl.load_workbook(SRC, data_only=False)
    R = Rows()
    labor(wb["Data"], R); markup(wb["Data"], R); packaging(wb["Data"], R); resin(wb["Data"], wb["Database"], R)
    machines(wb["Database"], R); decorative(wb["Database"], R); ics(wb["Data"], R); benchmark(wb["Data"], R)
    precost_constants(wb["Pre-cost"], wf["Pre-cost"], R)
    rates = pd.DataFrame(R)
    rates = rates[rates["value"].notna() | rates["rate_group"].eq("special_process_per_part")].reset_index(drop=True)
    rates.insert(0, "rate_id", range(1, len(rates) + 1))
    comp = components(wb)
    rev = [(c.value.date().isoformat() if isinstance(c.value, datetime.datetime) else None, norm(wb["Revisions"][f"B{c.row}"].value))
           for c in wb["Revisions"]["A"] if isinstance(c.value, datetime.datetime)]
    for d in (rates, comp):
        d["source_file"], d["snapshot"] = FNAME, SNAPSHOT
        for c in d.columns:
            if c in ("rate_id", "source_row"):
                d[c] = pd.to_numeric(d[c]).astype("Int64")
            elif d[c].dtype == object:
                d[c] = d[c].astype("string")
    rates.to_parquet(os.path.join(OUT, "ref_precost_rate.parquet"), index=False)
    comp.to_parquet(os.path.join(OUT, "fact_component_cost_2019.parquet"), index=False)
    print(f"wrote ref_precost_rate: {len(rates)} rows; fact_component_cost_2019: {len(comp)} rows")
    # the form's own arithmetic: one assembly step at SL/TH/ID = 'Pre-cost'!D30
    parse = {"groups": rates.groupby("rate_group").size().to_dict(), "revisions": len(rev), "last_revision": rev[-1] if rev else None,
             "precost_D30_one_assy_step": f(wb["Pre-cost"]["D30"].value), "precost_vendor_location": f(wb["Data"]["K68"].value),
             "component_vendors": comp["vendor"].value_counts().to_dict(), "component_dates": [comp.quote_date.min(), comp.quote_date.max()]}
    return rates, comp, parse


def tieouts(cur, parse=None):
    q = lambda s: [tuple(r) for r in cur.execute(s).fetchall()]
    rate = lambda grp, item, loc: (q(f"SELECT value FROM dbo.ref_precost_rate WHERE rate_group = '{grp}' AND item = '{item}' AND location = '{loc}'") or [(None,)])[0][0]
    t = {"parse": parse} if parse else {}
    sl = "Sri Lanka/Thailand/Indonesia"
    t["rate_card"] = {loc: {k: rate("deco_labor_per_step", k, loc) for k in ("Plate Mask", "Clamp Mask", "Tampo", "Free Hand", "Wash")}
                      | {"Assembly": rate("assembly_labor_per_step", "Assembly", loc)} for loc in (sl, "China Tier 1", "China Tier 2", "Vietnam")}
    # observed in the H.K. deco log (2025-26, latest quote per SKU-year) vs the rate card
    obs = q("""SELECT vendor_code, COUNT(*), AVG(deco_cost_per_step), AVG(assy_labor_per_step), AVG(ohp_pct)
               FROM dbo.fact_deco_quote WHERE is_latest = 1 AND season_year >= 2025 AND deco_cost_per_step > 0 GROUP BY vendor_code""")
    t["observed_log_2025_26"] = {r[0]: {"n": r[1], "deco_per_step": r[2], "assy_per_step": r[3], "ohp_pct": r[4]} for r in obs}
    ff = q("SELECT AVG(deco_cost_per_step), AVG(assy_labor_per_step), AVG(ohp_pct) FROM dbo.fact_vendor_quote")[0]
    t["observed_ff_2027_quotes"] = {"deco_per_step": ff[0], "assy_per_step": ff[1], "ohp_pct": ff[2]}
    sl_deco, sl_assy = t["rate_card"][sl]["Free Hand"], t["rate_card"][sl]["Assembly"]
    ffo = t["observed_log_2025_26"].get("FF", {})
    checks = {
        "sl_deco_rate_present": sl_deco is not None,
        "form_assembly_eq_rate_card": parse is None or (parse["precost_vendor_location"] == 3 and abs(parse["precost_D30_one_assy_step"] - sl_assy) < 1e-9),
        "ff_log_deco_within_5pct_of_card": bool(ffo) and abs(ffo["deco_per_step"] - sl_deco) / sl_deco < 0.05,
        "ff_quotes_deco_within_5pct_of_card": abs(ff[0] - sl_deco) / sl_deco < 0.05,
        "components_loaded": q("SELECT COUNT(*) FROM dbo.fact_component_cost_2019")[0][0] > 1000,
        "every_rate_group_has_vintage_label": not q("SELECT 1 FROM dbo.ref_precost_rate WHERE as_of_label IS NULL"),
    }
    t["checks"], t["pass"] = checks, all(checks.values())
    return t


def publish():
    from azure.identity import AzureCliCredential
    from azure.storage.blob import BlobServiceClient
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("curated")
    for p in [os.path.join(OUT, f"{t}.parquet") for t in TABLES] + [os.path.join(OUT, "precost_tieouts.json"),
                                                                     os.path.join(os.path.dirname(__file__), "DATA_DICTIONARY.md")]:
        with open(p, "rb") as fh:
            cc.upload_blob(f"v1/{os.path.basename(p)}", fh, overwrite=True, metadata={"snapshot": SNAPSHOT})
        print("curated/v1/" + os.path.basename(p))


def default(o):
    return int(o) if hasattr(o, "__int__") and not isinstance(o, float) else (float(o) if hasattr(o, "__float__") else str(o))


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "run"
    if arg == "publish":
        publish(); sys.exit(0)
    parse = None
    if arg == "run":
        try:
            _, _, parse = build()
        except TemplateError as e:
            print("TEMPLATE DRIFT:", e); sys.exit(1)
        con = L.connect(); cur = con.cursor()
        for t in TABLES:
            L.load_table(cur, t); con.commit()
    else:
        con = L.connect(); cur = con.cursor()
        prev = os.path.join(OUT, "precost_tieouts.json")
        parse = json.load(open(prev)).get("parse") if os.path.exists(prev) else None
    t = tieouts(cur, parse)
    t["run_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(t, open(os.path.join(OUT, "precost_tieouts.json"), "w"), indent=1, default=default)
    print(json.dumps(t, indent=1, default=default))
    sys.exit(0 if t["pass"] else 1)
