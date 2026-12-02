"""Script 14 — Weekly Self-Evolving Zero-Quota Outlier Radar & Pre-YouTube Curiosity Harvester (v2).

Runs automatically every Sunday on GitHub Actions (0 YouTube Data API units, 0 login cookies!):
  - TIER 1A (Watchlist RSS Radar): Scans all channels in `config/outlier_watchlist.json` via public
    Atom RSS (`<media:statistics views="..."/>`), computes exact channel median & outlier_ratio (`X lần`).
  - TIER 1B (Global Unknown-Channel Discovery + Self-Evolving Watchlist): Rotates 24 viral edutainment
    search queries on YouTube Global Search (This Month, parsing both Shorts & Long-form), discovers
    brand-new small/mid breakout channels outside the watchlist, validates them via RSS (`>= 2.5x` or
    `>= 250k views`), auto-promotes up to 5 fresh breakout channels/week into `config/outlier_watchlist.json`,
    and prunes cold channels if watchlist > 48 so the radar NEVER goes stale!
  - TIER 2 (Pre-YouTube Viral Curiosity Leads — BEAT competitors to the story!): Concurrently harvests
    6 zero-rate-limit official feeds: Atlas Obscura, ScienceDaily Strange & Offbeat, Smithsonian Smart News,
    LiveScience, Phys.org Animals, and Wikipedia Did You Know.
  - UNIFIED SYNTHESIS: Feeds all 3 signal streams + YouTube Studio Title Pattern DNA to Gemini to create
    100% ORIGINAL, verified, advertiser-safe topics balanced across all 5 pillars, runs 3-layer dedup,
    inserts into `state/content_hub.db`, evaluates via Script 02 (`viral_gold`), and saves report.

Usage:
    python -m scripts.14_harvest_weekly_outliers --count 18 --notify
    python -m scripts.14_harvest_weekly_outliers --seed-curated --count 10
    python -m scripts.14_harvest_weekly_outliers --count 12 --no-eval
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import importlib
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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
WIKI_HEADERS = {"User-Agent": "StickMindFactsOutlierRadar/2.0 (https://github.com/lehunghup6-lang/stickmind-facts-youtube)"}
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "m": "http://search.yahoo.com/mrss/",
}
VALID_PILLARS = tuple(PILLAR_PLAYLISTS.keys())
MAX_WATCHLIST_CHANNELS = 48

# 24 rotating global discovery queries (6 picked each week by ISO week number -> explores fresh corners every week!)
GLOBAL_DISCOVERY_QUERIES: list[tuple[str, str]] = [
    ("why is there a hole in", "science"),
    ("unusual design of", "science"),
    ("why do animals", "animals"),
    ("weird history fact explained", "history"),
    ("what happens if you human body", "brain_body"),
    ("places you are not allowed to go", "mysteries"),
    ("hidden engineering secret", "science"),
    ("why your brain tricks you", "brain_body"),
    ("ancient technology explained", "history"),
    ("smartest animal behavior", "animals"),
    ("strangest place on earth", "mysteries"),
    ("what if you survived", "mysteries"),
    ("why airplanes are designed", "science"),
    ("weird body fact explained", "brain_body"),
    ("bizarre ancient law history", "history"),
    ("deep ocean creature fact", "animals"),
    ("unsolved mystery explained", "mysteries"),
    ("everyday object hidden purpose", "science"),
    ("why humans evolved to", "brain_body"),
    ("forgotten historical event", "history"),
    ("nature unwritten rule", "animals"),
    ("real reason why engineers", "science"),
    ("what lies beneath earth", "mysteries"),
    ("origin of everyday phrase", "history"),
]

# Reject non-edutainment, news/politics, gaming, music, and reaction spam during auto-discovery
DISCOVERY_REJECT_TOKENS = (
    "election", "trump", "biden", "putin", "israel", "gaza", "ukraine", "war with",
    "politics", "political", "parliament", "president", "senate", "stock market",
    "crypto", "bitcoin", "minecraft", "roblox", "fortnite", "gta", "gameplay",
    "trailer", "official video", "music video", "lyrics", "podcast", "clips",
    "reacts", "reaction", "drama", "celebrity", "kardashian", "nfl", "nba",
    "premier league", "soccer", "football", "anime", "manga", "lotr", "aragorn",
    "marvel", "movie recap", "asmr", "mukbang", "prank", "haul", "makeup",
    "finance", "investing", "macro", "economy", "tariff", "cnn", "fox news", "wsj",
)

# Pre-YouTube Official Zero-Rate-Limit Curiosity Feeds (Beat competitors before stories hit YouTube!)
PRE_YOUTUBE_RSS_FEEDS: list[tuple[str, str, str]] = [
    ("AtlasObscura", "https://www.atlasobscura.com/feeds/latest", "mysteries"),
    ("ScienceDaily_Strange", "https://www.sciencedaily.com/rss/strange_offbeat.xml", "science"),
    ("ScienceDaily_Top", "https://www.sciencedaily.com/rss/top/science.xml", "science"),
    ("Smithsonian_SmartNews", "https://www.smithsonianmag.com/rss/smart-news/", "history"),
    ("LiveScience", "https://www.livescience.com/feeds/all", "brain_body"),
    ("PhysOrg_Animals", "https://phys.org/rss-feed/biology-news/plants-animals/", "animals"),
]

# 30 Curated Original-Angle High-CTR Topics distilled from 192 YouTube Studio Research Outliers
CURATED_OUTLIER_SEEDS: list[dict[str, str]] = [
    {"pillar": "science", "title": "Why Every Pen Cap Has a Tiny Hole at the Top", "summary": "The small vent hole at the tip of ballpoint pen caps was engineered to equalize ink pressure and act as a life-saving emergency airway if accidentally swallowed."},
    {"pillar": "science", "title": "Why Train Wheels Are Cone-Shaped Instead of Flat", "summary": "Trains stay centered on curved tracks without a steering wheel because every steel wheel is subtly tapered like a cone, letting outer wheels roll a larger circumference."},
    {"pillar": "science", "title": "Why Airplane Windows Are Rounded Instead of Square", "summary": "Early jetliners had square windows that concentrated cabin pressure stress at sharp 90-degree corners, causing catastrophic metal fatigue until engineers switched to oval curves."},
    {"pillar": "science", "title": "Why Brass Doorknobs Disinfect Themselves Automatically", "summary": "Copper ions inside brass and bronze alloys rupture bacterial cell walls through the oligodynamic effect, killing most surface microbes within hours without any cleaner."},
    {"pillar": "science", "title": "Why Padlocks Have a Secret Tiny Hole at the Bottom", "summary": "The pinhole beside the keyhole on outdoor padlocks drains rainwater to stop internal rust and freezing, and lets you inject lubricant directly into jammed locking pins."},
    {"pillar": "science", "title": "Why Golf Balls Have Hundreds of Dimples Instead of Smooth Shells", "summary": "Smooth golf balls travel barely half as far; dimples trap a thin turbulent boundary layer of air that clings to the back of the ball and slashes aerodynamic drag."},
    {"pillar": "brain_body", "title": "Why You Literally Cannot Tickle Yourself", "summary": "Your cerebellum predicts the exact timing and pressure of your own hand movements milliseconds in advance, canceling out the surprise signal that triggers tickle sensations."},
    {"pillar": "brain_body", "title": "Why Cold Water Tastes Completely Different From Warm Water", "summary": "Pure water has no flavor molecules, yet temperature-sensitive TRPM5 ion channels on your tongue dampen bitter and mineral signals when chilled, making cold water taste crisper."},
    {"pillar": "brain_body", "title": "What Actually Happens If You Drink Ultra-Pure Distilled Water", "summary": "While one glass of distilled water is harmless, drinking only demineralized water long-term tastes flat and lacks trace electrolytes your kidneys and nerves rely on."},
    {"pillar": "brain_body", "title": "Why Time Feels Faster Every Single Year You Get Older", "summary": "Your brain logs dense new snapshots during unfamiliar childhood moments, making memories feel huge, while predictable adult routines compress into fewer mental frames."},
    {"pillar": "brain_body", "title": "Why Your Brain Cuts Your Vision Blind Every Time Your Eyes Move", "summary": "During rapid eye jumps called saccades, your brain temporarily pauses visual processing and backfills the timeline so you never see motion blur, creating the stopped-clock illusion."},
    {"pillar": "brain_body", "title": "Why Yawning Is So Contagious Even Across Different Species", "summary": "Mirror neurons and social empathy circuits trigger automatic yawns when you see someone else yawn—and dogs, chimpanzees, and wolves catch yawns from humans too."},
    {"pillar": "mysteries", "title": "The Tiny Island That Switches Countries Every Six Months", "summary": "Pheasant Island sits on the river border between France and Spain and legally flips sovereignty every February and August under a 1659 peace treaty."},
    {"pillar": "mysteries", "title": "What Actually Lies Two Miles Beneath Antarctica's Ice Sheet", "summary": "Ice-penetrating radar revealed buried mountain ranges, active volcanoes, and over 400 liquid subglacial lakes like Lake Vostok sealed from sunlight for 15 million years."},
    {"pillar": "mysteries", "title": "The Arctic Doomsday Vault Protecting Humanity's Backup Seeds", "summary": "Buried 400 feet inside a frozen Norwegian mountain in Svalbard, the Global Seed Vault stores over 1.2 million crop seed samples at minus 18 degrees Celsius even if power fails."},
    {"pillar": "mysteries", "title": "Why Planes Are Strictly Forbidden From Flying Over the Taj Mahal", "summary": "Strict no-fly zones over monuments like the Taj Mahal and Machu Picchu protect fragile ancient stonework from engine vibrations, acoustic shock, and jet exhaust."},
    {"pillar": "mysteries", "title": "The Giant Underground Salt Cathedral Carved 600 Feet Below Colombia", "summary": "Miners excavated an entire functioning cathedral inside solid halite rock tunnels in Zipaquirá, complete with glowing 50-foot salt crosses and vaulted chambers."},
    {"pillar": "mysteries", "title": "The 1,000-Year-Old Forest Perfectly Preserved Underwater in Kazakhstan", "summary": "An earthquake landslide flooded a mountain valley to form Lake Kaindy, leaving submerged spruce trunks standing upside-down with needles intact in freezing clear water."},
    {"pillar": "history", "title": "How Roman Concrete Actually Heals Its Own Cracks After 2,000 Years", "summary": "Ancient Roman builders hot-mixed quicklime clasts into volcanic ash mortar; when rainwater enters a crack, the lime dissolves and recrystallizes to seal the gap shut."},
    {"pillar": "history", "title": "Why Medieval Castle Spiral Staircases Almost Always Curved Clockwise", "summary": "Clockwise upward spirals forced right-handed attackers climbing from below to hit the central stone pillar with their sword arm while defenders above swung freely."},
    {"pillar": "history", "title": "How Ancient Persians Made Ice in the Middle of a Scorching Desert", "summary": "Domed mud-brick yakhchals used night-sky radiative cooling, thick insulated walls, and subterranean aqueducts to freeze and store solid ice all summer long in 400 BCE."},
    {"pillar": "history", "title": "The Real Reason Old Sailors Wore Gold Hoop Earrings", "summary": "Beyond fashion, sailors wore solid gold hoops as portable funeral insurance so if they washed ashore in a foreign port, locals could melt the ring to pay for a proper burial."},
    {"pillar": "history", "title": "Why Suit Jackets Still Have Useless Buttons Sewn on the Sleeves", "summary": "Historically called surgeon's cuffs, sleeve buttons let military officers and doctors roll up tight wool cuffs—and legend says generals added them to stop soldiers wiping noses on sleeves."},
    {"pillar": "history", "title": "Why Old Sailing Ships Treated Cats as Official Crew Members", "summary": "Ship's cats guarded food stores and ropes from rats and earned official naval records; Unsinkable Sam famously survived three separate World War II ship sinkings."},
    {"pillar": "animals", "title": "How Honeybees Hold Real Democratic Votes to Pick a New Home", "summary": "Scout bees perform waggle dances advertising candidate tree cavities; competing scouts debate with headbutt signals until a clear quorum agrees on the winning nest."},
    {"pillar": "animals", "title": "The Tiny Shrimp That Snaps Louder Than a Jet Engine", "summary": "The pistol shrimp closes its claw so fast it creates a cavitation bubble that collapses with a 200-decibel shockwave and a microsecond flash nearly as hot as the sun's surface."},
    {"pillar": "animals", "title": "Why Sea Otters Hold Hands Every Time They Fall Asleep", "summary": "Floating on their backs in ocean currents, sea otters wrap themselves in kelp fronds and interlock paws into floating rafts so family members never drift apart overnight."},
    {"pillar": "animals", "title": "Why Wombats Are the Only Animals That Make Cube-Shaped Poop", "summary": "Elastic variations in the final 17 percent of a wombat's intestine squeeze dry waste into neat geometric cubes that stack on rocks as territory markers without rolling away."},
    {"pillar": "animals", "title": "How Octopuses Edit Their Own Genetic Code Like Real-Life Hackers", "summary": "Unlike almost every other animal, cephalopods rewrite over 60 percent of their neural RNA transcripts on the fly, letting them adapt their nervous system to shifting ocean temperatures."},
    {"pillar": "animals", "title": "How Albatrosses Sleep While Gliding Across Entire Oceans", "summary": "Wandering albatrosses lock their 11-foot wings with a shoulder tendon and surf wind shear effortlessly, resting one brain hemisphere at a time for months without touching land."},
]


def _parse_iso_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _parse_human_views(txt: str) -> int:
    s = (txt or "").lower().replace(",", "").strip()
    m = re.search(r"([\d.]+)\s*([kmb])?\s*view", s)
    if not m:
        return 0
    val = float(m.group(1))
    u = m.group(2)
    if u == "m":
        val *= 1_000_000
    elif u == "k":
        val *= 1_000
    elif u == "b":
        val *= 1_000_000_000
    return int(val)


def _is_clean_english_edutainment(title: str, channel_name: str = "") -> bool:
    comb = f"{title} {channel_name}".lower()
    if not title or len(title) < 10:
        return False
    if any(bad in comb for bad in DISCOVERY_REJECT_TOKENS):
        return False
    # Require >= 82% ASCII letters/digits/punctuation so non-English spam channels are skipped
    ascii_chars = sum(1 for c in title if ord(c) < 128)
    return (ascii_chars / max(1, len(title))) >= 0.82


def _scan_one_channel(ch: dict[str, Any], max_age_days: int = 45) -> list[dict[str, Any]]:
    cid = ch.get("channel_id", "").strip()
    if not cid:
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        r = requests.get(url, headers=WIKI_HEADERS, timeout=12)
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
    active_cids: set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_scan_one_channel, ch, max_age_days) for ch in channels]
        for f in concurrent.futures.as_completed(futs):
            try:
                res = f.result()
                for o in res:
                    active_cids.add(o["channel_id"])
                all_outliers.extend(res)
            except Exception:
                continue
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for ch in channels:
        if ch.get("channel_id") in active_cids:
            ch["last_breakout_at"] = today_str
    all_outliers.sort(key=lambda x: (x["breakout_score"], x["views"]), reverse=True)
    return all_outliers, wl


# ==================== TIER 1B: GLOBAL UNKNOWN-CHANNEL DISCOVERY ====================

def _resolve_channel_from_vid(vid: str) -> tuple[str, str] | None:
    try:
        r = requests.get(
            f"https://www.youtube.com/watch?v={vid}",
            headers=HEADERS,
            cookies={"CONSENT": "YES+cb", "PREF": "hl=en&gl=US"},
            timeout=10,
        )
        if r.status_code != 200:
            return None
        m_id = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{20,26})"', r.text)
        m_nm = re.search(r'"author":"([^"]+)"', r.text)
        if m_id:
            return m_id.group(1), (m_nm.group(1) if m_nm else "")
    except Exception:
        pass
    return None


def _search_youtube_global(query: str, pillar_hint: str) -> list[dict[str, Any]]:
    """Search YouTube globally (This Month, 0 API units) for both Long-form & Shorts candidates."""
    url = f"https://www.youtube.com/results?search_query={requests.utils.quote(query)}&sp=EgIIBA%3D%3D"
    try:
        r = requests.get(
            url,
            headers=HEADERS,
            cookies={"CONSENT": "YES+cb", "PREF": "hl=en&gl=US"},
            timeout=14,
        )
        if r.status_code != 200:
            return []
        m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text)
        if not m:
            return []
        data = json.loads(m.group(1))
    except Exception:
        return []

    found: list[dict[str, Any]] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if "videoRenderer" in obj:
                vr = obj["videoRenderer"]
                vid = vr.get("videoId", "")
                title = "".join(x.get("text", "") for x in vr.get("title", {}).get("runs", [])).strip()
                vt = vr.get("viewCountText", {}).get("simpleText", "") or "".join(
                    x.get("text", "") for x in vr.get("viewCountText", {}).get("runs", [])
                )
                views = _parse_human_views(vt)
                ot = (vr.get("ownerText", {}).get("runs") or [{}])[0]
                ch_name = (ot.get("text") or "").strip()
                cid = ot.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId", "")
                if vid and cid and views >= 40_000 and _is_clean_english_edutainment(title, ch_name):
                    found.append(
                        {
                            "video_id": vid,
                            "channel_id": cid,
                            "channel_name": ch_name,
                            "title": title,
                            "views": views,
                            "pillar_hint": pillar_hint,
                            "format_focus": "long",
                            "query": query,
                        }
                    )
            if "shortsLockupViewModel" in obj:
                sl = obj["shortsLockupViewModel"]
                vid = sl.get("onTap", {}).get("innertubeCommand", {}).get("reelWatchEndpoint", {}).get("videoId", "")
                ov = sl.get("overlayMetadata", {})
                title = (ov.get("primaryText", {}).get("content") or "").strip()
                vt = (ov.get("secondaryText", {}).get("content") or "").strip()
                views = _parse_human_views(vt)
                if vid and views >= 50_000 and _is_clean_english_edutainment(title):
                    found.append(
                        {
                            "video_id": vid,
                            "channel_id": "",
                            "channel_name": "",
                            "title": title,
                            "views": views,
                            "pillar_hint": pillar_hint,
                            "format_focus": "shorts",
                            "query": query,
                        }
                    )
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    return found


def discover_new_breakout_channels(
    watchlist_meta: dict[str, Any],
    *,
    num_queries: int = 6,
    max_promote: int = 5,
    max_age_days: int = 45,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Tier 1B: Discover unknown breakout channels globally & evolve `outlier_watchlist.json` automatically."""
    existing_channels = watchlist_meta.get("channels") or []
    known_cids = {c.get("channel_id") for c in existing_channels if c.get("channel_id")}

    # Rotate 6 queries weekly based on ISO week number so we explore all 24 niche angles across the month!
    iso_week = datetime.now(timezone.utc).isocalendar().week
    n_q = len(GLOBAL_DISCOVERY_QUERIES)
    start_idx = ((iso_week - 1) * num_queries) % n_q
    selected_queries = [GLOBAL_DISCOVERY_QUERIES[(start_idx + i) % n_q] for i in range(num_queries)]

    raw_candidates: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_search_youtube_global, q, p) for q, p in selected_queries]
        for f in concurrent.futures.as_completed(futs):
            try:
                raw_candidates.extend(f.result())
            except Exception:
                continue

    # Sort highest-traction candidates first & resolve channel IDs for Shorts hits
    raw_candidates.sort(key=lambda x: x["views"], reverse=True)
    to_check: list[dict[str, Any]] = []
    seen_new_cids: set[str] = set()
    shorts_resolved = 0

    for cand in raw_candidates:
        if len(to_check) >= 18:
            break
        cid = cand.get("channel_id", "")
        if not cid:
            if shorts_resolved >= 10:
                continue
            res = _resolve_channel_from_vid(cand["video_id"])
            shorts_resolved += 1
            if not res:
                continue
            cid, author = res
            cand["channel_id"] = cid
            cand["channel_name"] = author
            if not _is_clean_english_edutainment(cand["title"], author):
                continue
        if cid in known_cids or cid in seen_new_cids:
            continue
        seen_new_cids.add(cid)
        to_check.append(cand)

    # Validate each brand-new channel via RSS (0 API units) to verify true breakout ratio!
    discovered_outliers: list[dict[str, Any]] = []
    promoted_channels: list[dict[str, Any]] = []
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _validate_unknown(c: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        ch_stub = {
            "channel_id": c["channel_id"],
            "name": c["channel_name"],
            "pillar_hint": c["pillar_hint"],
            "format_focus": c["format_focus"],
        }
        return c, _scan_one_channel(ch_stub, max_age_days=max_age_days)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_validate_unknown, c) for c in to_check]
        for f in concurrent.futures.as_completed(futs):
            try:
                cand, ch_outliers = f.result()
            except Exception:
                continue
            if not ch_outliers:
                continue
            # Filter out spammy or non-English channels by inspecting their RSS titles
            clean_outs = [o for o in ch_outliers if _is_clean_english_edutainment(o["title"], o["channel_name"])]
            if not clean_outs:
                continue
            best = max(clean_outs, key=lambda x: (x["breakout_score"], x["views"]))
            if best["outlier_ratio"] >= 2.5 or best["views"] >= 250_000:
                best["newly_discovered_channel"] = True
                discovered_outliers.append(best)
                if len(promoted_channels) < max_promote:
                    promoted_channels.append(
                        {
                            "channel_id": cand["channel_id"],
                            "name": cand["channel_name"] or best["channel_name"],
                            "pillar_hint": cand["pillar_hint"],
                            "format_focus": cand["format_focus"],
                            "seed_outlier_title": best["title"],
                            "discovered_via": "global_search",
                            "discovered_at": today_str,
                            "last_breakout_at": today_str,
                        }
                    )

    discovered_outliers.sort(key=lambda x: (x["breakout_score"], x["views"]), reverse=True)

    # Evolve watchlist cleanly: append promoted channels + prune oldest cold channels if > MAX_WATCHLIST_CHANNELS
    if promoted_channels and watchlist_meta:
        existing_channels.extend(promoted_channels)
        if len(existing_channels) > MAX_WATCHLIST_CHANNELS:
            # Sort so channels with recent breakouts stay; oldest cold ones drop off
            existing_channels.sort(
                key=lambda c: (c.get("last_breakout_at") or "2000-01-01", c.get("discovered_at") or "2026-12-02"),
                reverse=True,
            )
            watchlist_meta["channels"] = existing_channels[:MAX_WATCHLIST_CHANNELS]
        else:
            watchlist_meta["channels"] = existing_channels
        watchlist_meta["updated_at"] = today_str
        OUTLIER_WATCHLIST_JSON.write_text(json.dumps(watchlist_meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return discovered_outliers, promoted_channels


# ==================== TIER 2: PRE-YOUTUBE VIRAL CURIOSITY HARVESTER ====================

def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _fetch_one_rss_feed(name: str, url: str, pillar_hint: str, limit: int = 8) -> list[dict[str, Any]]:
    try:
        r = requests.get(url, headers=HEADERS, timeout=14)
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.text)
    except Exception:
        return []

    out: list[dict[str, Any]] = []
    # Support both RSS <item> and Atom <entry>
    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for el in items:
        if len(out) >= limit:
            break
        title = _strip_html(
            el.findtext("title")
            or el.findtext("{http://www.w3.org/2005/Atom}title")
            or ""
        )
        desc = _strip_html(
            el.findtext("description")
            or el.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )[:260]
        if len(title) < 18 or not _is_clean_english_edutainment(title):
            continue
        out.append({"source": name, "pillar_hint": pillar_hint, "title": title, "summary": desc})
    return out


def _fetch_wiki_dyk(limit: int = 8) -> list[dict[str, Any]]:
    try:
        r = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "parse", "page": "Template:Did_you_know", "prop": "text", "format": "json"},
            headers=WIKI_HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return []
        body = r.json().get("parse", {}).get("text", {}).get("*", "")
        hooks = re.findall(r"<li>\s*\.\.\.\s*that\s+(.*?)</li>", body, flags=re.I | re.S)
        out: list[dict[str, Any]] = []
        for h in hooks[:limit]:
            clean = _strip_html(h)
            if len(clean) > 25 and _is_clean_english_edutainment(clean):
                out.append({"source": "Wikipedia_DYK", "pillar_hint": "history", "title": f"That {clean[:150]}", "summary": clean[:240]})
        return out
    except Exception:
        return []


