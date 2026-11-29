"""Script 10 — Auto Comment Bait & Golden-Hour Reply Engine (Booster #3).

Drives comment velocity (a massive YouTube Shorts & Long recommendation multiplier!):
  1. `--post-pinned --job-dir <dir>` : Posts the creator's `pinned_comment` onto a newly published video
     (quota-aware: costs 50 units; safely skipped on 403/scope/quota without breaking CI).
  2. `--reply-new --max-replies 3`   : Scans recent videos for unanswered viewer comments (1 API unit/video),
     uses Gemini to craft a witty, human 1-sentence American English reply in Pip's persona, and posts it!

Notes on YouTube OAuth Scope & Quota:
  - Posting comments requires `https://www.googleapis.com/auth/youtube.force-ssl` scope.
  - If current token lacks `force-ssl` or hits daily quota, this script gracefully logs drafted replies
    to `state/pending_comment_replies.json` and exits 0 (never crashes daily uploads!).
  - To enable API comment posting, run `python -m scripts.08_publish_youtube --auth-api` once locally
    (or put a 2nd free GCP project token into `YT_OAUTH_TOKEN_B64_ENGAGE` for dedicated 10,000-unit engagement quota!).

Usage:
    python -m scripts.10_engage_comments --reply-new --max-replies 3
    python -m scripts.10_engage_comments --post-pinned --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import requests

from config.settings import CHANNEL_ID, CHANNEL_NAME, GEMINI_MODELS, REPLIED_COMMENTS_JSON, STATE_DIR, load_gemini_keys
from storage.store import list_uploaded_videos, now_iso

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

s09 = importlib.import_module("scripts.09_analytics_optimizer")
PENDING_REPLIES_JSON = STATE_DIR / "pending_comment_replies.json"


def _load_replied_ids() -> set[str]:
    if REPLIED_COMMENTS_JSON.exists():
        try:
            data = json.loads(REPLIED_COMMENTS_JSON.read_text(encoding="utf-8"))
            return set(data.get("replied_ids", []))
        except Exception:
            pass
    return set()


def _save_replied_ids(ids: set[str]) -> None:
    payload = {"updated_at": now_iso(), "replied_ids": sorted(ids)[-2000:]}
    REPLIED_COMMENTS_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _generate_human_reply(video_title: str, viewer_name: str, comment_text: str) -> str:
    keys = load_gemini_keys()
    prompt = f"""You are Pip, the witty animated stickman creator behind the English YouTube channel "{CHANNEL_NAME}".
A viewer named "{viewer_name}" commented on your video "{video_title}":
"{comment_text}"

