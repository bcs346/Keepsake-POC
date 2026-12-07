"""Prep Keepsakes strategy docs for Foundry IQ (Blob knowledge source, CU `standard` extraction).

Runs locally (Windows + Office). Nothing leaves the machine; the output folder is what gets uploaded.

Steps per file:
  1. PPTX/DOCX -> PDF via Office COM; images then downsampled to 150 dpi (text/charts stay vector).
  2. Pages with very many embedded images are flattened to one rendered image (CU reads it with OCR).
  3. PDFs are split into parts that stay well inside CU's 8-minute analysis window;
     page offsets are kept in the file name: <stem>__p001-020.pdf.
  4. Files CU shouldn't get are skipped (duplicates, Mac metadata, restricted finance data -> SQL instead).
Inputs: data/raw/<channel folders>. Outputs: data/prepped/foundry-iq-docs/<folder>/..., prepped/foundry-iq-docs/manifest.csv, prep-report.md
"""
import csv
import hashlib
import os
import shutil
import sys
import time

import fitz  # PyMuPDF

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_ROOT = os.environ.get("KEEPSAKES_DATA_ROOT", ROOT)  # set when data\ lives outside the repo
RAW = os.path.join(DATA_ROOT, "data", "raw")
OUT = os.path.join(DATA_ROOT, "data", "prepped", "foundry-iq-docs")
CACHE = os.path.join(DATA_ROOT, "data", "prepped", "_pdf_full")

SOURCES = [
    "2025 Keepsake Strategies",
    "2026 Keepsake Strategies",
    "Keepsakes COP kickoff and finance docs",
    "Keepsake COS AI Data Docs",
    "Keepsake COS AI Data Docs 2026-12-03",
]
# Workbooks whose numbers go to SQL but whose narrative / method tabs go to retrieval: only these tabs are exported to PDF
# (hidden tabs are unhidden for the export). Numbers shown to Hallmark still come from SQL.
WORKBOOK_TABS = {
    "2027 COS Tracker.xlsx": ["Prelim Plans Notes", "2027 COS Summary", "Notes", "Record Keeping", "Tariff %"],
    "Copy of 2026 Pre-Cost Form Fall 2026 Hallmark IQ1.xlsx": ["Revisions", "Pre-cost", "Cost Summary", "Cost Summary (2)", "Summary",
                                                               "Parts Separation", "BPR", "Cost Saving", "Quote analysis", "Tool Plan 0"],
}
# Data Docs workbooks and the finance baselines go to Azure SQL, not to retrieval.
SKIP_NAMES = {
    "3D COP Taskforce - Finance Baselines.xlsx",
}
SKIP_EXT = {".ds_store"}
DATA_DOCS_KEEP = {"COS Report list includes.docx"}  # only the guide from Data Docs

# Part limits (conservative vs CU: 200 MB / 2,000 pages; Serverless indexer: 256 MB)
MAX_PAGES = 20
MAX_MB = 30
MAX_IMAGES = 150
FLATTEN_IMAGES_PER_PAGE = 40
FLATTEN_DPI = 150
IMAGE_DPI = 150
TIME_TEST_IMAGES = 100
TIME_TEST_MB = 15


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mb(path):
    return os.path.getsize(path) / 1_048_576


class Office:
    def __init__(self):
        import win32com.client as w
        self.w = w
        self._ppt = None
        self._word = None
        self._excel = None

    @property
    def excel(self):
        if self._excel is None:
            self._excel = self.w.DispatchEx("Excel.Application")
            self._excel.Visible = False
            self._excel.DisplayAlerts = False
        return self._excel

    def tabs_to_pdf(self, src, dst, tabs):
        """Export only `tabs` (unhiding them; every other tab hidden) to one PDF, each tab fit to one page wide. Never saved."""
        wb = self.excel.Workbooks.Open(src, 0, True)  # UpdateLinks=no, ReadOnly
        try:
            names = [s.Name for s in wb.Worksheets]
            missing = [t for t in tabs if t not in names]
            if missing:
                raise ValueError(f"tabs not found: {missing}")
            for t in tabs:
                wb.Worksheets(t).Visible = -1  # xlSheetVisible
            for n in names:
                if n not in tabs:
                    wb.Worksheets(n).Visible = 0
            for t in tabs:
                ws = wb.Worksheets(t)
                ws.Rows.Hidden = False  # e.g. the tracker's 'Notes' hides its plan definitions in rows 25-56
                ps = ws.PageSetup
                ps.Orientation = 2  # landscape
                ps.Zoom = False
                ps.FitToPagesWide = 1
                ps.FitToPagesTall = False
            wb.ExportAsFixedFormat(0, dst)  # xlTypePDF; hidden tabs are not exported
        finally:
            wb.Close(False)

    @property
    def ppt(self):
        if self._ppt is None:
            self._ppt = self.w.DispatchEx("PowerPoint.Application")
            self._ppt.DisplayAlerts = 1  # ppAlertsNone
        return self._ppt

    @property
    def word(self):
        if self._word is None:
            self._word = self.w.DispatchEx("Word.Application")
            self._word.Visible = False
            self._word.DisplayAlerts = 0
        return self._word

    def to_pdf(self, src, dst):
        ext = os.path.splitext(src)[1].lower()
        if ext in (".pptx", ".ppt", ".pptm"):
            pres = self.ppt.Presentations.Open(src, -1, 0, 0)  # ReadOnly, Untitled=no, WithWindow=no
            try:
                pres.SaveAs(dst, 32)  # ppSaveAsPDF (ExportAsFixedFormat fails over late-bound COM)
            finally:
                pres.Close()
        elif ext in (".docx", ".doc", ".docm"):
            doc = self.word.Documents.Open(src, False, True, False)  # ConfirmConversions, ReadOnly, AddToRecent
            try:
                doc.ExportAsFixedFormat(dst, 17, False, 1)  # wdExportFormatPDF, no open, OptimizeForOnScreen
            finally:
                doc.Close(0)
        else:
            raise ValueError(ext)

    def quit(self):
        for app in (self._ppt, self._word, self._excel):
            if app is not None:
                try:
                    app.Quit()
                except Exception:
                    pass


