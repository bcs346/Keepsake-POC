"""Product photo -> structured attributes (GPT-6.2 Astra, strict JSON schema) + UX thumbnails.

Analysis only: images are read, never generated, edited or used for training. Licensed status and size
come from PLM, never from the image. Output: data\\curated\\photo_attributes.parquet (+ jsonl cache),
thumbnails in the `thumbs` container, token usage appended to data\\curated\\cost_ledger.jsonl.

  python dataprep\\photo_attributes.py pilot 30
  python dataprep\\photo_attributes.py run
  python dataprep\\photo_attributes.py thumbs
  python dataprep\\photo_attributes.py finalize
  python dataprep\\photo_attributes.py aliases   # after finalize: <size>/<year>/<SKU>.webp, the name the web asks for
"""
import base64, io, json, os, random, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ROOT = os.environ.get("KEEPSAKES_DATA_ROOT", ROOT)  # set when data\ lives outside the repo
IMG = os.path.join(ROOT, "data", "raw", "Keepsake Product Images")
CUR = os.path.join(ROOT, "data", "curated")
CACHE = os.path.join(CUR, "photo_attributes.jsonl")
LEDGER = os.path.join(CUR, "cost_ledger.jsonl")
RG, FDRY, DEP = "rg-keepsakes-cos-poc", "fdry-keepsakes-cos-poc", "gpt-6.2-astra"
PRICE_IN, PRICE_OUT = 8.0, 40.0  # $ per 1M tokens, Global Standard (verify on invoice)
SPEND_CAP = 60.0                 # hard stop for this job
SKU = re.compile(r"([A-Z]{3}\d{4})")
PROMPT_VERSION = "photo-v1-2026-11-19"

E = lambda *v: {"type": "string", "enum": list(v)}
ARR = lambda *v: {"type": "array", "items": {"type": "string", "enum": list(v)}}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "form_factor": E("ball_round", "flat_disc", "figural_character", "figural_object_vehicle", "scene_diorama",
                         "frame_photo", "miniature", "multi_piece_set", "accessory"),
        "silhouette_complexity": {"type": "integer", "description": "1 closed simple shape .. 5 many protrusions/thin parts"},
        "deco_color_count": E("1-3", "4-6", "7-10", "11+"),
        "deco_techniques": ARR("mold_in_color", "spray", "masked_detail", "tampo_print", "decal", "glitter",
                               "metallic_foil", "wash_antique", "flocking", "clear_part"),
        "materials_visible": ARR("plastic_opaque", "plastic_clear", "die_cast", "porcelain_ceramic", "glass", "wood",
                                 "fabric", "paper", "mixed"),
        "part_count_est": E("1", "2-3", "4-6", "7+"),
        "magic_visible": ARR("none", "light_cue", "sound_cue", "motion_cue", "screen", "button", "unknown"),
        "story_moment": E("icon_only", "character_portrait", "iconic_scene", "tradition_milestone", "humor", "personalization"),
        "date_series_mark": E("none", "year_date", "series_mark", "both"),
        "fragility_flags": ARR("none", "thin_appendage", "cantilever", "sharp_point", "clear_window"),
        "display_readability": {"type": "integer", "description": "1..5 silhouette legible at tree distance"},
        "confidence": {"type": "number", "description": "0..1 overall confidence in this extraction"},
        "evidence": {"type": "string", "description": "<=25 words: the visible cues behind the less obvious fields"},
    },
    "required": ["form_factor", "silhouette_complexity", "deco_color_count", "deco_techniques", "materials_visible",
                 "part_count_est", "magic_visible", "story_moment", "date_series_mark", "fragility_flags",
                 "display_readability", "confidence", "evidence"],
}
SYSTEM = """You are a product-engineering analyst at a keepsake-ornament maker. You look at one studio product photo
(single ornament, white background, scaled to fill the frame, so absolute size is unknown) and record only what is
visible, for cost analysis of tooling, decoration and features.
Rules:
- Describe the object; never identify licensed characters by name, never judge whether it is licensed, never estimate size.
- deco_color_count = distinct paint/deco colors on the product (not background).
- masked_detail = crisp multi-color painted regions that imply paint masks; tampo_print = fine printed graphics/text.
- part_count_est = separately molded/assembled parts you can infer (seams, different materials, moving pieces).
- magic_visible: only cues you can see (bulbs/light pipes, speaker grilles, buttons, screens, gears/arms for motion).
  If nothing is visible, use ["none"]. Do not guess from theme.
- story_moment: iconic_scene = a recognisable moment/scene staged; character_portrait = a character posed alone;
  tradition_milestone = baby's first, dated family/occasion; personalization = photo frame or name area.
- Use [] for empty multi-selects only when "none" is not an allowed value.
- Lower confidence when the photo is ambiguous."""

