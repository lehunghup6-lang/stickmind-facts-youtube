"""Script 14 — Weekly Zero-Quota YouTube Outlier Radar & Original Idea Harvester.

Runs automatically every Sunday on GitHub Actions (0 YouTube Data API units, 0 login cookies!):
  1. Scans all ~32 curated breakout Shorts & Long-form channels in `config/outlier_watchlist.json`
     via public YouTube Atom RSS feeds (`<media:statistics views="..."/>`).
  2. Calculates each channel's live median views across its latest 15 uploads and detects true
     breakout outliers (`outlier_ratio >= 2.2x` or `>= 300k views` within the last 45 days).
  3. Uses Gemini to transmute the curiosity DNA of the week's top outliers into 100% ORIGINAL,
     adjacent, verified real-world factual topics aligned to our 3 high-CTR Series & Title Patterns.
  4. Runs 3-layer deduplication, inserts unique topics into `state/content_hub.db`, scores them via
     Script 02 (`viral_gold`), writes `state/weekly_outliers_report.json`, and optionally notifies Telegram.

Usage:
    python -m scripts.14_harvest_weekly_outliers --count 18
    python -m scripts.14_harvest_weekly_outliers --seed-curated --count 15
    python -m scripts.14_harvest_weekly_outliers --count 18 --notify
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import requests

from config.settings import (
    GEMINI_MODELS,
    OUTLIER_WATCHLIST_JSON,
    PILLAR_PLAYLISTS,
    WEEKLY_OUTLIERS_REPORT_JSON,
    load_gemini_keys,
)
from storage.store import export_git_registries, get_conn, insert_item

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HEADERS = {"User-Agent": "StickMindFactsOutlierRadar/1.0 (https://github.com/lehunghup6-lang/stickmind-facts-youtube)"}
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "m": "http://search.yahoo.com/mrss/",
}
VALID_PILLARS = tuple(PILLAR_PLAYLISTS.keys())

# 30 Curated Original-Angle High-CTR Topics distilled from 192 YouTube Studio Research Outliers (2026-12-02)
# Covers all 5 pillars & 3 proven >10M-view series: Hidden Everyday Engineering, YOU/Body/What-If, Absurd Micro-History & Smart Nature
CURATED_OUTLIER_SEEDS: list[dict[str, str]] = [
    # --- Series 1: Hidden Everyday Engineering (science) ---
    {
        "pillar": "science",
        "title": "Why Every Pen Cap Has a Tiny Hole at the Top",
        "summary": "The small vent hole at the tip of ballpoint pen caps was engineered to equalize ink pressure and act as a life-saving emergency airway if accidentally swallowed.",
    },
    {
        "pillar": "science",
        "title": "Why Train Wheels Are Cone-Shaped Instead of Flat",
        "summary": "Trains stay centered on curved tracks without a steering wheel because every steel wheel is subtly tapered like a cone, letting outer wheels roll a larger circumference.",
    },
    {
        "pillar": "science",
        "title": "Why Airplane Windows Are Rounded Instead of Square",
        "summary": "Early jetliners had square windows that concentrated cabin pressure stress at sharp 90-degree corners, causing catastrophic metal fatigue until engineers switched to oval curves.",
    },
    {
        "pillar": "science",
        "title": "Why Brass Doorknobs Disinfect Themselves Automatically",
        "summary": "Copper ions inside brass and bronze alloys rupture bacterial cell walls through the oligodynamic effect, killing most surface microbes within hours without any cleaner.",
    },
    {
        "pillar": "science",
        "title": "Why Padlocks Have a Secret Tiny Hole at the Bottom",
        "summary": "The pinhole beside the keyhole on outdoor padlocks drains rainwater to stop internal rust and freezing, and lets you inject lubricant directly into jammed locking pins.",
    },
    {
        "pillar": "science",
        "title": "Why Golf Balls Have Hundreds of Dimples Instead of Smooth Shells",
        "summary": "Smooth golf balls travel barely half as far; dimples trap a thin turbulent boundary layer of air that clings to the back of the ball and slashes aerodynamic drag.",
    },
    # --- Series 2: YOU / Body Paradox & What-If Survival (brain_body) ---
    {
        "pillar": "brain_body",
        "title": "Why You Literally Cannot Tickle Yourself",
        "summary": "Your cerebellum predicts the exact timing and pressure of your own hand movements milliseconds in advance, canceling out the surprise signal that triggers tickle sensations.",
    },
    {
        "pillar": "brain_body",
        "title": "Why Cold Water Tastes Completely Different From Warm Water",
        "summary": "Pure water has no flavor molecules, yet temperature-sensitive TRPM5 ion channels on your tongue dampen bitter and mineral signals when chilled, making cold water taste crisper.",
    },
    {
        "pillar": "brain_body",
        "title": "What Actually Happens If You Drink Ultra-Pure Distilled Water",
        "summary": "While one glass of distilled water is harmless, drinking only demineralized water long-term tastes flat and lacks trace electrolytes your kidneys and nerves rely on.",
    },
    {
        "pillar": "brain_body",
        "title": "Why Time Feels Faster Every Single Year You Get Older",
        "summary": "Your brain logs dense new snapshots during unfamiliar childhood moments, making memories feel huge, while predictable adult routines compress into fewer mental frames.",
    },
    {
        "pillar": "brain_body",
        "title": "Why Your Brain Cuts Your Vision Blind Every Time Your Eyes Move",
        "summary": "During rapid eye jumps called saccades, your brain temporarily pauses visual processing and backfills the timeline so you never see motion blur, creating the stopped-clock illusion.",
    },
    {
        "pillar": "brain_body",
        "title": "Why Yawning Is So Contagious Even Across Different Species",
        "summary": "Mirror neurons and social empathy circuits trigger automatic yawns when you see someone else yawn—and dogs, chimpanzees, and wolves catch yawns from humans too.",
    },
    # --- Series 3A: Guarded Places & Real-World Mysteries (mysteries) ---
    {
        "pillar": "mysteries",
        "title": "The Tiny Island That Switches Countries Every Six Months",
        "summary": "Pheasant Island sits on the river border between France and Spain and legally flips sovereignty every February and August under a 1659 peace treaty.",
    },
    {
        "pillar": "mysteries",
        "title": "What Actually Lies Two Miles Beneath Antarctica's Ice Sheet",
        "summary": "Ice-penetrating radar revealed buried mountain ranges, active volcanoes, and over 400 liquid subglacial lakes like Lake Vostok sealed from sunlight for 15 million years.",
    },
    {
        "pillar": "mysteries",
        "title": "The Arctic Doomsday Vault Protecting Humanity's Backup Seeds",
        "summary": "Buried 400 feet inside a frozen Norwegian mountain in Svalbard, the Global Seed Vault stores over 1.2 million crop seed samples at minus 18 degrees Celsius even if power fails.",
    },
    {
        "pillar": "mysteries",
        "title": "Why Planes Are Strictly Forbidden From Flying Over the Taj Mahal",
        "summary": "Strict no-fly zones over monuments like the Taj Mahal and Machu Picchu protect fragile ancient stonework from engine vibrations, acoustic shock, and jet exhaust.",
    },
    {
        "pillar": "mysteries",
        "title": "The Giant Underground Salt Cathedral Carved 600 Feet Below Colombia",
        "summary": "Miners excavated an entire functioning cathedral inside solid halite rock tunnels in Zipaquirá, complete with glowing 50-foot salt crosses and vaulted chambers.",
    },
    {
        "pillar": "mysteries",
        "title": "The 1,000-Year-Old Forest Perfectly Preserved Underwater in Kazakhstan",
        "summary": "An earthquake landslide flooded a mountain valley to form Lake Kaindy, leaving submerged spruce trunks standing upside-down with needles intact in freezing clear water.",
    },
    # --- Series 3B: Absurd Micro-History & Everyday Origins (history) ---
    {
        "pillar": "history",
        "title": "How Roman Concrete Actually Heals Its Own Cracks After 2,000 Years",
        "summary": "Ancient Roman builders hot-mixed quicklime clasts into volcanic ash mortar; when rainwater enters a crack, the lime dissolves and recrystallizes to seal the gap shut.",
    },
    {
        "pillar": "history",
        "title": "Why Medieval Castle Spiral Staircases Almost Always Curved Clockwise",
        "summary": "Clockwise upward spirals forced right-handed attackers climbing from below to hit the central stone pillar with their sword arm while defenders above swung freely.",
    },
    {
        "pillar": "history",
        "title": "How Ancient Persians Made Ice in the Middle of a Scorching Desert",
        "summary": "Domed mud-brick yakhchals used night-sky radiative cooling, thick insulated walls, and subterranean aqueducts to freeze and store solid ice all summer long in 400 BCE.",
    },
    {
        "pillar": "history",
        "title": "The Real Reason Old Sailors Wore Gold Hoop Earrings",
        "summary": "Beyond fashion, sailors wore solid gold hoops as portable funeral insurance so if they washed ashore in a foreign port, locals could melt the ring to pay for a proper burial.",
    },
    {
        "pillar": "history",
        "title": "Why Suit Jackets Still Have Useless Buttons Sewn on the Sleeves",
        "summary": "Historically called surgeon's cuffs, sleeve buttons let military officers and doctors roll up tight wool cuffs—and legend says generals added them to stop soldiers wiping noses on sleeves.",
    },
    {
        "pillar": "history",
        "title": "Why Old Sailing Ships Treated Cats as Official Crew Members",
        "summary": "Ship's cats guarded food stores and ropes from rats and earned official naval records; Unsinkable Sam famously survived three separate World War II ship sinkings.",
    },
    # --- Series 4: Smart Wild Nature & Unwritten Rules (animals) ---
    {
        "pillar": "animals",
        "title": "How Honeybees Hold Real Democratic Votes to Pick a New Home",
        "summary": "Scout bees perform waggle dances advertising candidate tree cavities; competing scouts debate with headbutt signals until a clear quorum agrees on the winning nest.",
    },
    {
        "pillar": "animals",
        "title": "The Tiny Shrimp That Snaps Louder Than a Jet Engine",
        "summary": "The pistol shrimp closes its claw so fast it creates a cavitation bubble that collapses with a 200-decibel shockwave and a microsecond flash nearly as hot as the sun's surface.",
    },
    {
        "pillar": "animals",
        "title": "Why Sea Otters Hold Hands Every Time They Fall Asleep",
        "summary": "Floating on their backs in ocean currents, sea otters wrap themselves in kelp fronds and interlock paws into floating rafts so family members never drift apart overnight.",
    },
    {
        "pillar": "animals",
        "title": "Why Wombats Are the Only Animals That Make Cube-Shaped Poop",
        "summary": "Elastic variations in the final 17 percent of a wombat's intestine squeeze dry waste into neat geometric cubes that stack on rocks as territory markers without rolling away.",
    },
    {
        "pillar": "animals",
        "title": "How Octopuses Edit Their Own Genetic Code Like Real-Life Hackers",
        "summary": "Unlike almost every other animal, cephalopods rewrite over 60 percent of their neural RNA transcripts on the fly, letting them adapt their nervous system to shifting ocean temperatures.",
    },
    {
        "pillar": "animals",
        "title": "How Albatrosses Sleep While Gliding Across Entire Oceans",
        "summary": "Wandering albatrosses lock their 11-foot wings with a shoulder tendon and surf wind shear effortlessly, resting one brain hemisphere at a time for months without touching land.",
    },
]


def _parse_iso_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _scan_one_channel(ch: dict[str, Any], max_age_days: int = 45) -> list[dict[str, Any]]:
    cid = ch.get("channel_id", "").strip()
    if not cid:
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code != 200 or "<entry>" not in r.text:
            return []
        root = ET.fromstring(r.text)
    except Exception:
        return []

    now = datetime.now(timezone.utc)
    entries: list[dict[str, Any]] = []
    for e in root.findall("a:entry", NS):
        vid = (e.findtext("yt:videoId", "", NS) or "").strip()
        title = re.sub(r"\s+", " ", (e.findtext("a:title", "", NS) or "")).strip()
        pub_raw = (e.findtext("a:published", "", NS) or "").strip()
        pub_dt = _parse_iso_dt(pub_raw)
        st = e.find("m:group/m:community/m:statistics", NS)
        views = int(st.attrib.get("views", "0")) if (st is not None and st.attrib.get("views", "").isdigit()) else 0
        if not vid or not title:
            continue
        age_days = max(0.1, (now - pub_dt).total_seconds() / 86400.0) if pub_dt else 999.0
        entries.append(
            {
                "video_id": vid,
                "title": title,
                "views": views,
                "published": pub_raw,
                "age_days": round(age_days, 1),
                "channel_id": cid,
                "channel_name": ch.get("name", ""),
                "pillar_hint": ch.get("pillar_hint", "science"),
                "format_focus": ch.get("format_focus", "shorts"),
            }
        )

    if len(entries) < 3:
        return []
    view_vals = [x["views"] for x in entries if x["views"] > 0]
    if not view_vals:
        return []
    median_v = max(1500.0, float(statistics.median(view_vals)))

    outliers: list[dict[str, Any]] = []
    for x in entries:
        if x["age_days"] > max_age_days:
            continue
        ratio = round(x["views"] / median_v, 2)
        if ratio >= 2.2 or x["views"] >= 300_000:
            x["channel_median_views"] = int(median_v)
            x["outlier_ratio"] = ratio
            x["breakout_score"] = round(min(ratio, 80.0) * math.log10(max(x["views"], 1000)), 2)
            outliers.append(x)
    return outliers


def scan_watchlist_outliers(max_age_days: int = 45) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not OUTLIER_WATCHLIST_JSON.exists():
        return [], {}
    wl = json.loads(OUTLIER_WATCHLIST_JSON.read_text(encoding="utf-8"))
    channels = wl.get("channels") or []
    all_outliers: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_scan_one_channel, ch, max_age_days) for ch in channels]
        for f in concurrent.futures.as_completed(futs):
            try:
                all_outliers.extend(f.result())
            except Exception:
                continue
    all_outliers.sort(key=lambda x: (x["breakout_score"], x["views"]), reverse=True)
    return all_outliers, wl


def _existing_titles(limit: int = 120) -> list[str]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT title FROM items ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [r["title"] for r in rows if r["title"]]
    finally:
        conn.close()


def synthesize_original_topics(
    outliers: list[dict[str, Any]],
    watchlist_meta: dict[str, Any],
    count: int = 18,
) -> list[dict[str, Any]]:
    keys = load_gemini_keys()
    if not keys or not outliers:
        return []

    top_signals = [
        {
            "title": o["title"],
            "channel": o["channel_name"],
            "format": o["format_focus"],
            "pillar_hint": o["pillar_hint"],
            "views": o["views"],
            "outlier_x": f"{o['outlier_ratio']}x",
        }
        for o in outliers[:20]
    ]
    existing = _existing_titles(100)
    patterns = watchlist_meta.get("title_patterns") or {}

    prompt = f"""You are the Head Viral Content Researcher for "StickMind Facts", a Tier-1 English stickman-animated YouTube channel (US/UK/CA/AU audiences, 5 daily Shorts + 1 daily 3-5m Long explainer).

