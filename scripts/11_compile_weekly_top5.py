"""Script 11 — Weekly "Top 5 Mind-Blowing Facts" 16:9 Widescreen Compilation Engine (Booster #5).

Automatically compiles the Top 5 highest-scoring / highest-viewed Shorts from `state/recent_scripts/`
(with automatic fallback generation from top approved topics in `content_hub.db` if fewer than 5
archived Short scripts exist yet) into ONE native 16:9 Widescreen (1920x1080 @ 30fps, ~3-4 min)
watch-time booster video featuring:
  - Animated Comic Intro Hook ("5 Mind-Blowing Real Facts That Sound 100% Fake")
  - Bold Full-Stage Countdown Bumpers (#5 -> #4 -> #3 -> #2 -> #1) with starburst + SFX + Pip
  - Native 16:9 Widescreen rendering of every segment (ZERO black bars, Polaroid photos + sticky notes + single-line subtitles!)
  - Exact `00:00` YouTube Chapters (`#5`..`#1`) + custom high-CTR 1280x720 Thumbnail
  - Passes Script 07 Viral QC & Script 08 Publisher (replaces Sunday's regular Long slot -> 0 extra daily quota!)

Usage:
    python -m scripts.11_compile_weekly_top5 --backend dry-run
    python -m scripts.11_compile_weekly_top5 --backend api --mode scheduled
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import (
    CHANNEL_NAME,
    DAILY_LONG_SLOT,
    JOBS_DIR,
    PILLAR_BADGES,
    PILLAR_PLAYLISTS,
    RECENT_SCRIPTS_DIR,
)
from storage.store import export_git_registries, get_conn, list_uploaded_videos, slugify, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

s03 = importlib.import_module("scripts.03_write_storyboard")
s04 = importlib.import_module("scripts.04_prepare_visuals")
s05 = importlib.import_module("scripts.05_produce_audio")
s06 = importlib.import_module("scripts.06_render_video")
s07 = importlib.import_module("scripts.07_audit_viral_qc")
s08 = importlib.import_module("scripts.08_publish_youtube")


def _load_ranked_recent_short_scripts(limit: int = 5) -> list[dict[str, Any]]:
    """Rank compact Short scripts in `state/recent_scripts/` by live views + engagement + viral score."""
    metrics_by_job: dict[str, dict[str, Any]] = {}
    for v in list_uploaded_videos(limit=120):
        metrics_by_job[v["job_id"]] = v

    candidates: list[tuple[float, dict[str, Any]]] = []
    for p in sorted(RECENT_SCRIPTS_DIR.glob("*.json"), reverse=True):
        try:
            sc = json.loads(p.read_text(encoding="utf-8"))
            if sc.get("format", "short") != "short" or len(sc.get("scenes", [])) < 4:
                continue
            m = metrics_by_job.get(sc["job_id"], {})
            views = int(m.get("views") or 0)
            likes = int(m.get("likes") or 0)
            comments = int(m.get("comments") or 0)
            qc_score = int(m.get("viral_qc_score") or sc.get("topic_score") or 80)
            rank_score = views + likes * 25 + comments * 60 + qc_score * 2.0
            candidates.append((rank_score, sc))
        except Exception:
            continue

    candidates.sort(key=lambda x: x[0], reverse=True)

    # Pick diverse pillars first so the Top 5 Compilation feels rich and surprising
    chosen: list[dict[str, Any]] = []
    seen_pillars: set[str] = set()
    seen_jobs: set[str] = set()
    for _score, sc in candidates:
        if len(chosen) >= limit:
            break
        if sc["pillar"] not in seen_pillars:
            chosen.append(sc)
            seen_pillars.add(sc["pillar"])
            seen_jobs.add(sc["job_id"])
    for _score, sc in candidates:
        if len(chosen) >= limit:
            break
        if sc["job_id"] not in seen_jobs:
            chosen.append(sc)
            seen_jobs.add(sc["job_id"])
    return chosen


def _synthesize_missing_segments(need: int, exclude_titles: set[str], exclude_item_ids: set[int] | None = None) -> list[dict[str, Any]]:
    """If fewer than `need` archived Short scripts exist yet, generate crisp 4-scene compilation segments via Gemini."""
    from difflib import SequenceMatcher

    excl_ids = exclude_item_ids or set()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM items
            WHERE status IN ('approved', 'new')
            ORDER BY viral_topic_score DESC, popularity DESC, id ASC LIMIT 35
            """
        ).fetchall()
        pool = [dict(r) for r in rows]
    finally:
        conn.close()

    def _is_excluded(it: dict[str, Any]) -> bool:
        if int(it.get("id") or -1) in excl_ids:
            return True
        low = it["title"].lower()
        return any(low == et or SequenceMatcher(None, low, et).ratio() >= 0.62 for et in exclude_titles)

    picked: list[dict[str, Any]] = []
    seen_p: set[str] = set()
    for it in pool:
        if len(picked) >= need:
            break
        if _is_excluded(it):
            continue
        if it["pillar"] not in seen_p or len(picked) + len(pool) <= need:
            picked.append(it)
            seen_p.add(it["pillar"])
    for it in pool:
        if len(picked) >= need:
            break
        if it not in picked and not _is_excluded(it):
            picked.append(it)

    if not picked:
        return []

    topics_text = "\n".join(
        f"{idx}. [{it['pillar']}] {it['title']} — {(it.get('summary') or '')[:180]}"
        for idx, it in enumerate(picked, start=1)
    )
    prompt = f"""You are the Head Writer for "{CHANNEL_NAME}", a fast-paced American English animated stickman YouTube channel.
Turn EACH of the {len(picked)} verified real-world topics below into a tight, punchy 30-second segment (EXACTLY 4 fast scenes, ~65-80 words per segment) for a "Top 5 Mind-Blowing Facts" 16:9 widescreen compilation!

TOPICS:
{topics_text}

RULES:
- Natural spoken American English with contractions ("didn't", "here's", "turns out"). ZERO AI clichés ("delve", "tapestry", "buckle up", "picture this", "did you know").
- Give each segment 1 `online_photo` scene with a clean 2-4 word English Wikipedia query (`visual_query`).
- Keep `fact_note` to 3-5 uppercase words for the widescreen sticky note!
- Allowed poses: {json.dumps(s03.ALLOWED_POSES)}
- Allowed expressions: {json.dumps(s03.ALLOWED_EXPRESSIONS)}
- Allowed props: {json.dumps(s03.ALLOWED_PROPS)}
- Allowed cameras: {json.dumps(s03.ALLOWED_CAMERAS)}
- Allowed sfx: {json.dumps(s03.ALLOWED_SFX)}

RETURN STRICT JSON ONLY:
{{
  "segments": [
    {{
      "pillar": "mysteries | science | history | brain_body | animals",
      "short_title": "Catchy 4-7 word segment title",
      "hero_photo_query": "2-4 word Wikimedia query",
      "scenes": [
        {{
          "role": "hook | setup | twist | payoff",
          "narration": "15-22 punchy natural spoken words",
          "screen_label": "2-4 WORD HEADER",
          "fact_note": "3-5 WORD STICKY NOTE",
          "visual_mode": "cartoon_prop | online_photo",
          "visual_query": "optional 2-4 word Wikimedia query or empty string",
          "stickman_pose": "one of allowed poses",
          "expression": "one of allowed expressions",
          "secondary_character": "none | crowd | skeptic | scientist | tiny_animal",
          "prop": "one of allowed props",
          "prop_text": "1-3 word callout e.g. '42B TONS'",
          "camera": "one of allowed cameras",
          "sfx": "one of allowed sfx",
          "speech_bubble": "optional 1-2 word comic bubble or ''"
        }}
      ]
    }}
  ]
}}"""
    raw = s03._call_gemini_json(prompt)
    out: list[dict[str, Any]] = []
    for idx, seg in enumerate(raw.get("segments") or []):
        fallback_it = picked[idx] if idx < len(picked) else picked[0]
        pillar = seg.get("pillar") if seg.get("pillar") in PILLAR_PLAYLISTS else fallback_it["pillar"]
        scenes = []
        for si, sc in enumerate(seg.get("scenes") or [], start=1):
            narr = s03._clean_narr(sc.get("narration", ""))
            if not narr:
                continue
            scenes.append(
                {
                    "role": sc.get("role", "story"),
                    "narration": narr,
                    "screen_label": (sc.get("screen_label") or "").upper()[:28],
                    "fact_note": (sc.get("fact_note") or "").strip()[:42],
                    "visual_mode": "online_photo" if sc.get("visual_mode") == "online_photo" and sc.get("visual_query") else "cartoon_prop",
                    "visual_query": (sc.get("visual_query") or "").strip()[:60],
                    "stickman_pose": sc.get("stickman_pose") if sc.get("stickman_pose") in s03.ALLOWED_POSES else s03.ALLOWED_POSES[si % len(s03.ALLOWED_POSES)],
                    "expression": sc.get("expression") if sc.get("expression") in s03.ALLOWED_EXPRESSIONS else "curious",
                    "secondary_character": sc.get("secondary_character") if sc.get("secondary_character") in ("none", "crowd", "skeptic", "scientist", "tiny_animal") else "none",
                    "prop": sc.get("prop") if sc.get("prop") in s03.ALLOWED_PROPS else "lightbulb_idea",
                    "prop_text": (sc.get("prop_text") or "").upper()[:18],
                    "camera": sc.get("camera") if sc.get("camera") in s03.ALLOWED_CAMERAS else "steady",
                    "sfx": sc.get("sfx") if sc.get("sfx") in s03.ALLOWED_SFX else "pop",
                    "speech_bubble": (sc.get("speech_bubble") or "").upper()[:14],
                }
            )
        if scenes:
            out.append(
                {
                    "video_title": (seg.get("short_title") or fallback_it["title"])[:60],
                    "pillar": pillar,
                    "hero_photo_query": seg.get("hero_photo_query") or fallback_it["title"][:40],
                    "scenes": scenes,
                }
            )
    return out


