"""Script 12 — Daily Viral Community Quiz Card (1080x1350) & Multi-Platform Trivia Publisher (Booster #6).

Capabilities:
  1. Generates a high-curiosity 4-option English trivia question tied to a recent StickMind Facts video or top fact,
     deduplicated via `state/community_polls.json`.
  2. Renders a Studio Pro v4 1080x1350 (4:5 portrait) Quiz Card (`state/quiz_cards/<poll_id>.png`) featuring:
     - Pillar-matched dark-studio radial spotlight backdrop + glowing floor
     - Tracked BeVietnamPro editorial typography + 4 frosted glass A/B/C/D option cards
     - 2x anti-aliased Hero Stickman Pip reacting on stage
  3. Automatically publishes the Quiz Card + Question caption directly to the Facebook Page via Meta Graph API
     (`POST /{page_id}/photos`, plus spoiler-padded Answer Reveal first comment — zero external YouTube links
     so Facebook reach stays 100% unthrottled!) whenever `FB_PAGE_ID` & `FB_PAGE_ACCESS_TOKEN` are available.
  4. Saves a 1-click YouTube Community Poll card to `state/latest_community_poll.txt` & optionally notifies Telegram.

Usage:
    python -m scripts.12_generate_community_poll --post-fb --notify
    python -m scripts.12_generate_community_poll --count 4
    python -m scripts.12_generate_community_poll --publish-fb-id poll_0004
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

from config.settings import (
    CHANNEL_HANDLE,
    CHANNEL_NAME,
    COMMUNITY_POLLS_JSON,
    GEMINI_MODELS,
    PILLAR_BADGES,
    PILLAR_THEME_MAP,
    STATE_DIR,
    VISUAL_THEMES,
    load_gemini_keys,
    resolve_font,
)
from engine.stickman_rig import CORAL, MINT, SKY, WHITE, YELLOW, draw_stickman_aa
from engine.thumbnail_maker import build_studio_backdrop, draw_soft_shadow_text, draw_tracked_text
from storage.store import get_conn, list_uploaded_videos, now_iso

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

LATEST_POLL_TXT = STATE_DIR / "latest_community_poll.txt"
QUIZ_CARDS_DIR = STATE_DIR / "quiz_cards"
QUIZ_CARDS_DIR.mkdir(parents=True, exist_ok=True)
GRAPH_BASE = "https://graph.facebook.com/v21.0"
OPTION_LETTERS = ["A", "B", "C", "D"]
OPTION_COLORS = [YELLOW, SKY, CORAL, MINT]


def _font(role: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(role), size)


def _strip_emojis(text: str) -> str:
    """Remove non-BMP emoji characters that render as empty boxes in PIL TrueType fonts."""
    cleaned = "".join(ch for ch in (text or "") if ord(ch) < 0x2600 or (0x2000 <= ord(ch) <= 0x206F))
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _wrap_lines(d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 4) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and d.textbbox((0, 0), cand, font=font)[2] > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def _load_poll_history() -> list[dict[str, Any]]:
    if COMMUNITY_POLLS_JSON.exists():
        try:
            data = json.loads(COMMUNITY_POLLS_JSON.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_poll_history(history: list[dict[str, Any]]) -> None:
    COMMUNITY_POLLS_JSON.write_text(json.dumps(history[-120:], ensure_ascii=False, indent=2), encoding="utf-8")


def _load_fb_credentials() -> tuple[str, str]:
    page_id = os.environ.get("FB_PAGE_ID", "").strip()
    token = os.environ.get("FB_PAGE_ACCESS_TOKEN", "").strip()
    if page_id and token:
        return page_id, token
    local_p = STATE_DIR / "fb_page_token.local.json"
    if local_p.exists():
        try:
            cfg = json.loads(local_p.read_text(encoding="utf-8"))
            page_id = page_id or str(cfg.get("FB_PAGE_ID") or cfg.get("page_id") or "").strip()
            token = token or str(cfg.get("FB_PAGE_ACCESS_TOKEN") or cfg.get("page_access_token") or cfg.get("access_token") or "").strip()
        except Exception:
            pass
    return page_id, token


def render_quiz_card_1080x1350(poll_entry: dict[str, Any], out_path: Path | None = None) -> Path:
    """Render a Studio Pro v4 1080x1350 (4:5 portrait) Quiz Card for Facebook & YouTube Community feeds."""
    W, H = 1080, 1350
    floor_y = 1246
    pillar = poll_entry.get("pillar", "science")
    theme_id = PILLAR_THEME_MAP.get(pillar, "sketchbook")
    theme = VISUAL_THEMES.get(theme_id, VISUAL_THEMES["sketchbook"])
    accent = theme.get("accent", YELLOW)

    img = build_studio_backdrop(W, H, theme, floor_y=floor_y, spotlight_cy_ratio=0.30)
    d = ImageDraw.Draw(img, "RGBA")

    # 1) Tracked Editorial Eyebrow
    badge = PILLAR_BADGES.get(pillar, "DAILY TRIVIA")
    eyebrow = f"DAILY BRAIN QUIZ  •  {badge}"
    draw_tracked_text(d, W // 2, 56, eyebrow, _font("comic_semi", 21), (accent[0], accent[1], accent[2], 240), tracking=6)

    # 2) Clean Wrapped Display Question (emoji-free for crisp TTF rendering)
    q_clean = _strip_emojis(poll_entry.get("question", ""))
    q_font = _font("display", 46)
    q_lines: list[str] = []
    for sz in (46, 42, 38, 34):
        cand_f = _font("display", sz)
        cand_lines = _wrap_lines(d, q_clean, cand_f, max_w=920, max_lines=4)
        # Ensure we didn't truncate words awkwardly
        if len(" ".join(cand_lines).split()) >= len(q_clean.split()) or sz == 34:
            q_font = cand_f
            q_lines = cand_lines
            break

    lh_q = d.textbbox((0, 0), "Ag", font=q_font)[3] + 12
    qy = 114
    for ln in q_lines:
        lw = d.textbbox((0, 0), ln, font=q_font)[2]
        draw_soft_shadow_text(d, ((W - lw) // 2, qy), ln, q_font, WHITE, shadow_offset=5)
        qy += lh_q

    # Accent divider bar under Question
    div_y = qy + 10
    d.rounded_rectangle([W // 2 - 52, div_y, W // 2 + 52, div_y + 5], radius=3, fill=accent)

    # 3) 4 Sleek Glassmorphic Option Cards (A / B / C / D)
    options = poll_entry.get("options") or []
    card_x0, card_x1 = 76, W - 76
    card_h = 104
    card_gap = 20
    oy = max(392, div_y + 34)
    # Keep bottom clear for CTA + Pip
    if oy + 4 * card_h + 3 * card_gap > 955:
        oy = 955 - (4 * card_h + 3 * card_gap)

    for idx, opt in enumerate(options[:4]):
        opt_clean = _strip_emojis(str(opt))
        col_badge = OPTION_COLORS[idx % len(OPTION_COLORS)]
        # Soft drop shadow + dark frosted glass option card
        d.rounded_rectangle([card_x0 + 4, oy + 7, card_x1 + 4, oy + card_h + 7], radius=24, fill=(3, 6, 15, 165))
        d.rounded_rectangle(
            [card_x0, oy, card_x1, oy + card_h],
            radius=24,
            fill=(20, 29, 54, 232),
            outline=(col_badge[0], col_badge[1], col_badge[2], 145),
            width=2,
        )
        # Circular A/B/C/D badge
        br = 30
        bcx, bcy = card_x0 + 54, oy + card_h // 2
        d.ellipse([bcx - br, bcy - br, bcx + br, bcy + br], fill=col_badge)
        f_let = _font("display", 30)
        lbb = d.textbbox((0, 0), OPTION_LETTERS[idx], font=f_let)
        lw_l, lh_l = lbb[2] - lbb[0], lbb[3] - lbb[1]
        d.text((bcx - lw_l // 2, bcy - lh_l // 2 - lbb[1]), OPTION_LETTERS[idx], font=f_let, fill=(12, 18, 34))

        # Auto-fit option text (1 or 2 clean lines vertically centered)
        txt_x0 = card_x0 + 106
        avail_w = card_x1 - txt_x0 - 28
        f_opt = _font("comic_bold", 30)
        opt_lines = [opt_clean]
        for sz in (30, 27, 24):
            cf = _font("comic_bold", sz)
            if d.textbbox((0, 0), opt_clean, font=cf)[2] <= avail_w:
                f_opt = cf
                opt_lines = [opt_clean]
                break
        else:
            f_opt = _font("comic_bold", 25)
            opt_lines = _wrap_lines(d, opt_clean, f_opt, max_w=avail_w, max_lines=2)

        ref_bb = d.textbbox((0, 0), "Ag", font=f_opt)
        line_h = ref_bb[3] - ref_bb[1]
        gap_in = 8
        tot_h = len(opt_lines) * line_h + gap_in * max(0, len(opt_lines) - 1)
        ty = oy + (card_h - tot_h) // 2 - ref_bb[1]
        for oln in opt_lines:
            d.text((txt_x0, ty), oln, font=f_opt, fill=(248, 250, 252, 248))
            ty += line_h + gap_in

        oy += card_h + card_gap

    # 4) Bottom Action Row: Left Bold CTA + Right 2x AA Thinking Pip
    cta_y = 1022
    draw_soft_shadow_text(d, (88, cta_y), "DROP YOUR GUESS", _font("display", 42), YELLOW, shadow_offset=4)
    draw_soft_shadow_text(d, (88, cta_y + 56), "IN THE COMMENTS!", _font("comic_bold", 34), WHITE, shadow_offset=4)

    sub_tag = "NO GOOGLING  •  90% GUESS WRONG"
    f_sub = _font("comic_semi", 19)
    stb = d.textbbox((0, 0), sub_tag, font=f_sub)
    sw_t = stb[2] - stb[0]
    d.rounded_rectangle(
        [88, cta_y + 118, 88 + sw_t + 36, cta_y + 158],
        radius=20,
        fill=(accent[0], accent[1], accent[2], 32),
        outline=(accent[0], accent[1], accent[2], 140),
        width=2,
    )
    d.text((106, cta_y + 126), sub_tag, font=f_sub, fill=accent)

    draw_stickman_aa(
        img, 845, floor_y, scale=0.72,
        pose="thinking_scratch", expression="curious", t=0.45, lip_open=0.1,
        theme=theme, boil_tick=1, is_hero=True, facing=-1,
        speech_bubble="A, B, C OR D?",
        font_bubble_path=resolve_font("comic_bold"), font_bubble_size=28,
    )

    # 5) Subtle centered footer handle
    d2 = ImageDraw.Draw(img, "RGBA")
    draw_tracked_text(d2, W // 2, 1286, CHANNEL_HANDLE.upper(), _font("comic_semi", 19), (203, 213, 225, 165), tracking=5)

    out_p = out_path or (QUIZ_CARDS_DIR / f"{poll_entry['id']}.png")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_p, "PNG", optimize=True)
    return out_p


def _clean_fb_reveal(reveal: str) -> str:
    """Keep Facebook reveal comment high-reach by replacing external YouTube links with native page CTA."""
    cleaned = re.sub(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)/\S+", "", reveal or "", flags=re.I)
    cleaned = re.sub(r"Watch (?:the full |our full |our )?animated (?:story|mystery|breakdown).*?$", "", cleaned, flags=re.I | re.M).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" 👇:")
    return f"{cleaned}\n\n🎬 Watch the full animated explanation right here on {CHANNEL_NAME}!"


def publish_poll_to_facebook(poll_entry: dict[str, Any], card_path: Path) -> dict[str, Any]:
    """Publish the 1080x1350 Quiz Card directly to Facebook Page + spoiler-padded answer reveal comment."""
    page_id, token = _load_fb_credentials()
    if not page_id or not token:
        return {"ok": False, "skipped": True, "reason": "missing_fb_credentials"}

    opts = poll_entry.get("options") or []
    opt_lines = "\n".join(f"{OPTION_LETTERS[i]}) {opts[i]}" for i in range(min(4, len(opts))))
    fb_reveal = _clean_fb_reveal(poll_entry.get("answer_reveal_comment", ""))
    caption = (
        f"🧠 DAILY BRAIN QUIZ!\n\n"
        f"{poll_entry['question']}\n\n"
        f"{opt_lines}\n\n"
        f"👇 Comment A, B, C, or D BEFORE tapping See More!\n"
        f".\n.\n.\n.\n.\n"
        f"✅ ANSWER: {OPTION_LETTERS[int(poll_entry.get('correct_index', 0))]}) {poll_entry.get('correct_option', '')}\n"
        f"{fb_reveal}\n\n"
        f"#Trivia #FunFacts #DidYouKnow #BrainTeaser #StickMindFacts"
    )

    with open(card_path, "rb") as fh:
        r = requests.post(
            f"{GRAPH_BASE}/{page_id}/photos",
            data={"caption": caption, "published": "true", "access_token": token},
            files={"source": (card_path.name, fh, "image/png")},
            timeout=60,
        )
    if r.status_code != 200:
        return {"ok": False, "http": r.status_code, "error": r.text[:300]}

    res = r.json()
    post_id = res.get("post_id") or res.get("id") or ""
    photo_id = res.get("id") or ""

    # Post spoiler-padded answer reveal as first comment (boosts comment count + teaches viewers!)
    comment_id = ""
    if post_id and poll_entry.get("answer_reveal_comment"):
        fb_reveal = (
            "🤔 Locked in your guess? Scroll down for the answer!\n"
            ".\n.\n.\n.\n"
            f"✅ {_clean_fb_reveal(poll_entry['answer_reveal_comment'])}"
        )
        try:
            cr = requests.post(
                f"{GRAPH_BASE}/{post_id}/comments",
                data={"message": fb_reveal, "access_token": token},
                timeout=30,
            )
            if cr.status_code == 200:
                comment_id = cr.json().get("id", "")
        except Exception as exc:
            print(f"[12_poll] FB answer comment warn: {exc}", flush=True)

    print(f"[12_poll] Published FB Quiz Photo! post_id={post_id} comment_id={comment_id}", flush=True)
    return {
        "ok": True,
        "post_id": post_id,
        "photo_id": photo_id,
        "comment_id": comment_id,
        "url": f"https://www.facebook.com/{post_id}" if post_id else "",
    }


def _call_gemini_poll(prompt: str) -> dict[str, Any]:
    keys = load_gemini_keys()
    last_err = ""
    for kid, api_key in keys:
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
                    },
                    timeout=35,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
                    parsed = json.loads(txt)
                    print(f"[12_poll] Gemini OK via {kid}/{model}", flush=True)
                    return parsed
                last_err = f"{kid}/{model} HTTP {r.status_code}"
            except Exception as exc:
                last_err = f"{kid}/{model} err: {exc}"
    raise RuntimeError(f"All Gemini keys failed for poll generation: {last_err}")


def generate_community_poll(notify: bool = False, post_fb: bool = False) -> dict[str, Any]:
    history = _load_poll_history()
    used_topics = {h.get("source_title", "").lower() for h in history}
    past_questions = [h.get("question", "") for h in history[-20:]]

    # Prefer tying poll to a recently published video (funnels poll voters straight into watching it!)
    recent_vids = list_uploaded_videos(limit=25)
    chosen_source: dict[str, Any] | None = None
    for v in recent_vids:
        t = (v.get("video_title") or "").strip()
        if not t or "compilation" in (v.get("format") or "").lower():
            continue
        if t.lower() not in used_topics and not any(
            len(set(re.findall(r"[a-z]{4,}", t.lower())) & set(re.findall(r"[a-z]{4,}", u))) >= 3
            for u in used_topics
        ):
            chosen_source = {
                "title": t,
                "pillar": v.get("pillar", "science"),
                "url": v.get("youtube_url", ""),
                "summary": "",
            }
            break

    if not chosen_source:
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT title, pillar, summary FROM items WHERE status IN ('approved', 'new') ORDER BY viral_topic_score DESC, popularity DESC LIMIT 30"
            ).fetchall()
            for r in rows:
                t_low = r["title"].lower()
                if t_low not in used_topics and not any(
                    len(set(re.findall(r"[a-z]{4,}", t_low)) & set(re.findall(r"[a-z]{4,}", u))) >= 3
                    for u in used_topics
                ):
                    chosen_source = {"title": r["title"], "pillar": r["pillar"], "url": "", "summary": r["summary"] or ""}
                    break
        finally:
            conn.close()

    if not chosen_source:
        chosen_source = {
            "title": "Weird Real-World Science & History Trivia",
            "pillar": "science",
            "url": "",
            "summary": "Surprising verified real-world engineering, animal, or brain fact.",
        }

    prompt = f"""You are the Community Growth Manager for "{CHANNEL_NAME}", a fun American English animated stickman trivia & facts YouTube & Facebook channel.

