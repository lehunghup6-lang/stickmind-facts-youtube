"""Cross-platform configuration, 5-slot Global English schedule, and asset/key loader for StickMind Facts.

Runs identically on Windows (local dev) and Ubuntu Linux (GitHub Actions).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Auto-resolve project root cleanly on both Windows & Linux GitHub Actions
ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
ENGINE_DIR = ROOT_DIR / "engine"
STATE_DIR = ROOT_DIR / "state"
DATA_DIR = ROOT_DIR / "data"
JOBS_DIR = ROOT_DIR / "jobs"
ASSETS_DIR = ROOT_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
DOCS_DIR = ROOT_DIR / "docs"

for _d in (STATE_DIR, DATA_DIR, JOBS_DIR, ASSETS_DIR, FONTS_DIR, DOCS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = STATE_DIR / "content_hub.db"
REGISTRY_ITEMS_JSON = STATE_DIR / "registry_items.json"
REGISTRY_VIDEOS_JSON = STATE_DIR / "registry_videos.json"
TOPIC_EVAL_JSON = STATE_DIR / "topic_evaluations.json"
PLAYLIST_CACHE_JSON = STATE_DIR / "playlist_cache.json"
GROWTH_INSIGHTS_PATH = STATE_DIR / "growth_insights.json"
COMMUNITY_POLLS_JSON = STATE_DIR / "community_polls.json"
REPLIED_COMMENTS_JSON = STATE_DIR / "replied_comments.json"
CROSSPOST_LOG_JSON = STATE_DIR / "crosspost_log.json"
OUTLIER_WATCHLIST_JSON = ROOT_DIR / "config" / "outlier_watchlist.json"
WEEKLY_OUTLIERS_REPORT_JSON = STATE_DIR / "weekly_outliers_report.json"
PEXELS_HISTORY_JSON = STATE_DIR / "pexels_history.json"
RECENT_SCRIPTS_DIR = STATE_DIR / "recent_scripts"
RECENT_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
KHOAHOC_CURATED_JSON = DATA_DIR / "khoahocfull_curated.json"

# Channel Identity (English Tier-1 Global Shorts Channel)
CHANNEL_NAME = os.environ.get("YT_CHANNEL_NAME", "StickMind Facts")
CHANNEL_HANDLE = os.environ.get("YT_CHANNEL_HANDLE", "@TheStickMindFacts")
CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UC1lLqs297A1j1wnriP8rF9Q")
STUDIO_CHANNEL_URL = f"https://studio.youtube.com/channel/{CHANNEL_ID}"
YT_CATEGORY_ID = "27"  # Education (high RPM + clean Shorts discovery for fun-facts/explainers)

# 5 Content Pillars -> Exact Live YouTube Playlists
PILLAR_PLAYLISTS = {
    "mysteries": "Real-World Mysteries",
    "science": "Weird Science & Engineering",
    "history": "Hidden History",
    "brain_body": "Brain & Body Facts",
    "animals": "Wild Animal Facts",
}

PILLAR_BADGES = {
    "mysteries": "REAL MYSTERY",
    "science": "WEIRD SCIENCE",
    "history": "HIDDEN HISTORY",
    "brain_body": "BRAIN & BODY",
    "animals": "WILD NATURE",
}

# 5 Daily Peak Slots optimized for Tier-1 Global English Audience (US East/West + UK/EU + AU)
# All times in UTC (exact for YouTube API publishAt & GitHub Actions) + GMT+7 VN & US EST reference:
#   Slot 1: 12:30 UTC (07:30 EST / 12:30 UK / 19:30 VN) -> Brain & Body Facts (Morning commute curiosity)
#   Slot 2: 16:30 UTC (11:30 EST / 16:30 UK / 23:30 VN) -> Weird Science & Engineering (US East lunch + UK tea)
#   Slot 3: 20:00 UTC (15:00 EST / 12:00 PST / 03:00 VN+1) -> Hidden History (US after-school + West lunch)
#   Slot 4: 23:30 UTC (18:30 EST / 15:30 PST / 06:30 VN+1) -> Real-World Mysteries (US Prime Time #1)
#   Slot 5: 02:00 UTC (21:00 EST / 18:00 PST / 09:00 VN+1) -> Wild Animal Facts (US Night Peak + West Prime + AU)
DAILY_SLOTS_5 = [
    {
        "slot": 1,
        "time_utc": "12:30",
        "label_est": "07:30 EST",
        "label_vn": "19:30 GMT+7",
        "preferred_pillars": ["brain_body", "science"],
        "audience_wave": "UK/EU Afternoon + US East Morning Commute",
    },
    {
        "slot": 2,
        "time_utc": "16:30",
        "label_est": "11:30 EST",
        "label_vn": "23:30 GMT+7",
        "preferred_pillars": ["science", "mysteries"],
        "audience_wave": "US East Lunch Break + UK Early Evening",
    },
    {
        "slot": 3,
        "time_utc": "20:00",
        "label_est": "15:00 EST",
        "label_vn": "03:00 GMT+7",
        "preferred_pillars": ["history", "brain_body"],
        "audience_wave": "US East After-School + US West Lunch",
    },
    {
        "slot": 4,
        "time_utc": "23:30",
        "label_est": "18:30 EST",
        "label_vn": "06:30 GMT+7",
        "preferred_pillars": ["mysteries", "history"],
        "audience_wave": "US East Prime Dinner + US West Commute",
    },
    {
        "slot": 5,
        "time_utc": "02:00",
        "label_est": "21:00 EST",
        "label_vn": "09:00 GMT+7",
        "preferred_pillars": ["animals", "science"],
        "audience_wave": "US Night Scroll + US West Prime + AU Afternoon",
    },
]

# Daily 16:9 Long-Form Animated Deep-Dive Explainer Slot (3-5 minutes, target 180-295s!)
# Placed at 18:00 UTC (13:00 EST / 18:00 UK / 01:00 VN) — prime US midday + UK/EU evening couch watching!
DAILY_LONG_SLOT = {
    "slot": 6,
    "time_utc": "18:00",
    "label_est": "13:00 EST",
    "label_vn": "01:00 GMT+7",
    "preferred_pillars": ["mysteries", "science", "history", "brain_body", "animals"],
    "audience_wave": "UK/EU Evening Prime + US Midday Break (16:9 Landscape)",
}

# Strict Format Targets (Enforced by Stage 3 Storyboard, Stage 5 Audio Guard & Stage 7 QC Gate)
FORMAT_SPECS = {
    "short": {
        "width": 1080,
        "height": 1920,
        "min_sec": 18.0,
        "target_min_sec": 22.0,    # High-APV sweet spot (22-29s -> pushes APV toward 90-105%+ without killing RPM!)
        "target_max_sec": 29.0,
        "hard_max_sec": 36.0,
        "min_words": 68,
        "max_words": 98,
        "min_scenes": 6,
        "max_scenes": 7,
    },
    "short_long": {
        "width": 1080,
        "height": 1920,
        "min_sec": 115.0,          # Hard QC floor (1m55s)
        "target_min_sec": 140.0,   # Extended Vertical Short: 2m20s - 2m45s (15-40s safety margin under YouTube 180s Shorts max!)
        "target_max_sec": 165.0,
        "hard_max_sec": 175.0,     # Hard cap 2m55s (guaranteed <= 180s YouTube Shorts classification!)
        "min_words": 420,
        "max_words": 540,
        "min_scenes": 13,
        "max_scenes": 19,
    },
    "long": {
        "width": 1920,
        "height": 1080,
        "min_sec": 155.0,          # Hard QC floor (2m35s)
        "target_min_sec": 180.0,   # Target 3-5 minutes (180-295s) for max YouTube Watch Time & RPM!
        "target_max_sec": 295.0,
        "hard_max_sec": 325.0,     # Hard cap 5m25s
        "min_words": 560,
        "max_words": 880,
        "min_scenes": 15,
        "max_scenes": 26,
    },
    "compilation": {
        "width": 1920,
        "height": 1080,
        "min_sec": 110.0,
        "target_min_sec": 150.0,
        "target_max_sec": 260.0,
        "hard_max_sec": 330.0,  # Weekly Top 5 Compilation (2.5 - 5.5 min)
        "min_words": 350,
        "max_words": 950,
        "min_scenes": 15,
        "max_scenes": 48,
    },
}

# 10 Rotating High-Retention English Viral Hook Frameworks (Anti-Repetition & Anti-AI-Slop Doctrine)
HOOK_FRAMEWORKS = [
    {
        "id": "absurd_contradiction",
        "name": "Absurd Reality Contradiction",
        "instruction": "Open with an immediate mind-bending contradiction in <= 9 words (e.g., 'One concrete wall actually slowed down Earth's rotation.'). NEVER start with 'Did you know' or 'Have you ever'.",
    },
    {
        "id": "weird_everyday_object",
        "name": "Hidden Reason Behind Everyday Thing",
        "instruction": "Point at something normal people ignore and expose its wild real purpose in the first 2 seconds (e.g., 'There are two real graves buried inside an active airport runway.').",
    },
    {
        "id": "forbidden_or_illegal_feel",
        "name": "Rule That Sounds Fake",
        "instruction": "Open with a bizarre rule, law, or engineering quirk that sounds completely fake until proven real (e.g., 'Pilots literally taxi planes over two graves every single day.').",
    },
    {
        "id": "what_if_disaster",
        "name": "Instant What-If Stakes",
        "instruction": "Drop the viewer straight into a high-stakes 'what happens if' scenario (e.g., 'What happens if a rooftop infinity pool catches fire?').",
    },
    {
        "id": "shocking_number",
        "name": "Hyper-Specific Shocking Metric",
        "instruction": "Lead with one concrete bizarre number or scale comparison (e.g., '42 billion tons of water in one spot actually tilted our planet.').",
    },
    {
        "id": "you_were_lied_to",
        "name": "School/Myth Correction",
        "instruction": "Politely flip a common assumption in 1 punchy sentence (e.g., 'Your brain actually deletes half of what your eyes see right now.').",
    },
    {
        "id": "secret_blueprint",
        "name": "How It Secretly Works",
        "instruction": "Zoom straight into the hidden trick behind an unbelievable feat (e.g., 'This billionaire borrowed cash he never spent—just to become rich.').",
    },
    {
        "id": "nature_cheat_code",
        "name": "Nature / Evolution Cheat Code",
        "instruction": "Frame an animal or body trait like a broken video-game superpower (e.g., 'This tiny sea creature basically has an infinite respawn glitch.').",
    },
    {
        "id": "time_capsule_moment",
        "name": "Drop Straight Into History",
        "instruction": "Start mid-action in a specific year and place like a movie cold open (e.g., 'In 1941, a farmer refused to move two graves—so the airport built around them.').",
    },
    {
        "id": "brain_test_interactive",
        "name": "2-Second Viewer Test",
        "instruction": "Challenge the viewer to notice something on themselves or guess in 2 seconds (e.g., 'Try humming while pinching your nose right now—you literally can't.').",
    },
]

# Natural Conversational English Narrator Pool (Microsoft Neural Voices via free edge-tts)
# Rotated with micro-rate & pitch variation + subtle breath/room-tone shaping so channel NEVER sounds robotic!
ENGLISH_VOICE_POOL = [
    {"voice": "en-US-AndrewNeural", "rate": "+12%", "pitch": "+0Hz", "style": "warm_storyteller"},
    {"voice": "en-US-BrianNeural", "rate": "+10%", "pitch": "+1Hz", "style": "curious_explainer"},
    {"voice": "en-US-GuyNeural", "rate": "+13%", "pitch": "-1Hz", "style": "punchy_energetic"},
    {"voice": "en-US-ChristopherNeural", "rate": "+11%", "pitch": "+1Hz", "style": "mystery_narrator"},
    {"voice": "en-GB-RyanNeural", "rate": "+10%", "pitch": "+0Hz", "style": "witty_british"},
]

# Gemini Free Tier Models (ordered fastest/highest-availability first based on live health probe)
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]
LOCAL_GEMINI_KEYS_DIR = str(Path.home() / ".gemini" / "config" / "skills" / "gemini-api-keys" / "scripts")
# Use separate keys from other projects to avoid quota contention
LOCAL_GEMINI_KEY_IDS = ["key_09", "key_10", "key_03", "key_04", "key_02"]

# 5 Cinematic Dark-Studio Palettes (Full-Bleed Kurzgesagt x Zack D. Studio Aesthetic — Ultra High OLED Contrast!)
VISUAL_THEMES = {
    "sketchbook": {
        "name": "Neural Indigo Studio",
        "bg_top": (14, 18, 36),
        "bg_bot": (9, 11, 24),
        "glow": (52, 46, 128),         # Rich indigo-violet center spotlight
        "grid": (34, 42, 74),
        "floor": (18, 24, 46),
        "ink": (248, 250, 252),
        "accent": (250, 204, 21),      # Electric gold
        "accent2": (56, 189, 248),     # Vivid sky cyan
        "highlight": (253, 224, 71),   # Bright active-word yellow
        "danger": (251, 113, 133),     # Neon coral rose
        "card_bg": (22, 29, 54),
        "dark_mode": True,
    },
    "mystery_board": {
        "name": "Midnight Noir Studio",
        "bg_top": (12, 13, 22),
        "bg_bot": (7, 8, 15),
        "glow": (74, 34, 88),          # Deep mystery plum spotlight
        "grid": (35, 38, 60),
        "floor": (17, 19, 32),
        "ink": (248, 250, 252),
        "accent": (251, 191, 36),      # Warm gold
        "accent2": (244, 63, 94),      # Crimson accent
        "highlight": (253, 224, 71),
        "danger": (244, 63, 94),
        "card_bg": (24, 26, 42),
        "dark_mode": True,
    },
    "vintage_parchment": {
        "name": "Warm Museum Noir",
        "bg_top": (26, 20, 16),
        "bg_bot": (15, 11, 9),
        "glow": (88, 56, 30),          # Warm bronze spotlight
        "grid": (54, 42, 33),
        "floor": (34, 26, 20),
        "ink": (254, 249, 239),
        "accent": (245, 158, 11),      # Burnished gold
        "accent2": (251, 146, 60),     # Terracotta glow
        "highlight": (253, 224, 71),
        "danger": (239, 68, 68),
        "card_bg": (38, 30, 24),
        "dark_mode": True,
    },
    "science_blueprint": {
        "name": "Aerospace Lab Studio",
        "bg_top": (10, 20, 38),
        "bg_bot": (6, 12, 24),
        "glow": (18, 72, 116),         # Deep cyan-blue spotlight
        "grid": (26, 48, 82),
        "floor": (13, 27, 50),
        "ink": (248, 250, 252),
        "accent": (56, 189, 248),      # Electric cyan
        "accent2": (52, 211, 153),     # Emerald mint
        "highlight": (253, 224, 71),
        "danger": (251, 113, 133),
        "card_bg": (16, 32, 58),
        "dark_mode": True,
    },
    "wild_emerald": {
        "name": "Wild Twilight Studio",
        "bg_top": (9, 25, 21),
        "bg_bot": (6, 15, 13),
        "glow": (22, 84, 64),          # Deep forest emerald spotlight
        "grid": (24, 54, 45),
        "floor": (12, 33, 28),
        "ink": (248, 250, 252),
        "accent": (163, 230, 53),      # Vibrant lime
        "accent2": (251, 191, 36),     # Sunlit amber
        "highlight": (253, 224, 71),
        "danger": (251, 113, 133),
        "card_bg": (15, 38, 32),
        "dark_mode": True,
    },
}

PILLAR_THEME_MAP = {
    "mysteries": "mystery_board",
    "science": "science_blueprint",
    "history": "vintage_parchment",
    "brain_body": "sketchbook",
    "animals": "wild_emerald",
}


def resolve_font(role: str = "comic_bold") -> str:
    """Resolve bundled modern editorial geometric TTFs consistently across Windows & Ubuntu GitHub Actions."""
    bundled = {
        "display": FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
        "anton": FONTS_DIR / "Anton-Regular.ttf",
        "barlow": FONTS_DIR / "BarlowCondensed-ExtraBold.ttf",
        "bebas": FONTS_DIR / "BebasNeue-Regular.ttf",
        "bangers": FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
        "comic_bold": FONTS_DIR / "BeVietnamPro-Bold.ttf",
        "comic_semi": FONTS_DIR / "BeVietnamPro-SemiBold.ttf",
        "caption": FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
        "body": FONTS_DIR / "BeVietnamPro-SemiBold.ttf",
        "hand": FONTS_DIR / "Nunito-ExtraBold.ttf",
        "mono": FONTS_DIR / "JetBrainsMono-Bold.ttf",
    }
    p = bundled.get(role, bundled["comic_bold"])
    if p.exists() and p.stat().st_size > 10_000:
        return str(p)
    fallback = FONTS_DIR / "BeVietnamPro-ExtraBold.ttf"
    if fallback.exists():
        return str(fallback)
    if sys.platform == "win32":
        return r"C:\Windows\Fonts\segoeuib.ttf"
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def resolve_chrome_executable() -> str | None:
    env_bin = os.environ.get("CHROME_EXECUTABLE")
    if env_bin and Path(env_bin).exists():
        return env_bin
    for c in [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]:
        if Path(c).exists():
            return c
    return shutil.which("google-chrome") or shutil.which("chromium")


def load_gemini_keys() -> list[tuple[str, str]]:
    """Load Gemini API keys: GitHub Actions Secrets (`GEMINI_API_KEYS`) first, then local vault."""
    pairs: list[tuple[str, str]] = []
    raw_pool = os.environ.get("GEMINI_API_KEYS", "").strip()
    if raw_pool:
        for i, k in enumerate([x.strip() for x in raw_pool.split(",") if x.strip()], start=1):
            pairs.append((f"env_pool_{i}", k))
    single = os.environ.get("GEMINI_API_KEY", "").strip()
    if single and all(k != single for _, k in pairs):
        pairs.append(("env_single", single))

    if not pairs and Path(LOCAL_GEMINI_KEYS_DIR).exists():
        if LOCAL_GEMINI_KEYS_DIR not in sys.path:
            sys.path.insert(0, LOCAL_GEMINI_KEYS_DIR)
        try:
            from gemini_keys import get_key  # type: ignore

            for kid in LOCAL_GEMINI_KEY_IDS:
                try:
                    val = get_key(kid)
                    if val:
                        pairs.append((kid, val))
                except Exception:
                    continue
        except Exception:
            pass
    return pairs
