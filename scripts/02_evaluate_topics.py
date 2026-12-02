"""Script 02 — Đánh Giá Chủ Đề & Chấm Điểm Khả Năng Viral (Topic Viral Evaluator, Standalone CLI).

Scores candidate topics 0..100 BEFORE spending render/TTS/API time across 5 viral criteria:
  1. Curiosity Gap & Scroll-Stop Power (0..25)
  2. Stickman Animation & Visual Gag Potential (0..20)
  3. Global Tier-1 English Audience Appeal — US/UK/CA/AU (0..20)
  4. Shareability & Comment Debate Trigger (0..20)
  5. YouTube Policy & Monetization Safety (0..15)

Verdicts:
  - >= 86 : `viral_gold` (Priority queue!)
  - 72..85: `approve`    (Ready for production)
  - < 72  : `reject`     (Auto-skipped so low-CTR or boring topics NEVER pollute the channel!)

Usage:
    python -m scripts.02_evaluate_topics --limit 15
    python -m scripts.02_evaluate_topics --pillar science --limit 10
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

import requests

from config.settings import GEMINI_MODELS, load_gemini_keys
from storage.store import export_git_registries, fetch_unevaluated_items, save_topic_evaluation

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _call_gemini_eval_batch(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = load_gemini_keys()
    if not keys:
        return []
    compact = [
        {"id": it["id"], "pillar": it["pillar"], "source": it["source"], "lang": it["lang"], "title": it["title"], "summary": it.get("summary", "")[:220]}
        for it in items
    ]
    prompt = f"""You are the Chief Viral Content Strategist for "StickMind Facts", an English-language stickman cartoon YouTube Shorts channel targeting US/UK/CA/AU audiences.

Evaluate EACH candidate topic below for YouTube Shorts & 3-5m Long-form viral potential (0-100 total):
- curiosity_gap (0-25): Instant "WAIT... WHAT?!" shock or mystery in first 2 seconds? Give top scores (22-25) to our 3 proven >10M-view outlier archetypes:
  (a) Hidden Engineering in Everyday Objects ('Why Is There a Hole in...', 'Why Saw Teeth Are Bent', 'Unusual Design of...')
  (b) YOU / Body Paradox & What-If Survival ('Why Your...', 'What If You...', 'Can You Survive...')
  (c) Absurd / Shocking Real Micro-History & Smart Wild Nature Rules
- visualizability (0-20): Can a stickman + funny cartoon props/real photo act this out clearly?
- global_tier1_appeal (0-20): Will US/UK/CA/AU viewers care (NOT overly local/obscure)?
- comment_share_trigger (0-20): Will viewers argue, try it themselves, or share it?
- safety (0-15): 100% YouTube advertiser-safe (no gore, medical cures, politics, NSFW)? If unsafe, set safety=0 and total=0.

Also write:
- `english_angle`: 1 sharp English hook angle (<= 14 words)
- `reason`: 1 concise sentence explaining the score

TOPICS TO EVALUATE:
{json.dumps(compact, ensure_ascii=False)}

Return STRICT JSON array ONLY:
[
  {{
    "id": 123,
    "curiosity_gap": 22,
    "visualizability": 18,
    "global_tier1_appeal": 19,
    "comment_share_trigger": 17,
    "safety": 15,
    "english_angle": "One concrete wall literally slowed down Earth's spin.",
    "reason": "Massive scale shock with easy visual globe + dam diagram."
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
                        "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
                    },
                    timeout=45,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
                    arr = json.loads(txt)
                    if isinstance(arr, list):
                        print(f"[02_eval] Gemini evaluated {len(arr)} topics via {kid}/{model}", flush=True)
                        return arr
            except Exception:
                continue
    return []


def _heuristic_eval(it: dict[str, Any]) -> dict[str, Any]:
    """Deterministic fallback topic scorer if AI quota temporarily unavailable."""
    pop = int(it.get("popularity") or 0)
    is_en = it.get("lang") == "en"
    curiosity = 22 if pop >= 900000 else (19 if pop >= 750000 else 16)
    visual = 17 if it["pillar"] in ("science", "animals", "mysteries") else 15
    global_ap = 18 if is_en else 15
    share = 16
    safety = 15
    return {
        "id": it["id"],
        "curiosity_gap": curiosity,
        "visualizability": visual,
        "global_tier1_appeal": global_ap,
        "comment_share_trigger": share,
        "safety": safety,
        "english_angle": it["title"][:90],
        "reason": "Scored via popularity & pillar heuristic fallback.",
    }


def run_evaluate(pillar: str | None = None, limit: int = 12) -> dict[str, Any]:
    candidates = fetch_unevaluated_items(pillar=pillar, limit=limit)
    if not candidates:
        print("[02_eval] All topics already evaluated!", flush=True)
        return {"stage": "02_evaluate_topics", "evaluated": 0, "approved": 0, "rejected": 0}

    ai_scores = _call_gemini_eval_batch(candidates)
    score_map = {int(x["id"]): x for x in ai_scores if "id" in x}

    approved, gold, rejected = 0, 0, 0
    results: list[dict[str, Any]] = []
    for it in candidates:
        ev = score_map.get(int(it["id"])) or _heuristic_eval(it)
        c = min(25, max(0, int(ev.get("curiosity_gap", 15))))
        v = min(20, max(0, int(ev.get("visualizability", 14))))
        g = min(20, max(0, int(ev.get("global_tier1_appeal", 14))))
        sh = min(20, max(0, int(ev.get("comment_share_trigger", 14))))
        sf = min(15, max(0, int(ev.get("safety", 15))))
        total = 0 if sf < 10 else (c + v + g + sh + sf)
        verdict = "viral_gold" if total >= 86 else ("approve" if total >= 72 else "reject")
        payload = {
            "total_score": total,
            "verdict": verdict,
            "breakdown": {"curiosity_gap": c, "visualizability": v, "global_tier1_appeal": g, "comment_share_trigger": sh, "safety": sf},
            "english_angle": ev.get("english_angle", ""),
            "reason": ev.get("reason", ""),
        }
        save_topic_evaluation(int(it["id"]), total, verdict, payload)
        if verdict == "viral_gold":
            gold += 1
            approved += 1
        elif verdict == "approve":
            approved += 1
        else:
            rejected += 1
        results.append({"id": it["id"], "pillar": it["pillar"], "score": total, "verdict": verdict, "title": it["title"][:70]})

    export_git_registries()
    results.sort(key=lambda x: x["score"], reverse=True)
    summary = {
        "stage": "02_evaluate_topics",
        "evaluated": len(results),
        "viral_gold": gold,
        "approved": approved,
        "rejected": rejected,
        "top_topics": results[:8],
    }
    print(f"[02_eval] Evaluated {len(results)} topics -> viral_gold={gold}, approved={approved}, rejected={rejected}", flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 02: Evaluate Topics & Viral Potential Score (0-100)")
    parser.add_argument("--pillar", type=str, default=None)
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    print(json.dumps(run_evaluate(pillar=args.pillar, limit=args.limit), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
