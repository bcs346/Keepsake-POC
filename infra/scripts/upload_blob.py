"""Upload local folders to the pilot storage account with a SHA-256 manifest.

Usage:
  python infra\\scripts\\upload_blob.py raw       # data\\raw -> raw (WORM; write-once; later drops under RAW_PREFIX, e.g. 2026-11-30-vendor-quotes/, 2026-12-02-plm-qty-deco/)
  python infra\\scripts\\upload_blob.py kb-docs   # data\\prepped\\foundry-iq-docs -> kb-docs (with page metadata)
  python infra\\scripts\\upload_blob.py verify raw|kb-docs

Auth: Entra (az login; Storage Blob Data Contributor). Shared-key auth is disabled on the account.
"""
import csv, hashlib, io, json, os, subprocess, sys, datetime
from concurrent.futures import ThreadPoolExecutor
from azure.storage.blob import BlobServiceClient, ContentSettings

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_ROOT = os.environ.get("KEEPSAKES_DATA_ROOT", ROOT)  # set this when data/ (gitignored) lives outside the repo
ACCOUNT = "stkeepsakescospoc"
RG = "rg-keepsakes-cos-poc"
SRC = {"raw": os.path.join(DATA_ROOT, "data", "raw"), "kb-docs": os.path.join(DATA_ROOT, "data", "prepped", "foundry-iq-docs")}
EXCLUDE_DIRS = {"_delivery"}  # the zip duplicates the extracted folders
# Later drops land under their own dated prefix in raw (WORM: new blobs only); local folder -> (blob prefix, snapshot)
RAW_PREFIX = {"Cost Quote Breakdowns Keepsakes Examples": ("2026-11-30-vendor-quotes", "2026-11-30"),
              "Keepsake COS AI Data Docs 2026-12-02": ("2026-12-02-plm-qty-deco", "2026-12-02"),
              "Keepsake COS AI Data Docs 2026-12-03": ("2026-12-03-tracker-precost-ho", "2026-12-03")}
CT = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
      ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xls": "application/vnd.ms-excel",
      ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      ".csv": "text/csv", ".md": "text/markdown"}


def client():
    from azure.identity import AzureCliCredential
    return BlobServiceClient(f"https://{ACCOUNT}.blob.core.windows.net", credential=AzureCliCredential())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def files(container):
    base = SRC[container]
    for d, dirs, fs in os.walk(base):
        dirs[:] = [x for x in dirs if x not in EXCLUDE_DIRS and not x.startswith("__")]
        for f in fs:
            if f.startswith("~$") or f.lower() == "thumbs.db":
                continue
            p = os.path.join(d, f)
            name = os.path.relpath(p, base).replace("\\", "/")
            top = name.split("/")[0]
            if container == "raw" and top in RAW_PREFIX:
                name = RAW_PREFIX[top][0] + name[len(top):]
            yield p, name


def snapshot(name):
    return next((s for pre, s in RAW_PREFIX.values() if name.startswith(pre + "/")), "2026-11-19")


def kb_meta():
    """Per-part metadata from the local prep manifest (source file, page offsets) for citations."""
    m = {}
    mf = os.path.join(SRC["kb-docs"], "manifest.csv")
    with open(mf, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("output"):
                m[r["output"].replace("\\", "/")] = r
    return m


def ascii_meta(v):
    return str(v).encode("ascii", "replace").decode()[:1000]


def upload(container):
    svc = client()
    cc = svc.get_container_client(container)
    existing = {b.name for b in cc.list_blobs()}
    meta = kb_meta() if container == "kb-docs" else {}
    todo = [(p, n) for p, n in files(container) if not (container == "kb-docs" and n in ("manifest.csv", "prep-report.md"))]
    rows = []

    def one(item):
        p, name = item
        digest = sha256(p)
        md = {"sha256": digest, "snapshot": snapshot(name)}
        if container == "kb-docs":
            r = meta.get(name, {})
            for k in ("source", "page_start", "page_end", "pages", "source_sha256"):
                if r.get(k):
                    md[k] = ascii_meta(r[k].replace("\\", "/"))
        status = "exists"
        if name not in existing:
            with open(p, "rb") as f:
                cc.upload_blob(name, f, overwrite=False, metadata=md, max_concurrency=4,
                               content_settings=ContentSettings(content_type=CT.get(os.path.splitext(p)[1].lower(), "application/octet-stream")))
            status = "uploaded"
        return {"blob": name, "bytes": os.path.getsize(p), "sha256": digest, "status": status}

    with ThreadPoolExecutor(8) as ex:
        for i, r in enumerate(ex.map(one, todo), 1):
            rows.append(r)
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    rows.sort(key=lambda r: r["blob"])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["blob", "bytes", "sha256", "status"])
    w.writeheader(); w.writerows(rows)
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M")
    man = f"_manifest/{container}-manifest-{stamp}.csv"
    target = svc.get_container_client("curated")  # never inside an indexed container
    target.upload_blob(man, buf.getvalue().encode(), overwrite=False)
    local = os.path.join(ROOT, "infra", f"{container}-manifest.csv")
    open(local, "w", encoding="utf-8", newline="").write(buf.getvalue())
    up = sum(r["status"] == "uploaded" for r in rows)
    print(f"{container}: {len(rows)} files, {sum(r['bytes'] for r in rows)/1e6:.1f} MB, uploaded {up}, already present {len(rows)-up}; manifest {man}")


def verify(container):
    svc = client()
    local = {n: (os.path.getsize(p)) for p, n in files(container)
             if not (container == "kb-docs" and n in ("manifest.csv", "prep-report.md"))}
    remote = {b.name: (b.size, (b.metadata or {}).get("sha256"))
              for b in svc.get_container_client(container).list_blobs(include=["metadata"])}
    missing = sorted(set(local) - set(remote))
    size_mismatch = [n for n in local if n in remote and remote[n][0] != local[n]]
    no_hash = [n for n in remote if not remote[n][1]]
    print(json.dumps({"container": container, "local": len(local), "remote": len(remote), "missing": missing[:10],
                      "n_missing": len(missing), "size_mismatch": size_mismatch[:10], "no_hash_metadata": len(no_hash)}, indent=1))
    if container == "raw":
        p = svc.get_container_client("raw").get_container_properties()
        print("immutability:", p.has_immutability_policy, "legal hold:", p.has_legal_hold)
    return not missing and not size_mismatch


if __name__ == "__main__":
    if sys.argv[1] == "verify":
        sys.exit(0 if verify(sys.argv[2]) else 1)
    upload(sys.argv[1])

