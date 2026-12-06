"""Script 03 — Lên Kịch Bản Tiếng Anh & Phân Cảnh Hoạt Hình Hình Que (Hỗ Trợ Short 30-50s & Long 16:9 <= 2 phút).

Creates an isolated project folder `jobs/<job_id>/` containing:
  - `topic_eval.json` : Topic viral evaluation scorecard
  - `script.json`     : Full English spoken script + stickman choreography + online image queries + chapters
  - `caption.txt`     : A/B titles, SEO description, and pinned comment bait

Usage:
    python -m scripts.03_write_storyboard --slot 1 --format short
    python -m scripts.03_write_storyboard --slot 6 --format long
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from config.settings import (
    CHANNEL_NAME,
    DAILY_LONG_SLOT,
    DAILY_SLOTS_5,
    ENGLISH_VOICE_POOL,
    FORMAT_SPECS,
    GEMINI_MODELS,
    HOOK_FRAMEWORKS,
    JOBS_DIR,
    PILLAR_BADGES,
    PILLAR_PLAYLISTS,
    PILLAR_THEME_MAP,
    RECENT_SCRIPTS_DIR,
    load_gemini_keys,
)
from storage.store import (
    export_git_registries,
    get_recent_hooks_and_voices,
    list_uploaded_videos,
    mark_item_status,
    pick_best_approved_item,
    slugify,
    upsert_video_record,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ALLOWED_POSES = [
    "shocked_jump", "pointing_board", "thinking_scratch", "walk_in",
    "running_panic", "eureka_bulb", "shrug_confused", "whisper_secret",
    "measuring_inspect", "laughing", "mind_blown", "facepalm",
]
ALLOWED_EXPRESSIONS = ["shocked", "curious", "smug", "happy", "scared", "deadpan", "mindblown", "angry"]
ALLOWED_PROPS = [
    "earth_globe", "dam_water", "airplane_runway", "brain_gears", "clock_fast",
    "magnifying_glass", "money_stack", "pyramid", "ocean_deep", "rocket_space",
    "skull_danger", "lightbulb_idea", "bar_chart", "question_marks", "newspaper_clip",
    "heart_beat", "microscope", "map_pin", "lightning_bolt", "trophy_crown",
    "warning_sign", "vs_split", "dna_helix", "volcano_lava", "submarine_deep",
    "coin_ridges", "iceberg_tip", "hourglass_sand", "magnet_field", "castle_tower",
    "telescope_stars", "compass_map",
]
ALLOWED_CAMERAS = ["steady", "zoom_in", "zoom_punch", "shake", "pan_right", "dutch_pop"]
ALLOWED_SFX = ["pop", "whoosh", "boing", "boom", "ding", "scribble", "gasp", "cash", "tick", "none"]

AI_CLICHE_BANLIST = [
    "delve", "tapestry", "unravel", "testament", "embark on a journey",
    "in the realm of", "let's dive in", "buckle up", "picture this",
    "did you know that", "in conclusion", "fascinating world of",
    "mind-blowing journey", "ever wondered why",
]


def _fetch_article_context(url: str) -> str:
    if not url or not url.startswith("http"):
        return ""
    try:
        r = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0 Safari/537.36"},
            timeout=12,
        )
        if r.status_code != 200 or len(r.text) < 400:
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "iframe"]):
            tag.decompose()
        body = soup.select_one("div.content-detail, div#article-body, article, div.mw-parser-output, main") or soup.body
        paras = [re.sub(r"\s+", " ", p.get_text(" ", strip=True)) for p in body.find_all("p")]
        return "\n".join([p for p in paras if len(p) > 40][:12])[:3000]
    except Exception:
        return ""


def _call_gemini_json(prompt: str, prefer_full: bool = False) -> dict[str, Any]:
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError("No Gemini API keys configured.")
    # For 3-5 min Long explainers (20-25 scenes), try full Flash models BEFORE Lite models so output never truncates short!
    if prefer_full:
        models_order = sorted(GEMINI_MODELS, key=lambda m: (1 if "lite" in m.lower() else 0))
    else:
        models_order = list(GEMINI_MODELS)
    last_err = ""
    for kid, api_key in keys:
        for model in models_order:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.82,
                            "topP": 0.92,
                            "maxOutputTokens": 8192,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=90 if prefer_full else 60,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
                    parsed = json.loads(txt)
                    if isinstance(parsed, list):
                        if parsed and isinstance(parsed[0], dict):
                            parsed = parsed[0] if ("scenes" in parsed[0] or "video_title" in parsed[0]) else {"scenes": parsed}
                        else:
                            raise ValueError("Gemini returned non-dict JSON list")
                    if not isinstance(parsed, dict):
                        raise ValueError(f"Gemini returned unexpected JSON type: {type(parsed).__name__}")
                    print(f"[03_script] Gemini OK via {kid}/{model}", flush=True)
                    return parsed
                last_err = f"{kid}/{model} HTTP {r.status_code}"
            except Exception as exc:
                last_err = f"{kid}/{model} err: {exc}"
    raise RuntimeError(f"All Gemini keys failed: {last_err}")


def _pick_hook_and_voice(recent_hooks: list[str], recent_voices: list[str], pillar: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Data-driven hook & voice selector: 70% exploit top performers from growth_insights.json, 30% explore."""
    from config.settings import GROWTH_INSIGHTS_PATH

    avail_h = [h for h in HOOK_FRAMEWORKS if h["id"] not in recent_hooks[:5]] or HOOK_FRAMEWORKS
    avail_v = [v for v in ENGLISH_VOICE_POOL if v["voice"] not in recent_voices[:2]] or ENGLISH_VOICE_POOL

    top_hooks: list[str] = []
    top_voices: list[str] = []
    if GROWTH_INSIGHTS_PATH.exists():
        try:
            gi = json.loads(GROWTH_INSIGHTS_PATH.read_text(encoding="utf-8"))
            top_hooks = [x["id"] for x in gi.get("top_hooks", [])[:3]]
            top_voices = [x["id"] for x in gi.get("top_voices", [])[:2]]
        except Exception:
            pass

    # 70% exploit winning hook if not recently used, else deterministic rotation
    day_idx = datetime.now(timezone.utc).toordinal() + datetime.now(timezone.utc).hour
    hook = None
    if top_hooks and (day_idx % 10) < 7:
        hook = next((h for h in avail_h if h["id"] in top_hooks), None)
    if not hook:
        hook = avail_h[day_idx % len(avail_h)]

    if top_voices and (day_idx % 10) < 7:
        v_win = next((v for v in avail_v if v["voice"] in top_voices), None)
        if v_win:
            return hook, v_win

    if pillar == "mysteries":
        pref = next((v for v in avail_v if v["voice"] == "en-US-ChristopherNeural"), None)
        if pref:
            return hook, pref
    if pillar == "history":
        pref = next((v for v in avail_v if v["voice"] == "en-GB-RyanNeural"), None)
        if pref:
            return hook, pref
    return hook, avail_v[0]