_lock = threading.Lock()


def endpoint_key():
    """Entra token provider (Cognitive Services OpenAI User); the openai client accepts a callable api_key."""
    from azure.identity import AzureCliCredential, get_bearer_token_provider
    return f"https://{FDRY}.openai.azure.com/openai/v1/", get_bearer_token_provider(
        AzureCliCredential(), "https://cognitiveservices.azure.com/.default")


def images():
    out = []
    for yd in sorted(os.listdir(IMG)):
        y = int(yd[:4])
        for f in sorted(os.listdir(os.path.join(IMG, yd))):
            if not f.lower().endswith((".jpg", ".jpeg", ".png")):
                continue
            m = SKU.search(f.upper())
            out.append({"image_file": f"{yd}/{f}", "path": os.path.join(IMG, yd, f), "season_year": y,
                        "base_sku": m.group(1) if m else None})
    return out


def encode(path, side=768):
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return base64.b64encode(b.getvalue()).decode()


def done():
    if not os.path.exists(CACHE):
        return {}
    return {json.loads(l)["image_file"]: json.loads(l) for l in open(CACHE, encoding="utf-8") if l.strip()}


def spent():
    if not os.path.exists(LEDGER):
        return 0.0
    return sum(json.loads(l)["usd"] for l in open(LEDGER, encoding="utf-8") if l.strip() and '"photo_attributes"' in l)


def extract(client, item):
    for attempt in range(6):
        try:
            r = client.chat.completions.create(
                model=DEP,
                messages=[{"role": "system", "content": SYSTEM},
                          {"role": "user", "content": [
                              {"type": "text", "text": "Extract the attributes for this product photo."},
                              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encode(item["path"]), "detail": "high"}}]}],
                response_format={"type": "json_schema", "json_schema": {"name": "photo_attributes", "strict": True, "schema": SCHEMA}},
                max_completion_tokens=1200)
            a = json.loads(r.choices[0].message.content)
            u = r.usage
            usd = (u.prompt_tokens * PRICE_IN + u.completion_tokens * PRICE_OUT) / 1e6
            rec = {"image_file": item["image_file"], "base_sku": item["base_sku"], "season_year": item["season_year"],
                   **a, "model": r.model, "deployment": DEP, "prompt_version": PROMPT_VERSION,
                   "tokens_in": u.prompt_tokens, "tokens_out": u.completion_tokens}
            with _lock:
                open(CACHE, "a", encoding="utf-8").write(json.dumps(rec) + "\n")
                open(LEDGER, "a", encoding="utf-8").write(json.dumps({"ts": time.time(), "job": "photo_attributes", "model": DEP,
                                                                      "tokens_in": u.prompt_tokens, "tokens_out": u.completion_tokens,
                                                                      "usd": round(usd, 5)}) + "\n")
            return rec
        except Exception as e:  # 429s and transient errors
            msg = str(e)
            if "429" in msg or "Timeout" in msg or "500" in msg or "503" in msg or "Connection" in msg:
                time.sleep(min(60, 4 * 2 ** attempt))
                continue
            print("FAIL", item["image_file"], msg[:300])
            return None
    print("GAVE UP", item["image_file"])
    return None


