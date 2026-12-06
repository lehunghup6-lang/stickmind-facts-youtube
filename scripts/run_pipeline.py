"""Master Orchestrator — Chạy Trọn Chuỗi 8 Bước (5 Shorts 30-50s + 1 Long 16:9 <= 2 phút mỗi ngày).

Usage:
    # Single Short Peak Slot (slot=1..5) — Recommended for cron-job.org!
    python -m scripts.run_pipeline --slot 1 --format short --backend api --mode scheduled

    # Daily 16:9 Long Video (<= 2 minutes, slot=6) — Recommended for cron-job.org #6!
    python -m scripts.run_pipeline --slot 6 --format long --backend api --mode scheduled

    # Full Daily Batch (5 Shorts + 1 Long = 6 videos in one run)
    python -m scripts.run_pipeline --daily-full --backend api --mode scheduled
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import DAILY_LONG_SLOT, DAILY_SLOTS_5
from storage.store import count_ready_by_pillar, init_db, list_uploaded_videos, mark_item_status, resolve_next_short_format

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

s01 = importlib.import_module("scripts.01_scrape_articles")
s02 = importlib.import_module("scripts.02_evaluate_topics")
s03 = importlib.import_module("scripts.03_write_storyboard")
s04 = importlib.import_module("scripts.04_prepare_visuals")
s05 = importlib.import_module("scripts.05_produce_audio")
s06 = importlib.import_module("scripts.06_render_video")
s07 = importlib.import_module("scripts.07_audit_viral_qc")
s08 = importlib.import_module("scripts.08_publish_youtube")
s11 = importlib.import_module("scripts.11_compile_weekly_top5")
s13 = importlib.import_module("scripts.13_crosspost_social")


def _safe_crosspost(job_dir: Path, backend: str, scheduled_for: str = "") -> dict[str, Any]:
    if backend == "dry-run":
        return {"skipped": True, "reason": "dry-run"}
    try:
        return s13.run_crosspost(job_dir, dry_run=False, scheduled_for=scheduled_for)
    except Exception as exc:
        print(f"[orchestrator] Crosspost warn (non-fatal): {exc}", flush=True)
        return {"ok": False, "error": str(exc)}


def produce_slot(slot: int, fmt: str, backend: str, mode: str, notify: bool, allow_online_visuals: bool = True) -> dict[str, Any]:
    if fmt == "compilation":
        try:
            comp = s11.build_compilation_job(segments_count=5, allow_online=allow_online_visuals)
            if comp.get("ok"):
                r8 = s08.run_publish(Path(comp["job_dir"]), backend=backend, mode=mode, notify=notify)
                r13 = _safe_crosspost(Path(comp["job_dir"]), backend, scheduled_for=r8.get("scheduled_for", ""))
                return {**comp, "format": "compilation", "slot": DAILY_LONG_SLOT["slot"], "publish": r8, "crosspost": r13}
            return {"ok": False, "format": "compilation", "slot": DAILY_LONG_SLOT["slot"], "error": "Compilation QC failed"}
        except Exception as exc:
            return {"ok": False, "format": "compilation", "slot": DAILY_LONG_SLOT["slot"], "error": str(exc)}

    fmt = "long" if (fmt == "long" or slot == 6) else ("short_long" if fmt == "short_long" else "short")
    slot_cfg = DAILY_LONG_SLOT if fmt == "long" else next((s for s in DAILY_SLOTS_5 if s["slot"] == slot), DAILY_SLOTS_5[0])
    counts = count_ready_by_pillar()
    pref_p = slot_cfg["preferred_pillars"][0]
    if counts.get(pref_p, {}).get("approved", 0) < 3:
        s02.run_evaluate(pillar=pref_p, limit=10)

    last_err = ""
    for attempt in range(1, 3):
        try:
            r3 = s03.run_storyboard(slot=slot_cfg["slot"], fmt=fmt)
            job_dir = Path(r3["job_dir"])
            r4 = s04.run_prepare_visuals(job_dir, allow_online=allow_online_visuals)
            r5 = s05.run_produce_audio(job_dir)
            r6 = s06.run_render_video(job_dir)
            r7 = s07.run_audit(job_dir)
            if not r7.get("overall_passed"):
                last_err = f"Viral QC fail (score={r7.get('viral_assessment', {}).get('total_score')}, tech={r7.get('tech_checks')})"
                print(f"[orchestrator] Attempt {attempt} blocked: {last_err}", flush=True)
                if r3.get("item_id"):
                    mark_item_status(int(r3["item_id"]), "approved")
                continue
            r8 = s08.run_publish(job_dir, backend=backend, mode=mode, notify=notify)
            r13 = _safe_crosspost(job_dir, backend, scheduled_for=r8.get("scheduled_for", ""))
            return {
                "ok": True,
                "format": fmt,
                "slot": slot_cfg["slot"],
                "job_id": r3["job_id"],
                "job_dir": str(job_dir),
                "topic_score": r3["topic_score"],
                "online_photos": r4["online_photos"],
                "duration_sec": r6["duration_sec"],
                "viral_score": r7["viral_assessment"]["total_score"],
                "viral_tier": r7["viral_assessment"]["viral_tier"],
                "publish": r8,
                "crosspost": r13,
            }
        except Exception as exc:
            last_err = str(exc)
            print(f"[orchestrator] Attempt {attempt} error on slot {slot} ({fmt}): {last_err}", flush=True)
    return {"ok": False, "format": fmt, "slot": slot, "error": last_err}


def main() -> None:
    parser = argparse.ArgumentParser(description="StickMind Facts 8-Stage Orchestrator (5 Shorts 30-50s + 1 Long <=2m)")
    parser.add_argument("--slot", type=int, default=0, choices=[0, 1, 2, 3, 4, 5, 6], help="1..5 = Short slot, 6 = Long/Compilation slot, 0 = batch")
    parser.add_argument("--format", dest="fmt", choices=["auto", "short", "short_long", "long", "compilation"], default="auto")
    parser.add_argument("--count", type=int, default=5, help="Shorts count if slot=0")
    parser.add_argument("--daily-full", action="store_true", help="Run full daily slate: 5 Shorts + 1 Long (or Sunday Top 5 Compilation)")
    parser.add_argument("--sunday-top5", action="store_true", help="On Sundays in --daily-full, replace Slot 6 Long with Weekly Top 5 Compilation")
    parser.add_argument("--backend", choices=["api", "dry-run"], default="dry-run")
    parser.add_argument("--mode", choices=["scheduled", "public", "unlisted", "private"], default="scheduled")
    parser.add_argument("--skip-scrape", action="store_true")
    parser.add_argument("--offline-visuals", action="store_true")
    parser.add_argument("--no-notify", action="store_true")
    args = parser.parse_args()

    init_db()
    counts = count_ready_by_pillar()
    total_avail = sum(v.get("new", 0) + v.get("approved", 0) for v in counts.values())
    if (not args.skip_scrape) and total_avail < 40:
        s01.run_scrape(seed_only=False)

    tasks: list[tuple[int, str]] = []
    if args.daily_full:
        is_sunday = datetime.now(timezone.utc).weekday() == 6
        slot6_fmt = "compilation" if (args.sunday_top5 and is_sunday) else "long"
        tasks = [(i, resolve_next_short_format(pending_offset=i - 1)) for i in range(1, 6)] + [(6, slot6_fmt)]
    elif args.fmt == "compilation":
        tasks = [(6, "compilation")]
    elif args.slot > 0:
        if args.slot == 6 and args.sunday_top5 and datetime.now(timezone.utc).weekday() == 6 and args.fmt in ("auto", "long"):
            resolved_fmt = "compilation"
        elif args.slot == 6:
            resolved_fmt = "long" if args.fmt == "auto" else args.fmt
        else:
            if args.fmt == "auto":
                resolved_fmt = resolve_next_short_format()
                print(f"[orchestrator] Auto Short cadence (2-3 quick -> 1 extended 2m30s) resolved Slot {args.slot} -> {resolved_fmt.upper()}", flush=True)
            else:
                resolved_fmt = args.fmt
        # Daily YouTube quota-day guard (resets at 08:00 UTC = 15:00 VN = 00:00 PST):
        # Prevents busting the 10,000-unit daily YouTube API cap when a manual makeup video was run earlier in the same cycle!
        if args.backend != "dry-run" and args.fmt != "compilation":
            now_utc = datetime.now(timezone.utc)
            reset_utc = now_utc.replace(hour=8, minute=0, second=0, microsecond=0)
            if now_utc < reset_utc:
                from datetime import timedelta
                reset_utc -= timedelta(days=1)
            used_units = 20  # small buffer for daily analytics/checks
            for v in list_uploaded_videos(limit=25):
                if v.get("status") == "uploaded" and v.get("created_at"):
                    try:
                        v_dt = datetime.fromisoformat(v["created_at"].replace("Z", "+00:00"))
                        if v_dt >= reset_utc:
                            used_units += 1700 if v.get("format") in ("long", "compilation") else 1650
                    except Exception:
                        pass
            next_min_cost = 1650 if resolved_fmt in ("long", "compilation") else 1600
            if used_units + next_min_cost > 10000:
                print(
                    f"[orchestrator] Slot {args.slot} skipped cleanly: current YouTube quota cycle already at ~{used_units}/10000 units (need {next_min_cost}).",
                    flush=True,
                )
                print(
                    json.dumps(
                        {"tasks": [], "succeeded": 1, "failed": 0, "skipped_reason": "youtube_daily_quota_cap", "used_units_est": used_units},
                        indent=2,
                    ),
                    flush=True,
                )
                return
        tasks = [(args.slot, resolved_fmt)]
    else:
        resolved_fmt = "short" if args.fmt == "auto" else args.fmt
        tasks = [(i, resolved_fmt) for i in range(1, min(5, max(1, args.count)) + 1)]

    results = [produce_slot(sl, f, args.backend, args.mode, not args.no_notify, not args.offline_visuals) for sl, f in tasks]
    out = {"tasks": tasks, "succeeded": sum(1 for r in results if r.get("ok")), "failed": sum(1 for r in results if not r.get("ok")), "results": results}
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    if out["succeeded"] == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