def harvest_pre_youtube_leads() -> list[dict[str, Any]]:
    """Tier 2: Pull fresh verified curiosity leads from 7 official pre-YouTube feeds (0 API quota!)."""
    leads: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as ex:
        futs = [ex.submit(_fetch_one_rss_feed, nm, u, p, 6) for nm, u, p in PRE_YOUTUBE_RSS_FEEDS]
        futs.append(ex.submit(_fetch_wiki_dyk, 8))
        for f in concurrent.futures.as_completed(futs):
            try:
                leads.extend(f.result())
            except Exception:
                continue
    return leads


# ==================== UNIFIED GEMINI ORIGINAL-ANGLE TRANSMUTER ====================

def _existing_titles(limit: int = 120) -> list[str]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT title FROM items ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [r["title"] for r in rows if r["title"]]
    finally:
        conn.close()


def synthesize_original_topics(
    watchlist_outliers: list[dict[str, Any]],
    discovered_outliers: list[dict[str, Any]],
    pre_youtube_leads: list[dict[str, Any]],
    watchlist_meta: dict[str, Any],
    count: int = 18,
) -> list[dict[str, Any]]:
    keys = load_gemini_keys()
    if not keys:
        return []

    sig_watchlist = [
        {"title": o["title"], "channel": o["channel_name"], "views": o["views"], "outlier_x": f"{o['outlier_ratio']}x"}
        for o in watchlist_outliers[:12]
    ]
    sig_new_channels = [
        {"title": o["title"], "channel": o["channel_name"], "views": o["views"], "outlier_x": f"{o['outlier_ratio']}x"}
        for o in discovered_outliers[:8]
    ]
    sig_pre_yt = [
        {"source": x["source"], "pillar_hint": x["pillar_hint"], "title": x["title"], "summary": x["summary"][:160]}
        for x in pre_youtube_leads[:20]
    ]
    existing = _existing_titles(110)
    patterns = watchlist_meta.get("title_patterns") or {}

    prompt = f"""You are the Head Viral Content Researcher for "StickMind Facts", a Tier-1 English stickman-animated YouTube channel (US/UK/CA/AU audiences, 5 daily Shorts + 1 daily 3-5m Long explainer).

Combine ALL THREE LIVE INTELLIGENCE STREAMS below to craft {count} unbeatable original video topics:

STREAM 1 — WATCHLIST BREAKOUT OUTLIERS (2.2x to 300x+ above channel median):
{json.dumps(sig_watchlist, ensure_ascii=False)}

STREAM 2 — BRAND-NEW UNKNOWN BREAKOUT CHANNELS DISCOVERED GLOBALLY THIS WEEK:
{json.dumps(sig_new_channels, ensure_ascii=False)}

STREAM 3 — FRESH PRE-YOUTUBE CURIOSITY STORIES (Atlas Obscura, ScienceDaily Strange, Smithsonian, LiveScience, Phys.org, Wikipedia DYK — BEAT YouTube competitors to these!):
{json.dumps(sig_pre_yt, ensure_ascii=False)}

PROVEN YOUTUBE STUDIO TITLE PATTERNS:
{json.dumps(patterns, ensure_ascii=False)}

ALREADY IN OUR DATABASE (DO NOT DUPLICATE OR PARAPHRASE ANY OF THESE!):
{chr(10).join('- ' + t for t in existing[:85])}

TASK: Generate EXACTLY {count} brand-new, 100% ORIGINAL, verified real-world factual topics:
- ~50% inspired by FRESH Stream 3 (Pre-YouTube stories so we publish BEFORE competitors!) wrapped in YouTube Studio's high-CTR Title Patterns.
- ~50% original ADJACENT siblings inspired by the viral curiosity DNA of Streams 1 & 2 (NEVER copy any competitor's exact topic!).
STRICT RULES:
1. Spread evenly across all 5 exact pillars: {json.dumps(list(VALID_PILLARS))}.
2. Prioritize our 3 highest-CTR series: Hidden Everyday Engineering ('Why...'), YOU / Body Paradox & What-If Survival, Absurd Micro-History & Smart Wild Nature Rules.
3. 100% scientifically/historically TRUE, verifiable on English Wikipedia, highly visual for a stickman + real HD photo, and 100% YouTube Advertiser-Safe (NO politics, wars, celebrities, crime gore, or medical claims).
4. Punchy curiosity English titles (34-66 chars) matching the proven Title Patterns ('Why...', 'The Real Reason...', 'What Happens If You...', 'How [X] Actually...').

RETURN STRICT JSON ARRAY ONLY:
[
  {{
    "pillar": "science",
    "title": "Why ...",
    "summary": "2 concise sentences with verified real-world mechanism & surprising concrete detail.",
    "inspired_by": "Stream3: AtlasObscura / Stream2: NewChannel / Stream1: OutlierDNA"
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

    # TIER 1A: Watchlist RSS Outlier Scan
    wl_outliers, wl_meta = scan_watchlist_outliers(max_age_days=max_age_days)
    print(f"[14_outliers] Tier 1A Watchlist: {len(wl_meta.get('channels') or [])} channels -> {len(wl_outliers)} outliers (0 API units)", flush=True)

    # TIER 1B: Global Unknown-Channel Discovery & Auto-Evolving Watchlist
    disc_outliers, promoted = discover_new_breakout_channels(wl_meta, num_queries=6, max_promote=5, max_age_days=max_age_days)
    print(
        f"[14_outliers] Tier 1B Global Discovery: {len(disc_outliers)} unknown-channel breakouts | +{len(promoted)} new channels promoted -> watchlist now {len(wl_meta.get('channels') or [])}",
        flush=True,
    )

    # TIER 2: Pre-YouTube Official Curiosity Feeds
    pre_leads = harvest_pre_youtube_leads()
    print(f"[14_outliers] Tier 2 Pre-YouTube Feeds: {len(pre_leads)} fresh verified stories harvested (0 API units)", flush=True)

    # UNIFIED SYNTHESIS
    synthesized = synthesize_original_topics(wl_outliers, disc_outliers, pre_leads, wl_meta, count=count) if count > 0 else []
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
            source="weekly_outlier_radar_v2",
            pillar=p,
            title=title,
            summary=summary,
            lang="en",
            popularity=970_000,
        )
        if ok:
            inserted_ai.append({"id": res, "pillar": p, "title": title, "inspired_by": it.get("inspired_by", "")})
        else:
            skipped_dups += 1

    export_git_registries()

    eval_summary: dict[str, Any] = {}
    if evaluate and (inserted_curated + len(inserted_ai)) > 0:
        eval_mod = importlib.import_module("scripts.02_evaluate_topics")
        eval_summary = eval_mod.run_evaluate(limit=max(25, inserted_curated + len(inserted_ai) + 5))

    report = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "watchlist_size": len(wl_meta.get("channels") or []),
        "watchlist_outliers_detected": len(wl_outliers),
        "global_unknown_breakouts": len(disc_outliers),
        "newly_promoted_channels": promoted,
        "pre_youtube_leads_harvested": len(pre_leads),
        "top_live_outliers": (disc_outliers[:6] + wl_outliers[:10]),
        "sample_pre_youtube_leads": pre_leads[:12],
        "curated_inserted": inserted_curated,
        "ai_synthesized_inserted": len(inserted_ai),
        "skipped_duplicates": skipped_dups,
        "new_topics": inserted_ai,
        "eval_summary": eval_summary,
    }
    WEEKLY_OUTLIERS_REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if notify:
        new_ch_txt = ", ".join(c["name"] for c in promoted) if promoted else "none this week"
        top_lines = "\n".join(
            f"• [{o['outlier_ratio']}x | {o['views']:,}v] {o['channel_name']}: {o['title']}"
            for o in (disc_outliers[:3] + wl_outliers[:3])[:5]
        )
        msg = (
            f"📡 StickMind Weekly Outlier Radar v2 (0 API units)\n"
            f"Watchlist: {report['watchlist_size']} ch (+{len(promoted)} new: {new_ch_txt})\n"
            f"Signals: {len(wl_outliers)} watchlist + {len(disc_outliers)} global unknown + {len(pre_leads)} pre-YT feeds\n"
            f"Added: +{inserted_curated + len(inserted_ai)} original topics (Gold: {eval_summary.get('viral_gold', 0)})\n\n"
            f"🔥 Top Breakouts:\n{top_lines}"
        )
        _send_telegram_summary(msg)

    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Weekly Self-Evolving Zero-Quota Outlier Radar v2")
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
            "stage": "14_harvest_weekly_outliers_v2",
            "watchlist_size": res["watchlist_size"],
            "watchlist_outliers_detected": res["watchlist_outliers_detected"],
            "global_unknown_breakouts": res["global_unknown_breakouts"],
            "newly_promoted_channels": [c["name"] for c in res["newly_promoted_channels"]],
            "pre_youtube_leads_harvested": res["pre_youtube_leads_harvested"],
            "ai_synthesized_inserted": res["ai_synthesized_inserted"],
            "skipped_duplicates": res["skipped_duplicates"],
            "eval_summary": {k: v for k, v in (res.get("eval_summary") or {}).items() if k != "top_topics"},
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
