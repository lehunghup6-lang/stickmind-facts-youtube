"""Script 09 — Auto Analytics Self-Optimizer (Booster #2).

Pulls live Views, Likes, and Comments from YouTube Data API v3 using pure `requests`
(only 1 API quota unit per 50 videos + 1 unit for channel stats = 2 units total!)
and updates:
  - `state/content_hub.db` (`videos.views`, `likes`, `comments`, `last_synced_at`)
  - `state/registry_videos.json`
  - `state/growth_insights.json` (automatically consumed by Script 03's 70/30 winner-weighted
    Hook Framework & Narrator Voice selector so the channel continuously self-optimizes!)

Usage:
    python -m scripts.09_analytics_optimizer
    python -m scripts.09_analytics_optimizer --notify
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from config.settings import CHANNEL_ID, CHANNEL_NAME, GROWTH_INSIGHTS_PATH, STATE_DIR
from storage.store import export_git_registries, list_uploaded_videos, now_iso, update_video_metrics

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def load_yt_access_token(prefer_env: tuple[str, ...] = ("YT_OAUTH_TOKEN_B64",)) -> tuple[str | None, list[str], str]:
    """Load & refresh OAuth2 access token using pure requests transport (Windows & Linux safe)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path: Path | None = None
    for env_name in prefer_env:
        raw = os.environ.get(env_name, "").strip()
        if raw:
            tmp = Path(tempfile.gettempdir()) / f"smf_{env_name.lower()}.json"
            tmp.write_bytes(base64.b64decode(raw))
            token_path = tmp
            break
    if not token_path:
        for cand in (STATE_DIR / "yt_oauth_token.json", STATE_DIR / "yt_oauth_token_long.json"):
            if cand.exists():
                token_path = cand
                break
    if not token_path or not token_path.exists():
        return None, [], "Missing YouTube OAuth token"

    try:
        creds = Credentials.from_authorized_user_file(str(token_path))
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            try:
                token_path.write_text(creds.to_json(), encoding="utf-8")
            except Exception:
                pass
        scopes = list(creds.scopes or [])
        return creds.token, scopes, ""
    except Exception as exc:
        return None, [], str(exc)


