"""Script 07 — Đánh Giá Video, Chấm Điểm Khả Năng Viral (100 Điểm), Kiểm Định Anti-AI & Ảnh QC 3x3 (Short 30-50s & Long <= 2p).

Usage:
    python -m scripts.07_audit_viral_qc --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from config.settings import FORMAT_SPECS, PILLAR_PLAYLISTS, resolve_font
from storage.store import export_git_registries, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

AI_SLOP_MARKERS = [
    "delve", "tapestry", "unravel", "testament", "embark on a journey",
    "in the realm of", "let's dive in", "buckle up", "picture this",
    "in conclusion", "fascinating world of", "hey guys", "welcome back to my channel",
]


def _probe(mp4_path: Path) -> dict[str, Any]:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(mp4_path)],
        text=True,
    )
    info = json.loads(out)
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    fr = vs.get("r_frame_rate", "30/1")
    num, den = map(float, fr.split("/")) if "/" in fr else (float(fr), 1.0)
    return {
        "width": int(vs.get("width") or 0),
        "height": int(vs.get("height") or 0),
        "fps": round(num / max(1.0, den), 2),
        "pix_fmt": vs.get("pix_fmt", ""),
        "duration_sec": round(float(info.get("format", {}).get("duration") or 0.0), 2),
        "size_bytes": mp4_path.stat().st_size,
    }


def _lufs(mp4_path: Path) -> float:
    proc = subprocess.run(["ffmpeg", "-i", str(mp4_path), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", proc.stderr)
    return float(m[-1]) if m else -14.0


def _contact_sheet(mp4_path: Path, dur: float, out_png: Path, is_long: bool) -> None:
    times = [0.12] + [round(0.9 + i * max(1.0, (dur - 1.8) / 8.0), 2) for i in range(8)]
    tw, th = (540, 304) if is_long else (360, 640)
    sheet = Image.new("RGB", (tw * 3 + 24, th * 3 + 24), (18, 22, 30))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(resolve_font("mono"), 22)
    for idx, ts in enumerate(times[:9]):
        tc = min(max(0.04, ts), max(0.1, dur - 0.15))
        tmp = out_png.parent / f"_qc_tmp_{idx}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{tc:.2f}", "-i", str(mp4_path), "-frames:v", "1", "-vf", f"scale={tw}:{th}", str(tmp)], check=False)
        if tmp.exists():
            r, c = divmod(idx, 3)
            x0, y0 = 6 + c * (tw + 6), 6 + r * (th + 6)
            sheet.paste(Image.open(tmp).convert("RGB"), (x0, y0))
            lbl = f"{tc:.1f}s" + (" [THUMB]" if (idx == 0 and is_long) else (" [COVER]" if idx == 0 else ""))
            draw.rectangle([x0 + 8, y0 + 8, x0 + 185, y0 + 40], fill=(15, 23, 42))
            draw.text((x0 + 14, y0 + 12), lbl, font=font, fill=(253, 224, 71))
            tmp.unlink(missing_ok=True)
    sheet.save(out_png, "PNG", optimize=True)


def run_audit(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    audio_m = json.loads((job_dir / "audio_manifest.json").read_text(encoding="utf-8"))
    vis_m_path = job_dir / "visuals" / "visuals_manifest.json"
    vis_m = json.loads(vis_m_path.read_text(encoding="utf-8")) if vis_m_path.exists() else {}
    mp4_path = job_dir / f"{script['job_id']}.mp4"
    if not mp4_path.exists():
        raise FileNotFoundError(f"Missing MP4: {mp4_path}")

    fmt = script.get("format", "short")
    is_long = fmt in ("long", "compilation")
    spec = FORMAT_SPECS.get(fmt, FORMAT_SPECS["short"])

    probe = _probe(mp4_path)
    lufs = _lufs(mp4_path)

    cover_ok = (job_dir / "cover_1080x1920.png").exists()
    thumb_path = job_dir / "thumbnail_1280x720.jpg"
    thumb_ok = thumb_path.exists() and thumb_path.stat().st_size < 2 * 1024 * 1024

    # Duration bounds from FORMAT_SPECS:
    #   Short      : 20s..54.0s (target 26-50s)
    #   Long       : 55s..119.5s (HARD MAX 2 MINUTES!)
    #   Compilation: 90s..330.0s (Weekly Top 5 Compilation ~2.5-5 min)
    if fmt == "compilation":
        dur_ok = 90.0 <= probe["duration_sec"] <= 330.0
    else:
        dur_ok = float(spec["min_sec"]) <= probe["duration_sec"] <= float(spec["hard_max_sec"])
    scenes = script.get("scenes", [])
    no_ending_repeat = True
    if len(scenes) >= 2:
        fw = set(re.findall(r"[a-z0-9]{3,}", (scenes[0].get("narration") or "").lower()))
        lw = set(re.findall(r"[a-z0-9]{3,}", (scenes[-1].get("narration") or "").lower()))
        if fw and lw and (len(fw & lw) / max(1, min(len(fw), len(lw)))) >= 0.65:
            no_ending_repeat = False
    tech_checks = {
        "resolution_matches_format": probe["width"] == spec["width"] and probe["height"] == spec["height"],
        "fps_30_cfr": 29.5 <= probe["fps"] <= 30.5,
        "pix_fmt_yuv420p": probe["pix_fmt"] == "yuv420p",
        "duration_within_spec": dur_ok,
        "audio_loudness_ok": -18.5 <= lufs <= -10.5,
        "thumbnail_and_cover_ok": thumb_ok if is_long else (cover_ok and thumb_ok),
        "no_ending_repeat": no_ending_repeat,
    }
    tech_passed = all(tech_checks.values())

    timings = audio_m.get("scenes", [])
    full_narr = " ".join(s.get("narration", "") for s in scenes)
    low_narr = full_narr.lower()
    wpm = round((len(full_narr.split()) / max(1.0, probe["duration_sec"])) * 60.0, 1)
    notes: list[str] = []

    # 1. Hook Scroll-Stop & 5-Second Double-Beat Retention (20 pts)
    lead_in = float(audio_m.get("lead_in_sec", 0.38))
    s1_dur = timings[0]["duration"] if timings else 9.0
    s1_words = len((scenes[0].get("narration", "") if scenes else "").split())
    two_beats_in_5s = len(timings) >= 2 and float(timings[1]["start"]) <= (6.2 if is_long else 4.2)
    s1 = 0
    # Fast opening cut + zero dead air (8 pts)
    if s1_dur <= (6.0 if is_long else 3.8) and lead_in <= (0.25 if is_long else 0.16):
        s1 += 6
    elif s1_dur <= (8.5 if is_long else 5.5):
        s1 += 4
    else:
        s1 += 2
        notes.append(f"Slow Scene 1 hook ({s1_dur:.1f}s)")
    if two_beats_in_5s:
        s1 += 2
    # Punchy non-generic opener (7 pts — also rejects slow 'Why...' lecture spoken openers on Shorts!)
    first_l = (scenes[0].get("narration", "") if scenes else "").lower()
    weak_openers = ("did you know", "ever wondered", "have you ever", "hey guys", "hello", "here's how", "for decades", "in this video", "today we", "why do ", "why does ", "why is ", "why are ")
    if not any(first_l.startswith(b) or (b in ("did you know", "ever wondered", "hey guys") and b in first_l) for b in weak_openers):
        s1 += 7
    else:
        s1 += 3
        notes.append("Passive/lecture opening phrase detected in Scene 1")
    s1 += 5 if script.get("topic_score", 80) >= 82 else 3
    s1 = min(20, s1)

    # 2. Animation & Visual Richness (20 pts)
    u_poses = len({s.get("stickman_pose") for s in scenes})
    u_props = len({s.get("prop") for s in scenes})
    min_sc = 14 if fmt == "long" else (11 if fmt == "short_long" else (8 if is_long else 5))
    min_div = 6 if fmt in ("long", "short_long") else (5 if is_long else 4)
    s2 = 12 if (len(scenes) >= min_sc and u_poses >= min_div and u_props >= min_div) else 7
    s2 += 8 if vis_m.get("online_photos_used", 0) >= (3 if fmt in ("long", "short_long") else (2 if is_long else 3)) else 5

    # 3. Thumbnail & Cover CTR Readiness (15 pts)
    ch_words = len((script.get("cover_headline") or "").split())
    s3 = (6 if (thumb_ok if is_long else cover_ok) else 0) + (5 if thumb_ok else 0) + (4 if 2 <= ch_words <= 8 else 2)

    # 4. Anti-AI Authenticity (20 pts)
    slop = [m for m in AI_SLOP_MARKERS if m in low_narr]
    s4 = 10 if not slop else 0
    if slop:
        notes.append(f"AI-slop phrase(s): {slop}")
    s4 += 5 if re.search(r"\b(don't|didn't|can't|won't|isn't|it's|that's|here's|you're|wasn't|couldn't)\b", low_narr) else 2
    s4 += 5 if any(s.get("speech_bubble") for s in scenes) else 3

    # 5. Retention & Engagement Loop (15 pts)
    if fmt == "compilation":
        in_sweet_dur = 110.0 <= probe["duration_sec"] <= 320.0
    elif fmt == "long":
        in_sweet_dur = 175.0 <= probe["duration_sec"] <= 305.0
    elif fmt == "short_long":
        in_sweet_dur = 125.0 <= probe["duration_sec"] <= 173.0
    else:
        in_sweet_dur = 20.0 <= probe["duration_sec"] <= 34.0
    s5 = (5 if in_sweet_dur else 3) + (4 if 135 <= wpm <= 245 else 2)
    s5 += 6 if ("?" in (script.get("comment_bait") or "") and len(script.get("pinned_comment") or "") >= 12) else 3

    # 6. Global English SEO & Privacy (10 pts)
    title = script.get("video_title", "")
    title_ok = (24 <= len(title) <= 85) and (("#Shorts" in title) if not is_long else ("#Shorts" not in title))
    s6 = 4 if title_ok else 2
    s6 += 3 if (len(script.get("tags", [])) >= 8 and script.get("playlist") in PILLAR_PLAYLISTS.values()) else 1
    desc = script.get("video_description", "")
    s6 += 3 if not re.search(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", desc, re.I) else 0

    total = s1 + s2 + s3 + s4 + s5 + s6
    if total >= 90:
        tier, expected_vvs = "S-TIER (HIGH VIRAL BREAKOUT)", ("75%+ Avg Retention" if is_long else "70%+ Viewed vs Swiped")
    elif total >= 80:
        tier, expected_vvs = "A-TIER (STRONG FEED PUSH)", ("65-75% Avg Retention" if is_long else "62-70% Viewed vs Swiped")
    elif total >= 74:
        tier, expected_vvs = "B-TIER (SOLID PERFORMER)", ("55-65% Avg Retention" if is_long else "55-62% Viewed vs Swiped")
    else:
        tier, expected_vvs = "FAIL (BLOCKED)", "<55%"

    overall = tech_passed and total >= 74
    qc_sheet = job_dir / "qc_sheet_3x3.png"
    _contact_sheet(mp4_path, probe["duration_sec"], qc_sheet, is_long=is_long)

    report = {
        "job_id": script["job_id"],
        "format": fmt,
        "overall_passed": overall,
        "tech_passed": tech_passed,
        "lufs": round(lufs, 2),
        "probe": probe,
        "tech_checks": tech_checks,
        "viral_assessment": {
            "total_score": total,
            "viral_tier": tier,
            "expected_metric": expected_vvs,
            "topic_score": script.get("topic_score", 0),
            "wpm": wpm,
            "unique_poses": u_poses,
            "unique_props": u_props,
            "online_photos_used": vis_m.get("online_photos_used", 0),
            "chapters_count": len(audio_m.get("chapters", [])),
            "breakdown": {
                "hook_scroll_stop": s1,
                "animation_visual_richness": s2,
                "thumbnail_cover_ctr": s3,
                "anti_ai_authenticity": s4,
                "retention_engagement": s5,
                "seo_policy_clean": s6,
            },
            "notes": notes,
        },
        "qc_sheet": str(qc_sheet),
    }
    (job_dir / "viral_qc_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    upsert_video_record(
        {
            "job_id": script["job_id"],
            "format": fmt,
            "viral_qc_score": total,
            "viral_tier": tier,
            "duration_sec": probe["duration_sec"],
            "status": "qc_passed" if overall else "qc_failed",
        }
    )
    export_git_registries()

    print(
        f"[07_audit] {fmt.upper()} QC={'PASS' if overall else 'FAIL'} | Score={total}/100 ({tier}) | "
        f"Dur={probe['duration_sec']}s | LUFS={lufs:.1f} | WPM={wpm}",
        flush=True,
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 07: Video Tech QC & 100-Point Viral Potential Audit")
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_audit(Path(args.job_dir)), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