def build_compilation_job(segments_count: int = 5, allow_online: bool = True) -> dict[str, Any]:
    chosen = _load_ranked_recent_short_scripts(limit=segments_count)
    if len(chosen) < segments_count:
        exclude = {re.sub(r"#shorts\b", "", c.get("video_title", ""), flags=re.I).strip().lower() for c in chosen}
        exclude_ids = {int(c["item_id"]) for c in chosen if c.get("item_id")}
        needed = segments_count - len(chosen)
        print(f"[11_top5] Found {len(chosen)} archived Short scripts -> synthesizing {needed} crisp segment(s)...", flush=True)
        chosen.extend(_synthesize_missing_segments(needed, exclude, exclude_ids))

    chosen = chosen[:segments_count]
    if len(chosen) < 3:
        raise RuntimeError(f"Need at least 3 segments for compilation, got {len(chosen)}")

    # Order from #N down to #1 (saving the #1 strongest segment for the finale!)
    countdown_list = list(reversed(chosen))
    n_seg = len(countdown_list)

    all_scenes: list[dict[str, Any]] = []
    sid = 1

    # 1. Animated Intro Hook Scene
    top_fact_clean = re.sub(r"#shorts\b", "", chosen[0].get("video_title", "Number One"), flags=re.I).strip()
    all_scenes.append(
        {
            "scene_id": sid,
            "chapter": "Intro",
            "role": "hook",
            "narration": f"Five real-world facts that sound totally fake—and number one is genuinely wild. Let's jump straight into number {n_seg}!",
            "screen_label": f"TOP {n_seg} REAL FACTS",
            "fact_note": "WAIT FOR #1!",
            "visual_mode": "cartoon_prop",
            "visual_query": "",
            "stickman_pose": "shocked_jump",
            "expression": "mindblown",
            "secondary_character": "crowd",
            "prop": "trophy_crown",
            "prop_text": f"TOP {n_seg}!",
            "camera": "zoom_punch",
            "sfx": "boom",
            "speech_bubble": "WAIT FOR #1!",
        }
    )
    sid += 1

    segment_titles: list[str] = []
    for idx, seg in enumerate(countdown_list):
        rank_num = n_seg - idx
        clean_t = re.sub(r"#shorts\b", "", seg.get("video_title", f"Fact {rank_num}"), flags=re.I).strip()
        short_lbl = clean_t[:34].rstrip(".,:;- ")
        segment_titles.append(f"#{rank_num} {clean_t}")
        ch_name = f"#{rank_num} — {short_lbl}"
        badge = PILLAR_BADGES.get(seg.get("pillar", "science"), "FUN FACT")

        # Countdown Bumper Scene (#5, #4, #3, #2, #1)
        bumper_line = (
            f"And taking the number one spot: {short_lbl}."
            if rank_num == 1
            else f"Number {rank_num}: {short_lbl}."
        )
        all_scenes.append(
            {
                "scene_id": sid,
                "chapter": ch_name,
                "role": "countdown_bumper",
                "narration": bumper_line,
                "screen_label": badge,
                "fact_note": short_lbl.upper(),
                "visual_mode": "cartoon_prop",
                "visual_query": "",
                "stickman_pose": "shocked_jump" if rank_num == 1 else "pointing_board",
                "expression": "mindblown" if rank_num == 1 else "smug",
                "secondary_character": "none",
                "prop": "trophy_crown" if rank_num == 1 else "lightbulb_idea",
                "prop_text": f"#{rank_num}",
                "camera": "zoom_punch",
                "sfx": "boom" if rank_num == 1 else "ding",
                "speech_bubble": "NUMBER ONE!" if rank_num == 1 else f"FACT #{rank_num}!",
            }
        )
        sid += 1

        # Include up to 5 crisp scenes per Short (keeps total video in the 2.5 - 4.2 min sweet spot!)
        seg_scenes = seg.get("scenes", [])[:5]
        for sub_idx, sc in enumerate(seg_scenes):
            copy_sc = dict(sc)
            copy_sc["scene_id"] = sid
            copy_sc["chapter"] = ch_name
            if not copy_sc.get("fact_note"):
                copy_sc["fact_note"] = (copy_sc.get("prop_text") or copy_sc.get("screen_label") or short_lbl)[:36]
            # Keep at most 1-2 online photos per segment so visuals stay varied & crisp
            if copy_sc.get("visual_mode") == "online_photo" and sub_idx > 2:
                copy_sc["visual_mode"] = "cartoon_prop"
            all_scenes.append(copy_sc)
            sid += 1

    # Final Outro & Subscribe CTA Scene
    all_scenes.append(
        {
            "scene_id": sid,
            "chapter": "Which Fact Won?",
            "role": "payoff",
            "narration": f"Which of these {n_seg} facts surprised you the most? Drop the number in the comments, and subscribe to {CHANNEL_NAME} for fresh animated facts every single day!",
            "screen_label": "COMMENT YOUR PICK!",
            "fact_note": "WHICH ONE WON?!",
            "visual_mode": "cartoon_prop",
            "visual_query": "",
            "stickman_pose": "laughing",
            "expression": "happy",
            "secondary_character": "crowd",
            "prop": "trophy_crown",
            "prop_text": "#1 TO #5?",
            "camera": "zoom_in",
            "sfx": "ding",
            "speech_bubble": "TELL ME!",
        }
    )

    week_label = datetime.now(timezone.utc).strftime("Week %W")
    video_title = f"Top {n_seg} Mind-Blowing Real Facts You Didn't Know ({week_label})"
    if len(video_title) > 78:
        video_title = f"Top {n_seg} Weirdest Real Facts You Missed This Week"
    cover_headline = f"TOP {n_seg} WILD FACTS!"
    comment_bait = f"Which fact blew your mind the most — #{n_seg}, #{max(1, n_seg-1)}, #3, #2, or #1? Drop your vote below!"
    pinned_comment = f"Poll time! Which fact sounded the fakest to you (#{n_seg} to #1)? Let's see which one wins 👇"

    desc_list = "\n".join(f"• {t}" for t in segment_titles)
    hashtags = ["#FunFacts", "#Top5Facts", "#WeirdScience", "#StickmanAnimation", "#StickMindFacts"]
    video_description = (
        f"Here are the {n_seg} wildest real-world facts from {CHANNEL_NAME} this week — animated in crisp 16:9 widescreen!\n\n"
        f"Featured Facts:\n{desc_list}\n\n"
        f"💬 {comment_bait}\n\n"
        f"Subscribe to {CHANNEL_NAME} for 5 animated Shorts + 1 widescreen mini-explainer every day!\n\n"
        f"📂 Playlist: {PILLAR_PLAYLISTS['mysteries']}\n"
        f"{' '.join(hashtags)}"
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    job_id = f"{stamp}_top{n_seg}_{slugify(top_fact_clean, max_len=24)}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    word_count = len(" ".join(s["narration"] for s in all_scenes).split())
    script = {
        "job_id": job_id,
        "format": "compilation",
        "item_id": None,
        "topic_score": 92,
        "source": "weekly_top5_compilation",
        "source_url": "",
        "pillar": "mysteries",
        "pillar_badge": f"TOP {n_seg} WEEKLY",
        "playlist": PILLAR_PLAYLISTS["mysteries"],
        "theme_id": "mystery_board",
        "slot": DAILY_LONG_SLOT["slot"],
        "scheduled_time_utc": DAILY_LONG_SLOT["time_utc"],
        "audience_wave": "Sunday Watch-Time Compilation (16:9 Widescreen)",
        "hook_id": "weekly_countdown_top5",
        "hook_name": "Weekly Top 5 Countdown",
        "voice_id": "en-US-AndrewNeural",
        "voice_rate": "+9%",
        "voice_pitch": "+0Hz",
        "voice_style": "warm_storyteller",
        "hero_photo_query": chosen[0].get("hero_photo_query") or top_fact_clean[:40],
        "video_title": video_title,
        "title_ab_alt": f"{n_seg} Real Facts That Sound Completely Fake (Animated)",
        "cover_headline": cover_headline,
        "comment_bait": comment_bait,
        "pinned_comment": pinned_comment,
        "video_description": video_description,
        "hashtags": hashtags,
        "tags": [
            "top 5 facts", "mind blowing facts", "weird facts", "fun facts compilation",
            "stickman animation", "real world mysteries", "weird science", "did you know",
            "explained", "stickmind facts",
        ],
        "word_count": word_count,
        "scenes": all_scenes,
    }

    (job_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (job_dir / "caption.txt").write_text(
        f"FORMAT: COMPILATION (1920x1080)\n"
        f"TITLE: {video_title}\n"
        f"THUMBNAIL HEADLINE: {cover_headline}\n"
        f"SEGMENTS: {n_seg} | SCENES: {len(all_scenes)} | WORDS: {word_count}\n\n"
        f"--- DESCRIPTION ---\n{video_description}\n\n"
        f"--- PINNED COMMENT ---\n{pinned_comment}\n",
        encoding="utf-8",
    )

    r4 = s04.run_prepare_visuals(job_dir, allow_online=allow_online)
    r5 = s05.run_produce_audio(job_dir)
    r6 = s06.run_render_video(job_dir)
    r7 = s07.run_audit(job_dir)

    upsert_video_record(
        {
            "job_id": job_id,
            "format": "compilation",
            "slot": DAILY_LONG_SLOT["slot"],
            "pillar": "mysteries",
            "hook_id": "weekly_countdown_top5",
            "voice_id": "en-US-AndrewNeural",
            "video_title": video_title,
            "topic_score": 92,
            "viral_qc_score": r7["viral_assessment"]["total_score"],
            "viral_tier": r7["viral_assessment"]["viral_tier"],
            "duration_sec": r6["duration_sec"],
            "status": "qc_passed" if r7.get("overall_passed") else "qc_failed",
        }
    )
    export_git_registries()

    return {
        "ok": bool(r7.get("overall_passed")),
        "job_id": job_id,
        "job_dir": str(job_dir),
        "segments": n_seg,
        "duration_sec": r6["duration_sec"],
        "online_photos": r4["online_photos"],
        "viral_score": r7["viral_assessment"]["total_score"],
        "viral_tier": r7["viral_assessment"]["viral_tier"],
        "chapters": len(json.loads((job_dir / "audio_manifest.json").read_text(encoding="utf-8")).get("chapters", [])),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 11: Weekly Top 5 16:9 Compilation Producer")
    parser.add_argument("--segments", type=int, default=5, help="Number of facts in countdown (default 5)")
    parser.add_argument("--backend", choices=["api", "dry-run"], default="dry-run")
    parser.add_argument("--mode", choices=["scheduled", "public", "unlisted", "private"], default="scheduled")
    parser.add_argument("--offline-visuals", action="store_true")
    parser.add_argument("--no-notify", action="store_true")
    args = parser.parse_args()

    res = build_compilation_job(segments_count=args.segments, allow_online=not args.offline_visuals)
    if res["ok"] and args.backend != "dry-run":
        pub = s08.run_publish(Path(res["job_dir"]), backend=args.backend, mode=args.mode, notify=not args.no_notify)
        res["publish"] = pub
    print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
