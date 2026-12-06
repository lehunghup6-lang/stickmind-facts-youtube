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
import concurrent.futures
import io
import json
import sys
import threading
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageEnhance, ImageOps

from config.settings import FORMAT_SPECS
from engine.ai_image_gen import generate_flux_3d_image, is_flux_available
from engine.stock_video_fetcher import (
    extract_clip_frame,
    fetch_pexels_hd_photo,
    fetch_stock_video_clip,
    get_pexels_api_key,
    get_pixabay_api_key,
    load_clip_history,
    save_clip_history,
)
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


def _prepare_fullbleed_photo(src_jpg: Path, out_jpg: Path, target_w: int, target_h: int) -> Path:
    """Style a verified real Wikimedia photo into a crisp, vivid full-bleed WxH canvas for Cinema Ken Burns."""
    raw = Image.open(src_jpg).convert("RGB")
    raw = ImageEnhance.Contrast(raw).enhance(1.10)
    raw = ImageEnhance.Color(raw).enhance(1.16)
    raw = ImageEnhance.Sharpness(raw).enhance(1.14)
    # Render 1.18x oversized so Cinema Ken Burns zooms & pans stay razor-sharp without upscaling blur!
    ov_w, ov_h = int(target_w * 1.18), int(target_h * 1.18)
    fitted = ImageOps.fit(raw, (ov_w, ov_h), method=Image.Resampling.LANCZOS)
    fitted.save(out_jpg, "JPEG", quality=92, optimize=True)
    return out_jpg