def run(n=None, workers=8):
    from openai import OpenAI
    base, key = endpoint_key()
    client = OpenAI(base_url=base, api_key=key, timeout=120)
    have = done()
    todo = [i for i in images() if i["image_file"] not in have]
    if n:
        random.seed(7)
        todo = random.sample(todo, min(n, len(todo)))
    print(f"to do: {len(todo)} (already {len(have)}); spent so far ${spent():.2f}")
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        futs = []
        for i in todo:
            if spent() > SPEND_CAP:
                print("SPEND CAP reached; stopping"); break
            futs.append(ex.submit(extract, client, i))
        ok = sum(1 for f in futs if f.result())
    recs = list(done().values())
    tin = sum(r["tokens_in"] for r in recs); tout = sum(r["tokens_out"] for r in recs)
    print(f"ok {ok}/{len(futs)} in {time.time()-t0:.0f}s; total recs {len(recs)}; avg in {tin/len(recs):.0f} out {tout/len(recs):.0f}; "
          f"spent ${spent():.2f}; projected all {len(images())}: ${spent()/len(recs)*len(images()):.2f}")


def thumbs():
    from azure.storage.blob import BlobServiceClient, ContentSettings
    from azure.identity import AzureCliCredential
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("thumbs")
    have = {b.name for b in cc.list_blobs()}

    def one(i):
        out = []
        for side in (256, 512):
            name = f"{side}/{i['season_year']}/{os.path.splitext(os.path.basename(i['image_file']))[0]}.webp"
            if name in have:
                continue
            im = Image.open(i["path"]).convert("RGB"); im.thumbnail((side, side))
            b = io.BytesIO(); im.save(b, "WEBP", quality=80)
            cc.upload_blob(name, b.getvalue(), overwrite=True, metadata={"base_sku": i["base_sku"] or "", "source": "display-only"},
                           content_settings=ContentSettings(content_type="image/webp", cache_control="max-age=86400"))
            out.append(name)
        return len(out)

    with ThreadPoolExecutor(8) as ex:
        n = sum(ex.map(one, images()))
    print("thumbnails uploaded:", n, "total in container:", sum(1 for _ in cc.list_blobs()))


def aliases():
    """Thumbnails are named after the photo file (PV.101.QXI1656, QGO2816_A); the web asks for <size>/<year>/<SKU>.webp.
    Copy each SKU-year's preferred photo (photo_sku_year.thumb_256) to that name. Idempotent; never overwrites."""
    import pandas as pd
    from azure.storage.blob import BlobServiceClient, ContentSettings
    from azure.identity import AzureCliCredential
    cc = BlobServiceClient("https://stkeepsakescospoc.blob.core.windows.net", credential=AzureCliCredential()).get_container_client("thumbs")
    have = {b.name for b in cc.list_blobs()}
    df = pd.read_parquet(os.path.join(CUR, "photo_sku_year.parquet"), columns=["base_sku", "season_year", "image_file", "thumb_256"])
    todo, missing_src = [], []
    for r in df.itertuples():
        for side in (256, 512):
            dst, src = f"{side}/{r.season_year}/{r.base_sku}.webp", r.thumb_256.replace("256/", f"{side}/", 1)
            if dst in have or dst == src:
                continue
            (todo if src in have else missing_src).append((dst, src, r))

    def one(t):
        dst, src, r = t
        cc.upload_blob(dst, cc.download_blob(src).readall(), overwrite=False,
                       metadata={"base_sku": r.base_sku, "source": "display-only", "alias_of": src, "photo_year": str(r.season_year)},
                       content_settings=ContentSettings(content_type="image/webp", cache_control="max-age=86400"))
        return dst

    with ThreadPoolExecutor(8) as ex:
        done_ = list(ex.map(one, todo))
    print("aliases written:", len(done_), "source thumbnail missing:", [d for d, _, _ in missing_src])
    fallbacks(cc)