Write ONE super natural, funny, warm human reply (8-22 words max) in casual American English.
Rules:
- Sound like a real creator replying from their phone (contractions, 1 emoji max, zero corporate/AI tone).
- NEVER say "Thanks for watching!" or "Great comment!" or "Stay tuned!".
- React directly to what they said and optionally end with a playful tiny follow-up question to spark a 2nd reply.
- Advertiser-safe, friendly, zero spam links.
Return ONLY the plain reply text, no quotes."""

    for _kid, api_key in keys:
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.85, "maxOutputTokens": 80},
                    },
                    timeout=25,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    txt = re.sub(r'^["\']+|["\']+$', "", txt).strip()
                    if 6 <= len(txt) <= 220:
                        return txt
            except Exception:
                continue
    return "Haha right?! Wild how real-world facts end up weirder than sci-fi — got any crazy ones we should animate next?"


def post_pinned_comment(job_dir: Path, dry_run: bool = False) -> dict[str, Any]:
    script_path = job_dir / "script.json"
    if not script_path.exists():
        return {"ok": False, "error": f"Missing {script_path}"}
    script = json.loads(script_path.read_text(encoding="utf-8"))
    comment_text = (script.get("pinned_comment") or script.get("comment_bait") or "").strip()
    if not comment_text:
        return {"ok": False, "skipped": True, "reason": "Empty pinned_comment"}

    # Lookup uploaded video ID from registry
    vid_id = ""
    for v in list_uploaded_videos(limit=50):
        if v.get("job_id") == script.get("job_id"):
            vid_id = v.get("youtube_video_id", "")
            break
    if not vid_id:
        return {"ok": False, "skipped": True, "reason": "Video not uploaded yet"}

    if dry_run:
        return {"ok": True, "dry_run": True, "video_id": vid_id, "comment": comment_text}

    token, scopes, err = s09.load_yt_access_token(("YT_OAUTH_TOKEN_B64_ENGAGE", "YT_OAUTH_TOKEN_B64_LONG", "YT_OAUTH_TOKEN_B64"))
    if not token:
        return {"ok": False, "skipped": True, "reason": err}

    if scopes and not any("force-ssl" in s for s in scopes):
        msg = "Token missing youtube.force-ssl scope — re-run `08_publish_youtube.py --auth-api` once to enable auto-comment posting."
        print(f"[10_comments] {msg}", flush=True)
        return {"ok": False, "skipped": True, "reason": msg, "comment": comment_text}

    r = requests.post(
        "https://www.googleapis.com/youtube/v3/commentThreads",
        params={"part": "snippet"},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "snippet": {
                "videoId": vid_id,
                "topLevelComment": {"snippet": {"textOriginal": comment_text}},
            }
        },
        timeout=25,
    )
    if r.status_code in (200, 201):
        cid = r.json().get("id", "")
        print(f"[10_comments] Posted top-level comment on {vid_id} ({cid})", flush=True)
        return {"ok": True, "video_id": vid_id, "comment_id": cid, "comment": comment_text}
    print(f"[10_comments] Post comment non-fatal HTTP {r.status_code}: {r.text[:220]}", flush=True)
    return {"ok": False, "skipped": True, "status_code": r.status_code, "error": r.text[:220], "comment": comment_text}


def reply_to_recent_comments(max_replies: int = 3, scan_videos: int = 10, dry_run: bool = False) -> dict[str, Any]:
    token, scopes, err = s09.load_yt_access_token(("YT_OAUTH_TOKEN_B64_ENGAGE", "YT_OAUTH_TOKEN_B64_LONG", "YT_OAUTH_TOKEN_B64"))
    if not token:
        print(f"[10_comments] Skipped (no token): {err}", flush=True)
        return {"ok": False, "skipped": True, "reason": err}

    can_write = (not dry_run) and (not scopes or any("force-ssl" in s for s in scopes))
    headers = {"Authorization": f"Bearer {token}"}
    replied = _load_replied_ids()
    videos = list_uploaded_videos(limit=scan_videos)

    posted: list[dict[str, Any]] = []
    drafted: list[dict[str, Any]] = []

    for v in videos:
        if len(posted) + len(drafted) >= max_replies:
            break
        vid = v.get("youtube_video_id", "")
        if not vid:
            continue
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/commentThreads",
                params={"part": "snippet,replies", "videoId": vid, "maxResults": 10, "order": "time"},
                headers=headers,
                timeout=20,
            )
            if r.status_code != 200:
                continue
            for th in r.json().get("items", []):
                if len(posted) + len(drafted) >= max_replies:
                    break
                top = th.get("snippet", {}).get("topLevelComment", {})
                parent_id = top.get("id", "")
                snip = top.get("snippet", {})
                author_ch = snip.get("authorChannelId", {}).get("value", "")
                text = (snip.get("textOriginal") or snip.get("textDisplay") or "").strip()
                author_name = (snip.get("authorDisplayName") or "friend").lstrip("@")
                if not parent_id or not text or author_ch == CHANNEL_ID or parent_id in replied:
                    continue
                # Skip if channel already replied
                replies_list = th.get("replies", {}).get("comments", [])
                if any(rp.get("snippet", {}).get("authorChannelId", {}).get("value") == CHANNEL_ID for rp in replies_list):
                    replied.add(parent_id)
                    continue
                # Skip obvious URL spam
                if "http://" in text.lower() or "https://" in text.lower():
                    continue

                reply_txt = _generate_human_reply(v.get("video_title", ""), author_name, text)
                item_rec = {
                    "video_id": vid,
                    "video_title": v.get("video_title", ""),
                    "parent_comment_id": parent_id,
                    "viewer": author_name,
                    "viewer_comment": text[:200],
                    "reply": reply_txt,
                }
                if can_write:
                    rp = requests.post(
                        "https://www.googleapis.com/youtube/v3/comments",
                        params={"part": "snippet"},
                        headers={**headers, "Content-Type": "application/json"},
                        json={"snippet": {"parentId": parent_id, "textOriginal": reply_txt}},
                        timeout=20,
                    )
                    if rp.status_code in (200, 201):
                        replied.add(parent_id)
                        posted.append({**item_rec, "status": "posted", "reply_id": rp.json().get("id", "")})
                    else:
                        drafted.append({**item_rec, "status": f"draft_only_http_{rp.status_code}"})
                        if rp.status_code == 403:
                            can_write = False
                else:
                    drafted.append({**item_rec, "status": "draft_only"})
        except Exception as exc:
            print(f"[10_comments] Scan warn on {vid}: {exc}", flush=True)

    _save_replied_ids(replied)
    if drafted:
        PENDING_REPLIES_JSON.write_text(json.dumps({"updated_at": now_iso(), "drafts": drafted}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[10_comments] Done: posted={len(posted)} | drafted={len(drafted)} | scanned_videos={len(videos)}", flush=True)
    return {"ok": True, "stage": "10_engage_comments", "posted": posted, "drafted": drafted, "scanned_videos": len(videos)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 10: Auto Comment Bait & Golden-Hour Reply Engine")
    parser.add_argument("--post-pinned", action="store_true", help="Post script's pinned_comment on uploaded video")
    parser.add_argument("--job-dir", type=str, default="", help="Job directory for --post-pinned")
    parser.add_argument("--reply-new", action="store_true", help="Scan recent videos and reply to unanswered viewer comments")
    parser.add_argument("--max-replies", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.post_pinned:
        if not args.job_dir:
            parser.error("--job-dir is required with --post-pinned")
        res = post_pinned_comment(Path(args.job_dir), dry_run=args.dry_run)
    else:
        res = reply_to_recent_comments(max_replies=args.max_replies, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