Below are THIS WEEK'S REAL BREAKOUT YOUTUBE OUTLIERS detected across 32 peer edutainment channels (each outperforming its channel median by 2.2x to 100x+!):
{json.dumps(top_signals, ensure_ascii=False)}

PROVEN TITLE PATTERNS FROM YOUTUBE STUDIO RESEARCH:
{json.dumps(patterns, ensure_ascii=False)}

ALREADY IN OUR DATABASE (DO NOT DUPLICATE OR PARAPHRASE ANY OF THESE!):
- {chr(10).join('- ' + t for t in existing[:75])}

TASK: Generate EXACTLY {count} brand-new, 100% ORIGINAL, verified real-world factual topic ideas inspired by the CURIOSITY DNA of this week's outliers above.
STRICT RULES:
1. NEVER copy or remake the exact same subject as any outlier above — instead create ADJACENT sibling topics using the SAME viral psychology across our 3 winning series:
   - Hidden Engineering in Everyday Objects (pillar: "science")
   - YOU / Body Paradox & What-If Survival (pillar: "brain_body")
   - Absurd Real Micro-History & Guarded/Hidden Places (pillar: "history" or "mysteries")
   - Smart Wild Nature & Unwritten Animal Rules (pillar: "animals")
2. Spread evenly across all 5 exact pillars: {json.dumps(list(VALID_PILLARS))}.
3. Every topic MUST be 100% scientifically/historically TRUE, verifiable on English Wikipedia, highly visual for a stickman + real photo, and 100% YouTube Advertiser-Safe (no politics, gore, medical advice, hate, or clickbait hoaxes).
4. Write punchy curiosity English titles (34-66 chars) matching the proven Title Patterns above ('Why...', 'The Real Reason...', 'What Happens If You...', 'How [X] Actually...').

