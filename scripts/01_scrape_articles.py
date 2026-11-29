"""Script 01 — Cào Bài & Nạp Kho Ý Tưởng Đa Nguồn (Standalone CLI).

Sources:
  1. Evergreen Global English Viral Classics (50 battle-tested topics across 5 pillars)
  2. Curated `data/khoahocfull_curated.json` (Top 1,000 high-view safe gems from user's 112k Sheet)
  3. Live English Wikipedia "Did You Know?" API
  4. Live English RSS (ScienceDaily Strange/Mind, LiveScience, Atlas Obscura)
  5. Reddit Top Curiosity (`r/todayilearned`, `r/explainlikeimfive`, `r/Damnthatsinteresting`)

Usage:
    python -m scripts.01_scrape_articles
    python -m scripts.01_scrape_articles --seed-only
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from typing import Any

import requests

from config.settings import KHOAHOC_CURATED_JSON, PILLAR_PLAYLISTS
from storage.store import count_ready_by_pillar, export_git_registries, init_db, insert_item

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HTTP_HEADERS = {
    "User-Agent": "StickMindFactsBot/1.0 (Educational YouTube Shorts Research; +https://github.com/lehunghup6-lang)"
}

UNSAFE_RX = re.compile(
    r"(suicide|self[- ]harm|rape|sexual|porn|nude|behead|massacre|school shooting|terrorist|"
    r"cocaine|heroin|meth|overdose|trump|biden|election|democrat|republican|abortion|gaza|israel|"
    r"cure cancer|miracle cure|vaccine kills|tình dục|hiếp dâm|tự tử|giết người|chôn sống|ung thư)",
    re.I,
)

ENGLISH_EVERGREEN_SEEDS: list[dict[str, Any]] = [
    # --- MYSTERIES ---
    {"pillar": "mysteries", "title": "Why There Are Two Real Graves Buried Inside an Active US Airport Runway", "summary": "At Savannah/Hilton Head International Airport in Georgia, two 19th-century graves sit embedded directly in active Runway 10/28 because descendants refused relocation during WWII expansion, and federal law protects them.", "popularity": 980000},
    {"pillar": "mysteries", "title": "The Quietest Room on Earth Where People Hallucinate After 45 Minutes", "summary": "Orfield Laboratories anechoic chamber in Minnesota measures -24.9 decibels. With 99.99% of sound absorbed, you hear your heartbeat, lungs, and blood flowing—causing disorientation.", "popularity": 920000},
    {"pillar": "mysteries", "title": "The 1518 Plague Where Hundreds of People Literally Couldn't Stop Dancing", "summary": "In July 1518 in Strasbourg, Frau Troffea stepped into the street and danced uncontrollably for days; within a month up to 400 residents joined in a documented mass psychogenic mania.", "popularity": 910000},
    {"pillar": "mysteries", "title": "The Desert Where 700-Pound Boulders Move Across Dry Mud By Themselves", "summary": "Death Valley's Racetrack Playa puzzled scientists for decades as giant rocks left long trails—solved in 2014 by thin floating ice sheets pushed by gentle wind.", "popularity": 870000},
    {"pillar": "mysteries", "title": "The Town in Australia Where Almost Everyone Lives Underground", "summary": "Coober Pedy sits in the scorching Australian Outback where summer temperatures top 120°F, so residents carved homes, churches, hotels, and shops deep into cool sandstone hills.", "popularity": 860000},
    {"pillar": "mysteries", "title": "The Real-Life Door to Hell That Has Been Burning Nonstop Since 1971", "summary": "Turkmenistan's Darvaza Gas Crater collapsed during Soviet drilling in 1971; geologists lit the methane expecting it to burn out in weeks, yet it blazed for over five decades.", "popularity": 890000},
    {"pillar": "mysteries", "title": "The Giant Yellow Concrete Arrows Hidden Across the American Desert", "summary": "70-foot yellow concrete arrows scattered across the US West weren't for aliens—they were the 1920s Transcontinental Airway System guiding early airmail pilots before radar existed.", "popularity": 845000},
    {"pillar": "mysteries", "title": "The Library Building Where You Can Walk Between the US and Canada Indoors", "summary": "Haskell Free Library and Opera House was built straddling the US-Canada border in Vermont and Quebec; the stage sits in Canada while most audience seats are in the United States.", "popularity": 840000},
    # --- SCIENCE & ENGINEERING ---
    {"pillar": "science", "title": "How One Giant Concrete Dam Actually Slowed Down Earth's Rotation", "summary": "NASA scientists calculated that filling China's Three Gorges Dam shifted 39 trillion kilograms of water 175 meters above sea level, increasing Earth's moment of inertia and lengthening every day by 0.06 microseconds.", "popularity": 990000},
    {"pillar": "science", "title": "Why Every Airplane Window Has a Tiny Pin-Sized Hole at the Bottom", "summary": "That tiny bleed hole sits in the middle pane of the three-layer acrylic window to equalize cabin air pressure between panes, protect the outer pane, and stop fog or frost from blocking your view.", "popularity": 960000},
    {"pillar": "science", "title": "What Actually Happens Inside a Rooftop Infinity Pool During a Storm or Fire", "summary": "Skyscraper infinity pools use double-wall catch basins, structural tuned mass dampers that help stabilize building sway in wind or earthquakes, and rapid emergency drainage systems.", "popularity": 950000},
    {"pillar": "science", "title": "Why Ancient Roman Concrete Heals Its Own Cracks After 2,000 Years", "summary": "MIT researchers discovered Romans mixed hot quicklime clasts into volcanic ash; whenever tiny cracks form and rainwater enters, the lime dissolves and recrystallizes—literally self-healing the concrete.", "popularity": 940000},
    {"pillar": "science", "title": "Why Space Isn't Actually Freezing Cold the Second You Step Outside", "summary": "Vacuum has no air molecules to conduct heat away; an astronaut loses heat slowly via radiation, while direct sunlight can roast spacesuits above 250°F.", "popularity": 910000},
    {"pillar": "science", "title": "Why Microwave Ovens Have That Dotted Metal Mesh on the Glass Door", "summary": "The metal screen acts as a Faraday cage: microwave wavelengths are about 12 cm wide—far too big for the 1mm holes—while tiny visible light waves pass right through.", "popularity": 905000},
    {"pillar": "science", "title": "Why Lightning Strikes Are Five Times Hotter Than the Surface of the Sun", "summary": "A single bolt heats air to roughly 50,000°F in microseconds—five times the Sun's 10,000°F surface—making air explode outward as the shockwave we hear as thunder.", "popularity": 895000},
    {"pillar": "science", "title": "How a Tiny Paint Fleck in Orbit Can Hit Like a Hand Grenade", "summary": "In low Earth orbit, space junk travels at 17,500 mph; kinetic energy scales with velocity squared, meaning even a paint chip can crater reinforced spacecraft windows.", "popularity": 885000},
    # --- HIDDEN HISTORY ---
    {"pillar": "history", "title": "Why US Quarters and Dimes Have Ridges Around the Edge—But Nickels Don't", "summary": "In the 1790s, people shaved silver off valuable coins. Mints added reeded edges to silver coins like dimes and quarters so tampering showed instantly—while cheap nickel coins didn't need them.", "popularity": 955000},
    {"pillar": "history", "title": "The Time Australia Actually Went to War Against Emus—And Lost", "summary": "In 1932, Australia deployed soldiers with Lewis machine guns against 20,000 emus raiding wheat farms. The fast, scatter-running birds dodged gunfire so effectively the military retreated.", "popularity": 945000},
    {"pillar": "history", "title": "Why Cleopatra Lived Closer to the Invention of the iPhone Than the Great Pyramid", "summary": "The Great Pyramid was built around 2560 BC. Cleopatra ruled around 30 BC—2,530 years after the pyramids, yet only 2,037 years before the iPhone launched in 2007.", "popularity": 930000},
    {"pillar": "history", "title": "Why Rich Victorians Literally Rented Pineapples Just to Carry Around Parties", "summary": "In 18th-century Britain, importing one fresh pineapple cost the equivalent of $8,000 today. Aristocrats rented them by the evening to carry under their arms as the ultimate status flex.", "popularity": 925000},
    {"pillar": "history", "title": "Why Oxford University Is Older Than the Aztec Empire", "summary": "Teaching at Oxford began around 1096 AD, while Tenochtitlan—the capital of the Aztec Empire—wasn't founded until 1325 AD, over two centuries later.", "popularity": 915000},
    {"pillar": "history", "title": "Why Astronauts Stopped Using Pencils After One Terrifying Spark Risk", "summary": "Contrary to the myth, NASA didn't spend millions on the space pen—Paul Fisher funded it privately. Both NASA and Soviet cosmonauts switched because floating graphite dust causes electrical shorts.", "popularity": 900000},
    {"pillar": "history", "title": "Why Medieval Castle Spiral Staircases Always Curved Clockwise Going Up", "summary": "Castle architects built clockwise upward spirals so mostly right-handed invaders climbing up had their sword arm blocked by the stone pillar, while defenders above had full swing room.", "popularity": 890000},
    {"pillar": "history", "title": "How a Failed Wallpaper Soot Cleaner Accidentally Became Play-Doh", "summary": "Kutol Products sold putty to scrub coal soot off wallpaper. When homes switched to gas heating, sales tanked—until a teacher used it for classroom crafts, rebranding it Play-Doh in 1956.", "popularity": 875000},
    # --- BRAIN & BODY ---
    {"pillar": "brain_body", "title": "Why Your Brain Literally Deletes Your Own Nose From Your Vision All Day", "summary": "Your nose sits right in the middle of your sightline, yet your visual cortex uses unconscious selective attention to edit it out—until someone mentions it and suddenly you see it!", "popularity": 975000},
    {"pillar": "brain_body", "title": "Why You Literally Cannot Hum While Pinching Your Nose Shut", "summary": "Humming vibrates your vocal cords by pushing air exclusively through your nasal passages. Pinch your nose shut and air pressure stalls in half a second—try it right now!", "popularity": 965000},
    {"pillar": "brain_body", "title": "Why Your Fingers Wrinkle in Water—It's Not Because They Soak Up Water", "summary": "Neuroscientists proved finger wrinkling is an active nervous-system reflex constricting blood vessels beneath skin, creating rain-tire treads that improve underwater grip by 12%.", "popularity": 950000},
    {"pillar": "brain_body", "title": "Why You Hate the Sound of Your Own Recorded Voice", "summary": "When you speak, you hear both air-conducted sound and warm low vibrations traveling through your skull bones. Recordings strip out bone conduction, making your voice sound thinner.", "popularity": 940000},
    {"pillar": "brain_body", "title": "Why You Instantly Forget Why You Walked Into Another Room", "summary": "Psychologists call it the Doorway Effect: crossing a physical threshold triggers your brain to file away the previous room's mental context as a completed 'event boundary'.", "popularity": 935000},
    {"pillar": "brain_body", "title": "Why You Randomly Jerk Awake Like You're Falling Right Before Sleep", "summary": "That sudden jolt is a hypnic jerk: as muscles relax rapidly during sleep onset, your brainstem can misread the sudden drop in muscle tone as physically falling and fire an emergency reflex.", "popularity": 920000},
    {"pillar": "brain_body", "title": "The Weird Psychological Trick That Makes Strangers Instantly Like You More", "summary": "Called the Benjamin Franklin Effect: asking someone for a tiny favor (like borrowing a pen) makes their brain rationalize they helped you because they must actually like you.", "popularity": 915000},
    {"pillar": "brain_body", "title": "Why Your Brain Refuses to Let You Tickle Yourself", "summary": "Your cerebellum generates an exact split-second prediction of your own hand motion and cancels the sensory surprise—only unpredictable external touch triggers tickle laughter.", "popularity": 895000},
    # --- WILD ANIMALS ---
    {"pillar": "animals", "title": "The Tiny Sea Creature That Literally Has an Infinite Respawn Glitch", "summary": "Turritopsis dohrnii, the immortal jellyfish, reverses its biological clock when stressed or injured—turning adult cells back into a baby polyp colony and restarting life all over again.", "popularity": 970000},
    {"pillar": "animals", "title": "Why Octopuses Have 3 Hearts, 9 Brains, and Blue Blood", "summary": "Two hearts pump copper-rich blue blood across gills while the third feeds the body—and stops beating when they swim! Two-thirds of their neurons live inside their eight arms.", "popularity": 960000},
    {"pillar": "animals", "title": "The Shrimp That Punches So Fast It Literally Boils Water and Flashes Light", "summary": "The peacock mantis shrimp snaps its clubs at 50 mph with .22-caliber bullet acceleration, forming collapsing cavitation bubbles that flash with light and briefly hit thousands of degrees.", "popularity": 945000},
    {"pillar": "animals", "title": "Why Wombats Are the Only Animals on Earth That Poop Perfect Cubes", "summary": "Biophysicists solved the mystery: a wombat's intestine has alternating stiff and stretchy muscular walls that dry out and rhythmically press waste into stackable cubes that won't roll off rocks.", "popularity": 935000},
    {"pillar": "animals", "title": "Why Sharks Are Actually Older Than Trees and Saturn's Rings", "summary": "Shark fossils date back roughly 450 million years—about 90 million years before Earth's first trees evolved and hundreds of millions of years before Saturn's icy rings formed.", "popularity": 930000},
    {"pillar": "animals", "title": "Why Crows Can Remember Your Face and Warn Their Kids About You for Years", "summary": "University of Washington researchers wearing caveman masks tagged crows—years later, even young crows born afterward swooped and scolded anyone wearing that exact mask.", "popularity": 925000},
    {"pillar": "animals", "title": "Why Woodpeckers Don't Get Concussions Slamming Their Heads 20 Times a Second", "summary": "Woodpeckers have a shock-absorbing hyoid bone wrapping around their skull, tiny dense brains with minimal slosh room, and stiff tail feathers bracing every impact.", "popularity": 915000},
    {"pillar": "animals", "title": "Why Tardigrades Can Survive Outer Space Without a Spacesuit", "summary": "Microscopic water bears expel 97% of their body water and curl into a glass-like 'tun' state, surviving freezing vacuum, crushing trenches, boiling heat, and space radiation.", "popularity": 905000},
]


def _classify_pillar(text: str, default: str = "science") -> str:
    low = text.lower()
    if any(k in low for k in ("mystery", "unexplained", "vanish", "disappear", "bizarre", "strange place", "secret", "oddity", "buried", "island")):
        return "mysteries"
    if any(k in low for k in ("brain", "psychology", "sleep", "dream", "memory", "human body", "eye", "heart", "emotion", "habit", "illusion", "nerve", "dna")):
        return "brain_body"
    if any(k in low for k in ("animal", "shark", "octopus", "bird", "crow", "insect", "bee", "ant", "spider", "whale", "dinosaur", "species", "evolution", "jellyfish", "fish")):
        return "animals"
    if any(k in low for k in ("ancient", "century", "roman", "egypt", "medieval", "empire", "war", "king", "queen", "archaeolog", "fossil", "invented", "history")):
        return "history"
    return default


def _is_safe(text: str) -> bool:
    return not bool(UNSAFE_RX.search(text or ""))


def _clean_html(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def seed_evergreen_english() -> int:
    added = 0
    for item in ENGLISH_EVERGREEN_SEEDS:
        ok, _ = insert_item(source="evergreen_en", pillar=item["pillar"], title=item["title"], summary=item["summary"], lang="en", popularity=item["popularity"])
        if ok:
            added += 1
    return added


def import_khoahocfull_curated(limit: int = 350) -> int:
    if not KHOAHOC_CURATED_JSON.exists():
        return 0
    data = json.loads(KHOAHOC_CURATED_JSON.read_text(encoding="utf-8"))
    by_pillar: dict[str, list[dict[str, Any]]] = {p: [] for p in PILLAR_PLAYLISTS}
    for row in data.get("items", []):
        p = row.get("p", "science")
        if p in by_pillar:
            by_pillar[p].append(row)
    per_pillar = max(20, limit // 5)
    added = 0
    for p, rows in by_pillar.items():
        for row in rows[:per_pillar]:
            t_vi = (row.get("t") or "").strip()
            if not _is_safe(t_vi):
                continue
            ok, _ = insert_item(
                source="khoahocfull_sheet",
                pillar=p,
                title=t_vi,
                title_orig=t_vi,
                summary=f"Curated high-view article ({row.get('v', 0):,} views on khoahoc.tv). Cross-check fact and adapt into native American English.",
                url=row.get("u", ""),
                lang="vi",
                popularity=min(850000, int(row.get("v", 10000))),
            )
            if ok:
                added += 1
    return added


def scrape_wikipedia_dyk() -> int:
    added = 0
    try:
        r = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "parse", "page": "Template:Did_you_know", "prop": "text", "format": "json"},
            headers=HTTP_HEADERS,
            timeout=15,
        )
        if r.status_code != 200:
            return 0
        raw_html = r.json().get("parse", {}).get("text", {}).get("*", "")
        for li in re.findall(r"<li[^>]*>(.*?)</li>", raw_html, re.S):
            txt = _clean_html(li)
            if not txt.startswith("... that "):
                continue
            fact = re.sub(r"\(pictured.*?\)", "", re.sub(r"^\.\.\.\s*that\s+", "", txt, flags=re.I)).strip()
            if len(fact) < 28 or len(fact) > 220 or not _is_safe(fact):
                continue
            m = re.search(r'href="(/wiki/[^":#]+)"', li)
            url = f"https://en.wikipedia.org{m.group(1)}" if m else ""
            title = fact[0].upper() + fact[1:]
            ok, _ = insert_item(source="wikipedia_dyk", pillar=_classify_pillar(title, "history"), title=title, summary=f"Verified English Wikipedia fact: {title}", url=url, lang="en", popularity=760000)
            if ok:
                added += 1
    except Exception as exc:
        print(f"[01_scrape] wikipedia warn: {exc}", flush=True)
    return added


def scrape_rss_feeds() -> int:
    feeds = [
        ("sciencedaily_strange", "https://www.sciencedaily.com/rss/strange_offbeat.xml", "science", 780000),
        ("sciencedaily_mind", "https://www.sciencedaily.com/rss/mind_brain.xml", "brain_body", 750000),
        ("livescience", "https://www.livescience.com/feeds/all", "science", 770000),
        ("atlas_obscura", "https://www.atlasobscura.com/feeds/latest", "mysteries", 790000),
    ]
    added = 0
    for src, url, def_p, base_pop in feeds:
        try:
            r = requests.get(url, headers=HTTP_HEADERS, timeout=15)
            if r.status_code != 200 or "<item" not in r.text:
                continue
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:18]:
                t = _clean_html(item.findtext("title") or "")
                desc = _clean_html(item.findtext("description") or "")
                link = (item.findtext("link") or "").strip()
                if len(t) < 18 or not _is_safe(t + " " + desc):
                    continue
                ok, _ = insert_item(source=src, pillar=_classify_pillar(t + " " + desc, def_p), title=t, summary=desc[:700], url=link, lang="en", popularity=base_pop)
                if ok:
                    added += 1
        except Exception as exc:
            print(f"[01_scrape] RSS {src} warn: {exc}", flush=True)
    return added


def scrape_reddit_facts() -> int:
    subs = [("todayilearned", "history"), ("explainlikeimfive", "science"), ("Damnthatsinteresting", "mysteries")]
    added = 0
    for sub, def_p in subs:
        try:
            r = requests.get(f"https://www.reddit.com/r/{sub}/top.json?t=month&limit=18", headers=HTTP_HEADERS, timeout=12)
            if r.status_code != 200:
                continue
            for child in r.json().get("data", {}).get("children", []):
                d = child.get("data", {})
                if d.get("over_18") or d.get("stickied"):
                    continue
                t = re.sub(r"^(TIL|ELI5)[:,\s-]+", "", (d.get("title") or "").strip(), flags=re.I).strip()
                score = int(d.get("score") or 0)
                if len(t) < 22 or score < 1500 or not _is_safe(t):
                    continue
                url = d.get("url") or f"https://www.reddit.com{d.get('permalink', '')}"
                ok, _ = insert_item(source=f"reddit_{sub}", pillar=_classify_pillar(t, def_p), title=t[:200], summary=f"High-upvote English curiosity post ({score:,} upvotes on r/{sub}): {t}", url=url, lang="en", popularity=min(900000, 700000 + score))
                if ok:
                    added += 1
        except Exception as exc:
            print(f"[01_scrape] reddit r/{sub} warn: {exc}", flush=True)
    return added


def run_scrape(seed_only: bool = False) -> dict[str, Any]:
    init_db()
    stats = {
        "evergreen_en": seed_evergreen_english(),
        "khoahocfull_curated": import_khoahocfull_curated(limit=350),
        "wikipedia_dyk": 0 if seed_only else scrape_wikipedia_dyk(),
        "rss_feeds": 0 if seed_only else scrape_rss_feeds(),
        "reddit_facts": 0 if seed_only else scrape_reddit_facts(),
    }
    export_git_registries()
    counts = count_ready_by_pillar()
    res = {"stage": "01_scrape_articles", "added": stats, "total_added": sum(stats.values()), "bank_by_pillar": counts}
    print(f"[01_scrape] Added {res['total_added']} new articles | Breakdown: {stats}", flush=True)
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 01: Scrape & Seed Hybrid Article Bank")
    parser.add_argument("--seed-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run_scrape(seed_only=args.seed_only), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