def _clean_narr(text: str) -> str:
    out = re.sub(r"\[[^\]]+\]", "", re.sub(r"\s+", " ", (text or ""))).strip()
    for bad in AI_CLICHE_BANLIST:
        out = re.sub(re.escape(bad), "", out, flags=re.I)
    return re.sub(r"\s{2,}", " ", out).strip()


def run_storyboard(slot: int = 1, fmt: str = "short") -> dict[str, Any]:
    fmt = fmt if fmt in ("short", "short_long", "long") else "short"
    spec = FORMAT_SPECS[fmt]
    if fmt == "long":
        slot_cfg = DAILY_LONG_SLOT
        # Rotate preferred pillar by weekday so each day's 16:9 mini-doc covers a fresh pillar!
        day_pillars = DAILY_LONG_SLOT["preferred_pillars"]
        rot = datetime.now(timezone.utc).weekday() % len(day_pillars)
        pref_pillars = day_pillars[rot:] + day_pillars[:rot]
    else:
        slot_cfg = next((s for s in DAILY_SLOTS_5 if s["slot"] == slot), DAILY_SLOTS_5[0])
        pref_pillars = slot_cfg["preferred_pillars"]

    item = pick_best_approved_item(pref_pillars)
    if not item:
        raise RuntimeError("No approved/new topics available! Run 01_scrape_articles & 02_evaluate_topics first.")

    article_ctx = _fetch_article_context(item.get("url", ""))
    topic_eval = json.loads(item["topic_eval_json"]) if item.get("topic_eval_json") else {"total_score": max(75, item.get("viral_topic_score", 78)), "verdict": item.get("topic_verdict", "approve")}
    recent_hooks, recent_voices = get_recent_hooks_and_voices(limit=6)
    hook, voice = _pick_hook_and_voice(recent_hooks, recent_voices, item["pillar"])
    published_titles = [
        re.sub(r"#shorts\b", "", v.get("video_title", ""), flags=re.I).strip()
        for v in list_uploaded_videos(limit=40)
        if v.get("video_title")
    ]
    avoid_block = (
        "\nALREADY PUBLISHED VIDEOS ON THIS CHANNEL (DO NOT REPEAT THE SAME CORE FACT OR ANGLE — if the source covers multiple facts, pick a completely DIFFERENT unused fact!):\n- "
        + "\n- ".join(published_titles[:30])
        if published_titles
        else ""
    )

    if fmt == "long":
        format_brief = (
            f"ONE gripping, deep-dive 16:9 Widescreen Animated Explainer YouTube Video — STRICTLY 3 to 5 minutes "
            f"(180 to 295 seconds! Strictly {spec['min_words']}-{spec['max_words']} total spoken words across 20-25 fast, richly paced animated scenes, "
            f"grouped into 5 clear YouTube Chapters: 'The Hook', 'The Mystery', 'How It Actually Works', 'The Wild Twist', 'The Big Takeaway').\n"
            f"- 5-SECOND DOUBLE-BEAT HOOK: Scene 1 (`role='hook'`) MUST be a razor-sharp 8-12 word curiosity bomb (<= 3.0s) and Scene 2 (`role='hook_escalate'`) MUST cut in immediately with a 12-16 word stakes/twist escalation so the opening 5-6 seconds hook viewers instantly!\n"
            f"- HIGH-RETENTION 3-5 MIN STORY ARC: Do NOT pad with fluff! Give real concrete mechanisms, vivid analogies, surprising numbers, historical/scientific case studies, and mini chapter cliffhangers ('Wait—that's only half of it...') every ~40 seconds to keep viewers watching all the way to minute 4!\n"
            f"- Include `online_photo` with a crisp, clean English `visual_query` on 6-9 key factual proof scenes (avoid medical scans/diagrams; prefer iconic landmarks, animals, astronauts, nature, objects, historical scenes) so real Cinema Photo Cards appear beside our stickman.\n"
            f"- Include a punchy `fact_note` (short 3-6 word editorial takeaway) for each scene to display on our widescreen studio glass card!"
        )
        scene_word_guide = "Scene 1: 8-12 words ONLY; Scene 2: 12-16 words; Scenes 3-25: 28-38 rich, punchy spoken words per scene (20-25 scenes total -> 620-820 words -> 3.5-4.5 minutes!)"
        title_guide = (
            "Curiosity-driven 16:9 YouTube title 36-68 chars (DO NOT include #Shorts). "
            "Follow proven 1M-5M Long-form outlier formulas: "
            "'The Real Reason Why [Mystery] Happened' | 'What [Place/Body] Actually Looks Like Without [X]' | "
            "'Why [Everyday/Nature Trait] Is Almost Impossible' | 'Everything We Know About [Mystery]' | "
            "'What If [Wild Experiment] Happened to You?'"
        )
        hashtags_default = ["#FunFacts", "#WeirdScience", "#StickmanAnimation", "#Explained", "#StickMindFacts"]
    elif fmt == "short_long":
        format_brief = (
            f"ONE binge-worthy, deep-dive EXTENDED vertical 9:16 YouTube Short — STRICTLY 2m20s to 2m45s "
            f"(140 to 165 seconds — safely under YouTube's 3-minute Shorts cap! Strictly {spec['min_words']}-{spec['max_words']} total spoken words "
            f"across 14-18 rapid, richly paced vertical scenes grouped into 4 clear chapters: 'The Hook', 'How It Really Works', 'The Wild Twist', 'The Final Truth').\n"
            f"- 0-2 SECOND ANTI-SWIPE HOOK (CRITICAL — MUST BEAT 65%+ VIEWED-VS-SWIPED!):\n"
            f"    * Scene 1 (`role='hook'`): STRICTLY 6 to 9 words (1.8-2.3 seconds MAX!). Drop straight into a jaw-dropping assertion, dare, or contradiction in the FIRST 4 WORDS. NEVER start Scene 1 spoken narration with 'Why', 'How', 'Here's how', 'Scientists discovered', 'For decades', 'Today', 'In this video', or 'Did you know'.\n"
            f"    * Scene 2 (`role='hook_escalate'`): STRICTLY 9 to 13 words — immediately escalates with concrete visual stakes!\n"
            f"- 2.5-MINUTE VERTICAL RETENTION ENGINE: Every 30-35 seconds (around Scenes 5, 9, and 13), drop a sharp curiosity pattern interrupt ('Wait—that's not even the craziest part...', 'Turns out, engineers missed one tiny detail...') with real numbers, vivid analogies, and unexpected twists so vertical viewers watch past minute 2!\n"
            f"- VISUAL RICHNESS: Set `visual_mode='online_photo'` with DISTINCT concrete 2-4 word English Wikimedia `visual_query` on 6-8 key proof scenes (including Scenes 1 & 2) + concrete 2-3 word Pexels `broll_query` on EVERY scene!\n"
            f"- CLEAN PUNCHY ENDING: End the final scene (`role='payoff'`) with ONE complete, memorable punchline ending in `.` or `!`. NEVER repeat Scene 1, NEVER write 'LOOP', NEVER trail off with '...'."
        )
        scene_word_guide = "Scene 1: 6-9 words MAX (NO 'Why...' lecture!); Scene 2: 9-13 words; Scenes 3-18: 25-34 punchy storytelling words per scene (14-18 scenes total -> 440-525 words -> 2m20s-2m45s!)"
        title_guide = (
            "Punchy curiosity English Extended Short title 32-64 chars (DO NOT include #Shorts; pipeline appends it). "
            "Follow proven 1M+ vertical storytelling formulas: "
            "'The Real Reason [Everyday/Wild Thing] Happens' | 'What Actually Happens If [Wild Scenario]' | "
            "'Why [Shocking Fact] Is Actually Terrifying' | 'How One [Tiny Thing] Changed Everything'."
        )
        hashtags_default = ["#Shorts", "#FunFacts", "#DidYouKnow", "#WeirdScience", "#StickMindFacts"]
    else:
        format_brief = (
            f"ONE razor-sharp, high-velocity vertical 9:16 YouTube Short — STRICTLY 22 to 29 seconds "
            f"(Strictly {spec['min_words']}-{spec['max_words']} total spoken words across 6-7 rapid animated scenes, ZERO filler, ZERO slow buildup!).\n"
            f"- 0-2 SECOND ANTI-SWIPE HOOK (CRITICAL — MUST BEAT 65%+ VIEWED-VS-SWIPED!):\n"
            f"    * Scene 1 (`role='hook'`): STRICTLY 6 to 9 words (1.8-2.3 seconds MAX!). Drop straight into a physical dare, shocking assertion, or impossible contradiction using 'You/Your' or a jaw-dropping concrete image in the FIRST 4 WORDS (e.g., 'Pinch your nose and hum—it is literally impossible.', 'Every pen cap hole was designed to save lives.'). NEVER start Scene 1's spoken narration with 'Why', 'How', 'Here's how', 'Scientists discovered', 'For decades', 'Today', 'In this video', or 'Did you know' (no lecture questions in spoken Scene 1!).\n"
            f"    * Scene 2 (`role='hook_escalate'`): STRICTLY 9 to 13 words (2.2-2.9 seconds) — immediately escalates with a new visual proof/photo!\n"
            f"- VISUAL RICHNESS (MANDATORY!): Set `visual_mode='online_photo'` with a DISTINCT, concrete 2-4 word English Wikimedia `visual_query` on AT LEAST 4 to 5 scenes INCLUDING Scene 1 AND Scene 2 (never reuse the same visual_query across 2 scenes!) so real HD photos appear immediately at 0.15s and swap fresh imagery every 3-4 seconds!\n"
            f"- CLEAN PUNCHY ENDING (NO REPEATS / NO FAKE LOOPS!): End the final scene (`role='payoff'`) with ONE complete, memorable punchline or twist sentence ending in `.` or `!`. NEVER repeat Scene 1 at the end, NEVER write 'LOOP'/'ENDLESS LOOP', and NEVER trail off unfinished ('...', 'which is why', 'because'). Place your engagement question in `comment_bait` and `pinned_comment`!"
        )
        scene_word_guide = "Scene 1: 6-9 words MAX (action/shock statement, NO 'Why...' lecture!); Scene 2: 9-13 words; Scenes 3-7: 11-16 ultra-punchy spoken words per scene (6-7 scenes total -> 72-94 words -> 22-29 seconds!)"
        title_guide = (
            "Punchy curiosity English Short title 32-64 chars (DO NOT include #Shorts; pipeline appends it). "
            "MUST match one of YouTube Studio's top 3 proven Shorts outlier formulas (237M+ views): "
            "(1) Counter-intuitive 'Why' question ('Why Your Fingers Never Actually Touch'), "
            "(2) Direct punchy fact/action ('The Unusual Design of Soviet Keys'), or "
            "(3) Personal warning / 'What If' using YOU/YOUR ('Your Phone Won't Save You in the Amazon')."
        )
        hashtags_default = ["#Shorts", "#FunFacts", "#DidYouKnow", "#StickmanAnimation", "#StickMindFacts"]

    prompt = f"""You are the Head Writer & Animation Director for "{CHANNEL_NAME}", an American English stickman-cartoon YouTube channel (Casually Explained + Sam O'Nella + MinuteEarth + Zack D. Films style).

TASK: Turn the verified real-world topic below into {format_brief}

TOPIC INPUT:
- Pillar: {item['pillar']} ({PILLAR_PLAYLISTS[item['pillar']]})
- Raw Topic: {item['title']}
- Summary: {item.get('summary', '')}
- Suggested Viral Angle: {topic_eval.get('english_angle', '')}
- Source Context:
{article_ctx if article_ctx else '(Use verified mainstream real-world scientific/historical facts matching the summary.)'}

HOOK FRAMEWORK: {hook['name']} — {hook['instruction']}
{avoid_block}
STRICT ANTI-AI & 5-SECOND RETENTION RULES:
1. Natural, witty spoken American English with contractions ("didn't", "here's", "turns out"), punchy short reactions ("Yep.", "Wait—seriously?", "Sounds fake, right?").
2. BANNED OPENING & AI PHRASES: NEVER use "delve", "tapestry", "unravel", "testament", "embark", "realm", "buckle up", "picture this", "did you know", "ever wondered", "have you ever", "let's dive in", "fascinating world", "in conclusion". NEVER start Scene 1 with passive openers like "Here's how", "For decades", "Scientists discovered", "Today", or "In this video".
3. 5-SECOND DOUBLE-BEAT HOOK: Scene 1 (`role="hook"`) MUST be <= 11 words (<= 2.8 seconds) hitting an immediate curiosity bomb in the first 5 words, with `camera="zoom_punch"` and `sfx="boom"` or `"gasp"`. Scene 2 (`role="hook_escalate"`) MUST cut in at ~2.5s (10-14 words) with a new pose/prop/photo to lock in 5-second retention!
4. Keep every single scene moving visually with distinct poses, expressions, props, and real-world numbers/comparisons.
5. Final scene MUST end on a fresh, complete, memorable punchline sentence (NEVER repeat Scene 1's line, NEVER add a loop scene, NEVER trail off unfinished with '...').
6. 100% YouTube Advertiser-Safe.

ENUMS (exact values only):
- stickman_pose: {json.dumps(ALLOWED_POSES)}
- expression: {json.dumps(ALLOWED_EXPRESSIONS)}
- secondary_character: ["none", "crowd", "skeptic", "scientist", "tiny_animal"]
- prop: {json.dumps(ALLOWED_PROPS)}
- camera: {json.dumps(ALLOWED_CAMERAS)}
- sfx: {json.dumps(ALLOWED_SFX)}

RETURN STRICT JSON ONLY:
{{
  "video_title": "{title_guide}",
  "title_ab_alt": "Alternative A/B title 32-66 chars",
  "cover_headline": "3-6 SHORT, PUNCHY CLICKBAIT UPPERCASE WORDS (MAX 34 CHARS TOTAL, NO long 11+ letter academic words!) clearly stating the CORE SHOCKING FACT so viewers tap in 0.5s (e.g. 'CROWS NEVER FORGET YOU?!', 'ONE TICK RUINS MEAT?!', 'ICE WATER RIPS ARTERIES?!', '1 ATOM EATS A STAR?!', '2 GRAVES ON A RUNWAY?!')",
  "hero_photo_query": "2-4 clean English Wikipedia keywords for main real-world photo",
  "description_hook": "1 engaging summary sentence",
  "comment_bait": "Fun polarizing question to trigger comments",
  "pinned_comment": "Casual pinned comment from creator",
  "hashtags": {json.dumps(hashtags_default)},
  "tags": ["10-14 lowercase English YouTube search tags"],
  "scenes": [
    {{
      "chapter": "Short chapter title e.g. 'The Mystery' (group scenes into 5 chapters for long format)",
      "role": "hook | hook_escalate | setup | context | twist | proof | visual_gag | deeper_fact | payoff",
      "narration": "{scene_word_guide}",
      "screen_label": "2-4 WORD COMIC HEADER",
      "fact_note": "Short 3-6 word sticky-note fact callout (used on 16:9 widescreen chalkboard)",
      "visual_mode": "cartoon_prop | online_photo",
      "visual_query": "optional 2-4 word specific Wikipedia entity photo query (landmark, animal, historical object) if visual_mode is online_photo else empty string",
      "broll_query": "REQUIRED 2-3 simple everyday English Pexels stock-video keywords showing concrete visual motion for this scene (e.g. 'airplane window clouds', 'person writing pen', 'waves crashing ocean', 'human eye closeup', 'ancient stone castle') — NEVER proper nouns or abstract words!",
      "broll_query_2": "REQUIRED 2nd DIFFERENT 2-3 word concrete Pexels stock-video query for a rapid 2.5s mid-scene visual cut",
      "stickman_pose": "one of ALLOWED_POSES",
      "expression": "one of ALLOWED_EXPRESSIONS",
      "secondary_character": "none | crowd | skeptic | scientist | tiny_animal",
      "prop": "one of ALLOWED_PROPS",
      "prop_text": "1-3 word callout label e.g. '+0.06 us'",
      "camera": "one of ALLOWED_CAMERAS",
      "sfx": "one of ALLOWED_SFX",
      "speech_bubble": "optional 1-2 word comic bubble like 'WAIT?!' or ''"
    }}
  ]
}}
"""

    def _parse_scenes(payload: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, sc in enumerate((payload.get("scenes") or [])[: spec["max_scenes"]], start=1):
            narr = _clean_narr(sc.get("narration", ""))
            if not narr:
                continue
            pose = sc.get("stickman_pose") if sc.get("stickman_pose") in ALLOWED_POSES else ALLOWED_POSES[idx % len(ALLOWED_POSES)]
            expr = sc.get("expression") if sc.get("expression") in ALLOWED_EXPRESSIONS else "curious"
            prop = sc.get("prop") if sc.get("prop") in ALLOWED_PROPS else "lightbulb_idea"
            cam = sc.get("camera") if sc.get("camera") in ALLOWED_CAMERAS else ("zoom_in" if idx in (1, 4) else "steady")
            sfx = sc.get("sfx") if sc.get("sfx") in ALLOWED_SFX else "pop"
            sec = sc.get("secondary_character") if sc.get("secondary_character") in ("none", "crowd", "skeptic", "scientist", "tiny_animal") else "none"
            vmode = "online_photo" if sc.get("visual_mode") == "online_photo" and sc.get("visual_query") else "cartoon_prop"
            role_raw = (sc.get("role") or "story").strip().lower()
            if idx == 1:
                role_val = "hook"
            elif idx == 2 and role_raw in ("", "story", "setup", "intro"):
                role_val = "hook_escalate"
            else:
                role_val = role_raw
            out.append(
                {
                    "scene_id": idx,
                    "chapter": (sc.get("chapter") or ("Intro" if idx == 1 else "The Story")).strip()[:36],
                    "role": role_val,
                    "narration": narr,
                    "screen_label": (sc.get("screen_label") or "").upper()[:30],
                    "fact_note": (sc.get("fact_note") or "").strip()[:48],
                    "visual_mode": vmode,
                    "visual_query": (sc.get("visual_query") or "").strip()[:60],
                    "broll_query": (sc.get("broll_query") or sc.get("visual_query") or "").strip()[:50],
                    "broll_query_2": (sc.get("broll_query_2") or "").strip()[:50],
                    "stickman_pose": pose,
                    "expression": expr,
                    "secondary_character": sec,
                    "prop": prop,
                    "prop_text": (sc.get("prop_text") or "").upper()[:20],
                    "camera": cam,
                    "sfx": sfx,
                    "speech_bubble": (sc.get("speech_bubble") or "").upper()[:16],
                }
            )
        return out

    is_wide = (fmt == "long")
    is_extended = fmt in ("long", "short_long")
    raw = _call_gemini_json(prompt, prefer_full=is_extended)
    scenes = _parse_scenes(raw)
    wc = sum(len(s["narration"].split()) for s in scenes)

    if is_extended and (len(scenes) < spec["min_scenes"] or wc < spec["min_words"]):
        # Smart Part-2 Continuation Append: instead of throwing away a good draft on Lite models,
        # keep Scenes 1..(N-1) and ask Gemini to write ONLY the remaining deep-dive scenes to hit target duration!
        for cont_pass in range(2):
            if len(scenes) >= spec["min_scenes"] and wc >= spec["min_words"]:
                break
            words_needed = max(130, (spec["min_words"] + 55) - wc)
            scenes_needed = max(5, min(spec["max_scenes"] - len(scenes) + 1, 9))
            kept = scenes[:-1] if len(scenes) >= 6 else scenes
            kept_summary = "\n".join(f"- Scene {s['scene_id']} ({s['chapter']}): {s['narration']}" for s in kept[-6:])
            print(
                f"[03_script] {fmt.upper()} draft at {wc}w / {len(scenes)} scenes (< {spec['min_words']}w / {spec['min_scenes']}s) -> appending Part 2 continuation (pass {cont_pass + 1})...",
                flush=True,
            )
            per_sc_w = "25-34" if fmt == "short_long" else "30-38"
            cont_prompt = (
                f"You are continuing an American English stickman-cartoon deep-dive YouTube video for \"{CHANNEL_NAME}\" on: {item['title']}.\n"
                f"Here are the most recent scenes already written:\n{kept_summary}\n\n"
                f"TASK: Write the NEXT {scenes_needed} scenes (~{words_needed} to {words_needed + 85} NEW spoken words total, ~{per_sc_w} words per scene) "
                f"to seamlessly continue from the last scene above into Chapters 'The Wild Twist' and 'The Big Takeaway', ending on a strong standalone closing punchline (NEVER repeat Scene 1, NEVER trail off with '...').\n"
                f"Use exact ENUMS:\n"
                f"- stickman_pose: {json.dumps(ALLOWED_POSES)}\n"
                f"- expression: {json.dumps(ALLOWED_EXPRESSIONS)}\n"
                f"- secondary_character: [\"none\", \"crowd\", \"skeptic\", \"scientist\", \"tiny_animal\"]\n"
                f"- prop: {json.dumps(ALLOWED_PROPS)}\n"
                f"- camera: {json.dumps(ALLOWED_CAMERAS)}\n"
                f"- sfx: {json.dumps(ALLOWED_SFX)}\n\n"
                f"RETURN STRICT JSON ONLY:\n{{\"scenes\": [{{ \"chapter\": \"The Wild Twist\", \"role\": \"twist | proof | deeper_fact | payoff\", \"narration\": \"{per_sc_w} natural spoken words\", \"screen_label\": \"2-4 WORD HEADER\", \"fact_note\": \"3-6 word takeaway\", \"visual_mode\": \"cartoon_prop | online_photo\", \"visual_query\": \"optional 2-4 word clean photo query\", \"broll_query\": \"2-3 concrete Pexels stock video words\", \"broll_query_2\": \"2nd concrete Pexels stock video words\", \"stickman_pose\": \"...\", \"expression\": \"...\", \"secondary_character\": \"none\", \"prop\": \"...\", \"prop_text\": \"1-3 words\", \"camera\": \"...\", \"sfx\": \"...\", \"speech_bubble\": \"\" }}]}}"
            )
            try:
                raw_c = _call_gemini_json(cont_prompt, prefer_full=True)
                extra = _parse_scenes(raw_c)
                if extra:
                    # Drop forced 'hook' role on appended scenes & renumber cleanly
                    merged = kept + extra
                    for new_idx, sc in enumerate(merged[: spec["max_scenes"]], start=1):
                        sc["scene_id"] = new_idx
                        if new_idx > 2 and sc.get("role") in ("hook", "hook_escalate"):
                            sc["role"] = "deeper_fact" if new_idx < len(merged) else "payoff"
                    scenes = merged[: spec["max_scenes"]]
                    wc = sum(len(s["narration"].split()) for s in scenes)
                    print(f"[03_script] Appended {len(extra)} scenes -> now {wc} words / {len(scenes)} scenes!", flush=True)
            except Exception as exc:
                print(f"[03_script] Continuation warn: {exc}", flush=True)
                break
    elif (not is_extended) and (len(scenes) < spec["min_scenes"] or wc < spec["min_words"]):
        print(
            f"[03_script] Draft too short ({wc} words / {len(scenes)} scenes < {spec['min_words']}w / {spec['min_scenes']}s) -> expanding once...",
            flush=True,
        )
        expand_prompt = (
            prompt
            + f"\n\nCRITICAL LENGTH CORRECTION: Your previous draft was TOO SHORT ({wc} words across {len(scenes)} scenes). "
            f"You MUST output AT LEAST {spec['min_scenes']} scenes and STRICTLY {spec['min_words'] + 12} to {spec['max_words'] - 5} total spoken words across all scenes!"
        )
        try:
            raw2 = _call_gemini_json(expand_prompt, prefer_full=False)
            scenes2 = _parse_scenes(raw2)
            wc2 = sum(len(s["narration"].split()) for s in scenes2)
            if wc2 > wc or len(scenes2) > len(scenes):
                raw, scenes, wc = raw2, scenes2, wc2
        except Exception as exc:
            print(f"[03_script] Expand retry warn (keeping previous draft): {exc}", flush=True)

    def _ending_repeat_reason(sc_list: list[dict[str, Any]]) -> str:
        if len(sc_list) < 2:
            return ""
        first_w = set(re.findall(r"[a-z0-9]{3,}", sc_list[0]["narration"].lower()))
        last_sc = sc_list[-1]
        last_n = last_sc["narration"].strip()
        last_w = set(re.findall(r"[a-z0-9]{3,}", last_n.lower()))
        if first_w and last_w:
            overlap = len(first_w & last_w) / max(1, min(len(first_w), len(last_w)))
            if overlap >= 0.55:
                return f"final scene repeats Scene 1 ({overlap:.0%} overlap)"
        if "LOOP" in (last_sc.get("screen_label", "") + " " + last_sc.get("prop_text", "")).upper():
            return "fake LOOP screen label detected"
        if re.search(r"(\.\.\.|…|\b(?:which is why|that is why|that's why|because|can|remember that)\W*)$", last_n, re.I):
            return f"unfinished cliffhanger ending: '{last_n[-32:]}'"
        # Also catch penultimate scene trailing off into a repeated final scene
        if len(sc_list) >= 3 and re.search(r"(\.\.\.|…)$", sc_list[-2]["narration"].strip()):
            return "penultimate scene trails off with '...'"
        return ""

    bad_end = _ending_repeat_reason(scenes)
    if bad_end:
        print(f"[03_script] Ending guard triggered ({bad_end}) -> regenerating clean standalone ending...", flush=True)
        fix_prompt = (
            prompt
            + f"\n\nCRITICAL ENDING FIX: Your previous draft failed validation because: {bad_end}. "
            f"Do NOT repeat Scene 1 at the end, do NOT write 'LOOP' or 'ENDLESS LOOP', and do NOT leave ANY sentence unfinished with '...' or 'which is why'! "
            f"Make the final scene a brand-new, complete, witty closing sentence ending cleanly with '.' or '!'."
        )
        try:
            raw_fix = _call_gemini_json(fix_prompt, prefer_full=is_extended)
            scenes_fix = _parse_scenes(raw_fix)
            wc_fix = sum(len(s["narration"].split()) for s in scenes_fix)
            if len(scenes_fix) >= spec["min_scenes"] - 1 and wc_fix >= max(spec["min_words"] - 80, wc - 120) and not _ending_repeat_reason(scenes_fix):
                raw, scenes, wc = raw_fix, scenes_fix, wc_fix
        except Exception as exc:
            print(f"[03_script] Ending fix retry warn: {exc}", flush=True)

    # Hard deterministic fallback: if final scene STILL duplicates Scene 1, drop it & renumber cleanly
    if len(scenes) > spec["min_scenes"]:
        first_w = set(re.findall(r"[a-z0-9]{3,}", scenes[0]["narration"].lower()))
        last_w = set(re.findall(r"[a-z0-9]{3,}", scenes[-1]["narration"].lower()))
        if first_w and last_w and (len(first_w & last_w) / max(1, min(len(first_w), len(last_w)))) >= 0.60:
            print("[03_script] Stripping duplicate Scene-1 echo from final scene!", flush=True)
            scenes = scenes[:-1]
            scenes[-1]["role"] = "payoff"
            scenes[-1]["narration"] = re.sub(r"(\.\.\.|…)+$", ".", scenes[-1]["narration"].strip())

    if len(scenes) < spec["min_scenes"] - 1:
        raise ValueError(f"Storyboard produced only {len(scenes)} valid scenes for {fmt} (need >= {spec['min_scenes'] - 1}).")

    is_vertical_short = fmt in ("short", "short_long")
    raw_title = re.sub(r"#shorts\b", "", (raw.get("video_title") or item["title"]).strip(), flags=re.I).strip()
    if len(raw_title) > 68:
        raw_title = raw_title[:65].rsplit(" ", 1)[0].strip()
    video_title = f"{raw_title} #Shorts" if is_vertical_short else raw_title

    ch = " ".join((raw.get("cover_headline") or "WAIT... IS THIS REAL?!").upper().split()[:7])
    hashtags = [h if h.startswith("#") else f"#{h}" for h in (raw.get("hashtags") or hashtags_default)[:6]]
    if is_vertical_short and "#Shorts" not in hashtags:
        hashtags.insert(0, "#Shorts")
    if is_wide:
        hashtags = [h for h in hashtags if h.lower() != "#shorts"]
    if "#StickMindFacts" not in hashtags:
        hashtags.append("#StickMindFacts")

    tags = [str(t).strip().lower() for t in (raw.get("tags") or []) if str(t).strip()]
    base_tags = ["fun facts", "did you know", "stickman animation", "weird facts", "mind blowing facts", "stickmind facts"]
    if is_vertical_short:
        base_tags.extend(["animated shorts", "youtube shorts"])
    else:
        base_tags.extend(["explained", "mini documentary", "weird science"])
    for bt in base_tags:
        if bt not in tags:
            tags.append(bt)

    comment_bait = (raw.get("comment_bait") or "Did you know this before today? Drop your reaction below!").strip()
    pinned_comment = (raw.get("pinned_comment") or f"{comment_bait} 👇").strip()
    pillar = item["pillar"]
    desc_hook = (raw.get("description_hook") or scenes[0]["narration"]).strip()
    video_description = (
        f"{desc_hook}\n\n"
        f"💬 {comment_bait}\n\n"
        f"Subscribe to {CHANNEL_NAME} for 5 animated Shorts + 1 deep-dive mini-explainer every single day — real mysteries, weird science, hidden history, brain tricks, and wild nature!\n\n"
        f"📂 Playlist: {PILLAR_PLAYLISTS[pillar]}\n"
        f"{' '.join(hashtags)}"
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tag_prefix = "long" if is_wide else f"s{slot_cfg['slot']}"
    job_id = f"{stamp}_{tag_prefix}_{slugify(raw_title, max_len=32)}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Calmer storytelling pace (+8%) on 16:9 Long, crisp (+10%) on 2m30s Extended Short, punchy (+12%) on quick Short
    v_rate = "+8%" if is_wide else ("+10%" if fmt == "short_long" else voice["rate"])
    word_count = len(" ".join(s["narration"] for s in scenes).split())

    # Ready-to-copy Cross-Platform Caption (TikTok / Facebook Reels / Instagram Reels — zero #Shorts!)
    xp_tags = ["#fyp", "#funfacts", "#didyouknow", "#stickman", "#weirdfacts", "#learnontiktok", "#reels", "#StickMindFacts"]
    cross_platform_caption = f"{raw_title} 🤯\n\n{comment_bait}\n\n{' '.join(xp_tags)}"

    script = {
        "job_id": job_id,
        "format": fmt,
        "item_id": item["id"],
        "topic_score": int(topic_eval.get("total_score", 80)),
        "source": item["source"],
        "source_url": item.get("url", ""),
        "pillar": pillar,
        "pillar_badge": PILLAR_BADGES[pillar],
        "playlist": PILLAR_PLAYLISTS[pillar],
        "theme_id": PILLAR_THEME_MAP.get(pillar, "sketchbook"),
        "slot": slot_cfg["slot"],
        "scheduled_time_utc": slot_cfg["time_utc"],
        "audience_wave": slot_cfg["audience_wave"],
        "hook_id": hook["id"],
        "hook_name": hook["name"],
        "voice_id": voice["voice"],
        "voice_rate": v_rate,
        "voice_pitch": voice["pitch"],
        "voice_style": voice["style"],
        "hero_photo_query": (raw.get("hero_photo_query") or raw_title[:45]).strip(),
        "video_title": video_title,
        "title_ab_alt": (raw.get("title_ab_alt") or raw_title)[:72],
        "cover_headline": ch,
        "comment_bait": comment_bait,
        "pinned_comment": pinned_comment,
        "cross_platform_caption": cross_platform_caption,
        "video_description": video_description,
        "hashtags": hashtags,
        "tags": tags[:15],
        "word_count": word_count,
        "scenes": scenes,
    }

    (job_dir / "topic_eval.json").write_text(json.dumps(topic_eval, ensure_ascii=False, indent=2), encoding="utf-8")
    (job_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (job_dir / "caption.txt").write_text(
        f"FORMAT: {fmt.upper()} ({spec['width']}x{spec['height']})\n"
        f"TITLE: {script['video_title']}\n"
        f"ALT TITLE (A/B): {script['title_ab_alt']}\n"
        f"THUMBNAIL / COVER HEADLINE: {script['cover_headline']}\n"
        f"TOPIC VIRAL SCORE: {script['topic_score']}/100 | WORDS: {word_count}\n"
        f"PLAYLIST: {script['playlist']}\n"
        f"VOICE: {script['voice_id']} | HOOK: {script['hook_name']}\n"
        f"PEAK SLOT: #{slot_cfg['slot']} ({slot_cfg['time_utc']} UTC / {slot_cfg['label_est']} / {slot_cfg['label_vn']})\n\n"
        f"--- DESCRIPTION ---\n{script['video_description']}\n\n"
        f"--- PINNED COMMENT ---\n{script['pinned_comment']}\n\n"
        f"--- TIKTOK / FB REELS / IG REELS CAPTION ---\n{cross_platform_caption}\n",
        encoding="utf-8",
    )

    # Archive compact Short script snapshot in state/recent_scripts/ (keeps latest 35 for Sunday Top 5 Compilation!)
    if fmt == "short":
        try:
            RECENT_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
            (RECENT_SCRIPTS_DIR / f"{job_id}.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
            old_files = sorted(RECENT_SCRIPTS_DIR.glob("*.json"), reverse=True)[35:]
            for of in old_files:
                of.unlink(missing_ok=True)
        except Exception:
            pass

    mark_item_status(int(item["id"]), "scripted")
    upsert_video_record(
        {
            "job_id": job_id,
            "item_id": item["id"],
            "format": fmt,
            "slot": slot_cfg["slot"],
            "pillar": pillar,
            "hook_id": hook["id"],
            "voice_id": voice["voice"],
            "video_title": video_title,
            "topic_score": script["topic_score"],
            "status": "scripted",
        }
    )
    export_git_registries()

    print(f"[03_script] Created {fmt.upper()} job {job_id} | topic={script['topic_score']}/100 | {word_count} words | {len(scenes)} scenes", flush=True)
    return {"stage": "03_write_storyboard", "format": fmt, "job_id": job_id, "job_dir": str(job_dir), "topic_score": script["topic_score"], "scenes": len(scenes)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 03: Write Viral English Script & Stickman Storyboard (Short or <=2m Long)")
    parser.add_argument("--slot", type=int, default=1, choices=[1, 2, 3, 4, 5, 6])
    parser.add_argument("--format", dest="fmt", choices=["short", "short_long", "long"], default="short")
    args = parser.parse_args()
    print(json.dumps(run_storyboard(slot=args.slot, fmt=args.fmt), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