RETURN STRICT JSON ARRAY ONLY:
[
  {{
    "pillar": "science",
    "title": "Why ...",
    "summary": "2 concise sentences with verified real-world mechanism & surprising concrete detail.",
    "inspired_by": "short name of the outlier DNA pattern used"
  }}
]
"""
    for kid, api_key in keys:
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.85,
                            "topP": 0.92,
                            "maxOutputTokens": 4096,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=60,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
                    arr = json.loads(txt)
                    if isinstance(arr, list) and arr:
                        print(f"[14_outliers] Gemini synthesized {len(arr)} original ideas via {kid}/{model}", flush=True)
                        return arr
            except Exception:
                continue
    return []


def _send_telegram_summary(msg: str) -> None:
    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{bot}/sendMessage",
            json={"chat_id": chat, "text": msg[:3900], "disable_web_page_preview": True},
            timeout=15,
        )
    except Exception:
        pass


def run_harvest(
    *,
    count: int = 18,
    max_age_days: int = 45,
    seed_curated: bool = False,
    evaluate: bool = True,
    notify: bool = False,
) -> dict[str, Any]:
    inserted_curated = 0
    if seed_curated:
        for item in CURATED_OUTLIER_SEEDS:
            ok, _ = insert_item(
                source="studio_research_seed",
                pillar=item["pillar"],
                title=item["title"],
                summary=item["summary"],
                lang="en",
                popularity=980_000,
            )
            if ok:
                inserted_curated += 1
        print(f"[14_outliers] Curated Studio Research seeds inserted: {inserted_curated}/{len(CURATED_OUTLIER_SEEDS)}", flush=True)

    outliers, wl_meta = scan_watchlist_outliers(max_age_days=max_age_days)
    print(f"[14_outliers] Scanned {len(wl_meta.get('channels') or [])} watchlist channels -> {len(outliers)} live outliers detected (0 API units!)", flush=True)

    synthesized = synthesize_original_topics(outliers, wl_meta, count=count) if count > 0 else []
    inserted_ai: list[dict[str, Any]] = []
    skipped_dups = 0
    for it in synthesized:
        p = str(it.get("pillar", "")).strip().lower()
        if p not in VALID_PILLARS:
            p = "science"
        title = str(it.get("title", "")).strip()
        summary = str(it.get("summary", "")).strip()
        if not title:
            continue
        ok, res = insert_item(
            source="weekly_outlier_radar",
            pillar=p,
            title=title,
            summary=summary,
            lang="en",
            popularity=965_000,
        )
        if ok:
            inserted_ai.append({"id": res, "pillar": p, "title": title, "inspired_by": it.get("inspired_by", "")})
        else:
            skipped_dups += 1

    export_git_registries()

    eval_summary: dict[str, Any] = {}
    if evaluate and (inserted_curated + len(inserted_ai)) > 0:
        from scripts import __name__ as _pkg  # noqa: F401
        import importlib

        eval_mod = importlib.import_module("scripts.02_evaluate_topics")
        eval_summary = eval_mod.run_evaluate(limit=max(25, inserted_curated + len(inserted_ai) + 5))

    report = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "channels_scanned": len(wl_meta.get("channels") or []),
        "outliers_detected": len(outliers),
        "top_live_outliers": outliers[:15],
        "curated_inserted": inserted_curated,
        "ai_synthesized_inserted": len(inserted_ai),
        "skipped_duplicates": skipped_dups,
        "new_topics": inserted_ai,
        "eval_summary": eval_summary,
    }
    WEEKLY_OUTLIERS_REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if notify:
        top3 = "\n".join(
            f"• [{o['outlier_ratio']}x | {o['views']:,}v] {o['channel_name']}: {o['title']}"
            for o in outliers[:5]
        )
        msg = (
            f"📡 StickMind Weekly Outlier Radar\n"
            f"Scanned: {report['channels_scanned']} channels | Detected: {len(outliers)} outliers (0 API units)\n"
            f"Added: +{inserted_curated + len(inserted_ai)} original topics (Gold: {eval_summary.get('viral_gold', 0)})\n\n"
            f"🔥 Top Breakouts This Week:\n{top3}"
        )
        _send_telegram_summary(msg)

    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Weekly Zero-Quota YouTube Outlier Radar & Idea Harvester")
    ap.add_argument("--count", type=int, default=18, help="Number of AI-synthesized original ideas to harvest")
    ap.add_argument("--max-age-days", type=int, default=45, help="Max age in days for RSS outlier detection")
    ap.add_argument("--seed-curated", action="store_true", help="Also insert the 30 curated Studio Research seed topics")
    ap.add_argument("--no-eval", action="store_true", help="Skip running 02_evaluate_topics immediately")
    ap.add_argument("--notify", action="store_true", help="Send weekly radar summary to Telegram")
    args = ap.parse_args()
    res = run_harvest(
        count=args.count,
        max_age_days=args.max_age_days,
        seed_curated=args.seed_curated,
        evaluate=not args.no_eval,
        notify=args.notify,
    )
    print(json.dumps(
        {
            "stage": "14_harvest_weekly_outliers",
            "channels_scanned": res["channels_scanned"],
            "outliers_detected": res["outliers_detected"],
            "curated_inserted": res["curated_inserted"],
            "ai_synthesized_inserted": res["ai_synthesized_inserted"],
            "skipped_duplicates": res["skipped_duplicates"],
            "eval_summary": {k: v for k, v in (res.get("eval_summary") or {}).items() if k != "top_items"},
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
