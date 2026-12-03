"""Cinema Motion v6 — Free HD Stock Video Fetcher (Pexels -> Pixabay -> Wikimedia Commons Video).

Powers 100% full-screen real-motion B-roll (9:16 portrait for Shorts, 16:9 landscape for Longs)
at $0 cost on GitHub Actions, with persistent cross-episode anti-repetition (`state/pexels_history.json`),
brand-safety filtering, and fast FFmpeg exact-resolution normalization.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import requests

from config.settings import PEXELS_HISTORY_JSON, STATE_DIR

USER_AGENT = "StickMindFactsCinemaBot/6.0 (https://github.com/lehunghup6-lang/stickmind-facts-youtube)"
HEADERS = {"User-Agent": USER_AGENT}

BAD_VIDEO_TOKENS = (
    "bikini", "lingerie", "sexy", "nude", "nsfw", "kissing", "romantic couple",
    "blood", "gore", "corpse", "murder", "gun", "shooting", "politics", "election",
    "protest", "cigarette", "smoking", "vape", "alcohol party", "casino", "gambling",
    "green screen", "chroma key", "mockup", "logo intro", "subscribe button",
    "vertical phone screen", "tiktok template", "text overlay",
    "abstract background", "solid color", "gradient background", "black background",
)

# Clean high-impact fallback queries per pillar when an ultra-specific query misses on Pexels
PILLAR_FALLBACK_QUERIES: dict[str, list[str]] = {
    "science": ["laboratory science experiment", "technology gears closeup", "space galaxy stars", "engineering bridge architecture"],
    "brain_body": ["human eye closeup", "brain neurons abstract", "person thinking shock", "heartbeat medical monitor"],
    "mysteries": ["foggy forest aerial", "deep ocean underwater", "ancient ruins mystery", "desert landscape aerial"],
    "history": ["ancient castle stone", "old library books", "historic museum artifact", "roman architecture ruins"],
    "animals": ["wild animal wildlife", "ocean creature underwater", "forest bird flying", "nature wildlife closeup"],
}


def get_pexels_api_key() -> str:
    k = os.environ.get("PEXELS_API_KEY", "").strip()
    if k:
        return k
    local_p = STATE_DIR / "pexels.local.json"
    if local_p.exists():
        try:
            return str(json.loads(local_p.read_text(encoding="utf-8")).get("api_key", "")).strip()
        except Exception:
            pass
    return ""


def get_pixabay_api_key() -> str:
    k = os.environ.get("PIXABAY_API_KEY", "").strip()
    if k:
        return k
    local_p = STATE_DIR / "pixabay.local.json"
    if local_p.exists():
        try:
            return str(json.loads(local_p.read_text(encoding="utf-8")).get("api_key", "")).strip()
        except Exception:
            pass
    return ""


def load_clip_history() -> list[str]:
    if PEXELS_HISTORY_JSON.exists():
        try:
            data = json.loads(PEXELS_HISTORY_JSON.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data[-260:]]
        except Exception:
            pass
    return []


def save_clip_history(keys: list[str]) -> None:
    dedup: list[str] = []
    seen: set[str] = set()
    for k in keys[-300:]:
        if k and k not in seen:
            seen.add(k)
            dedup.append(k)
    PEXELS_HISTORY_JSON.write_text(json.dumps(dedup[-260:], ensure_ascii=False, indent=2), encoding="utf-8")


def _clean_video_query(query: str) -> str:
    q = re.sub(r"[^a-zA-Z0-9\s-]", " ", (query or "").strip())
    words = [w for w in q.split() if len(w) >= 2]
    return " ".join(words[:4])


def _is_safe_video_meta(text: str) -> bool:
    low = (text or "").lower()
    return not any(tok in low for tok in BAD_VIDEO_TOKENS)


def _query_pexels_videos(
    query: str,
    *,
    orientation: str = "portrait",
    per_page: int = 8,
    page: int = 1,
) -> list[dict[str, Any]]:
    api_key = get_pexels_api_key()
    if not api_key or not query:
        return []
    params: dict[str, Any] = {"query": query, "per_page": per_page, "page": max(1, page), "size": "medium"}
    if orientation in ("portrait", "landscape"):
        params["orientation"] = orientation
    out: list[dict[str, Any]] = []
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            params=params,
            headers={"Authorization": api_key, "User-Agent": USER_AGENT},
            timeout=12,
        )
        if r.status_code != 200:
            return []
        for v in r.json().get("videos", []):
            vid_id = str(v.get("id") or "")
            vurl_page = str(v.get("url") or "")
            if not _is_safe_video_meta(vurl_page):
                continue
            dur = float(v.get("duration") or 6.0)
            if dur < 2.2:
                continue
            vfiles = [
                f for f in (v.get("video_files") or [])
                if (f.get("file_type") == "video/mp4")
                and min(int(f.get("width") or 0), int(f.get("height") or 0)) >= 540
            ]
            if not vfiles:
                continue
            # Prefer matching orientation + crisp 720p/1080p <= 1920px for blazing fast download (<2s!)
            if orientation == "portrait":
                orient_matched = [f for f in vfiles if int(f.get("height") or 0) >= int(f.get("width") or 0)]
            else:
                orient_matched = [f for f in vfiles if int(f.get("width") or 0) >= int(f.get("height") or 0)]
            pool = orient_matched or vfiles
            hd = sorted(
                [f for f in pool if max(int(f.get("width") or 0), int(f.get("height") or 0)) <= 1920],
                key=lambda x: int(x.get("width") or 0) * int(x.get("height") or 0),
                reverse=True,
            )
            chosen = hd[0] if hd else sorted(pool, key=lambda x: int(x.get("width") or 0))[0]
            link = str(chosen.get("link") or "")
            if link:
                vkey = f"pexels:{vid_id}" if vid_id else f"pexels:{hashlib.md5(link.encode()).hexdigest()[:10]}"
                out.append(
                    {
                        "source": "pexels",
                        "clip_id": vkey,
                        "url": link,
                        "duration": dur,
                        "width": int(chosen.get("width") or 0),
                        "height": int(chosen.get("height") or 0),
                        "query": query,
                    }
                )
    except Exception:
        pass
    return out


def _query_pixabay_videos(query: str, per_page: int = 6) -> list[dict[str, Any]]:
    api_key = get_pixabay_api_key()
    if not api_key or not query:
        return []
    out: list[dict[str, Any]] = []
    try:
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key, "q": query, "video_type": "film", "safesearch": "true", "per_page": per_page},
            headers=HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return []
        for hit in r.json().get("hits", []):
            tags = str(hit.get("tags") or "")
            if not _is_safe_video_meta(tags):
                continue
            dur = float(hit.get("duration") or 6.0)
            if dur < 2.2:
                continue
            vids = hit.get("videos") or {}
            chosen = vids.get("medium") or vids.get("large") or vids.get("small")
            if chosen and chosen.get("url"):
                hid = str(hit.get("id") or "")
                link = str(chosen["url"])
                out.append(
                    {
                        "source": "pixabay",
                        "clip_id": f"pixabay:{hid}" if hid else f"pixabay:{hashlib.md5(link.encode()).hexdigest()[:10]}",
                        "url": link,
                        "duration": dur,
                        "width": int(chosen.get("width") or 1280),
                        "height": int(chosen.get("height") or 720),
                        "query": query,
                    }
                )
    except Exception:
        pass
    return out


def _clip_passes_visual_check(mp4_path: Path) -> bool:
    """Reject pitch-black fade-in clips or flat blank-color/solid-blur Pexels videos via quick 2-frame NumPy audit."""
    tmp_jpg = mp4_path.with_suffix(".chk.jpg")
    try:
        for ts in (0.6, 1.8):
            if not extract_clip_frame(mp4_path, tmp_jpg, t_sec=ts):
                continue
            im = Image.open(tmp_jpg).convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
            arr = np.asarray(im, dtype=np.float32) / 255.0
            lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            mean_l = float(np.mean(lum))
            std_l = float(np.std(lum))
            dark_r = float(np.mean(lum < 0.08))
            # Reject nearly pitch-black clips or flat solid-color gradients with zero visual subject detail
            if mean_l < 0.12 or dark_r > 0.65 or std_l < 0.085:
                return False
        return True
    except Exception:
        return True
    finally:
        tmp_jpg.unlink(missing_ok=True)


def _normalize_clip_to_exact_mp4(
    url: str,
    out_mp4: Path,
    *,
    target_w: int,
    target_h: int,
    clip_sec: float = 5.5,
    start_sec: float = 0.5,
) -> bool:
    """Download & transcode stock clip to exact WxH @ 30fps, center-cropped full-bleed, cinema color graded."""
    tmp_raw = out_mp4.with_suffix(".raw.tmp")
    try:
        with requests.get(url, headers=HEADERS, timeout=18, stream=True) as resp:
            if resp.status_code != 200:
                return False
            cl = int(resp.headers.get("Content-Length") or 0)
            if cl > 36_000_000:
                return False
            total = 0
            with open(tmp_raw, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=131072):
                    fh.write(chunk)
                    total += len(chunk)
                    if total > 28_000_000:
                        break
        if total < 60_000:
            tmp_raw.unlink(missing_ok=True)
            return False

        # Exact edge-to-edge full-bleed cover crop + subtle cinema contrast/saturation boost!
        vf = (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},"
            f"fps=30,"
            f"eq=contrast=1.08:saturation=1.15:brightness=-0.02"
        )
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", f"{max(0.0, start_sec):.2f}",
                "-i", str(tmp_raw),
                "-t", f"{clip_sec:.2f}",
                "-an", "-vf", vf,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(out_mp4),
            ],
            capture_output=True,
            timeout=45,
        )
        tmp_raw.unlink(missing_ok=True)
        if proc.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 40_000:
            if _clip_passes_visual_check(out_mp4):
                return True
        out_mp4.unlink(missing_ok=True)
        return False
    except Exception:
        tmp_raw.unlink(missing_ok=True)
        out_mp4.unlink(missing_ok=True)
        return False


def extract_clip_frame(mp4_path: Path, out_jpg: Path, t_sec: float = 0.6) -> bool:
    """Extract a crisp HD still frame from a normalized clip (useful as Hero Cover fallback!)."""
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", f"{t_sec:.2f}", "-i", str(mp4_path),
                "-frames:v", "1", "-q:v", "2",
                str(out_jpg),
            ],
            capture_output=True,
            timeout=15,
        )
        return proc.returncode == 0 and out_jpg.exists() and out_jpg.stat().st_size > 15_000
    except Exception:
        return False


def fetch_stock_video_clip(
    query: str,
    out_mp4: Path,
    *,
    target_w: int = 1080,
    target_h: int = 1920,
    clip_sec: float = 5.5,
    pillar: str = "science",
    exclude_ids: set[str] | None = None,
    allow_pillar_fallback: bool = True,
) -> dict[str, Any] | None:
    """Fetch 1 unique, brand-safe, exact-resolution HD moving video clip (Pexels Portrait/Landscape -> Pixabay)."""
    orientation = "portrait" if target_h > target_w else "landscape"
    skip = exclude_ids or set()
    clean_q = _clean_video_query(query)
    if not clean_q:
        return None

    # Build progressive query cascade: exact 3-4 words -> shorter 2-word core -> optional broad pillar visual
    queries_to_try = [clean_q]
    words = clean_q.split()
    if len(words) >= 3:
        queries_to_try.append(" ".join(words[:2]))
        queries_to_try.append(" ".join(words[-2:]))
    if allow_pillar_fallback:
        fb_list = PILLAR_FALLBACK_QUERIES.get(pillar, PILLAR_FALLBACK_QUERIES["science"])
        # Deterministically pick 1 pillar fallback based on query hash so fallback scenes stay varied
        fb_q = fb_list[abs(hash(clean_q)) % len(fb_list)]
        queries_to_try.append(fb_q)

    seen_q: set[str] = set()
    for q_idx, q_try in enumerate(queries_to_try):
        ql = q_try.lower()
        if not ql or ql in seen_q:
            continue
        seen_q.add(ql)

        cands = _query_pexels_videos(q_try, orientation=orientation, per_page=8, page=1)
        # If strict portrait missed on an exact subject, try general orientation (FFmpeg center-crops cleanly!)
        if len(cands) < 2 and orientation == "portrait" and q_idx == 0:
            cands.extend(_query_pexels_videos(q_try, orientation="", per_page=6, page=1))
        if not cands:
            cands.extend(_query_pixabay_videos(q_try, per_page=6))

        fresh = [c for c in cands if c["clip_id"] not in skip]
        for cand in fresh[:5]:
            start_s = 1.4 if cand["duration"] >= (clip_sec + 2.0) else (0.6 if cand["duration"] >= (clip_sec + 0.8) else 0.2)
            if _normalize_clip_to_exact_mp4(
                cand["url"],
                out_mp4,
                target_w=target_w,
                target_h=target_h,
                clip_sec=min(clip_sec, max(2.6, cand["duration"] - start_s)),
                start_sec=start_s,
            ):
                return cand
    return None
