"""Cache raw cell grids (cached values) of the analytic sheets to local pickles for fast re-analysis.
Read-only on source workbooks. Cache lives in data/cache/sheets (local only; delete when done)."""
import os, pickle
import openpyxl
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BASE = os.path.join(ROOT, "data", "raw", "Keepsake COS AI Data Docs")
CACHE = os.path.join(ROOT, "data", "cache", "sheets")
os.makedirs(CACHE, exist_ok=True)

WANT = {
    "COP KPS PLM Data.xlsx": ["PLM Pull", "Data", "Analysis"],
    "2025 COS Tracker - Final 1.xlsx": ["2025 COS Summary", "2025 SKU Information", "2025 Line Sheet", "2025 Costing Sheet", "Tariff %", "2025 COS Category"],
    "2026 COS Tracker - Final 1.xlsx": ["2026 COS Summary", "2026 SKU Information", "2026 Line Sheet", "2026 Costing Sheet", "Tariff %", "Notes", "2026 COS Category"],
    "2027 Qty COS 9.28.26 1.xlsx": ["PLM", "worksheet", "data", "dashboard view"],
    "HOLIDAY 2026 - KEEPSAKES through 10.24.26 updated ST.xlsx": ["KEEPSAKES (SKU DETAIL)", "DATA (IDW-NEW)", "2026 HOLIDAY ML", "2026 Unsold $ & Pacing Gap", "Price Bucket SKU", "FAQ_Notes", "KEEPSAKES (SUMMARY)", "Price & Inventory Analysis"],
    "SKU Sales 2025 Full Season through 12.24.25.xlsx": ["KEEPSAKES (SKU DETAIL)", "DATA (IDW-NEW)", "2025 HOLIDAY ML", "2025 Unsold $ & Pacing Gap", "Performance to Comp", "Bookings Impact", "KEEPSAKES (SUMMARY)"],
}
TAG = {
    "COP KPS PLM Data.xlsx": "plm",
    "2025 COS Tracker - Final 1.xlsx": "cos25",
    "2026 COS Tracker - Final 1.xlsx": "cos26",
    "2027 Qty COS 9.28.26 1.xlsx": "q27",
    "HOLIDAY 2026 - KEEPSAKES through 10.24.26 updated ST.xlsx": "st26",
    "SKU Sales 2025 Full Season through 12.24.25.xlsx": "sales25",
}
for f, sheets in WANT.items():
    wb = openpyxl.load_workbook(os.path.join(BASE, f), read_only=True, data_only=True)
    for s in sheets:
        rows = list(wb[s].iter_rows(values_only=True))
        df = pd.DataFrame(rows)
        key = f"{TAG[f]}__{s}".replace(" ", "_").replace("$", "D").replace("&", "and").replace("%", "pct").replace("(", "").replace(")", "")
        df.to_pickle(os.path.join(CACHE, key + ".pkl"))
        print(key, df.shape)
    wb.close()