def render_errors(doc):
    """Count MuPDF resource errors when rendering every page (a cheap integrity check)."""
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.reset_mupdf_warnings()
    for pg in doc:
        pg.get_pixmap(dpi=24)
    return fitz.TOOLS.mupdf_warnings().count("cannot find")


def downsample_safely(path):
    """Downsample images to IMAGE_DPI; keep originals if that breaks rendering."""
    base = fitz.open(path)
    before = render_errors(base)
    doc = fitz.open(path)
    doc.rewrite_images(dpi_threshold=200, dpi_target=IMAGE_DPI, quality=80)
    if render_errors(doc) > before:
        doc.close()
        return base, "kept original images (downsampling broke rendering)"
    base.close()
    return doc, ""


def hidden_slides(path):
    try:
        from pptx import Presentation
        return sum(1 for sl in Presentation(path).slides if sl._element.get("show") == "0")
    except Exception:
        return 0


def flatten_heavy_pages(doc):
    """Replace pages that embed many images with a single rendered image of the page."""
    flattened = []
    for i in range(len(doc)):
        page = doc[i]
        if len(page.get_images(full=True)) >= FLATTEN_IMAGES_PER_PAGE:
            pix = page.get_pixmap(dpi=FLATTEN_DPI)
            rect = page.rect
            doc.delete_page(i)
            new = doc.new_page(pno=i, width=rect.width, height=rect.height)
            new.insert_image(rect, stream=pix.tobytes("jpeg", jpg_quality=82))
            flattened.append(i + 1)
    return flattened