def run_prepare_visuals(job_dir: Path, allow_online: bool = True) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    vis_dir = job_dir / "visuals"
    vis_dir.mkdir(parents=True, exist_ok=True)

    fmt = script.get("format", "short")
    is_wide = fmt in ("long", "compilation")
    spec = FORMAT_SPECS.get(fmt, FORMAT_SPECS["short"])
    target_w, target_h = int(spec["width"]), int(spec["height"])
    pillar = script.get("pillar", "science")
    has_stock_api = bool(allow_online)
    flux_ok = bool(allow_online and is_flux_available())
    max_flux_images = 4 if is_wide else (3 if fmt == "short_long" else 2)
    flux_count = 0

    # 1) Fetch Hero Cover Visual for 0:00 Cover & 16:9 Thumbnail:
    #    For Long / Extended Shorts, prioritize dramatic Cloudflare Flux 3D illustrations first (avoids off-topic Wikipedia
    #    literal-name mismatches like a Chinese gate for 'Door to Hell'!), falling back cleanly to Wikipedia -> Pexels HD!
    hero_raw = vis_dir / "hero_raw.jpg"
    hero_q = (script.get("hero_photo_query") or script.get("title") or "").strip()
    hero_meta = None
    if flux_ok and hero_q and fmt in ("long", "short_long"):
        hero_meta = generate_flux_3d_image(
            hero_q,
            hero_raw,
            pillar=pillar,
            extra_context=script.get("cover_headline", ""),
            steps=4,
        )
        if hero_meta:
            flux_count += 1
    if not hero_meta and allow_online and hero_q:
        hero_meta = _fetch_wikimedia_photo(hero_q, hero_raw)
    if not hero_meta and flux_ok and hero_q:
        hero_meta = generate_flux_3d_image(
            hero_q,
            hero_raw,
            pillar=pillar,
            extra_context=script.get("cover_headline", ""),
            steps=4,
        )
        if hero_meta:
            flux_count += 1
    if not hero_meta and allow_online and hero_q:
        hero_meta = fetch_pexels_hd_photo(
            hero_q,
            hero_raw,
            orientation="landscape" if is_wide else "portrait",
        )
    hero_photo_path = hero_raw if (hero_meta and hero_raw.exists()) else None

    # 2) Cinema Motion v6.2: Prepare 1-2 Full-Screen Moving HD B-Roll Cuts + Cloudflare Flux 3D / Wikimedia Entity Photos!
    max_online_photos = 10 if fmt == "compilation" else (9 if fmt == "long" else (8 if fmt == "short_long" else 5))
    clip_sec = 7.5 if is_wide else (6.8 if fmt == "short_long" else 5.2)

    history_ids = load_clip_history()
    used_clip_ids: set[str] = set(history_ids[-160:])
    newly_used_clip_ids: list[str] = []
    used_urls: set[str] = set()
    if hero_meta and hero_meta.get("url"):
        used_urls.add(hero_meta["url"])

    lock = threading.Lock()
    scene_visuals: dict[str, Any] = {}
    broll_count = 0
    photo_count = 0

    # Pick up to max_flux_images high-impact / abstract / twist scenes for 3D Pixar x NatGeo Flux illustrations!
    flux_target_sids: set[int] = set()
    if flux_ok:
        for sc in script["scenes"]:
            role = (sc.get("role") or "").lower()
            vmode = (sc.get("visual_mode") or "").lower()
            if role in ("twist", "mechanism", "proof", "hook") or vmode == "cartoon_prop":
                flux_target_sids.add(int(sc["scene_id"]))
                if len(flux_target_sids) >= max_flux_images:
                    break

    def _build_scene_media(sc: dict[str, Any]) -> tuple[str, dict[str, Any], int, int, int]:
        sid = int(sc["scene_id"])
        vmode = sc.get("visual_mode", "cartoon_prop")
        vq = (sc.get("visual_query") or "").strip()
        bq1 = (sc.get("broll_query") or vq or sc.get("screen_label") or script.get("hero_photo_query") or "").strip()
        bq2 = (sc.get("broll_query_2") or "").strip()
        cuts: list[dict[str, Any]] = []
        loc_broll = 0
        loc_photo = 0
        loc_flux = 0

        # Cut A: Full-Screen Real Moving Stock Video MP4 (Pexels -> Pixabay -> NASA -> Wikimedia Video)
        if has_stock_api and bq1:
            mp4_a = vis_dir / f"scene_{sid:02d}_broll_a.mp4"
            with lock:
                ex_snap = set(used_clip_ids)
            meta_a = fetch_stock_video_clip(
                bq1,
                mp4_a,
                target_w=target_w,
                target_h=target_h,
                clip_sec=clip_sec,
                pillar=pillar,
                exclude_ids=ex_snap,
                allow_pillar_fallback=True,
            )
            if meta_a and mp4_a.exists():
                with lock:
                    if meta_a["clip_id"] not in used_clip_ids:
                        used_clip_ids.add(meta_a["clip_id"])
                        newly_used_clip_ids.append(meta_a["clip_id"])
                cuts.append({"type": "video", "path": str(mp4_a), "meta": meta_a})
                loc_broll += 1

        # Optional Specific Entity Real HD Photo (Wikimedia) OR Cloudflare Flux 3D Illustration -> Full-Screen Ken Burns Cut!
        full_photo_p: Path | None = None
        photo_meta: dict[str, Any] | None = None

        if allow_online and sid in flux_target_sids and is_flux_available():
            flux_raw = vis_dir / f"scene_{sid:02d}_flux_raw.jpg"
            flux_subj = vq or bq1 or sc.get("screen_label") or script.get("title", "")
            fm = generate_flux_3d_image(
                flux_subj,
                flux_raw,
                pillar=pillar,
                extra_context=sc.get("screen_label", ""),
                steps=4,
            )
            if fm and flux_raw.exists():
                full_photo_p = _prepare_fullbleed_photo(flux_raw, vis_dir / f"scene_{sid:02d}_fullphoto.jpg", target_w, target_h)
                photo_meta = fm
                loc_photo += 1
                loc_flux += 1

        if not full_photo_p and allow_online and vmode == "online_photo" and vq:
            raw_p = vis_dir / f"scene_{sid:02d}_raw.jpg"
            with lock:
                u_snap = set(used_urls)
                allow_p = photo_count < max_online_photos
            if allow_p:
                pm = _fetch_wikimedia_photo(vq, raw_p, exclude_urls=u_snap)
                if pm and raw_p.exists():
                    with lock:
                        if pm.get("url"):
                            used_urls.add(pm["url"])
                    full_photo_p = _prepare_fullbleed_photo(raw_p, vis_dir / f"scene_{sid:02d}_fullphoto.jpg", target_w, target_h)
                    photo_meta = pm
                    loc_photo += 1

        # Cut B: Rapid 2.5-4.0s visual switch! Keep Pexels lean on 15-scene extended formats (odd scenes + entity photos).
        want_second_cut = (fmt == "short") or (sid % 2 == 1)
        if full_photo_p:
            # Blend moving video + vivid 3D/Entity cut smoothly (keep real video first on odd scenes for immediate motion!)
            if cuts and sid % 2 == 1:
                cuts.append({"type": "photo", "path": str(full_photo_p), "meta": photo_meta or {}})
            else:
                cuts.insert(0, {"type": "photo", "path": str(full_photo_p), "meta": photo_meta or {}})
        elif has_stock_api and want_second_cut:
            q2 = bq2 or f"{bq1} closeup"
            mp4_b = vis_dir / f"scene_{sid:02d}_broll_b.mp4"
            with lock:
                ex_snap = set(used_clip_ids)
            meta_b = fetch_stock_video_clip(
                q2,
                mp4_b,
                target_w=target_w,
                target_h=target_h,
                clip_sec=clip_sec,
                pillar=pillar,
                exclude_ids=ex_snap,
                allow_pillar_fallback=(fmt == "short"),
            )
            if meta_b and mp4_b.exists():
                with lock:
                    if meta_b["clip_id"] not in used_clip_ids:
                        used_clip_ids.add(meta_b["clip_id"])
                        newly_used_clip_ids.append(meta_b["clip_id"])
                cuts.append({"type": "video", "path": str(mp4_b), "meta": meta_b})
                loc_broll += 1

        if cuts:
            return (
                str(sid),
                {
                    "mode": "cinema_cuts",
                    "cuts": cuts,
                    "prop": sc.get("prop", "lightbulb_idea"),
                    "prop_text": sc.get("prop_text", ""),
                },
                loc_broll,
                loc_photo,
                loc_flux,
            )

        # Graceful legacy fallback if completely offline (Studio Pro Polaroid / Cartoon Prop)
        return (
            str(sid),
            {
                "mode": "procedural_cartoon_prop",
                "prop": sc.get("prop", "lightbulb_idea"),
                "prop_text": sc.get("prop_text", ""),
            },
            0,
            0,
            0,
        )

    # Fetch all scenes in parallel (4 workers keeps Pexels, NASA, Cloudflare & Wikimedia polite while finishing in ~8-15s!)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(_build_scene_media, sc) for sc in script["scenes"]]
        for f in concurrent.futures.as_completed(futs):
            sid_s, sv_obj, lb, lp, lf = f.result()
            scene_visuals[sid_s] = sv_obj
            broll_count += lb
            photo_count += lp
            flux_count += lf

    if newly_used_clip_ids:
        save_clip_history(history_ids + newly_used_clip_ids)

    # If hero lookup missed, extract a razor-sharp HD frame from Scene 1's Pexels HD clip (or scene photo)!
    if not hero_photo_path:
        s1_cuts = (scene_visuals.get("1") or {}).get("cuts") or []
        for c in s1_cuts:
            if c["type"] == "video" and Path(c["path"]).exists():
                if extract_clip_frame(Path(c["path"]), hero_raw, t_sec=0.6):
                    hero_photo_path = hero_raw
                    hero_meta = {"source": "pexels_scene1_frame"}
                    break
            elif c["type"] == "photo" and Path(c["path"]).exists():
                hero_photo_path = Path(c["path"])
                hero_meta = {"source": "scene1_photo"}
                break

    # Ensure Scene 1 ALWAYS has a full-bleed visual even if stock video was temporarily unreachable
    if hero_photo_path and hero_photo_path.exists():
        s1_vis = scene_visuals.get("1") or {}
        if s1_vis.get("mode") != "cinema_cuts":
            fp1 = _prepare_fullbleed_photo(hero_photo_path, vis_dir / "scene_01_fullphoto.jpg", target_w, target_h)
            scene_visuals["1"] = {
                "mode": "cinema_cuts",
                "cuts": [{"type": "photo", "path": str(fp1), "meta": hero_meta or {}}],
                "prop": script["scenes"][0].get("prop", "lightbulb_idea"),
                "prop_text": script["scenes"][0].get("prop_text", ""),
            }
            photo_count += 1

    # 3) Generate BOTH High-CTR Vertical Shorts Cover (1080x1920) AND Landscape Thumbnail (1280x720)!
    cover_path = generate_vertical_cover_1080x1920(script, job_dir / "cover_1080x1920.png", hero_photo=hero_photo_path)
    thumb_path = generate_landscape_thumbnail_1280x720(script, job_dir / "thumbnail_1280x720.jpg", hero_photo=hero_photo_path)

    manifest = {
        "job_id": script["job_id"],
        "render_style": "cinema_v6.2" if broll_count > 0 else "studio_v4",
        "hero_photo": str(hero_photo_path) if hero_photo_path else "",
        "hero_photo_meta": hero_meta or {},
        "cover_1080x1920": str(cover_path),
        "thumbnail_1280x720": str(thumb_path),
        "broll_clips_used": broll_count,
        "flux_3d_used": flux_count,
        "online_photos_used": photo_count + broll_count + (1 if hero_photo_path else 0),
        "scenes": scene_visuals,
    }
    (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[04_visuals] Ready (Cinema v6.2) | broll_mp4={broll_count} | flux_3d={flux_count} | "
        f"photos={photo_count} (hero={'YES' if hero_photo_path else 'PROP'}) | "
        f"cover={cover_path.name} | thumb={thumb_path.name}",
        flush=True,
    )
    return {
        "stage": "04_prepare_visuals",
        "job_id": script["job_id"],
        "broll_clips": broll_count,
        "flux_3d": flux_count,
        "online_photos": photo_count,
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
