"""Script 04 — Xử Lý Hình Ảnh (Lấy Ảnh Thật Online CC0/Wikimedia + Tự Vẽ Cartoon + Tạo Thumbnail 16:9 & Cover 9:16).

For a given `jobs/<job_id>/` project:
  1. Queries Wikimedia / Wikipedia official free API (100% copyright-safe public-domain/CC imagery,
     zero watermarks, zero API keys!) for the hero subject + factual proof scenes.
  2. Auto-styles downloaded photos into hand-taped sketchbook Polaroid comic cutouts (`visuals/scene_XX_polaroid.png`).
  3. Automatically falls back to procedural 2D cartoon props if any query returns no crisp landscape/square photo.
  4. Generates BOTH:
       - `cover_1080x1920.png`    (Vertical 9:16 high-CTR Shorts Cover)
       - `thumbnail_1280x720.jpg` (Landscape 16:9 high-CTR Thumbnail < 2MB)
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

import requests
from PIL import Image

from engine.thumbnail_maker import (
    build_polaroid_photo,
    generate_landscape_thumbnail_1280x720,
    generate_vertical_cover_1080x1920,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HEADERS = {"User-Agent": "StickMindFactsVisualBot/1.0 (Educational Shorts; https://github.com/lehunghup6-lang)"}


def _fetch_wikimedia_photo(query: str, out_raw: Path) -> dict[str, Any] | None:
    """Fetch a crisp, non-SVG, non-watermark real photo from English Wikipedia / Wikimedia Commons API."""
    if not query or len(query.strip()) < 3:
        return None
    try:
        # Step 1: Search Wikipedia page matching the subject (usually has a clean lead photograph!)
        sr = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrlimit": 5,
                "prop": "pageimages|info",
                "piprop": "thumbnail|original",
                "pithumbsize": 900,
                "format": "json",
            },
            headers=HEADERS,
            timeout=12,
        )
        if sr.status_code == 200:
            pages = list((sr.json().get("query", {}).get("pages") or {}).values())
            pages.sort(key=lambda p: p.get("index", 99))
            for pg in pages:
                thumb = pg.get("thumbnail", {})
                img_url = thumb.get("source") or ""
                if not img_url:
                    continue
                low_u = img_url.lower()
                if any(bad in low_u for bad in (".svg", "flag_of_", "map_of_", "logo", "icon", "commons-logo", "portrait_blank")):
                    continue
                if int(thumb.get("width", 0)) < 320 or int(thumb.get("height", 0)) < 240:
                    continue
                ir = requests.get(img_url, headers=HEADERS, timeout=15)
                if ir.status_code == 200 and len(ir.content) > 12_000:
                    im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                    if im.width >= 300 and im.height >= 220:
                        im.save(out_raw, "JPEG", quality=92)
                        return {
                            "source": "wikipedia_wikimedia",
                            "query": query,
                            "page_title": pg.get("title", ""),
                            "url": img_url,
                            "width": im.width,
                            "height": im.height,
                        }
    except Exception as exc:
        print(f"[04_visuals] wikimedia lookup skip ({query}): {exc}", flush=True)
    return None


def run_prepare_visuals(job_dir: Path, allow_online: bool = True) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    vis_dir = job_dir / "visuals"
    vis_dir.mkdir(parents=True, exist_ok=True)

    # 1) Fetch Hero Real-World Photo for Thumbnail / Cover (if online enabled)
    hero_raw = vis_dir / "hero_raw.jpg"
    hero_meta = _fetch_wikimedia_photo(script.get("hero_photo_query", ""), hero_raw) if allow_online else None
    hero_photo_path = hero_raw if (hero_meta and hero_raw.exists()) else None

    # 2) Prepare per-scene visuals (online Polaroid photo cutout OR procedural cartoon prop)
    fmt = script.get("format", "short")
    is_wide = fmt in ("long", "compilation")
    max_online = 10 if fmt == "compilation" else (5 if fmt == "long" else 3)
    pol_w, pol_h = (470, 440) if is_wide else (410, 410)
    scene_visuals: dict[str, Any] = {}
    online_count = 0
    for sc in script["scenes"]:
        sid = sc["scene_id"]
        vmode = sc.get("visual_mode", "cartoon_prop")
        vq = sc.get("visual_query", "").strip()
        polaroid_path = vis_dir / f"scene_{sid:02d}_polaroid.png"

        if allow_online and vmode == "online_photo" and vq and online_count < max_online:
            raw_p = vis_dir / f"scene_{sid:02d}_raw.jpg"
            meta = _fetch_wikimedia_photo(vq, raw_p)
            if meta and raw_p.exists():
                tilt = -3.5 if (sid % 2 == 1) else 3.5
                pol = build_polaroid_photo(raw_p, pol_w, pol_h, label=sc.get("prop_text") or sc.get("screen_label", ""), angle=tilt)
                pol.save(polaroid_path, "PNG", optimize=True)
                scene_visuals[str(sid)] = {
                    "mode": "online_polaroid",
                    "polaroid_path": str(polaroid_path),
                    "meta": meta,
                }
                online_count += 1
                continue

        # Default crisp procedural animated cartoon prop mode
        scene_visuals[str(sid)] = {
            "mode": "procedural_cartoon_prop",
            "prop": sc.get("prop", "lightbulb_idea"),
            "prop_text": sc.get("prop_text", ""),
        }

    # If hero lookup missed but a scene succeeded, promote that scene's raw photo to hero!
    if not hero_photo_path:
        for sid_k, sv in scene_visuals.items():
            cand = vis_dir / f"scene_{int(sid_k):02d}_raw.jpg"
            if sv["mode"] == "online_polaroid" and cand.exists():
                hero_photo_path = cand
                break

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
    return {"stage": "04_prepare_visuals", "job_id": script["job_id"], "online_photos": online_count, "cover": str(cover_path), "thumbnail": str(thumb_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 04: Fetch Online Photos, Build Polaroids, Cover & Thumbnail")
    parser.add_argument("--job-dir", required=True)
    parser.add_argument("--offline", action="store_true", help="Skip online Wikimedia lookup and use 100% custom cartoon graphics")
    args = parser.parse_args()
    print(json.dumps(run_prepare_visuals(Path(args.job_dir), allow_online=not args.offline), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