def plan_parts(doc, path_mb):
    """Greedy page-boundary split by page count, estimated size and image count."""
    n = len(doc)
    imgs = [len(doc[i].get_images(full=True)) for i in range(n)]
    per_page_mb = path_mb / max(n, 1)
    # balanced target size so we don't leave a 1-page tail part
    k = max(1, -(-n // MAX_PAGES), -(-int(path_mb) // MAX_MB), -(-sum(imgs) // MAX_IMAGES))
    target = -(-n // k)
    parts, start, cur_img = [], 0, 0
    for i in range(n):
        pages = i - start + 1
        est_mb = pages * per_page_mb
        if i > start and (pages > target or est_mb > MAX_MB or cur_img + imgs[i] > MAX_IMAGES):
            parts.append((start, i - 1))
            start, cur_img = i, 0
        cur_img += imgs[i]
    parts.append((start, n - 1))
    return parts, imgs


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    office = Office()
    rows = []
    t0 = time.time()
    try:
        for folder in SOURCES:
            src_dir = os.path.join(RAW, folder)
            if not os.path.isdir(src_dir):
                continue
            names = sorted(os.listdir(src_dir))
            pdf_stems = {os.path.splitext(n)[0].lower() for n in names if n.lower().endswith(".pdf")}
            for name in names:
                src = os.path.join(src_dir, name)
                ext = os.path.splitext(name)[1].lower()
                stem = os.path.splitext(name)[0].strip()
                row = dict(source=os.path.join(folder, name), source_mb=round(mb(src), 1), output="",
                           page_start="", page_end="", pages="", out_mb="", images="", flattened="",
                           status="", note="", source_sha256="", out_sha256="")
                if os.path.isdir(src) or ext in SKIP_EXT or name.startswith("~$"):
                    continue
                if name in SKIP_NAMES:
                    row.update(status="skip", note="restricted finance data -> Azure SQL, not retrieval")
                    rows.append(row); continue
                if folder == "Keepsake COS AI Data Docs" and name not in DATA_DOCS_KEEP:
                    row.update(status="skip", note="structured workbook -> Azure SQL, not retrieval")
                    rows.append(row); continue
                if ext in (".pptx", ".ppt") and stem.lower() in pdf_stems:
                    row.update(status="skip", note="PDF copy exists (deck embeds video); index the PDF")
                    rows.append(row); continue
                row["source_sha256"] = sha256(src)
                out_dir = os.path.join(OUT, folder)
                os.makedirs(out_dir, exist_ok=True)

                if ext in (".xlsx", ".xls") and name not in WORKBOOK_TABS:
                    dst = os.path.join(out_dir, name)
                    shutil.copy2(src, dst)
                    row.update(output=os.path.relpath(dst, OUT), out_mb=round(mb(dst), 1), status="copy",
                               note="small workbook; CU counts 1 sheet = 1 page", out_sha256=sha256(dst))
                    rows.append(row); continue

                if ext == ".pdf":
                    full = src
                else:
                    full = os.path.join(CACHE, folder, stem + ".pdf")
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    if not os.path.exists(full):
                        print(f"[{time.time()-t0:6.0f}s] export {name} ({row['source_mb']} MB)", flush=True)
                        try:
                            if name in WORKBOOK_TABS:
                                office.tabs_to_pdf(src, full, WORKBOOK_TABS[name])
                            else:
                                office.to_pdf(src, full)
                        except Exception as e:  # keep going; report the failure
                            row.update(status="error", note=f"export failed: {e}")
                            rows.append(row); continue

                doc, ds_note = downsample_safely(full)
                hid = hidden_slides(src) if ext in (".pptx", ".ppt", ".pptm") else 0
                flattened = flatten_heavy_pages(doc)
                tmp = None
                if True:
                    tmp = os.path.join(CACHE, "_flat_" + stem + ".pdf")
                    doc.save(tmp, garbage=4, deflate=True)
                    doc.close()
                    doc = fitz.open(tmp)
                parts, imgs = plan_parts(doc, mb(tmp or full))
                for (a, b) in parts:
                    fname = f"{stem}.pdf" if len(parts) == 1 else f"{stem}__p{a+1:03d}-{b+1:03d}.pdf"
                    dst = os.path.join(out_dir, fname)
                    part = fitz.open()
                    part.insert_pdf(doc, from_page=a, to_page=b)
                    part.set_metadata({"title": f"{stem} (pages {a+1}-{b+1} of {len(doc)})",
                                       "subject": f"source={row['source']}; page_offset={a}"})
                    part.save(dst, garbage=4, deflate=True)
                    part.close()
                    r = dict(row)
                    n_img = sum(imgs[a:b+1])
                    notes = [x for x in (ds_note, f"{hid} hidden slide(s) excluded" if hid else "") if x]
                    if n_img >= TIME_TEST_IMAGES or mb(dst) >= TIME_TEST_MB:
                        notes.append("time-test first")
                    r.update(output=os.path.relpath(dst, OUT), page_start=a + 1, page_end=b + 1,
                             pages=b - a + 1, out_mb=round(mb(dst), 2), images=n_img,
                             flattened=",".join(str(p) for p in flattened if a < p <= b + 1),
                             status="split" if len(parts) > 1 else "pdf", note="; ".join(notes),
                             out_sha256=sha256(dst))
                    rows.append(r)
                doc.close()
                if tmp:
                    os.remove(tmp)
    finally:
        office.quit()

    cols = ["source", "source_mb", "status", "output", "page_start", "page_end", "pages", "out_mb",
            "images", "flattened", "note", "source_sha256", "out_sha256"]
    with open(os.path.join(OUT, "manifest.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    sent = [r for r in rows if r["status"] in ("pdf", "split", "copy")]
    pages = sum(int(r["pages"] or 1) for r in sent)
    src_mb = sum(r["source_mb"] for r in {r["source"]: r for r in sent}.values())
    out_mb = sum(float(r["out_mb"] or 0) for r in sent)
    biggest = sorted(sent, key=lambda r: float(r["out_mb"] or 0), reverse=True)[:5]
    with open(os.path.join(OUT, "prep-report.md"), "w", encoding="utf-8") as f:
        f.write("# Foundry IQ doc prep report\n\n")
        f.write(f"- Upload files: {len(sent)} (from {len({r['source'] for r in sent})} sources)\n")
        f.write(f"- Pages (CU billable estimate): {pages}\n")
        f.write(f"- Size: {src_mb:.0f} MB source -> {out_mb:.0f} MB upload\n")
        f.write(f"- Skipped: {sum(r['status']=='skip' for r in rows)} · Errors: {sum(r['status']=='error' for r in rows)}\n")
        f.write(f"- Limits per part: <= {MAX_PAGES} pages, <= {MAX_MB} MB, <= {MAX_IMAGES} images; pages with >= {FLATTEN_IMAGES_PER_PAGE} images flattened at {FLATTEN_DPI} dpi\n\n")
        f.write("## Largest upload files\n\n| file | MB | pages | images | note |\n|---|---:|---:|---:|---|\n")
        for r in biggest:
            f.write(f"| {r['output']} | {r['out_mb']} | {r['pages']} | {r['images']} | {r['note']} |\n")
        f.write("\n## Skipped / errors\n\n")
        for r in rows:
            if r["status"] in ("skip", "error"):
                f.write(f"- {r['source']}: {r['note']}\n")
    print(f"done in {time.time()-t0:.0f}s: {len(sent)} upload files, {pages} pages, {out_mb:.0f} MB")


if __name__ == "__main__":
    sys.exit(main())