def fallbacks(cc):
    """SKU-years with no same-year photo but a photo of the SAME product from another season year (base SKUs are reused
    across years, so the first line of the description must match). Writes thumbs/index/fallback_v1.json:
    {"SKU|year": {"photo_year": 2025, "path": "256/2025/SKU.webp"}}; the web labels it '<photo_year> photo'."""
    sys.path.insert(0, os.path.dirname(__file__))
    import load_sql
    have = {}
    for b in cc.list_blobs(name_starts_with="256/"):
        _, y, f = b.name.split("/")
        have.setdefault(f[:-5], set()).add(int(y))
    first = lambda s: (s or "").splitlines()[0].strip().lower() if (s or "").strip() not in ("", "0") else ""
    cur = load_sql.connect().cursor()
    desc = {}
    for s, y, d in cur.execute("""SELECT base_sku, season_year, design_desc FROM dbo.dim_sku_year
                                  UNION SELECT base_sku, season_year, design_desc FROM dbo.fact_plm_line
                                  UNION SELECT base_sku, season_year, design_desc FROM dbo.fact_sku_cost_2027""").fetchall():
        if first(d):
            desc.setdefault((s, int(y)), set()).add(first(d))
    out = {}
    orig = {(s, int(y)): int(o) for s, y, o in cur.execute(
        "SELECT base_sku, season_year, original_sell_year FROM dbo.fact_plm_line WHERE original_sell_year IS NOT NULL").fetchall()}
    for (s, y), d in sorted(desc.items()):
        if y in have.get(s, ()):
            continue
        # same description AND a PLM carryover: the later year's row originated in or before the earlier year
        same = [o for o in have.get(s, ()) if desc.get((s, o), set()) & d and orig.get((s, max(o, y)), 9999) <= min(o, y)]
        if same:
            o = min(same, key=lambda o: (abs(o - y), -o))
            out[f"{s}|{y}"] = {"photo_year": o, "path": f"256/{o}/{s}.webp"}
    from azure.storage.blob import ContentSettings
    cc.upload_blob("index/fallback_v1.json", json.dumps(out, indent=0), overwrite=True,
                   content_settings=ContentSettings(content_type="application/json", cache_control="max-age=3600"))
    print("fallbacks (same product, other year):", len(out))


def finalize():
    import pandas as pd
    df = pd.DataFrame(list(done().values()))
    for c in ["deco_techniques", "materials_visible", "magic_visible", "fragility_flags"]:
        df[c] = df[c].map(lambda v: ",".join(v) if isinstance(v, list) else v)
    df["magic_visible_any"] = (~df.magic_visible.fillna("none").isin(["none", "unknown", ""])).astype(int)
    df["thumb_256"] = df.apply(lambda r: f"256/{r.season_year}/{os.path.splitext(os.path.basename(r.image_file))[0]}.webp", axis=1)
    df["snapshot"] = "2026-11-19"
    df.to_parquet(os.path.join(CUR, "photo_attributes.parquet"), index=False)
    # one row per SKU-year for joins: prefer the plain-named photo (AAA9999.jpg) over variants
    df["plain"] = df.image_file.str.contains(r"/[A-Z]{3}\d{4}\.jpg$", case=False).astype(int)
    one = df.sort_values(["plain", "confidence"], ascending=False).drop_duplicates(["base_sku", "season_year"])
    one.drop(columns=["plain"]).to_parquet(os.path.join(CUR, "photo_sku_year.parquet"), index=False)
    usd = (df.tokens_in.sum() * PRICE_IN + df.tokens_out.sum() * PRICE_OUT) / 1e6
    print("photo_sku_year rows:", len(one), " model cost from tokens: $%.2f" % usd)
    print(df.shape, df.base_sku.isna().sum(), "rows without SKU")
    print(df.form_factor.value_counts().to_dict())
    print("magic visible:", df.magic_visible_any.mean().round(3), "mean conf:", df.confidence.mean().round(3))


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "pilot":
        run(int(sys.argv[2]) if len(sys.argv) > 2 else 30, workers=6)
    elif c == "run":
        run(workers=8)
    elif c == "thumbs":
        thumbs()
    elif c == "finalize":
        finalize()
    elif c == "aliases":
        aliases()