Create ONE ultra-clickable 4-option Trivia Poll / Quiz inspired by this real-world topic:
- Topic: {chosen_source['title']}
- Pillar: {chosen_source['pillar']}
- Extra Context: {chosen_source['summary'][:300]}
- Related Video URL (optional): {chosen_source['url']}

DO NOT repeat any of these past poll questions or topics:
{json.dumps(past_questions, ensure_ascii=False)}

COMMUNITY QUIZ BEST PRACTICES:
1. `question`: Short, high-curiosity trivia question in natural English (10-24 words, max 145 chars). VARY the opening style naturally every day (e.g., direct intriguing question, 'Quick check:', 'Weird real-world fact:', 'Be honest:', 'Pop quiz:', or jumping straight into the mystery). DO NOT repeat generic clickbait openers like "90% guess wrong!" or "Only 1% get this right!" across posts!
2. `options`: EXACTLY 4 crisp options (each <= 52 chars — fits YouTube's 65-char limit and looks clean on Quiz Cards!). Make all 4 options plausible so viewers debate in comments!
3. `correct_index`: 0, 1, 2, or 3 (index of the 100% factually true answer).
4. `answer_reveal_comment`: Short, punchy 1-2 sentence reveal + curiosity hook (max 240 chars).
5. 100% advertiser-safe, factually accurate, zero AI clichés.

RETURN STRICT JSON ONLY:
{{
  "question": "...",
  "options": ["Option 1", "Option 2", "Option 3", "Option 4"],
  "correct_index": 1,
  "answer_reveal_comment": "..."
}}"""

    raw = _call_gemini_poll(prompt)
    question = (raw.get("question") or "").strip()[:220]
    options = [str(o).strip()[:60] for o in (raw.get("options") or []) if str(o).strip()][:4]
    if len(options) != 4 or not question:
        raise ValueError(f"Invalid poll response: {raw}")

    c_idx = int(raw.get("correct_index", 0))
    if not (0 <= c_idx <= 3):
        c_idx = 0

    reveal = (raw.get("answer_reveal_comment") or f"Correct answer: {options[c_idx]}!").strip()
    if chosen_source.get("url") and chosen_source["url"] not in reveal:
        reveal = f"{reveal}\n🎬 Watch the animated story: {chosen_source['url']}"

    poll_entry: dict[str, Any] = {
        "id": f"poll_{len(history) + 1:04d}",
        "created_at": now_iso(),
        "pillar": chosen_source["pillar"],
        "source_title": chosen_source["title"],
        "related_url": chosen_source.get("url", ""),
        "question": question,
        "options": options,
        "correct_index": c_idx,
        "correct_option": options[c_idx],
        "answer_reveal_comment": reveal,
        "posted": False,
        "fb_posted": False,
    }

    card_path = render_quiz_card_1080x1350(poll_entry)
    poll_entry["quiz_card_path"] = str(card_path.relative_to(STATE_DIR.parent)).replace("\\", "/")

    fb_res: dict[str, Any] = {}
    if post_fb:
        fb_res = publish_poll_to_facebook(poll_entry, card_path)
        if fb_res.get("ok"):
            poll_entry["fb_posted"] = True
            poll_entry["fb_post_id"] = fb_res.get("post_id", "")
            poll_entry["fb_post_url"] = fb_res.get("url", "")
            poll_entry["fb_posted_at"] = now_iso()

    history.append(poll_entry)
    _save_poll_history(history)

    # Check how many days remain on YouTube Community scheduled queue -> auto-remind if <= 2 days left!
    yt_queue_alert = ""
    try:
        now_utc = datetime.now(timezone.utc)
        future_dates = []
        for h in history:
            sf = h.get("scheduled_for")
            if sf:
                dt = datetime.fromisoformat(str(sf).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt > now_utc:
                    future_dates.append(dt)
        if not future_dates:
            yt_queue_alert = "\n⚠️ YOUTUBE COMMUNITY QUEUE EMPTY! Hãy mở Antigravity hẹn tiếp 10–14 bài YouTube Community mới!"
        else:
            days_left = (max(future_dates) - now_utc).total_seconds() / 86400.0
            if days_left <= 2.2:
                yt_queue_alert = (
                    f"\n⚠️ YOUTUBE COMMUNITY SẮP HẾT LỊCH (còn {days_left:.1f} ngày — bài cuối {max(future_dates).strftime('%Y-%m-%d')})! "
                    f"Hãy kích hoạt Antigravity để hẹn tiếp 10–14 ngày mới!"
                )
    except Exception:
        pass

    formatted = (
        f"🗳️ {CHANNEL_NAME} — Daily Community Quiz ({poll_entry['id']})\n"
        f"{'📘 Facebook Page: PUBLISHED ✅ ' + poll_entry.get('fb_post_url', '') if poll_entry.get('fb_posted') else '📘 Facebook Page: draft'}\n"
        f"{yt_queue_alert}\n\n"
        f"QUESTION:\n{question}\n\n"
        f"OPTIONS:\n"
        f"A) {options[0]}\n"
        f"B) {options[1]}\n"
        f"C) {options[2]}\n"
        f"D) {options[3]}\n\n"
        f"✅ Correct Answer: {OPTION_LETTERS[c_idx]}) {options[c_idx]}\n"
        f"💬 Pinned Reveal Comment:\n{reveal}\n"
    )
    LATEST_POLL_TXT.write_text(formatted, encoding="utf-8")

    if notify:
        try:
            s08 = importlib.import_module("scripts.08_publish_youtube")
            s08.send_telegram_alert(formatted)
        except Exception:
            pass

    print(f"[12_poll] Generated {poll_entry['id']} (card={card_path.name} | fb={'OK' if poll_entry.get('fb_posted') else 'skip'}): {question[:80]}", flush=True)
    return {"ok": True, "stage": "12_generate_community_poll", "fb_result": fb_res, **poll_entry}


def publish_existing_poll_to_fb(poll_id: str) -> dict[str, Any]:
    """Render Quiz Card & publish an existing unposted poll entry from state/community_polls.json to Facebook Page."""
    history = _load_poll_history()
    target = next((h for h in history if h.get("id") == poll_id), None)
    if not target:
        raise ValueError(f"Poll ID not found: {poll_id}")
    card_path = render_quiz_card_1080x1350(target)
    target["quiz_card_path"] = str(card_path.relative_to(STATE_DIR.parent)).replace("\\", "/")
    fb_res = publish_poll_to_facebook(target, card_path)
    if fb_res.get("ok"):
        target["fb_posted"] = True
        target["fb_post_id"] = fb_res.get("post_id", "")
        target["fb_post_url"] = fb_res.get("url", "")
        target["fb_posted_at"] = now_iso()
        _save_poll_history(history)
    return {"ok": bool(fb_res.get("ok")), "poll_id": poll_id, "card": str(card_path), "fb_result": fb_res}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 12: Daily Community Quiz Card (1080x1350) & Facebook Auto-Publisher")
    parser.add_argument("--notify", action="store_true", help="Send generated quiz summary to Telegram")
    parser.add_argument("--post-fb", action="store_true", help="Auto-publish 1080x1350 Quiz Card to Facebook Page via Graph API")
    parser.add_argument("--count", type=int, default=1, help="Generate N unique polls + quiz cards (default: 1)")
    parser.add_argument("--publish-fb-id", type=str, default="", help="Render & publish an existing poll_XXXX entry to Facebook")
    args = parser.parse_args()

    if args.publish_fb_id:
        print(json.dumps(publish_existing_poll_to_fb(args.publish_fb_id), ensure_ascii=False, indent=2), flush=True)
        return

    results = []
    for _ in range(max(1, args.count)):
        results.append(generate_community_poll(notify=args.notify, post_fb=args.post_fb))
    print(json.dumps(results[0] if len(results) == 1 else results, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
