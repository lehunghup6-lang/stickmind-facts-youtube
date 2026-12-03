"""Script 04 — Pro Visuals Engine v4 (Aesthetic-Filtered HD Photos -> Cinema Cards + Studio Cover & Thumbnail).

For a given `jobs/<job_id>/` project:
  1. Queries English Wikipedia & Wikimedia Commons for crisp, colorful, high-resolution public-domain/CC photography.
  2. Runs a strict NumPy Pixel Aesthetic Filter rejecting dark CT/X-ray/MRI scans, monochrome diagrams, maps, logos,
     black-void specimens, or distorted aspect ratios — falling back cleanly to 2x supersampled Studio Cartoon Props!
  3. Styles approved photos into sleek rounded Cinema Photo Cards (`visuals/scene_XX_polaroid.png`) with soft glow & shadow.
  4. Generates BOTH:
       - `cover_1080x1920.png`    (Vertical 9:16 Full-Bleed Dark Studio Shorts Cover)
       - `thumbnail_1280x720.jpg` (Landscape 16:9 High-CTR Studio Thumbnail < 2MB)
  5. Writes `visuals/visuals_manifest.json` for Script 06 (Video Renderer) and Script 07 (Viral QC).

Usage:
    python -m scripts.04_prepare_visuals --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image

from engine.thumbnail_maker import (
    build_polaroid_photo,
    generate_landscape_thumbnail_1280x720,
    generate_vertical_cover_1080x1920,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HEADERS = {"User-Agent": "StickMindFactsVisualBot/2.0 (Educational Explainers; https://github.com/lehunghup6-lang)"}

BAD_URL_TOKENS = (
    ".svg",
    "flag_of_",
    "map_of_",
    "location_map",
    "logo",
    "icon",
    "commons-logo",
    "portrait_blank",
    "coat_of_arms",
    "signature",
    "autograph",
    "ct_scan",
    "ct-scan",
    "x-ray",
    "xray",
    "radiograph",
    "mri_",
    "mri-",
    "diagram",
    "schematic",
    "schema",
    "chart",
    "graph_",
    "plot_",
    "dissection",
    "specimen",
    "histology",
    "micrograph",
    "drawing",
    "sketch",
    "engraving",
    "etching",
    "woodcut",
    "manuscript",
    "page_",
    "book_cover",
    "stamp_",
    "seal_of_",
    "infrared",
    "reflectance",
    "spectroscop",
    "mineralogy",
    "comparison",
    # Brand-safety & anti-caricature / anti-vintage-illustration tokens (YouTube Advertiser-Safe!)
    "jim_crow",
    "jim-crow",
    "jim crow",
    "blackface",
    "minstrel",
    "caricature",
    "lithograph",
    "sheet_music",
    "sheet music",
    "racist",
    "slavery",
    "lynch",
    "nazi",
    "swastika",
    "hitler",
    "ku_klux",
    "kkk",
    "propaganda",
    "cartoon",
    "comic_",
    "mugshot",
    "corpse",
    "autopsy",
    "cadaver",
    "nude",
    "nsfw",
    "erotic",
    "genital",
    "poster",
)

CAMERA_FLUFF_WORDS = {
    "close", "up", "closeup", "macro", "photo", "photograph", "picture", "image",
    "dramatic", "cinematic", "scary", "creepy", "shocking", "hd", "4k", "real",
    "background", "wallpaper", "view", "shot", "detail", "detailed",
}


def _clean_wiki_query(query: str) -> str:
    """Strip photography fluff ('close up', 'dramatic', etc.) so Wikipedia hits exact subject articles."""
    raw_words = [w for w in (query or "").strip().split() if w]
    cleaned = [w for w in raw_words if w.lower().strip(",.?!-") not in CAMERA_FLUFF_WORDS]
    # Keep concise 2-4 core subject words for crisp Wikipedia article matching
    if len(cleaned) >= 2:
        return " ".join(cleaned[:4])
    return " ".join(raw_words[:4])


def _is_safe_and_relevant_title(page_title: str, query: str) -> bool:
    """Block unsafe/caricature/off-topic Wikipedia articles (e.g. 'Jim Crow' when searching 'American crow')."""
    low_t = (page_title or "").lower()
    if any(tok in low_t for tok in BAD_URL_TOKENS):
        return False
    # Require meaningful lexical overlap between core query words and the Wikipedia page title
    q_words = [w.lower() for w in _clean_wiki_query(query).split() if len(w) >= 3]
    if q_words:
        hits = sum(1 for w in q_words if w in low_t or (w.endswith("s") and w[:-1] in low_t))
        if hits == 0:
            return False
    return True


def _is_aesthetic_photo(im: Image.Image, url: str) -> bool:
    """Reject dark medical CT scans, monochrome diagrams, text scans, or weird aspect ratios."""
    low_u = (url or "").lower()
    if any(tok in low_u for tok in BAD_URL_TOKENS):
        return False

    w, h = im.size
    if w < 420 or h < 300:
        return False
    aspect = w / max(1, h)
    if aspect > 2.35 or aspect < 0.55:
        return False

    # Downsample to 96x96 for instant NumPy color & tonal quality check
    arr = np.asarray(im.resize((96, 96), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    sat = np.where(cmax > 1e-4, (cmax - cmin) / np.maximum(cmax, 1e-4), 0.0)

    dark_ratio = float(np.mean(lum < 0.12))
    white_ratio = float(np.mean(lum > 0.92))
    mean_lum = float(np.mean(lum))
    mean_sat = float(np.mean(sat))
    lum_std = float(np.std(lum))

    # Reject pitch-black CT scans / fossils on black voids
    if dark_ratio > 0.45 or mean_lum < 0.17:
        return False
    # Reject bright white document scans / line diagrams / flat vector exports
    if white_ratio > 0.55:
        return False
    # Reject washed-out monochrome / grayscale scientific scans unless genuinely rich photographic tones
    if mean_sat < 0.085 and (dark_ratio > 0.22 or white_ratio > 0.25 or lum_std < 0.16):
        return False
    # Reject completely flat low-contrast images
    if lum_std < 0.10:
        return False
    return True


def _try_download_candidate(img_url: str, out_raw: Path) -> tuple[int, int] | None:
    low_u = (img_url or "").lower()
    if not img_url or any(tok in low_u for tok in BAD_URL_TOKENS):
        return None
    try:
        ir = requests.get(img_url, headers=HEADERS, timeout=14)
        if ir.status_code != 200 or len(ir.content) < 18_000:
            return None
        im = Image.open(io.BytesIO(ir.content)).convert("RGB")
        if not _is_aesthetic_photo(im, img_url):
            return None
        im.save(out_raw, "JPEG", quality=92)
        return im.width, im.height
    except Exception:
        return None


def _fetch_wikimedia_photo(
    query: str,
    out_raw: Path,
    exclude_urls: set[str] | None = None,
) -> dict[str, Any] | None:
    """Fetch a crisp, vibrant, brand-safe, aesthetic-verified real photograph from Wikipedia or Wikimedia Commons."""
    if not query or len(query.strip()) < 3:
        return None
    skip_urls = exclude_urls or set()

    clean_q = _clean_wiki_query(query)
    # Also try a shorter 2-word subject query if clean_q has 3+ words (e.g. 'American crow face' -> 'American crow')
    wiki_queries = [clean_q]
    cw = clean_q.split()
    if len(cw) >= 3:
        wiki_queries.append(" ".join(cw[:2]))

    # Pass 1: English Wikipedia article lead photos (strictly title-verified + brand-safe!)
    for wq in wiki_queries:
        try:
            sr = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": wq,
                    "gsrlimit": 6,
                    "prop": "pageimages|info",
                    "piprop": "thumbnail",
                    "pithumbsize": 1000,
                    "format": "json",
                },
                headers=HEADERS,
                timeout=12,
            )
            if sr.status_code == 200:
                pages = list((sr.json().get("query", {}).get("pages") or {}).values())
                pages.sort(key=lambda p: p.get("index", 99))
                for pg in pages:
                    pg_title = pg.get("title", "")
                    if not _is_safe_and_relevant_title(pg_title, wq):
                        continue
                    thumb = pg.get("thumbnail", {})
                    img_url = thumb.get("source") or ""
                    if img_url in skip_urls:
                        continue
                    if int(thumb.get("width", 0)) < 420 or int(thumb.get("height", 0)) < 300:
                        continue
                    dims = _try_download_candidate(img_url, out_raw)
                    if dims:
                        return {
                            "source": "wikipedia_verified",
                            "query": wq,
                            "page_title": pg_title,
                            "url": img_url,
                            "width": dims[0],
                            "height": dims[1],
                        }
        except Exception as exc:
            print(f"[04_visuals] wikipedia lookup skip ({wq}): {exc}", flush=True)

    # Pass 2: Wikimedia Commons real bitmap photography search (brand-safe!)
    try:
        cr = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": 6,
                "gsrsearch": f"{clean_q} filetype:bitmap",
                "gsrlimit": 8,
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": 1000,
                "format": "json",
            },
            headers=HEADERS,
            timeout=12,
        )
        if cr.status_code == 200:
            pages = list((cr.json().get("query", {}).get("pages") or {}).values())
            pages.sort(key=lambda p: p.get("index", 99))
            for pg in pages:
                pg_title = pg.get("title", "")
                if any(tok in pg_title.lower() for tok in BAD_URL_TOKENS):
                    continue
                ii = (pg.get("imageinfo") or [{}])[0]
                if not str(ii.get("mime", "")).startswith("image/jpeg"):
                    continue
                img_url = ii.get("thumburl") or ii.get("url") or ""
                if img_url in skip_urls:
                    continue
                dims = _try_download_candidate(img_url, out_raw)
                if dims:
                    return {
                        "source": "commons_verified",
                        "query": clean_q,
                        "page_title": pg_title,
                        "url": img_url,
                        "width": dims[0],
                        "height": dims[1],
                    }
    except Exception as exc:
        print(f"[04_visuals] commons lookup skip ({clean_q}): {exc}", flush=True)

    return None


def run_prepare_visuals(job_dir: Path, allow_online: bool = True) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    vis_dir = job_dir / "visuals"
    vis_dir.mkdir(parents=True, exist_ok=True)

    # 1) Fetch Hero Real-World Photo for Thumbnail / Cover (if online enabled)
    hero_raw = vis_dir / "hero_raw.jpg"
    hero_meta = _fetch_wikimedia_photo(script.get("hero_photo_query", ""), hero_raw) if allow_online else None
    hero_photo_path = hero_raw if (hero_meta and hero_raw.exists()) else None

    # 2) Prepare per-scene visuals (sleek Cinema Photo Card OR 2x Studio Cartoon Prop)
    fmt = script.get("format", "short")
    is_wide = fmt in ("long", "compilation")
    max_online = 10 if fmt == "compilation" else (9 if fmt == "long" else 5)
    card_w, card_h = (660, 440) if is_wide else (860, 440)
    scene_visuals: dict[str, Any] = {}
    used_urls: set[str] = set()
    if hero_meta and hero_meta.get("url"):
        used_urls.add(hero_meta["url"])
    online_count = 0
    for sc in script["scenes"]:
        sid = sc["scene_id"]
        vmode = sc.get("visual_mode", "cartoon_prop")
        vq = sc.get("visual_query", "").strip()
        polaroid_path = vis_dir / f"scene_{sid:02d}_polaroid.png"

        if allow_online and vmode == "online_photo" and vq and online_count < max_online:
            raw_p = vis_dir / f"scene_{sid:02d}_raw.jpg"
            meta = _fetch_wikimedia_photo(vq, raw_p, exclude_urls=used_urls)
            if meta and raw_p.exists():
                if meta.get("url"):
                    used_urls.add(meta["url"])
                card = build_polaroid_photo(
                    raw_p,
                    card_w,
                    card_h,
                    label=sc.get("prop_text") or sc.get("screen_label", ""),
                    angle=0.0,
                )
                card.save(polaroid_path, "PNG", optimize=True)
                scene_visuals[str(sid)] = {
                    "mode": "online_polaroid",
                    "polaroid_path": str(polaroid_path),
                    "meta": meta,
                }
                online_count += 1
                continue

        scene_visuals[str(sid)] = {
            "mode": "procedural_cartoon_prop",
            "prop": sc.get("prop", "lightbulb_idea"),
            "prop_text": sc.get("prop_text", ""),
        }

    # If hero lookup missed but a scene succeeded, promote that scene's verified photo to hero!
    if not hero_photo_path:
        for sid_k, sv in scene_visuals.items():
            cand = vis_dir / f"scene_{int(sid_k):02d}_raw.jpg"
            if sv["mode"] == "online_polaroid" and cand.exists():
                hero_photo_path = cand
                break

    # ANTI-SWIPE SCENE 1 GUARANTEE (Shorts): Scene 1 (0.15s-2.5s) MUST show a real HD Hero Photo Card
    # (only promote hero_raw.jpg so Scene 1 & Scene 2 never duplicate the exact same scene photo!)
    if (not is_wide) and hero_photo_path and hero_photo_path.exists() and hero_photo_path.name == "hero_raw.jpg":
        s1_vis = scene_visuals.get("1", {})
        if s1_vis.get("mode") != "online_polaroid" and script.get("scenes"):
            sc1 = script["scenes"][0]
            p1_path = vis_dir / "scene_01_polaroid.png"
            card1 = build_polaroid_photo(
                hero_photo_path,
                card_w,
                card_h,
                label=sc1.get("prop_text") or sc1.get("screen_label", ""),
                angle=0.0,
            )
            card1.save(p1_path, "PNG", optimize=True)
            scene_visuals["1"] = {
                "mode": "online_polaroid",
                "polaroid_path": str(p1_path),
                "meta": hero_meta or {"source": "hero_promoted"},
            }
            online_count += 1

    # 3) Generate BOTH High-CTR Vertical Shorts Cover (1080x1920) AND Landscape Thumbnail (1280x720)!
    cover_path = generate_vertical_cover_1080x1920(script, job_dir / "cover_1080x1920.png", hero_photo=hero_photo_path)
    thumb_path = generate_landscape_thumbnail_1280x720(script, job_dir / "thumbnail_1280x720.jpg", hero_photo=hero_photo_path)

    manifest = {
        "job_id": script["job_id"],
        "hero_photo": str(hero_photo_path) if hero_photo_path else "",
        "hero_photo_meta": hero_meta or {},
        "cover_1080x1920": str(cover_path),
        "thumbnail_1280x720": str(thumb_path),
        "online_photos_used": online_count + (1 if hero_photo_path else 0),
        "scenes": scene_visuals,
    }
    (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[04_visuals] Ready | online_photos={online_count} (hero={'YES' if hero_photo_path else 'PROP'}) | "
        f"cover={cover_path.name} | thumb={thumb_path.name}",
        flush=True,
    )
    return {
        "stage": "04_prepare_visuals",
        "job_id": script["job_id"],
        "online_photos": online_count,
        "cover": str(cover_path),
        "thumbnail": str(thumb_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 04: Fetch Aesthetic-Verified Photos, Build Cinema Cards, Cover & Thumbnail")
    parser.add_argument("--job-dir", required=True)
    parser.add_argument("--offline", action="store_true", help="Skip online Wikimedia lookup and use 100% Studio graphics")
    args = parser.parse_args()
    print(json.dumps(run_prepare_visuals(Path(args.job_dir), allow_online=not args.offline), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
