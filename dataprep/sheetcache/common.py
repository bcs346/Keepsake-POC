"""Shared loaders: tidy DataFrames from cached raw sheet grids, plus SKU normalization."""
import os, re
import numpy as np
import pandas as pd

CACHE = os.path.join(os.path.dirname(__file__), "..", "..", "data", "cache", "sheets")
ERR = {"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!"}
SKU7 = re.compile(r"([A-Z]{3}\d{4})\s*$")


def raw(key):
    return pd.read_pickle(os.path.join(CACHE, key + ".pkl"))


def norm_sku(x):
    """Canonical join key = trailing 3-letter + 4-digit base SKU (e.g. 0005QXR8002 -> QXR8002)."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    s = str(x).strip().upper()
    m = SKU7.search(s)
    return m.group(1) if m else None


def tidy(key, header_row, first_data_row=None, key_col=None):
    """header_row / first_data_row are 1-based Excel rows."""
    df = raw(key)
    hdr = [str(h).strip().replace("\n", " ") if h is not None else f"col{i}" for i, h in enumerate(df.iloc[header_row - 1])]
    # de-duplicate header names
    seen = {}
    cols = []
    for h in hdr:
        if h in seen:
            seen[h] += 1
            cols.append(f"{h}__{seen[h]}")
        else:
            seen[h] = 0
            cols.append(h)
    out = df.iloc[(first_data_row or header_row + 1) - 1:].copy()
    out.columns = cols
    out = out.dropna(how="all")
    if key_col:
        out = out[out[key_col].notna() & (out[key_col].astype(str).str.strip() != "")]
    return out.reset_index(drop=True)


def num(s):
    return pd.to_numeric(s.where(~s.astype(str).isin(ERR)), errors="coerce")


def count_errors(df):
    return int(df.astype(str).isin(ERR).sum().sum())


def load_all():
    t = {}
    t["plm"] = tidy("plm__PLM_Pull", 2, key_col="SKU")
    t["plmdata"] = tidy("plm__Data", 1, key_col="Sku")
    t["cos25"] = tidy("cos25__2025_SKU_Information", 7, key_col="Zero Filled SKU")
    t["cos26"] = tidy("cos26__2026_SKU_Information", 7, key_col="Zero Filled SKU")
    t["ls25"] = tidy("cos25__2025_Line_Sheet", 3, key_col="Old Matl Num -C 1")
    t["ls26"] = tidy("cos26__2026_Line_Sheet", 3, key_col="Old Matl Num -C 1")
    t["q27"] = tidy("q27__worksheet", 1, key_col="Sku")
    t["q27plm"] = tidy("q27__PLM", 2, key_col="Sku")
    t["st26"] = tidy("st26__KEEPSAKES_SKU_DETAIL", 15, key_col="2026 SKU")
    t["s25"] = tidy("sales25__KEEPSAKES_SKU_DETAIL", 15, key_col="2025 SKU")
    t["idw26"] = tidy("st26__DATA_IDW-NEW", 2, key_col="SKU")
    t["idw25"] = tidy("sales25__DATA_IDW-NEW", 2, key_col="SKU")
    t["ml26"] = tidy("st26__2026_HOLIDAY_ML", 2, key_col="Colorway")
    t["ml25"] = tidy("sales25__2025_HOLIDAY_ML", 2)
    keycols = {"plm": "SKU", "plmdata": "Sku", "cos25": "Zero Filled SKU", "cos26": "Zero Filled SKU",
               "ls25": "Old Matl Num -C 1", "ls26": "Old Matl Num -C 1", "q27": "Sku", "q27plm": "Sku",
               "st26": "2026 SKU", "s25": "2025 SKU", "idw26": "SKU", "idw25": "SKU", "ml26": "Colorway"}
    for k, c in keycols.items():
        t[k]["k7"] = t[k][c].map(norm_sku)
    return t, keycols