def _rank_dimension(records: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        val = (r.get(key) or "").strip()
        if val:
            buckets[val].append(r)

    ranked: list[dict[str, Any]] = []
    for dim_id, rows in buckets.items():
        n = len(rows)
        tot_views = sum(int(x.get("views") or 0) for x in rows)
        tot_likes = sum(int(x.get("likes") or 0) for x in rows)
        tot_comments = sum(int(x.get("comments") or 0) for x in rows)
        tot_qc = sum(int(x.get("viral_qc_score") or 80) for x in rows)
        # Engagement-weighted score: views + 25*likes + 60*comments + baseline QC tie-breaker
        avg_views = tot_views / n
        avg_eng = (tot_views + tot_likes * 25 + tot_comments * 60) / n
        avg_qc = tot_qc / n
        composite = round(avg_eng + avg_qc * 0.5, 2)
        ranked.append(
            {
                "id": dim_id,
                "videos": n,
                "total_views": tot_views,
                "avg_views": round(avg_views, 1),
                "total_likes": tot_likes,
                "total_comments": tot_comments,
                "avg_qc": round(avg_qc, 1),
                "composite_score": composite,
            }
        )
    ranked.sort(key=lambda x: (x["composite_score"], x["avg_views"], x["avg_qc"]), reverse=True)
    return ranked


def run_analytics_sync(notify: bool = False) -> dict[str, Any]:
    token, _scopes, err = load_yt_access_token()
    if not token:
        print(f"[09_analytics] Skipped (no token): {err}", flush=True)
        return {"ok": False, "skipped": True, "reason": err}

    headers = {"Authorization": f"Bearer {token}"}

    # 1. Channel-level snapshot (1 API unit)
    channel_snapshot: dict[str, Any] = {"channel_id": CHANNEL_ID, "synced_at": now_iso()}
    try:
        r_ch = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "statistics,snippet", "id": CHANNEL_ID},
            headers=headers,
            timeout=20,
        )
        if r_ch.status_code == 200 and r_ch.json().get("items"):
            it = r_ch.json()["items"][0]
            st = it.get("statistics", {})
            channel_snapshot.update(
                {
                    "title": it.get("snippet", {}).get("title", CHANNEL_NAME),
                    "subscribers": int(st.get("subscriberCount") or 0),
                    "total_views": int(st.get("viewCount") or 0),
                    "video_count": int(st.get("videoCount") or 0),
                }
            )
    except Exception as exc:
        print(f"[09_analytics] Channel stats warn: {exc}", flush=True)

    # 2. Video-level metrics sync (1 API unit per 50 videos!)
    videos = list_uploaded_videos(limit=150)
    vid_ids = [v["youtube_video_id"] for v in videos if v.get("youtube_video_id")]
    synced = 0
    live_map: dict[str, dict[str, Any]] = {}

    for i in range(0, len(vid_ids), 50):
        chunk = vid_ids[i : i + 50]
        try:
            rv = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "statistics,status,snippet", "id": ",".join(chunk)},
                headers=headers,
                timeout=25,
            )
            if rv.status_code != 200:
                print(f"[09_analytics] videos.list HTTP {rv.status_code}: {rv.text[:180]}", flush=True)
                continue
            for item in rv.json().get("items", []):
                vid = item["id"]
                st = item.get("statistics", {})
                views = int(st.get("viewCount") or 0)
                likes = int(st.get("likeCount") or 0)
                comments = int(st.get("commentCount") or 0)
                update_video_metrics(vid, views, likes, comments)
                live_map[vid] = {
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "privacy": item.get("status", {}).get("privacyStatus", ""),
                    "published_at": item.get("snippet", {}).get("publishedAt", ""),
                }
                synced += 1
        except Exception as exc:
            print(f"[09_analytics] videos.list chunk warn: {exc}", flush=True)

    # Refresh records with live stats
    refreshed = list_uploaded_videos(limit=150)
    public_only = []
    for v in refreshed:
        m = live_map.get(v["youtube_video_id"], {})
        v["privacy"] = m.get("privacy", "")
        if m.get("privacy") == "public" or int(v.get("views") or 0) > 0:
            public_only.append(v)

    eval_pool = public_only if len(public_only) >= 3 else refreshed
    top_hooks = _rank_dimension(eval_pool, "hook_id")
    top_voices = _rank_dimension(eval_pool, "voice_id")
    top_pillars = _rank_dimension(eval_pool, "pillar")
    format_breakdown = _rank_dimension(eval_pool, "format")

    top_videos = sorted(
        refreshed,
        key=lambda x: (
            int(x.get("views") or 0) + int(x.get("likes") or 0) * 25 + int(x.get("comments") or 0) * 60,
            int(x.get("viral_qc_score") or 0),
        ),
        reverse=True,
    )[:10]

    insights = {
        "updated_at": now_iso(),
        "channel_snapshot": channel_snapshot,
        "videos_tracked": len(refreshed),
        "videos_synced_live": synced,
        "optimizer_mode": "exploit_70_explore_30" if len(public_only) >= 5 else "warmup_collecting_data",
        "top_hooks": top_hooks[:6],
        "top_voices": top_voices[:5],
        "top_pillars": top_pillars[:5],
        "format_breakdown": format_breakdown,
        "top_videos": [
            {
                "job_id": v["job_id"],
                "youtube_video_id": v["youtube_video_id"],
                "youtube_url": v.get("youtube_url", ""),
                "format": v.get("format", "short"),
                "pillar": v.get("pillar", ""),
                "hook_id": v.get("hook_id", ""),
                "voice_id": v.get("voice_id", ""),
                "title": v.get("video_title", ""),
                "views": int(v.get("views") or 0),
                "likes": int(v.get("likes") or 0),
                "comments": int(v.get("comments") or 0),
                "viral_qc_score": int(v.get("viral_qc_score") or 0),
            }
            for v in top_videos
        ],
    }

    GROWTH_INSIGHTS_PATH.write_text(json.dumps(insights, ensure_ascii=False, indent=2), encoding="utf-8")
    export_git_registries()

    print(
        f"[09_analytics] Synced {synced}/{len(vid_ids)} videos | Subs={channel_snapshot.get('subscribers', 0)} "
        f"| Mode={insights['optimizer_mode']} | TopHook={(top_hooks[0]['id'] if top_hooks else 'n/a')}",
        flush=True,
    )

    if notify:
        try:
            from scripts import _notify_helper  # noqa: F401
        except Exception:
            pass
        try:
            import importlib

            s08 = importlib.import_module("scripts.08_publish_youtube")
            best_v = insights["top_videos"][0] if insights["top_videos"] else None
            msg = (
                f"📊 {CHANNEL_NAME} — Daily Growth Analytics\n"
                f"• Subscribers: {channel_snapshot.get('subscribers', 0):,} | Channel Views: {channel_snapshot.get('total_views', 0):,}\n"
                f"• Tracked Uploads: {synced} | Optimizer: {insights['optimizer_mode']}\n"
                + (f"• Winning Hook: {top_hooks[0]['id']} ({top_hooks[0]['avg_views']} avg views)\n" if top_hooks else "")
                + (f"• Winning Voice: {top_voices[0]['id']}\n" if top_voices else "")
                + (f"• Top Video: {best_v['title']} ({best_v['views']} views, {best_v['likes']} likes)\n  {best_v['youtube_url']}" if best_v else "")
            )
            s08.send_telegram_alert(msg)
        except Exception:
            pass

    return {"ok": True, "stage": "09_analytics_optimizer", **insights}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 09: Sync YouTube Analytics & Update 70/30 Self-Optimizer")
    parser.add_argument("--notify", action="store_true", help="Also send daily analytics digest to Telegram")
    args = parser.parse_args()
    print(json.dumps(run_analytics_sync(notify=args.notify), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
