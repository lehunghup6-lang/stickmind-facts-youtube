"""Script 13 — Official Multi-Platform Auto Cross-Poster (Facebook Reels/Video + Instagram Reels + TikTok).

100% official APIs — zero brittle browser bots, zero account-ban risks, zero failures when unconfigured:
  - Facebook Page Reels (9:16 Shorts) & Facebook Video (16:9 Long/Compilation) via Meta Graph API v21.0
    (Direct binary upload — NO external video host required! Permanent Page Access Token never expires!)
  - Instagram Reels (9:16 Shorts) via Instagram Graph API v21.0
    (Optional temporary MP4 staging via Cloudflare R2 pure-Python S3 SigV4 -> auto-cleaned after publish!)
  - TikTok (9:16 Shorts) via Official TikTok Content Posting API v2 (`open.tiktokapis.com`)
    (Direct binary FILE_UPLOAD — supports both `inbox` Draft mode for instant unaudited use & `direct` Public mode!)

Activated automatically per platform ONLY when its environment variables / GitHub Secrets are configured:
  - Facebook : FB_PAGE_ID, FB_PAGE_ACCESS_TOKEN
  - Instagram: IG_USER_ID, IG_ACCESS_TOKEN (or FB_PAGE_ACCESS_TOKEN), plus R2_ACCOUNT_ID, R2_ACCESS_KEY_ID,
               R2_SECRET_ACCESS_KEY, R2_BUCKET, R2_PUBLIC_BASE_URL
  - TikTok   : TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REFRESH_TOKEN (optional: TIKTOK_MODE=inbox|direct,
               TIKTOK_PRIVACY=PUBLIC_TO_EVERYONE|SELF_ONLY)

Usage:
    # Check configured platforms & verify live tokens
    python -m scripts.13_crosspost_social --check-config

    # Cross-post a rendered job to all configured platforms
    python -m scripts.13_crosspost_social --job-dir jobs/<job_id>

    # Convert a 1-hour Meta Graph Explorer User Token -> Permanent Never-Expiring Page Token + IG User ID
    python -m scripts.13_crosspost_social --exchange-fb-token <SHORT_USER_TOKEN> --fb-app-id <ID> --fb-app-secret <SECRET>
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from config.settings import CROSSPOST_LOG_JSON
from storage.store import now_iso

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

GRAPH_VER = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VER}"
GRAPH_VIDEO_BASE = f"https://graph-video.facebook.com/{GRAPH_VER}"
TIKTOK_BASE = "https://open.tiktokapis.com/v2"


# ---------------------------------------------------------------------------
# Cross-post anti-duplication log
# ---------------------------------------------------------------------------
def _load_log() -> dict[str, Any]:
    if CROSSPOST_LOG_JSON.exists():
        try:
            data = json.loads(CROSSPOST_LOG_JSON.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_log(data: dict[str, Any]) -> None:
    # Keep last 400 jobs compactly
    keys = list(data.keys())[-400:]
    trimmed = {k: data[k] for k in keys}
    CROSSPOST_LOG_JSON.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")


def _clean_caption(script: dict[str, Any], max_len: int = 2000) -> str:
    cap = (script.get("cross_platform_caption") or "").strip()
    if not cap:
        raw_title = re.sub(r"#shorts\b", "", script.get("video_title", ""), flags=re.I).strip()
        bait = (script.get("comment_bait") or "").strip()
        cap = f"{raw_title} 🤯\n\n{bait}\n\n#fyp #funfacts #didyouknow #stickman #weirdfacts #reels #StickMindFacts"
    return cap[:max_len]


# ---------------------------------------------------------------------------
# Pure-Python Cloudflare R2 S3 SigV4 Temporary Uploader (for Instagram Reels)
# ---------------------------------------------------------------------------
def _sign_s3_v4(
    method: str,
    account_id: str,
    bucket: str,
    key: str,
    access_key: str,
    secret_key: str,
    payload_hash: str,
    content_type: str = "",
) -> tuple[str, dict[str, str]]:
    host = f"{account_id}.r2.cloudflarestorage.com"
    canonical_uri = f"/{quote(bucket, safe='')}/{quote(key, safe='/')}"
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    region = "auto"
    service = "s3"

    hdrs = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        hdrs["content-type"] = content_type

    sorted_keys = sorted(hdrs.keys())
    canonical_headers = "".join(f"{k}:{hdrs[k]}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)
    canonical_req = "\n".join([method, canonical_uri, "", canonical_headers, signed_headers, payload_hash])

    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    str_to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_req.encode()).hexdigest()])

    def _hm(k: bytes, msg: str) -> bytes:
        return hmac.new(k, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hm(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hm(k_date, region)
    k_service = _hm(k_region, service)
    k_signing = _hm(k_service, "aws4_request")
    sig = hmac.new(k_signing, str_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    req_headers = {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed_headers}, Signature={sig}",
    }
    if content_type:
        req_headers["Content-Type"] = content_type
    return f"https://{host}{canonical_uri}", req_headers


def _r2_upload_temp_mp4(mp4_path: Path, key: str) -> tuple[str | None, str]:
    acc = os.environ.get("R2_ACCOUNT_ID", "").strip()
    ak = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    sk = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    bucket = os.environ.get("R2_BUCKET", "").strip()
    pub_base = os.environ.get("R2_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not all([acc, ak, sk, bucket, pub_base]):
        return None, "Missing R2_* env vars for Instagram public video staging"

    data = mp4_path.read_bytes()
    p_hash = hashlib.sha256(data).hexdigest()
    url, headers = _sign_s3_v4("PUT", acc, bucket, key, ak, sk, p_hash, content_type="video/mp4")
    r = requests.put(url, headers=headers, data=data, timeout=120)
    if r.status_code not in (200, 201, 204):
        return None, f"R2 PUT HTTP {r.status_code}: {r.text[:160]}"
    return f"{pub_base}/{quote(key, safe='/')}", ""


def _r2_delete_temp_mp4(key: str) -> None:
    acc = os.environ.get("R2_ACCOUNT_ID", "").strip()
    ak = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    sk = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    bucket = os.environ.get("R2_BUCKET", "").strip()
    if not all([acc, ak, sk, bucket]):
        return
    try:
        empty_hash = hashlib.sha256(b"").hexdigest()
        url, headers = _sign_s3_v4("DELETE", acc, bucket, key, ak, sk, empty_hash)
        requests.delete(url, headers=headers, timeout=30)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 1. FACEBOOK PAGE REELS (9:16) & VIDEOS (16:9) — Official Meta Graph API
# ---------------------------------------------------------------------------
def _parse_scheduled_unix(scheduled_for: str) -> int | None:
    """Parse 'YYYY-MM-DD HH:MM UTC' or ISO-8601 into Unix timestamp if 15 min..28 days in the future."""
    raw = (scheduled_for or "").strip()
    if not raw:
        return None
    dt = None
    for fmt_str in ("%Y-%m-%d %H:%M UTC", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S UTC"):
        try:
            dt = datetime.strptime(raw, fmt_str).replace(tzinfo=timezone.utc)
            break
        except ValueError:
            continue
    if dt is None:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    now_ts = int(time.time())
    ts = int(dt.timestamp())
    # Meta Graph API requires scheduled_publish_time between 10 minutes and 29 days in the future
    if now_ts + 900 <= ts <= now_ts + 28 * 86400:
        return ts
    return None


def publish_facebook(
    mp4_path: Path,
    script: dict[str, Any],
    dry_run: bool = False,
    scheduled_for: str = "",
) -> dict[str, Any]:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if not page_id or not token:
        return {"ok": False, "skipped": True, "reason": "Missing FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN"}

    fmt = script.get("format", "short")
    caption = _clean_caption(script, max_len=2000)
    raw_title = re.sub(r"#shorts\b", "", script.get("video_title", ""), flags=re.I).strip()[:100]
    sched_str = (scheduled_for or script.get("scheduled_for") or "").strip()
    sched_ts = _parse_scheduled_unix(sched_str)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "platform": "facebook",
            "kind": "reel" if fmt == "short" else "video",
            "page_id": page_id,
            "scheduled_for": sched_str if sched_ts else "immediate",
        }

    if fmt == "short":
        # Official 3-Step Facebook Reels Direct Binary Upload API (supports native SCHEDULED!)
        r1 = requests.post(
            f"{GRAPH_BASE}/{page_id}/video_reels",
            data={"upload_phase": "start", "access_token": token},
            timeout=30,
        )
        if r1.status_code != 200:
            return {"ok": False, "platform": "facebook", "step": "start", "status_code": r1.status_code, "error": r1.text[:260]}
        j1 = r1.json()
        video_id = j1.get("video_id", "")
        upload_url = j1.get("upload_url", "")
        if not video_id or not upload_url:
            return {"ok": False, "platform": "facebook", "step": "start", "error": f"Unexpected response: {j1}"}

        mp4_bytes = mp4_path.read_bytes()
        r2 = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(len(mp4_bytes)),
                "Content-Type": "application/octet-stream",
            },
            data=mp4_bytes,
            timeout=180,
        )
        if r2.status_code != 200 or not r2.json().get("success", True):
            return {"ok": False, "platform": "facebook", "step": "upload", "status_code": r2.status_code, "error": r2.text[:260]}

        finish_data: dict[str, str] = {
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "SCHEDULED" if sched_ts else "PUBLISHED",
            "title": raw_title,
            "description": caption,
            "access_token": token,
        }
        if sched_ts:
            finish_data["scheduled_publish_time"] = str(sched_ts)

        r3 = requests.post(f"{GRAPH_BASE}/{page_id}/video_reels", data=finish_data, timeout=60)
        actual_state = finish_data["video_state"]
        if r3.status_code != 200 and sched_ts:
            # Safe fallback to immediate PUBLISHED if Meta rejects scheduling window
            print(f"[13_crosspost] FB Reel schedule warn ({r3.text[:140]}), falling back to PUBLISHED", flush=True)
            finish_data.pop("scheduled_publish_time", None)
            finish_data["video_state"] = "PUBLISHED"
            actual_state = "PUBLISHED"
            r3 = requests.post(f"{GRAPH_BASE}/{page_id}/video_reels", data=finish_data, timeout=60)
        if r3.status_code != 200:
            return {"ok": False, "platform": "facebook", "step": "finish", "status_code": r3.status_code, "error": r3.text[:260]}

        post_id = r3.json().get("post_id") or video_id
        reel_url = f"https://www.facebook.com/reel/{video_id}"
        print(f"[13_crosspost] Facebook REEL {actual_state} OK: {reel_url} ({sched_str if actual_state == 'SCHEDULED' else 'now'})", flush=True)
        return {
            "ok": True,
            "platform": "facebook",
            "kind": "reel",
            "video_state": actual_state,
            "scheduled_for": sched_str if actual_state == "SCHEDULED" else "",
            "video_id": video_id,
            "post_id": post_id,
            "url": reel_url,
        }

    # 16:9 Long / Compilation & Extended 2m30s Vertical Shorts (`short_long` > 90s Reels API limit) -> Standard FB Page Video!
    vid_data: dict[str, str] = {
        "title": raw_title,
        "description": caption,
        "published": "false" if sched_ts else "true",
        "access_token": token,
    }
    if sched_ts:
        vid_data["scheduled_publish_time"] = str(sched_ts)

    with open(mp4_path, "rb") as fh:
        rv = requests.post(
            f"{GRAPH_VIDEO_BASE}/{page_id}/videos",
            data=vid_data,
            files={"source": (mp4_path.name, fh, "video/mp4")},
            timeout=240,
        )
    actual_state = "SCHEDULED" if sched_ts else "PUBLISHED"
    if rv.status_code != 200 and sched_ts:
        print(f"[13_crosspost] FB Video schedule warn ({rv.text[:140]}), falling back to published=true", flush=True)
        vid_data.pop("scheduled_publish_time", None)
        vid_data["published"] = "true"
        actual_state = "PUBLISHED"
        with open(mp4_path, "rb") as fh:
            rv = requests.post(
                f"{GRAPH_VIDEO_BASE}/{page_id}/videos",
                data=vid_data,
                files={"source": (mp4_path.name, fh, "video/mp4")},
                timeout=240,
            )
    if rv.status_code != 200:
        return {"ok": False, "platform": "facebook", "step": "video_upload", "status_code": rv.status_code, "error": rv.text[:260]}
    vid_id = rv.json().get("id", "")
    fb_url = f"https://www.facebook.com/{page_id}/videos/{vid_id}"
    print(f"[13_crosspost] Facebook VIDEO {actual_state} OK: {fb_url} ({sched_str if actual_state == 'SCHEDULED' else 'now'})", flush=True)
    return {
        "ok": True,
        "platform": "facebook",
        "kind": "video",
        "video_state": actual_state,
        "scheduled_for": sched_str if actual_state == "SCHEDULED" else "",
        "video_id": vid_id,
        "url": fb_url,
    }


# ---------------------------------------------------------------------------
# 2. INSTAGRAM REELS (9:16 Shorts) — Official Instagram Graph API
# ---------------------------------------------------------------------------
def publish_instagram_reel(mp4_path: Path, script: dict[str, Any], public_video_url: str = "", dry_run: bool = False) -> dict[str, Any]:
    if script.get("format", "short") != "short":
        return {"ok": False, "skipped": True, "reason": "Instagram Reels cross-post is for 9:16 Shorts only"}

    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    token = (os.environ.get("IG_ACCESS_TOKEN") or os.environ.get("FB_PAGE_ACCESS_TOKEN") or "").strip()
    if not ig_user_id or not token:
        return {"ok": False, "skipped": True, "reason": "Missing IG_USER_ID / IG_ACCESS_TOKEN"}

    caption = _clean_caption(script, max_len=2100)
    if dry_run:
        return {"ok": True, "dry_run": True, "platform": "instagram", "ig_user_id": ig_user_id}

    temp_r2_key = ""
    video_url = public_video_url.strip()
    if not video_url:
        temp_r2_key = f"stickmind_tmp/{script['job_id']}.mp4"
        video_url, r2_err = _r2_upload_temp_mp4(mp4_path, temp_r2_key)
        if not video_url:
            return {"ok": False, "skipped": True, "platform": "instagram", "reason": r2_err}

    try:
        r1 = requests.post(
            f"{GRAPH_BASE}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            },
            timeout=45,
        )
        if r1.status_code != 200 or not r1.json().get("id"):
            return {"ok": False, "platform": "instagram", "step": "create_container", "status_code": r1.status_code, "error": r1.text[:260]}
        creation_id = r1.json()["id"]

        # Poll container processing (usually 10-35 seconds)
        ready = False
        last_status = ""
        for _ in range(24):
            time.sleep(4)
            rs = requests.get(
                f"{GRAPH_BASE}/{creation_id}",
                params={"fields": "status_code,status", "access_token": token},
                timeout=20,
            )
            if rs.status_code == 200:
                last_status = rs.json().get("status_code", "")
                if last_status == "FINISHED":
                    ready = True
                    break
                if last_status in ("ERROR", "EXPIRED"):
                    return {"ok": False, "platform": "instagram", "step": "processing", "error": rs.text[:220]}
        if not ready:
            return {"ok": False, "platform": "instagram", "step": "processing_timeout", "last_status": last_status}

        r3 = requests.post(
            f"{GRAPH_BASE}/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=45,
        )
        if r3.status_code != 200:
            return {"ok": False, "platform": "instagram", "step": "publish", "status_code": r3.status_code, "error": r3.text[:260]}
        media_id = r3.json().get("id", "")
        print(f"[13_crosspost] Instagram REEL published OK: media_id={media_id}", flush=True)
        return {"ok": True, "platform": "instagram", "media_id": media_id}
    finally:
        if temp_r2_key:
            _r2_delete_temp_mp4(temp_r2_key)


# ---------------------------------------------------------------------------
# 3. TIKTOK (9:16 Shorts) — Official Content Posting API v2
# ---------------------------------------------------------------------------
def _get_tiktok_access_token() -> tuple[str | None, str]:
    direct_tok = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
    ck = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    cs = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()
    rt = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    if ck and cs and rt:
        r = requests.post(
            f"{TIKTOK_BASE}/oauth/token/",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_key": ck,
                "client_secret": cs,
                "grant_type": "refresh_token",
                "refresh_token": rt,
            },
            timeout=25,
        )
        if r.status_code == 200 and r.json().get("access_token"):
            return r.json()["access_token"], ""
        return None, f"TikTok token refresh HTTP {r.status_code}: {r.text[:200]}"
    if direct_tok:
        return direct_tok, ""
    return None, "Missing TIKTOK_REFRESH_TOKEN (or TIKTOK_ACCESS_TOKEN)"


def publish_tiktok(mp4_path: Path, script: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    if script.get("format", "short") not in ("short", "short_long"):
        return {"ok": False, "skipped": True, "reason": "TikTok cross-post is for 9:16 Shorts only"}

    has_creds = bool(os.environ.get("TIKTOK_ACCESS_TOKEN") or (os.environ.get("TIKTOK_CLIENT_KEY") and os.environ.get("TIKTOK_REFRESH_TOKEN")))
    if not has_creds:
        return {"ok": False, "skipped": True, "reason": "Missing TIKTOK_* secrets"}

    mode = os.environ.get("TIKTOK_MODE", "inbox").strip().lower()  # 'inbox' (draft, works immediately!) or 'direct' (audited public)
    privacy = os.environ.get("TIKTOK_PRIVACY", "SELF_ONLY").strip().upper()
    caption = _clean_caption(script, max_len=2150)

    if dry_run:
        return {"ok": True, "dry_run": True, "platform": "tiktok", "mode": mode, "privacy": privacy}

    access_token, err = _get_tiktok_access_token()
    if not access_token:
        return {"ok": False, "platform": "tiktok", "step": "auth", "error": err}

    mp4_bytes = mp4_path.read_bytes()
    size = len(mp4_bytes)
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"}

    # TikTok FILE_UPLOAD allows single chunk up to 64MB; split larger 2m30s extended Shorts cleanly into 10MB chunks!
    max_single = 60 * 1024 * 1024
    if size <= max_single:
        chunk_size = size
        total_chunks = 1
    else:
        chunk_size = 10 * 1024 * 1024
        total_chunks = max(1, size // chunk_size)

    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": size,
        "chunk_size": chunk_size,
        "total_chunk_count": total_chunks,
    }
    if mode == "direct":
        init_url = f"{TIKTOK_BASE}/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": caption[:150],
                "privacy_level": privacy,
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
                "video_cover_timestamp_ms": 100,
            },
            "source_info": source_info,
        }
    else:
        # Inbox/Draft mode: works immediately on Unaudited TikTok Developer apps with 0 shadowban risk!
        init_url = f"{TIKTOK_BASE}/post/publish/inbox/video/init/"
        payload = {"source_info": source_info}

    r1 = requests.post(init_url, headers=headers, json=payload, timeout=30)
    if r1.status_code != 200 or r1.json().get("error", {}).get("code") not in (None, "", "ok"):
        return {"ok": False, "platform": "tiktok", "step": "init", "status_code": r1.status_code, "error": r1.text[:260]}

    data1 = r1.json().get("data", {})
    publish_id = data1.get("publish_id", "")
    upload_url = data1.get("upload_url", "")
    if not upload_url:
        return {"ok": False, "platform": "tiktok", "step": "init", "error": f"Missing upload_url: {r1.text[:220]}"}

    for ci in range(total_chunks):
        start_b = ci * chunk_size
        end_b = size if (ci == total_chunks - 1) else (start_b + chunk_size)
        part = mp4_bytes[start_b:end_b]
        r2 = requests.put(
            upload_url,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(part)),
                "Content-Range": f"bytes {start_b}-{end_b - 1}/{size}",
            },
            data=part,
            timeout=180,
        )
        if r2.status_code not in (200, 201, 206):
            return {"ok": False, "platform": "tiktok", "step": f"upload_chunk_{ci}", "status_code": r2.status_code, "error": r2.text[:260]}

    print(f"[13_crosspost] TikTok ({mode}) uploaded OK: publish_id={publish_id}", flush=True)
    return {"ok": True, "platform": "tiktok", "mode": mode, "publish_id": publish_id}


# ---------------------------------------------------------------------------
# Orchestrator & Token Helpers
# ---------------------------------------------------------------------------
def run_crosspost(
    job_dir: Path,
    dry_run: bool = False,
    public_video_url: str = "",
    scheduled_for: str = "",
) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    job_id = script["job_id"]
    mp4_path = job_dir / f"{job_id}.mp4"
    if not mp4_path.exists():
        return {"ok": False, "error": f"Missing MP4: {mp4_path}"}

    log = _load_log()
    prev = log.get(job_id, {})
    results: dict[str, Any] = {}

    if prev.get("facebook", {}).get("ok"):
        results["facebook"] = {"ok": True, "skipped": True, "reason": "already_posted"}
    else:
        results["facebook"] = publish_facebook(mp4_path, script, dry_run=dry_run, scheduled_for=scheduled_for)

    if prev.get("instagram", {}).get("ok"):
        results["instagram"] = {"ok": True, "skipped": True, "reason": "already_posted"}
    else:
        results["instagram"] = publish_instagram_reel(mp4_path, script, public_video_url=public_video_url, dry_run=dry_run)

    if prev.get("tiktok", {}).get("ok"):
        results["tiktok"] = {"ok": True, "skipped": True, "reason": "already_posted"}
    else:
        results["tiktok"] = publish_tiktok(mp4_path, script, dry_run=dry_run)

    if not dry_run:
        entry = dict(prev)
        entry["updated_at"] = now_iso()
        entry["video_title"] = script.get("video_title", "")
        for plat, res in results.items():
            if res.get("ok") and not res.get("skipped"):
                entry[plat] = res
        if any(entry.get(p, {}).get("ok") for p in ("facebook", "instagram", "tiktok")):
            log[job_id] = entry
            _save_log(log)

    posted_count = sum(1 for r in results.values() if r.get("ok") and not r.get("skipped"))
    skipped_count = sum(1 for r in results.values() if r.get("skipped"))
    print(f"[13_crosspost] {job_id} | posted={posted_count} | skipped={skipped_count}", flush=True)
    return {"ok": True, "stage": "13_crosspost_social", "job_id": job_id, "posted": posted_count, "results": results}


def check_config() -> dict[str, Any]:
    out: dict[str, Any] = {"facebook": {"configured": False}, "instagram": {"configured": False}, "tiktok": {"configured": False}}

    fb_pid = os.environ.get("FB_PAGE_ID", "").strip()
    fb_tok = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if fb_pid and fb_tok:
        r = requests.get(f"{GRAPH_BASE}/{fb_pid}", params={"fields": "id,name,instagram_business_account", "access_token": fb_tok}, timeout=15)
        out["facebook"] = {"configured": True, "ok": r.status_code == 200, "info": r.json() if r.status_code == 200 else r.text[:160]}

    ig_id = os.environ.get("IG_USER_ID", "").strip()
    ig_tok = (os.environ.get("IG_ACCESS_TOKEN") or fb_tok).strip()
    r2_ok = all(os.environ.get(k) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_PUBLIC_BASE_URL"))
    if ig_id and ig_tok:
        r = requests.get(f"{GRAPH_BASE}/{ig_id}", params={"fields": "id,username", "access_token": ig_tok}, timeout=15)
        out["instagram"] = {"configured": True, "ok": r.status_code == 200, "r2_ready": r2_ok, "info": r.json() if r.status_code == 200 else r.text[:160]}

    if os.environ.get("TIKTOK_ACCESS_TOKEN") or (os.environ.get("TIKTOK_CLIENT_KEY") and os.environ.get("TIKTOK_REFRESH_TOKEN")):
        tok, err = _get_tiktok_access_token()
        out["tiktok"] = {"configured": True, "ok": bool(tok), "mode": os.environ.get("TIKTOK_MODE", "inbox"), "error": err}

    return out


def exchange_fb_permanent_page_token(short_user_token: str, app_id: str, app_secret: str) -> dict[str, Any]:
    """One-shot helper: Exchange a 1-hour Meta Graph API Explorer User Token -> Never-Expiring Permanent Page Token!"""
    r1 = requests.get(
        f"{GRAPH_BASE}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_user_token,
        },
        timeout=20,
    )
    if r1.status_code != 200 or not r1.json().get("access_token"):
        return {"ok": False, "step": "long_lived_user_token", "error": r1.text[:300]}
    ll_user_tok = r1.json()["access_token"]

    r2 = requests.get(
        f"{GRAPH_BASE}/me/accounts",
        params={"fields": "id,name,access_token,instagram_business_account{id,username}", "access_token": ll_user_tok},
        timeout=20,
    )
    if r2.status_code != 200:
        return {"ok": False, "step": "fetch_pages", "error": r2.text[:300]}
    pages = r2.json().get("data", [])
    return {
        "ok": True,
        "note": "Each page access_token below is a PERMANENT (never-expiring) Page Access Token!",
        "pages": [
            {
                "FB_PAGE_ID": p["id"],
                "page_name": p.get("name", ""),
                "FB_PAGE_ACCESS_TOKEN": p.get("access_token", ""),
                "IG_USER_ID": (p.get("instagram_business_account") or {}).get("id", ""),
                "ig_username": (p.get("instagram_business_account") or {}).get("username", ""),
            }
            for p in pages
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 13: Official Cross-Poster (Facebook Reels + Instagram Reels + TikTok)")
    parser.add_argument("--job-dir", type=str, default="", help="Job directory containing script.json & <job_id>.mp4")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--public-video-url", type=str, default="")
    parser.add_argument("--scheduled-for", type=str, default="", help="Optional UTC schedule time ('YYYY-MM-DD HH:MM UTC') for native FB scheduling")
    parser.add_argument("--check-config", action="store_true", help="Verify configured social tokens without uploading")
    parser.add_argument("--exchange-fb-token", type=str, default="", help="Short-lived Meta User Token to exchange for Permanent Page Token")
    parser.add_argument("--fb-app-id", type=str, default=os.environ.get("FB_APP_ID", ""))
    parser.add_argument("--fb-app-secret", type=str, default=os.environ.get("FB_APP_SECRET", ""))
    args = parser.parse_args()

    if args.exchange_fb_token:
        if not args.fb_app_id or not args.fb_app_secret:
            parser.error("--fb-app-id and --fb-app-secret are required with --exchange-fb-token")
        print(json.dumps(exchange_fb_permanent_page_token(args.exchange_fb_token, args.fb_app_id, args.fb_app_secret), ensure_ascii=False, indent=2), flush=True)
        return

    if args.check_config:
        print(json.dumps(check_config(), ensure_ascii=False, indent=2), flush=True)
        return

    if not args.job_dir:
        parser.error("--job-dir is required")
    print(
        json.dumps(
            run_crosspost(
                Path(args.job_dir),
                dry_run=args.dry_run,
                public_video_url=args.public_video_url,
                scheduled_for=args.scheduled_for,
            ),
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
