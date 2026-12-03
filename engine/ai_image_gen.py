"""Cinema Motion v6.2 — Free AI 3D Cinematic Illustration Generator (Cloudflare Workers AI Flux-1-Schnell).

Generates vivid, zero-text 3D documentary illustrations (Pixar x National Geographic style) for abstract,
historical, microscopic, or "what-if" scenes where real stock footage does not exist — at $0 cost using
Cloudflare Workers AI Free Tier (10,000 daily free neurons, auto-resetting at 00:00 UTC).

Safely circuit-breaks on HTTP 429/403 so jobs gracefully fall back to Wikimedia / Pexels HD visuals with zero delay.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from config.settings import STATE_DIR

USER_AGENT = "StickMindFactsFlux3D/6.2 (https://github.com/lehunghup6-lang/stickmind-facts-youtube)"
MODEL_SLUG = "@cf/black-forest-labs/flux-1-schnell"

# Process-wide circuit breaker: if Cloudflare daily 10,000 neurons are depleted, stop calling immediately for this run.
_CF_DISABLED_FOR_RUN = False

PILLAR_STYLE_HINTS: dict[str, str] = {
    "science": "sleek sci-fi engineering and physics visualization, dramatic cyan and golden rim lighting",
    "brain_body": "vivid stylized 3D anatomical and psychological visualization, glowing bioluminescent accents, studio dark background",
    "mysteries": "moody atmospheric documentary scene, dramatic volumetric mist and spotlight beam, deep cinematic shadows",
    "history": "rich cinematic historical diorama render, warm dramatic museum spotlighting, ultra-detailed textures",
    "animals": "ultra-detailed wildlife documentary 3D close-up render, golden hour cinematic lighting, vivid natural colors",
}


def get_cf_credentials() -> tuple[str, str]:
    """Resolve Cloudflare Account ID & API Token from ENV (GitHub Actions) or local config files."""
    acct = os.environ.get("CF_ACCOUNT_ID", "").strip()
    tok = os.environ.get("CF_API_TOKEN", "").strip()
    if acct and tok:
        return acct, tok

    candidates = [
        STATE_DIR / "cloudflare.local.json",
        Path.home() / ".gemini" / "config" / "cloudflare" / "credentials.json",
    ]
    for p in candidates:
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                a = str(d.get("account_id") or d.get("CF_ACCOUNT_ID") or "").strip()
                t = str(d.get("api_token") or d.get("CF_API_TOKEN") or "").strip()
                if a and t:
                    return a, t
            except Exception:
                continue
    return "", ""


def is_flux_available() -> bool:
    if _CF_DISABLED_FOR_RUN:
        return False
    acct, tok = get_cf_credentials()
    return bool(acct and tok)


def _sanitize_subject(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\s,.-]", " ", (text or "").strip())
    s = re.sub(r"\s+", " ", s).strip()
    return s[:160]


def build_3d_cinematic_prompt(subject: str, pillar: str = "science", extra_context: str = "") -> str:
    """Build a crisp, brand-safe, ZERO-TEXT 3D cinematic documentary prompt for Flux-1-Schnell."""
    subj = _sanitize_subject(subject)
    ctx = _sanitize_subject(extra_context)
    style = PILLAR_STYLE_HINTS.get(pillar, PILLAR_STYLE_HINTS["science"])
    core = f"{subj}, {ctx}" if (ctx and ctx.lower() not in subj.lower()) else subj
    return (
        f"Ultra detailed 3D cinematic documentary render of {core}, {style}, "
        "Pixar meets National Geographic visual quality, crisp central focal subject, "
        "rich contrast and vibrant colors, shallow depth of field, clean composition, "
        "strictly no text, no letters, no numbers, no watermark, no signs, no UI overlay"
    )


def generate_flux_3d_image(
    subject: str,
    out_jpg: Path,
    *,
    pillar: str = "science",
    extra_context: str = "",
    steps: int = 4,
    timeout: int = 35,
) -> dict[str, Any] | None:
    """Generate 1 crisp 3D cinematic JPEG via Cloudflare Workers AI Flux-1-Schnell ($0 Free Tier)."""
    global _CF_DISABLED_FOR_RUN
    if _CF_DISABLED_FOR_RUN:
        return None
    acct, tok = get_cf_credentials()
    if not acct or not tok or not subject.strip():
        return None

    prompt = build_3d_cinematic_prompt(subject, pillar=pillar, extra_context=extra_context)
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{MODEL_SLUG}"
    try:
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {tok}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            json={"prompt": prompt, "steps": max(2, min(8, int(steps)))},
            timeout=timeout,
        )
        if resp.status_code in (401, 403, 429):
            _CF_DISABLED_FOR_RUN = True
            print(
                f"[ai_image_gen] Cloudflare Flux paused for this run (HTTP {resp.status_code}); "
                "using Wikimedia/Pexels HD fallback cleanly.",
                flush=True,
            )
            return None
        if resp.status_code != 200:
            return None

        ct = (resp.headers.get("Content-Type") or "").lower()
        img_bytes: bytes | None = None
        if "json" in ct:
            data = resp.json()
            res = data.get("result") or {}
            b64 = res.get("image") if isinstance(res, dict) else None
            if b64:
                img_bytes = base64.b64decode(b64)
        elif ct.startswith("image/") or len(resp.content) > 25_000:
            img_bytes = resp.content

        if not img_bytes or len(img_bytes) < 20_000:
            return None

        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        if min(im.width, im.height) < 512:
            return None
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        im.save(out_jpg, "JPEG", quality=93, optimize=True)
        return {
            "source": "cloudflare_flux_3d",
            "model": MODEL_SLUG,
            "query": subject,
            "width": im.width,
            "height": im.height,
        }
    except Exception as exc:
        print(f"[ai_image_gen] Flux skip ({subject[:32]}): {exc}", flush=True)
        return None
