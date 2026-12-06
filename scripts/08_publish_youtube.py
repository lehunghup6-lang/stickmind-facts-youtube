"""Script 08 — Đăng Video Lên YouTube (Quota-Safe Cho 5 Shorts + 1 Long/Ngày = 9,950 / 10,000 units) & Báo Telegram.

Quota optimization for 6 uploads/day on 1 free YouTube Data API v3 GCP Project:
  - 5 Shorts x 1,600 (videos.insert) + 5 x 50 (playlist)              = 8,250 units
    (Shorts bake cover_1080x1920.png into Frame 0..11, saving 250 units!)
  - 1 Long 16:9 x 1,600 (videos.insert) + 50 (thumbnail) + 50 (playlist) = 1,700 units
  - TOTAL DAILY = 9,950 / 10,000 units!
  - Optional: If `YT_OAUTH_TOKEN_B64_LONG` is configured from a 2nd free GCP project,
    Long videos automatically use that separate 10,000-unit quota pool for huge safety headroom!

Usage:
    python -m scripts.08_publish_youtube --job-dir jobs/<job_id> --backend api --mode scheduled
    python -m scripts.08_publish_youtube --auth-api
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from config.settings import CHANNEL_NAME, DAILY_LONG_SLOT, DAILY_SLOTS_5, PLAYLIST_CACHE_JSON, STATE_DIR, YT_CATEGORY_ID
from storage.store import export_git_registries, mark_item_status, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

LOCAL_TELEGRAM_SCRIPT = Path.home() / ".gemini" / "config" / "telegram" / "send_telegram.py"


def compute_schedule_utc(preferred_slot: int = 1, fmt: str = "short") -> tuple[datetime, str]:
    now_utc = datetime.now(timezone.utc)
    booked: set[str] = set()
    reg_path = STATE_DIR / "registry_videos.json"
    is_wide = fmt in ("long", "compilation")
    if reg_path.exists():
        try:
            for v in json.loads(reg_path.read_text(encoding="utf-8")):
                v_wide = v.get("format", "short") in ("long", "compilation")
                if v.get("status") == "uploaded" and v.get("scheduled_for") and (v_wide == is_wide):
                    booked.add(v["scheduled_for"].replace(" UTC", "").strip())
        except Exception:
            pass

    if is_wide:
        all_times = [DAILY_LONG_SLOT["time_utc"]]
    else:
        slot_cfg = next((s for s in DAILY_SLOTS_5 if s["slot"] == preferred_slot), DAILY_SLOTS_5[0])
        all_times = [slot_cfg["time_utc"]] + [s["time_utc"] for s in DAILY_SLOTS_5 if s["time_utc"] != slot_cfg["time_utc"]]

    for day_off in range(0, 60):
        base_d = now_utc + timedelta(days=day_off)
        for st_str in all_times:
            hh, mm = map(int, st_str.split(":"))
            cand = base_d.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now_utc + timedelta(minutes=25):
                continue
            if cand.strftime("%Y-%m-%d %H:%M") not in booked:
                return cand, cand.strftime("%Y-%m-%dT%H:%M:%SZ")
    fb = (now_utc + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    return fb, fb.strftime("%Y-%m-%dT%H:%M:%SZ")


def send_telegram_alert(message: str, files: list[Path] | None = None) -> bool:
    bot_tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot_tok and chat_id:
        try:
            requests.post(f"https://api.telegram.org/bot{bot_tok}/sendMessage", json={"chat_id": chat_id, "text": message}, timeout=20)
            for f in files or []:
                if not f.exists() or f.stat().st_size > 46 * 1024 * 1024:
                    continue
                ep = "sendPhoto" if f.suffix.lower() in {".png", ".jpg", ".jpeg"} else "sendDocument"
                fld = "photo" if ep == "sendPhoto" else "document"
                with open(f, "rb") as fh:
                    requests.post(f"https://api.telegram.org/bot{bot_tok}/{ep}", data={"chat_id": chat_id}, files={fld: fh}, timeout=60)
            return True
        except Exception as exc:
            print(f"[08_publish] Telegram warn: {exc}", flush=True)
            return False
    if LOCAL_TELEGRAM_SCRIPT.exists():
        cmd = ["python", str(LOCAL_TELEGRAM_SCRIPT), "--message", message]
        valid = [str(f) for f in (files or []) if f.exists()]
        if valid:
            cmd.extend(["--files", *valid])
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120).returncode == 0
    return False


def _materialize_b64(env_var: str, local_fb: Path) -> Path | None:
    raw = os.environ.get(env_var, "").strip()
    if raw:
        tmp = Path(tempfile.gettempdir()) / f"smf_{env_var.lower()}.json"
        tmp.write_bytes(base64.b64decode(raw))
        return tmp
    return local_fb if local_fb.exists() else None


def _resolve_playlist_id(yt: Any, title: str) -> str:
    cache: dict[str, str] = {}
    if PLAYLIST_CACHE_JSON.exists():
        try:
            cache = json.loads(PLAYLIST_CACHE_JSON.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    if title in cache:
        return cache[title]
    for p in yt.playlists().list(part="snippet", mine=True, maxResults=25).execute().get("items", []):
        t = (p.get("snippet", {}).get("title") or "").strip()
        if t:
            cache[t] = p["id"]
    PLAYLIST_CACHE_JSON.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    return cache.get(title, "")


def _build_final_description(job_dir: Path, script: dict[str, Any]) -> str:
    desc = script["video_description"]
    if script.get("format") in ("long", "compilation", "short_long"):
        am_path = job_dir / "audio_manifest.json"
        if am_path.exists():
            chapters = json.loads(am_path.read_text(encoding="utf-8")).get("chapters", [])
            if len(chapters) >= 2:
                ch_block = "⏱️ Chapters:\n" + "\n".join(f"{c['time']} — {c['title']}" for c in chapters)
                desc = f"{desc}\n\n{ch_block}"
    return desc[:4900]


def publish_via_youtube_api(mp4_path: Path, script: dict[str, Any], mode: str = "scheduled") -> dict[str, Any]:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    fmt = script.get("format", "short")
    is_wide = fmt in ("long", "compilation")
    # Support optional separate OAuth token for Long/Compilation videos (2nd free GCP project) to avoid 9,950/10,000 tightness!
    token_path = None
    if is_wide:
        token_path = _materialize_b64("YT_OAUTH_TOKEN_B64_LONG", STATE_DIR / "yt_oauth_token_long.json")
    if not token_path:
        token_path = _materialize_b64("YT_OAUTH_TOKEN_B64", STATE_DIR / "yt_oauth_token.json")
    if not token_path:
        raise FileNotFoundError("Missing YT_OAUTH_TOKEN_B64 or state/yt_oauth_token.json. Run `--auth-api` once locally.")

    creds = Credentials.from_authorized_user_file(str(token_path))
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    yt = build("youtube", "v3", credentials=creds)
    publish_at_iso, sched_str = None, ""
    if mode == "scheduled":
        dt_utc, publish_at_iso = compute_schedule_utc(int(script.get("slot", 1)), fmt=fmt)
        sched_str = dt_utc.strftime("%Y-%m-%d %H:%M UTC")

    body: dict[str, Any] = {
        "snippet": {
            "title": script["video_title"][:100],
            "description": _build_final_description(mp4_path.parent, script),
            "tags": script.get("tags", [])[:15],
            "categoryId": YT_CATEGORY_ID,
            "defaultLanguage": "en-US",
            "defaultAudioLanguage": "en-US",
        },
        "status": {
            "privacyStatus": "private" if publish_at_iso else mode,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": False,
        },
    }
    if publish_at_iso:
        body["status"]["publishAt"] = publish_at_iso

    resp = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(mp4_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4"),
    ).execute()
    vid_id = resp["id"]
    print(f"[08_publish] YouTube API {fmt.upper()} upload OK: {vid_id} | publishAt={sched_str or mode}", flush=True)

    # Upload custom 1280x720 Thumbnail ONLY for 16:9 Long/Compilation videos (50 units — keeps 5 Shorts + 1 Long = 9,950/10,000 units/day!)
    thumb_ok = False
    thumb_file = mp4_path.parent / "thumbnail_1280x720.jpg"
    if is_wide and thumb_file.exists():
        try:
            yt.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(str(thumb_file), mimetype="image/jpeg")).execute()
            thumb_ok = True
        except Exception as exc:
            print(f"[08_publish] thumbnail set warn (non-fatal): {exc}", flush=True)

    pl_ok = False
    pl_name = (script.get("playlist") or "").strip()
    if pl_name:
        try:
            pl_id = _resolve_playlist_id(yt, pl_name)
            if pl_id:
                yt.playlistItems().insert(
                    part="snippet",
                    body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": vid_id}}},
                ).execute()
                pl_ok = True
        except Exception as exc:
            print(f"[08_publish] playlist warn (non-fatal): {exc}", flush=True)

    yt_url = f"https://youtu.be/{vid_id}" if is_wide else f"https://youtube.com/shorts/{vid_id}"
    return {
        "ok": True,
        "backend": "api",
        "format": fmt,
        "youtube_video_id": vid_id,
        "youtube_url": yt_url,
        "studio_edit_url": f"https://studio.youtube.com/video/{vid_id}/edit",
        "playlist_assigned": pl_ok,
        "thumbnail_uploaded": thumb_ok,
        "scheduled_for": sched_str,
        "publish_mode": mode,
    }


def run_publish(job_dir: Path, backend: str = "dry-run", mode: str = "scheduled", notify: bool = True) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    fmt = script.get("format", "short")
    qc_p = job_dir / "viral_qc_report.json"
    qc = json.loads(qc_p.read_text(encoding="utf-8")) if qc_p.exists() else {"overall_passed": True, "viral_assessment": {"total_score": 0, "viral_tier": ""}}
    if not qc.get("overall_passed"):
        raise RuntimeError(f"Job {script['job_id']} FAILED Script 07 Viral QC Gate. Upload blocked.")

    mp4_path = job_dir / f"{script['job_id']}.mp4"
    fallback_sched_str = ""
    if mode == "scheduled":
        dt_fb, _ = compute_schedule_utc(int(script.get("slot", 1)), fmt=fmt)
        fallback_sched_str = dt_fb.strftime("%Y-%m-%d %H:%M UTC")
    err = ""
    if backend == "api":
        try:
            res = publish_via_youtube_api(mp4_path, script, mode=mode)
        except Exception as exc:
            err = str(exc)
            res = {
                "ok": False,
                "backend": "api_fallback",
                "format": fmt,
                "error": err,
                "youtube_video_id": "",
                "youtube_url": "",
                "scheduled_for": fallback_sched_str,
                "publish_mode": mode,
            }
    else:
        res = {"ok": True, "backend": "dry-run", "format": fmt, "youtube_video_id": "", "youtube_url": "", "scheduled_for": fallback_sched_str, "publish_mode": mode}

    uploaded_ok = bool(res.get("ok")) and backend != "dry-run"
    upsert_video_record(
        {
            "job_id": script["job_id"],
            "format": fmt,
            "youtube_video_id": res.get("youtube_video_id", ""),
            "youtube_url": res.get("youtube_url", ""),
            "publish_mode": mode,
            "scheduled_for": res.get("scheduled_for", ""),
            "status": "uploaded" if uploaded_ok else ("upload_fallback" if err else "ready_dry_run"),
        }
    )
    if uploaded_ok and script.get("item_id"):
        mark_item_status(int(script["item_id"]), "uploaded")
    export_git_registries()

    if notify:
        va = qc.get("viral_assessment", {})
        badge = (
            "16:9 TOP 5 COMPILATION" if fmt == "compilation"
            else ("16:9 LONG (3-5m)" if fmt == "long" else ("9:16 EXTENDED SHORT (2m20-2m50s)" if fmt == "short_long" else "9:16 SHORT (22-29s)"))
        )
        icon = "✅ AUTO-PUBLISHED" if uploaded_ok else ("⚠️ MANUAL FALLBACK" if err else "🧪 DRY-RUN READY")
        xp_cap = script.get("cross_platform_caption", "").strip()
        msg = (
            f"🎬 {CHANNEL_NAME} [{badge}] — {icon}\n"
            f"• Title: {script['video_title']}\n"
            f"• Playlist: {script['playlist']} | Voice: {script['voice_id']}\n"
            f"• Topic Score: {script.get('topic_score', 0)}/100 | Viral QC: {va.get('total_score', 0)}/100 ({va.get('viral_tier', '')})\n"
            f"• Slot #{script.get('slot')}: {res.get('scheduled_for', '')}\n"
            f"• Link: {res.get('youtube_url') or mp4_path.name}"
            + (f"\n• Err: {err[:160]}" if err else "")
            + f"\n\n💬 Pinned Comment:\n{script.get('pinned_comment', '')}"
            + (f"\n\n📱 TikTok / FB / IG Reels Caption (Copy & Repost):\n{xp_cap}" if xp_cap else "")
        )
        attach = [job_dir / "thumbnail_1280x720.jpg", job_dir / "qc_sheet_3x3.png"]
        # Always attach clean watermark-free Short MP4 (<=46MB) for instant 1-tap TikTok/FB/IG Reels cross-posting!
        if mp4_path.exists() and mp4_path.stat().st_size <= 46 * 1024 * 1024 and (fmt in ("short", "short_long") or not uploaded_ok):
            attach.append(mp4_path)
        send_telegram_alert(msg, files=[p for p in attach if p.exists()])

    return {"stage": "08_publish_youtube", "job_id": script["job_id"], **res}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 08: Publish to YouTube Data API v3 & Notify Telegram")
    parser.add_argument("--job-dir", type=str, default="")
    parser.add_argument("--backend", choices=["api", "dry-run"], default="dry-run")
    parser.add_argument("--mode", choices=["scheduled", "public", "unlisted", "private"], default="scheduled")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--auth-api", action="store_true")
    parser.add_argument("--no-browser", action="store_true", help="Print OAuth URL without launching OS default browser")
    args = parser.parse_args()

    if args.auth_api:
        from google_auth_oauthlib.flow import InstalledAppFlow

        secrets = STATE_DIR / "client_secrets.json"
        if not secrets.exists():
            sib = Path(r"d:\AT\Youtube\app-extension-lab\state\client_secrets.json")
            if sib.exists():
                secrets.write_bytes(sib.read_bytes())
            else:
                raise FileNotFoundError(f"Place client_secrets.json at {secrets}")
        flow = InstalledAppFlow.from_client_secrets_file(
            str(secrets),
            [
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube",
                "https://www.googleapis.com/auth/youtube.force-ssl",
            ],
        )
        print("IMPORTANT: Login with lehunghup@gmail.com and select Brand Account 'StickMind Facts' (UC1lLqs297A1j1wnriP8rF9Q)!", flush=True)
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent", open_browser=not args.no_browser)
        tok = STATE_DIR / "yt_oauth_token.json"
        tok.write_text(creds.to_json(), encoding="utf-8")
        b64 = base64.b64encode(tok.read_bytes()).decode("ascii")
        tok.with_suffix(".b64").write_text(b64, encoding="utf-8")
        print(f"Saved {tok} and Base64 ({len(b64)} chars) -> {tok.with_suffix('.b64')}", flush=True)
        return

    if not args.job_dir:
        parser.error("--job-dir is required")
    print(json.dumps(run_publish(Path(args.job_dir), backend=args.backend, mode=args.mode, notify=not args.no_notify), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
