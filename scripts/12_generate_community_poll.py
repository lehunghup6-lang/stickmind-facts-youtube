"""Script 12 — Daily Viral Community Poll Trivia Generator (Booster #6).

YouTube Community Polls get pushed aggressively to NON-subscribers' home feeds for FREE
(often pulling 10x-50x more impressions than new channels' videos, warming up cold viewers
straight into your Shorts!).

Generates a punchy 4-option English trivia poll linked to a recent video or top fact,
deduplicated via `state/community_polls.json`, writes a 1-click copy-paste card to
`state/latest_community_poll.txt`, and optionally delivers it straight to Telegram.

Usage:
    python -m scripts.12_generate_community_poll
    python -m scripts.12_generate_community_poll --notify
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from typing import Any

import requests

from config.settings import CHANNEL_NAME, COMMUNITY_POLLS_JSON, GEMINI_MODELS, STATE_DIR, load_gemini_keys
from storage.store import get_conn, list_uploaded_videos, now_iso

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

LATEST_POLL_TXT = STATE_DIR / "latest_community_poll.txt"


def _load_poll_history() -> list[dict[str, Any]]:
    if COMMUNITY_POLLS_JSON.exists():
        try:
            data = json.loads(COMMUNITY_POLLS_JSON.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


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


def generate_community_poll(notify: bool = False) -> dict[str, Any]:
    history = _load_poll_history()
    used_topics = {h.get("source_title", "").lower() for h in history}
    past_questions = [h.get("question", "") for h in history[-15:]]

    # Prefer tying poll to a recently published video (funnels poll voters straight into watching it!)
    recent_vids = list_uploaded_videos(limit=15)
    chosen_source: dict[str, Any] | None = None
    for v in recent_vids:
        t = (v.get("video_title") or "").strip()
        if t and t.lower() not in used_topics:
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
                "SELECT title, pillar, summary FROM items WHERE status IN ('approved', 'new') ORDER BY viral_topic_score DESC, popularity DESC LIMIT 20"
            ).fetchall()
            for r in rows:
                if r["title"].lower() not in used_topics:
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

    prompt = f"""You are the Community Growth Manager for "{CHANNEL_NAME}", a fun American English animated stickman trivia & facts YouTube channel.

Create ONE ultra-clickable 4-option YouTube Community Poll (Text Poll) inspired by this real-world topic:
- Topic: {chosen_source['title']}
- Pillar: {chosen_source['pillar']}
- Extra Context: {chosen_source['summary'][:300]}
- Related Video URL (optional): {chosen_source['url']}

DO NOT repeat any of these past poll questions:
{json.dumps(past_questions, ensure_ascii=False)}

YOUTUBE COMMUNITY POLL BEST PRACTICES:
1. `question`: Short, curiosity-gap trivia question in natural English (10-28 words, max 160 chars). Add a fun teaser like "90% of people guess wrong! 👀" or "No Googling! 🧠".
2. `options`: EXACTLY 4 crisp options (each <= 55 chars — YouTube's hard limit is 65 chars!). Make all 4 options sound plausible so people debate in the comments!
3. `correct_index`: 0, 1, 2, or 3 (index of the 100% factually true answer).
4. `answer_reveal_comment`: Short, punchy 1-2 sentence reveal + link teaser that the creator can pin in the poll's comments (e.g., "Answer: Option B! ... Watch the full animated story on our channel 👇").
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
    options = [str(o).strip()[:62] for o in (raw.get("options") or []) if str(o).strip()][:4]
    if len(options) != 4 or not question:
        raise ValueError(f"Invalid poll response: {raw}")

    c_idx = int(raw.get("correct_index", 0))
    if not (0 <= c_idx <= 3):
        c_idx = 0

    reveal = (raw.get("answer_reveal_comment") or f"Correct answer: {options[c_idx]}!").strip()
    if chosen_source.get("url") and chosen_source["url"] not in reveal:
        reveal = f"{reveal}\n🎬 Watch the animated story: {chosen_source['url']}"

    poll_entry = {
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
    }

    history.append(poll_entry)
    COMMUNITY_POLLS_JSON.write_text(json.dumps(history[-120:], ensure_ascii=False, indent=2), encoding="utf-8")

    formatted = (
        f"🗳️ {CHANNEL_NAME} — Daily Community Poll ({poll_entry['id']})\n\n"
        f"QUESTION:\n{question}\n\n"
        f"OPTIONS:\n"
        f"1) {options[0]}\n"
        f"2) {options[1]}\n"
        f"3) {options[2]}\n"
        f"4) {options[3]}\n\n"
        f"✅ Correct Answer: {options[c_idx]}\n"
        f"💬 Pinned Reveal Comment:\n{reveal}\n"
    )
    LATEST_POLL_TXT.write_text(formatted, encoding="utf-8")

    if notify:
        try:
            s08 = importlib.import_module("scripts.08_publish_youtube")
            s08.send_telegram_alert(formatted)
        except Exception:
            pass

    print(f"[12_poll] Generated {poll_entry['id']}: {question[:80]}", flush=True)
    return {"ok": True, "stage": "12_generate_community_poll", **poll_entry}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 12: Daily YouTube Community Poll Trivia Generator")
    parser.add_argument("--notify", action="store_true", help="Send generated poll card to Telegram")
    args = parser.parse_args()
    print(json.dumps(generate_community_poll(notify=args.notify), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
