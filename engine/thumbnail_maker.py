"""Editorial Thumbnail Engine v7.1 + Shared Cinematic Dark Backdrop Builder & Cinema Photo Cards.

Upgrades in v7.1:
  - 4 TRULY DISTINCT 16:9 Landscape Layouts (eliminates repetitive Left-Text / Right-Photo lock!):
      1. `cinema_gradient` — Left Bold Split + Pip Bottom-Left + Saliency-Guided Curved Arrow (ONLY style with arrow!)
      2. `vox_highlight`   — FLIPPED Right-Side Headline & Tilted Vox Tape + Bright Photo LEFT + Pip Bottom-Left (NO arrow!)
      3. `magazine_left`   — Bottom Cinema Poster (Full-Bleed Vivid Photo Top + Giant Lower-Band Title + Pip Bottom-Left, NO arrow!)
      4. `clean_duo`       — Full-Width Top Documentary Banner + Open Hero Center/Bottom + Pip Bottom-Right-Safe (NO arrow!)
  - 4 Distinct 9:16 Vertical Layouts (varies both Pip side AND headline vertical band — including Lower-Mid Poster on Style C!).
  - Smart NumPy Visual Saliency Focal Detector (`_find_visual_focal_point`) so arrows point AT the actual visual subject, never empty sky!
  - Dynamic Character Integration (`_draw_pip_with_thumbnail_fx`): thematic backlight rim halo + comic VFX (lightning, '?!', sparks, rays).
  - 6 Rotating Luxury Editorial Palettes (max 2 hues per thumbnail, rotates smoothly even within the same pillar!).
"""
from __future__ import annotations

import math
import re
import zlib
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from config.settings import PILLAR_BADGES, resolve_font
from engine.stickman_rig import (
    draw_cartoon_prop_aa,
    render_stickman_sprite_aa,
)

COVER_STYLES = (
    "cinema_gradient",
    "vox_highlight",
    "magazine_left",
    "clean_duo",
)

# 6 Refined Editorial Luxury Palettes (STRICTLY max 2 hues per thumbnail: Silver/Ivory Lead + 1 Rich Accent!)
EDITORIAL_PALETTES: list[dict[str, Any]] = [
    {
        "name": "champagne_gold",
        "lead_top": (255, 255, 255),
        "lead_bot": (208, 218, 232),
        "acc_top": (254, 243, 180),
        "acc_bot": (245, 168, 28),
        "acc_solid": (252, 211, 77),
        "acc_glow": (245, 178, 35, 70),
        "tape_bg": (250, 204, 21),
        "tape_fg": (10, 14, 24),
        "tint": (7, 10, 20),
    },
    {
        "name": "electric_ice",
        "lead_top": (255, 255, 255),
        "lead_bot": (204, 224, 240),
        "acc_top": (186, 230, 253),
        "acc_bot": (14, 165, 233),
        "acc_solid": (56, 189, 248),
        "acc_glow": (56, 189, 248, 70),
        "tape_bg": (56, 189, 248),
        "tape_fg": (7, 14, 26),
        "tint": (5, 12, 22),
    },
    {
        "name": "cinema_crimson",
        "lead_top": (255, 255, 255),
        "lead_bot": (218, 218, 228),
        "acc_top": (255, 125, 148),
        "acc_bot": (225, 29, 72),
        "acc_solid": (244, 63, 94),
        "acc_glow": (244, 63, 94, 74),
        "tape_bg": (225, 29, 72),
        "tape_fg": (255, 255, 255),
        "tint": (12, 8, 15),
    },
    {
        "name": "luminous_mint",
        "lead_top": (255, 255, 255),
        "lead_bot": (210, 230, 222),
        "acc_top": (167, 243, 208),
        "acc_bot": (16, 185, 129),
        "acc_solid": (52, 211, 153),
        "acc_glow": (52, 211, 153, 68),
        "tape_bg": (52, 211, 153),
        "tape_fg": (6, 18, 14),
        "tint": (5, 14, 12),
    },
    {
        "name": "sunset_amber",
        "lead_top": (255, 251, 235),
        "lead_bot": (228, 216, 196),
        "acc_top": (254, 215, 170),
        "acc_bot": (234, 88, 12),
        "acc_solid": (251, 146, 60),
        "acc_glow": (249, 115, 22, 70),
        "tape_bg": (249, 115, 22),
        "tape_fg": (255, 255, 255),
        "tint": (15, 10, 8),
    },
    {
        "name": "royal_violet",
        "lead_top": (255, 255, 255),
        "lead_bot": (218, 214, 238),
        "acc_top": (221, 214, 254),
        "acc_bot": (139, 92, 246),
        "acc_solid": (167, 139, 250),
        "acc_glow": (139, 92, 246, 72),
        "tape_bg": (139, 92, 246),
        "tape_fg": (255, 255, 255),
        "tint": (10, 8, 22),
    },
]

PILLAR_BASE_PALETTE_IDX: dict[str, int] = {
    "brain_body": 0,  # champagne_gold
    "science": 1,     # electric_ice
    "mysteries": 2,   # cinema_crimson
    "animals": 3,     # luminous_mint
    "history": 4,     # sunset_amber
}


def _font(role: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(role), size)


def draw_tracked_text(
    d: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    tracking: int = 4,
) -> tuple[int, int]:
    """Draw cleanly tracked uppercase editorial text centered at center_x; returns (width, height)."""
    if not text:
        return (0, 0)
    widths = [d.textbbox((0, 0), ch, font=font)[2] for ch in text]
    total_w = sum(widths) + tracking * max(0, len(text) - 1)
    bb_all = d.textbbox((0, 0), text, font=font)
    th = bb_all[3] - bb_all[1]
    x = center_x - total_w // 2
    for ch, cw in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += cw + tracking
    return (total_w, th)


def draw_soft_shadow_text(
    d: ImageDraw.ImageDraw,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    shadow_offset: int = 5,
) -> None:
    """Crisp editorial typography with clean deep drop shadow (fast in both RGB and RGBA modes!)."""
    x, y = pos
    is_rgba = getattr(d, "mode", "RGB") == "RGBA"
    sh_col = (4, 8, 18, 200) if is_rgba else (5, 8, 18)
    d.text((x, y + shadow_offset), text, font=font, fill=sh_col)
    d.text((x, y), text, font=font, fill=fill[:3] if not is_rgba else fill)


def build_studio_backdrop(
    w: int,
    h: int,
    theme: dict[str, Any],
    *,
    floor_y: int = 0,
    spotlight_cy_ratio: float = 0.36,
) -> Image.Image:
    """Pre-compute a rich, smooth cinematic dark-studio backdrop with radial spotlight, subtle dots & glowing floor."""
    top = np.array(theme.get("bg_top", (14, 18, 36)), dtype=np.float32)
    bot = np.array(theme.get("bg_bot", (8, 10, 22)), dtype=np.float32)
    glow = np.array(theme.get("glow", (52, 46, 128)), dtype=np.float32)
    accent = np.array(theme.get("accent", (250, 204, 21)), dtype=np.float32)

    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]

    img = top[None, None, :] * (1.0 - yy[:, :, None]) + bot[None, None, :] * yy[:, :, None]

    dx = (xx - 0.50) * (1.0 if w <= h else 1.25)
    dy = (yy - spotlight_cy_ratio) * (1.35 if w <= h else 1.05)
    r2 = dx * dx + dy * dy
    spot = np.exp(-r2 * 4.4)[:, :, None]
    img = img + (glow[None, None, :] - top[None, None, :]) * (spot * 0.72)

    vx = (xx - 0.50) * 2.0
    vy = (yy - 0.48) * 2.0
    vig = np.clip(1.0 - 0.30 * (vx * vx * 0.65 + vy * vy * 0.55), 0.62, 1.0)[:, :, None]
    img = img * vig

    if 0 < floor_y < h:
        floor_rgb = np.array(theme.get("floor", (16, 22, 42)), dtype=np.float32)
        f_span = max(1, h - floor_y)
        fy = np.linspace(0.0, 1.0, f_span, dtype=np.float32)[:, None, None]
        floor_grad = floor_rgb[None, None, :] * (1.0 - fy * 0.52) + bot[None, None, :] * (fy * 0.52)
        fx_center = np.exp(-((xx - 0.50) * 2.1) ** 2)[:, :, None]
        refl = np.exp(-fy * 4.8) * fx_center
        img[floor_y:, :, :] = floor_grad + glow[None, None, :] * (refl * 0.28)

        edge_fade = np.clip(1.0 - ((xx - 0.50) * 1.92) ** 2, 0.0, 1.0)[0]
        for dy_l in range(-3, 10):
            row = floor_y + dy_l
            if 0 <= row < h:
                alpha = 0.72 if dy_l in (0, 1) else (0.28 * math.exp(-abs(dy_l) * 0.42))
                w_row = (alpha * edge_fade)[:, None]
                img[row, :, :] = img[row, :, :] * (1.0 - w_row) + accent[None, :] * w_row

    rgb = np.clip(img, 0, 255).astype(np.uint8)
    out = Image.fromarray(rgb)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    step = 56
    dot_max_y = floor_y - 24 if floor_y > 0 else h
    for gx in range(step // 2, w, step):
        for gy in range(step // 2, dot_max_y, step):
            nx = (gx / w - 0.5) * 2.0
            ny = (gy / max(1, h) - spotlight_cy_ratio) * 2.0
            a = int(34 * math.exp(-(nx * nx + ny * ny) * 1.6))
            if a > 4:
                od.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(255, 255, 255, a))

    out = Image.alpha_composite(out.convert("RGBA"), overlay).convert("RGB")
    return out


def build_polaroid_photo(
    photo_path: Path,
    box_w: int,
    box_h: int,
    label: str = "",
    angle: float = 0.0,
    accent: tuple[int, int, int] = (56, 189, 248),
) -> Image.Image:
    """Style a verified real photo into a sleek, modern rounded Cinema Photo Card with soft shadow & bottom scrim."""
    raw = Image.open(photo_path).convert("RGB")
    raw = ImageEnhance.Contrast(raw).enhance(1.08)
    raw = ImageEnhance.Color(raw).enhance(1.12)
    raw = ImageEnhance.Sharpness(raw).enhance(1.14)

    fitted = ImageOps.fit(raw, (box_w, box_h), method=Image.Resampling.LANCZOS).convert("RGBA")

    if label:
        scrim = np.zeros((box_h, box_w, 4), dtype=np.uint8)
        scrim_h = int(box_h * 0.34)
        grad = np.linspace(0.0, 215.0, scrim_h, dtype=np.float32)[:, None]
        scrim[box_h - scrim_h :, :, 0] = 8
        scrim[box_h - scrim_h :, :, 1] = 12
        scrim[box_h - scrim_h :, :, 2] = 24
        scrim[box_h - scrim_h :, :, 3] = np.clip(grad, 0, 215).astype(np.uint8)
        fitted = Image.alpha_composite(fitted, Image.fromarray(scrim))

    rad = 30
    mask_hi = Image.new("L", (box_w * 2, box_h * 2), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle([0, 0, box_w * 2 - 1, box_h * 2 - 1], radius=rad * 2, fill=255)
    mask = mask_hi.resize((box_w, box_h), Image.Resampling.LANCZOS)
    fitted.putalpha(mask)

    pad = 28
    cw, ch = box_w + pad * 2, box_h + pad * 2
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    sh = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [pad, pad + 10, pad + box_w, pad + box_h + 10],
        radius=rad,
        fill=(2, 5, 14, 185),
    )
    sh = sh.filter(ImageFilter.GaussianBlur(radius=14))
    card = Image.alpha_composite(card, sh)
    card.paste(fitted, (pad, pad), fitted)

    rim = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle(
        [pad, pad, pad + box_w - 1, pad + box_h - 1],
        radius=rad,
        outline=(accent[0], accent[1], accent[2], 185),
        width=4,
    )
    rd.rounded_rectangle(
        [pad + 3, pad + 3, pad + box_w - 4, pad + box_h - 4],
        radius=max(10, rad - 3),
        outline=(255, 255, 255, 55),
        width=2,
    )
    if label:
        lbl = label.upper()[:28]
        f_lbl = _font("comic_semi", 23)
        draw_tracked_text(rd, pad + box_w // 2, pad + box_h - 46, lbl, f_lbl, (248, 250, 252, 238), tracking=4)

    card = Image.alpha_composite(card, rim)
    if abs(angle) > 0.2:
        card = card.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    return card


# ==================== EDITORIAL THUMBNAIL ENGINE v7.1 ====================

def _pick_cover_style(script: dict[str, Any]) -> str:
    """Deterministically rotate across all 4 distinct layouts & styles so consecutive videos NEVER look alike!"""
    forced = str(script.get("cover_style") or "").strip().lower()
    if forced in COVER_STYLES:
        return forced

    job_id = str(script.get("job_id") or "")
    m_date = re.match(r"^(\d{8})_", job_id)
    m_slot = re.search(r"_s(\d)_", job_id)
    if m_date:
        day_num = int(m_date.group(1))
        if m_slot:
            slot_off = int(m_slot.group(1)) - 1
        elif "_long_" in job_id:
            # Long videos rotate cleanly day-by-day: Mon=A, Tue=B, Wed=C, Thu=D!
            return COVER_STYLES[day_num % len(COVER_STYLES)]
        else:
            slot_off = zlib.crc32(job_id.encode("utf-8")) & 3
        return COVER_STYLES[(day_num + slot_off) % len(COVER_STYLES)]

    seed = f"{job_id}|{script.get('title', '')}|{script.get('cover_headline', '')}"
    return COVER_STYLES[zlib.crc32(seed.encode("utf-8")) % len(COVER_STYLES)]


def _get_editorial_palette(script: dict[str, Any]) -> dict[str, Any]:
    """Select a refined 2-hue palette that ALSO varies cleanly across consecutive episodes (even same pillar!)."""
    forced = str(script.get("cover_palette") or "").strip().lower()
    if forced:
        for p in EDITORIAL_PALETTES:
            if p["name"] == forced:
                return p

    pillar = str(script.get("pillar") or "brain_body").strip().lower()
    base_idx = PILLAR_BASE_PALETTE_IDX.get(pillar, 0)
    job_id = str(script.get("job_id") or "")
    m_date = re.match(r"^(\d{8})_", job_id)
    if m_date:
        # Rotate through 3 harmonious palettes per pillar across days so same-pillar videos stay fresh!
        step = (int(m_date.group(1)) + (2 if "_long_" in job_id else 0)) % 3
        shift = (0, 1, 5)[step]
        return EDITORIAL_PALETTES[(base_idx + shift) % len(EDITORIAL_PALETTES)]
    h = zlib.crc32(f"{job_id}|{script.get('cover_headline', '')}".encode("utf-8"))
    return EDITORIAL_PALETTES[(base_idx + (h % 3)) % len(EDITORIAL_PALETTES)]


def _split_shock_lines(headline: str, max_line_chars: int = 13, prefer_two_lines: bool = False) -> list[str]:
    """Split a 3-7 word headline into crisp, character-balanced editorial lines (no cramped overflow!)."""
    words = (headline or "WAIT... IS THIS REAL?!").upper().strip().split()[:7]
    n = len(words)
    if n <= 1:
        return [" ".join(words)] if words else ["WAIT?!"]
    if n == 2:
        joined = " ".join(words)
        return [joined] if len(joined) <= 10 else [words[0], words[1]]

    def _score_split(parts: list[str]) -> float:
        lens = [len(p) for p in parts]
        mx, mn = max(lens), min(lens)
        orphan_pen = sum(2.5 for l in lens if l <= 2)
        return mx * 2.2 + (mx - mn) * 0.45 + orphan_pen

    best_2: list[str] | None = None
    best_2_score = 1e9
    for i in range(1, n):
        cand = [" ".join(words[:i]), " ".join(words[i:])]
        sc = _score_split(cand)
        if sc < best_2_score:
            best_2_score = sc
            best_2 = cand

    limit_2 = max_line_chars + (5 if prefer_two_lines else 0)
    if best_2 and max(len(x) for x in best_2) <= limit_2:
        return best_2

    if n >= 3:
        best_3: list[str] | None = None
        best_3_score = 1e9
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                cand = [" ".join(words[:i]), " ".join(words[i:j]), " ".join(words[j:])]
                sc = _score_split(cand)
                if sc < best_3_score:
                    best_3_score = sc
                    best_3 = cand
        if best_3:
            return best_3

    return best_2 or [" ".join(words)]


def _find_visual_focal_point(
    raw_photo_fitted: Image.Image,
    search_box: tuple[int, int, int, int],
) -> tuple[float, float] | None:
    """Fast NumPy saliency detector (edge energy + color saturation + center-bias) so arrows point AT the real subject!

    Returns `(fx, fy)` inside `search_box`, or `None` if the region is too flat/empty (skips pointless arrows!).
    """
    w, h = raw_photo_fitted.size
    x0, y0, x1, y1 = (
        max(0, min(w - 10, int(search_box[0]))),
        max(0, min(h - 10, int(search_box[1]))),
        max(10, min(w, int(search_box[2]))),
        max(10, min(h, int(search_box[3]))),
    )
    if x1 - x0 < 60 or y1 - y0 < 60:
        return None

    crop = raw_photo_fitted.crop((x0, y0, x1, y1)).convert("RGB")
    gw, gh = 64, 64
    small = np.asarray(crop.resize((gw, gh), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    lum = 0.299 * small[:, :, 0] + 0.587 * small[:, :, 1] + 0.114 * small[:, :, 2]

    # Gradient magnitude (sharp visual texture/object boundary)
    gx = np.abs(np.diff(lum, axis=1, append=lum[:, -1:]))
    gy = np.abs(np.diff(lum, axis=0, append=lum[-1:, :]))
    edge = np.hypot(gx, gy)

    # Color saturation & vivid brightness (highlights bright/colorful focal objects over dark background)
    cmax = np.max(small, axis=2)
    cmin = np.min(small, axis=2)
    sat = np.where(cmax > 0.06, (cmax - cmin) / np.maximum(cmax, 1e-4), 0.0)
    bright_gate = np.clip((lum - 0.10) / 0.35, 0.0, 1.0)

    sal = (edge * 2.4 + sat * 0.95) * (0.30 + 0.70 * bright_gate)
    if float(np.percentile(sal, 95)) < 0.16:
        return None

    # Smooth into 8x8 blocks + gentle center-of-box preference so arrow never hits a noisy corner pixel!
    yy = np.linspace(-1.0, 1.0, gh, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, gw, dtype=np.float32)[None, :]
    center_w = np.exp(-(xx * xx + yy * yy) * 0.85)
    sal_weighted = sal * center_w

    # 7x7 box-average filter via cumulative sums (fast pure NumPy)
    k = 7
    pad_s = np.pad(sal_weighted, k // 2, mode="edge")
    cs = np.cumsum(np.cumsum(pad_s, axis=0), axis=1)
    # Use clean 5x5 rolling sum to find strongest visual cluster
    win = np.zeros_like(sal_weighted)
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            win += np.roll(np.roll(sal_weighted, dy, axis=0), dx, axis=1)
    # Trim extreme 10% border of search_box so arrowhead stays cleanly framed
    win[:6, :] = 0.0
    win[-6:, :] = 0.0
    win[:, :6] = 0.0
    win[:, -6:] = 0.0

    best_idx = int(np.argmax(win))
    by, bx = divmod(best_idx, gw)
    fx = x0 + (bx + 0.5) / gw * (x1 - x0)
    fy = y0 + (by + 0.5) / gh * (y1 - y0)
    return (fx, fy)


def _prepare_fitted_photo(w: int, h: int, photo_path: Path) -> Image.Image:
    raw = Image.open(photo_path).convert("RGB")
    raw = ImageEnhance.Contrast(raw).enhance(1.18)
    raw = ImageEnhance.Color(raw).enhance(1.16)
    raw = ImageEnhance.Sharpness(raw).enhance(1.15)
    return ImageOps.fit(raw, (w, h), method=Image.Resampling.LANCZOS)


def _apply_directional_scrim(
    fitted: Image.Image,
    *,
    mode: str,
    tint: tuple[int, int, int] = (6, 10, 18),
) -> Image.Image:
    """Apply silky directional cinema scrim matching the chosen layout (left / right / bottom / top / vertical_top / vertical_bottom)."""
    w, h = fitted.size
    arr = np.asarray(fitted, dtype=np.float32)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]

    if mode == "left":
        m = np.clip((0.64 - xx) / 0.44, 0.0, 1.0) ** 1.48 * 0.88
        b = np.clip((yy - 0.76) / 0.24, 0.0, 1.0) * 0.50
        dark_mask = np.clip(np.maximum(m, b), 0.0, 0.90)
    elif mode == "right":
        m = np.clip((xx - 0.34) / 0.46, 0.0, 1.0) ** 1.45 * 0.88
        b = np.clip((yy - 0.78) / 0.22, 0.0, 1.0) * 0.46
        dark_mask = np.clip(np.maximum(m, b), 0.0, 0.90)
    elif mode == "bottom":
        # Full-bleed bright upper 55%, silky cinema poster fade rising from bottom!
        b = np.clip((yy - 0.34) / 0.56, 0.0, 1.0) ** 1.45 * 0.90
        t = np.clip((0.14 - yy) / 0.14, 0.0, 1.0) * 0.28
        dark_mask = np.clip(np.maximum(b, t), 0.0, 0.92)
    elif mode == "top":
        # Clean top documentary banner fade, wide-open vivid hero subject across center-bottom!
        t = np.clip((0.52 - yy) / 0.42, 0.0, 1.0) ** 1.55 * 0.88
        b = np.clip((yy - 0.76) / 0.24, 0.0, 1.0) * 0.48
        dark_mask = np.clip(np.maximum(t, b), 0.0, 0.90)
    elif mode == "vertical_lower":
        # 9:16 Style C: vivid hero photo upper 55%, smooth cinema fade across lower-mid headline band!
        t = np.clip((0.16 - yy) / 0.16, 0.0, 1.0) * 0.42
        b = np.clip((yy - 0.42) / 0.44, 0.0, 1.0) ** 1.45 * 0.88
        dark_mask = np.clip(np.maximum(t, b), 0.0, 0.90)
    else:  # vertical_top (default 9:16 upper-mid golden band)
        t = np.clip((0.56 - yy) / 0.56, 0.0, 1.0) ** 1.62 * 0.82
        b = np.clip((yy - 0.65) / 0.35, 0.0, 1.0) ** 1.55 * 0.78
        side = np.clip(np.abs(xx - 0.50) * 2.0 - 0.56, 0.0, 1.0) * 0.24
        dark_mask = np.clip(np.maximum(t, b) + side * 0.36, 0.0, 0.90)

    tint_arr = np.array(tint, dtype=np.float32)[None, None, :]
    out = arr * (1.0 - dark_mask[:, :, None]) + tint_arr * dark_mask[:, :, None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def _build_editorial_studio_backdrop(
    w: int,
    h: int,
    palette: dict[str, Any],
    cx_ratio: float = 0.64,
    cy_ratio: float = 0.62,
) -> Image.Image:
    """Clean editorial dark-studio canvas when no hero photograph is available (soft thematic spotlight)."""
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    dx = (xx - cx_ratio) * (1.15 if w <= h else 1.32)
    dy = (yy - cy_ratio) * (1.22 if w <= h else 1.06)
    spot = np.exp(-(dx * dx + dy * dy) * 4.8)[:, :, None]
    base = np.array(palette["tint"], dtype=np.float32)[None, None, :]
    acc = np.array(palette["acc_bot"], dtype=np.float32)[None, None, :]
    glow = base * 0.55 + acc * 0.45
    img = base + (glow - base) * (spot * 0.85)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def _draw_gradient_text(
    img: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    top_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
    *,
    shadow_blur: int = 24,
    shadow_alpha: int = 215,
    hairline_stroke: int = 2,
    accent_glow: tuple[int, int, int, int] | None = None,
) -> None:
    """Photoshop-grade vertical gradient typography with soft cinematic drop shadow & whisper-thin hairline edge."""
    if not text:
        return
    x, y = pos
    w, h = img.size
    tmp = ImageDraw.Draw(img)
    bb = tmp.textbbox((x, y), text, font=font, stroke_width=hairline_stroke)
    pad = shadow_blur * 2 + 24
    x0, y0 = max(0, bb[0] - pad), max(0, bb[1] - pad)
    x1, y1 = min(w, bb[2] + pad), min(h, bb[3] + pad)
    cw, ch = max(1, x1 - x0), max(1, y1 - y0)
    lx, ly = x - x0, y - y0

    sh = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.text(
        (lx, ly + 10),
        text,
        font=font,
        fill=(0, 0, 0, shadow_alpha),
        stroke_width=hairline_stroke + 2,
        stroke_fill=(0, 0, 0, shadow_alpha),
    )
    comp = sh.filter(ImageFilter.GaussianBlur(radius=shadow_blur))

    if accent_glow is not None:
        gl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        ImageDraw.Draw(gl).text((lx, ly), text, font=font, fill=accent_glow)
        gl = gl.filter(ImageFilter.GaussianBlur(radius=18))
        comp = Image.alpha_composite(comp, gl)

    if hairline_stroke > 0:
        edge = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        ImageDraw.Draw(edge).text(
            (lx, ly + 2),
            text,
            font=font,
            fill=(6, 10, 18, 195),
            stroke_width=hairline_stroke,
            stroke_fill=(6, 10, 18, 195),
        )
        comp = Image.alpha_composite(comp, edge)

    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).text((lx, ly), text, font=font, fill=255)
    gy0 = max(0, bb[1] - y0)
    gy1 = max(gy0 + 1, bb[3] - y0)
    yy = np.clip((np.arange(ch, dtype=np.float32) - gy0) / max(1.0, gy1 - gy0), 0.0, 1.0)[:, None, None]
    tc = np.array(top_rgb, dtype=np.float32)[None, None, :]
    bc = np.array(bot_rgb, dtype=np.float32)[None, None, :]
    grad_rgb = np.clip(tc * (1.0 - yy) + bc * yy, 0, 255).astype(np.uint8)
    grad_rgb = np.broadcast_to(grad_rgb, (ch, cw, 3)).copy()
    grad_rgba = np.dstack([grad_rgb, np.array(mask, dtype=np.uint8)])
    comp = Image.alpha_composite(comp, Image.fromarray(grad_rgba))

    crop_base = img.crop((x0, y0, x1, y1)).convert("RGBA")
    blended = Image.alpha_composite(crop_base, comp).convert("RGB")
    img.paste(blended, (x0, y0))


def _draw_vox_highlight_tape(
    img: Image.Image,
    text: str,
    font: ImageFont.FreeTypeFont,
    *,
    anchor_center_x: int | None,
    anchor_left_x: int | None,
    anchor_right_x: int | None,
    top_y: int,
    safe_min: int,
    safe_max: int,
    bg_rgb: tuple[int, int, int],
    fg_rgb: tuple[int, int, int],
    angle_deg: float = -2.0,
) -> int:
    """Draw a sleek tilted Vox/Johnny Harris editorial highlighter tape strictly clamped inside safe margins."""
    dummy = ImageDraw.Draw(img)
    bb = dummy.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x = max(24, int(th * 0.28))
    pad_y = max(14, int(th * 0.16))
    tape_w = tw + pad_x * 2
    tape_h = th + pad_y * 2
    margin = 26

    tape = Image.new("RGBA", (tape_w + margin * 2, tape_h + margin * 2), (0, 0, 0, 0))
    td = ImageDraw.Draw(tape)
    rad = max(10, min(18, int(tape_h * 0.14)))
    td.rounded_rectangle([margin, margin, margin + tape_w, margin + tape_h], radius=rad, fill=(*bg_rgb, 255))
    td.text((margin + pad_x - bb[0], margin + pad_y - bb[1]), text, font=font, fill=(*fg_rgb, 255))
    tape = tape.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)

    bbox = tape.getbbox()
    if bbox:
        tape = tape.crop(bbox)

    sh_pad = 22
    tsh = Image.new("RGBA", (tape.width + sh_pad * 2, tape.height + sh_pad * 2), (0, 0, 0, 0))
    tsh.paste((0, 0, 0, 175), (sh_pad, sh_pad), tape.split()[3])
    tsh = tsh.filter(ImageFilter.GaussianBlur(radius=14))

    if anchor_center_x is not None:
        px = anchor_center_x - tape.width // 2
    elif anchor_right_x is not None:
        px = anchor_right_x - tape.width
    else:
        px = int(anchor_left_x or safe_min)
    px = max(safe_min, min(safe_max - tape.width, px))
    py = top_y - 4

    comp = img.convert("RGBA")
    comp.alpha_composite(tsh, (px - sh_pad, py - sh_pad + 12))
    comp.alpha_composite(tape, (px, py))
    img.paste(comp.convert("RGB"))
    return py + tape.height


def _draw_targeted_editorial_arrow(
    img: Image.Image,
    p0: tuple[float, float],
    target: tuple[float, float],
    color: tuple[int, int, int] = (255, 255, 255),
    width: int = 8,
    draw_reticle: bool = True,
) -> None:
    """Sleek curved editorial arrow ending cleanly just before the saliency-detected focal target + subtle focus ring!"""
    dx = target[0] - p0[0]
    dy = target[1] - p0[1]
    dist = math.hypot(dx, dy)
    if dist < 90:
        return

    # Stop arrowhead ~34px before the exact focal center so it points AT the subject without covering it!
    trim = min(36.0, dist * 0.14)
    p2 = (target[0] - dx / dist * trim, target[1] - dy / dist * trim)
    # Natural upward-bowing control point perpendicular to the line
    mx, my = (p0[0] + p2[0]) * 0.5, (p0[1] + p2[1]) * 0.5
    bow = min(95.0, dist * 0.24)
    p1 = (mx - dy / dist * (bow * 0.35), my - abs(dx / dist) * bow * 0.72)

    pts = []
    for i in range(25):
        s = i / 24.0
        inv = 1.0 - s
        pts.append(
            (
                inv * inv * p0[0] + 2.0 * inv * s * p1[0] + s * s * p2[0],
                inv * inv * p0[1] + 2.0 * inv * s * p1[1] + s * s * p2[1],
            )
        )

    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).line([(x + 4, y + 6) for x, y in pts], fill=(0, 0, 0, 185), width=width + 6, joint="curve")
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.line(pts, fill=(*color, 245), width=width, joint="curve")
    tip, prev = pts[-1], pts[-3]
    ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
    hl = max(24, width * 3.4)
    a1 = (tip[0] - hl * math.cos(ang - 0.52), tip[1] - hl * math.sin(ang - 0.52))
    a2 = (tip[0] - hl * math.cos(ang + 0.52), tip[1] - hl * math.sin(ang + 0.52))
    ld.line([a1, tip, a2], fill=(*color, 250), width=width, joint="curve")

    # Subtle glowing target halo around the real visual focal subject!
    if draw_reticle:
        r_ring = 28 if img.width <= 1280 else 34
        tx, ty = target
        ld.ellipse([tx - r_ring - 2, ty - r_ring - 2, tx + r_ring + 2, ty + r_ring + 2], outline=(0, 0, 0, 160), width=7)
        ld.ellipse([tx - r_ring, ty - r_ring, tx + r_ring, ty + r_ring], outline=(*color, 225), width=4)

    out = Image.alpha_composite(img.convert("RGBA"), sh)
    out = Image.alpha_composite(out, layer).convert("RGB")
    img.paste(out)


def _draw_pip_with_thumbnail_fx(
    img: Image.Image,
    cx: float,
    foot_y: float,
    *,
    scale: float,
    pose: str,
    expression: str,
    facing: int,
    lip_open: float,
    boil_tick: int,
    style: str,
    palette: dict[str, Any],
) -> None:
    """Composite Brand Host Pip with studio backlight rim halo + crisp style-matched comic VFX!"""
    w, h = img.size
    acc = palette["acc_solid"]
    pip_theme = {"dark_mode": True, "accent": acc, "card_bg": palette["tint"]}

    # 1) Soft Thematic Studio Backlight Halo behind Pip (separates Pip cleanly from ANY bright or dark photo!)
    body_cy = foot_y - 195.0 * scale
    rx = int(135.0 * scale)
    ry = int(195.0 * scale)
    halo = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse([cx - rx, body_cy - ry, cx + rx, body_cy + ry], fill=(*acc, 78))
    hd.ellipse([cx - int(rx * 0.65), body_cy - int(ry * 0.65), cx + int(rx * 0.65), body_cy + int(ry * 0.65)], fill=(255, 255, 255, 58))
    halo = halo.filter(ImageFilter.GaussianBlur(radius=max(18, int(36 * scale))))

    # 2) Subtle radial studio aura rays behind Pip on magazine_left / clean_duo
    if style in ("magazine_left", "clean_duo"):
        ray_l = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ray_l)
        hx = cx
        hy = foot_y - 295.0 * scale
        for ri in range(8):
            a = math.radians(-165 + ri * 42)
            r0 = 78.0 * scale
            r1 = (128.0 + (ri % 2) * 26.0) * scale
            rd.line(
                [(hx + math.cos(a) * r0, hy + math.sin(a) * r0), (hx + math.cos(a) * r1, hy + math.sin(a) * r1)],
                fill=(*acc, 165),
                width=max(3, int(5 * scale)),
            )
        halo = Image.alpha_composite(halo, ray_l)

    comp = Image.alpha_composite(img.convert("RGBA"), halo)

    # 3) 2x Supersampled Anti-Aliased Pip Sprite + soft drop shadow behind sprite
    sprite, ax, ay = render_stickman_sprite_aa(
        scale=scale,
        pose=pose,
        expression=expression,
        t=0.45,
        lip_open=lip_open,
        theme=pip_theme,
        boil_tick=boil_tick,
        is_hero=True,
        facing=facing,
        speech_bubble="",
        font_bubble_path=None,
    )
    px, py = int(cx - ax), int(foot_y - ay)
    sh_sp = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    sh_sp.paste((0, 0, 0, 165), (0, 0), sprite.split()[3])
    sh_sp = sh_sp.filter(ImageFilter.GaussianBlur(radius=max(6, int(10 * scale))))
    comp.alpha_composite(sh_sp, (px + int(4 * scale), py + int(8 * scale)))
    comp.alpha_composite(sprite, (px, py))

    # 4) Crisp Style-Matched Comic Character VFX around Pip's temples (NEVER touches headline above!)
    vfx = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vfx)
    hx = cx
    hy = foot_y - 308.0 * scale
    side = 1 if facing >= 0 else -1

    if style == "cinema_gradient":
        # Crisp electric spark accents beside Pip's outer temple
        for idx, (ox, oy, rad, col) in enumerate(
            [
                (-82 * side, -16, 15, acc),
                (-98 * side, 22, 10, (255, 255, 255)),
                (76 * side, -34, 12, acc),
            ]
        ):
            sx, sy = hx + ox * scale, hy + oy * scale
            rr = rad * scale
            vd.line([(sx - rr, sy), (sx + rr, sy)], fill=(0, 0, 0, 210), width=max(4, int(6 * scale)))
            vd.line([(sx, sy - rr), (sx, sy + rr)], fill=(0, 0, 0, 210), width=max(4, int(6 * scale)))
            vd.line([(sx - rr, sy), (sx + rr, sy)], fill=(*col, 245), width=max(2, int(3.5 * scale)))
            vd.line([(sx, sy - rr), (sx, sy + rr)], fill=(*col, 245), width=max(2, int(3.5 * scale)))
    elif style == "vox_highlight":
        # Punchy floating comic '?!' burst beside Pip's facing side!
        f_em = _font("anton", max(32, int(52 * scale)))
        ex = int(hx + (66 * side - (26 if side < 0 else 0)) * scale)
        ey = int(hy - 44 * scale)
        vd.text((ex + 3, ey + 4), "?!", font=f_em, fill=(0, 0, 0, 225), stroke_width=4, stroke_fill=(0, 0, 0, 225))
        vd.text((ex, ey), "?!", font=f_em, fill=(*acc, 255), stroke_width=2, stroke_fill=(8, 12, 22, 255))
        # Subtle motion ticks on opposite side
        for deg in ((155, 180, 205) if side > 0 else (-25, 0, 25)):
            a = math.radians(deg)
            p_a = (hx + math.cos(a) * 68 * scale, hy + math.sin(a) * 68 * scale)
            p_b = (hx + math.cos(a) * 92 * scale, hy + math.sin(a) * 92 * scale)
            vd.line([p_a, p_b], fill=(0, 0, 0, 200), width=max(4, int(6 * scale)))
            vd.line([p_a, p_b], fill=(255, 255, 255, 235), width=max(2, int(3 * scale)))
    elif style == "magazine_left":
        # Glowing golden/accent idea sparkles + crisp exclamation pop
        for ox, oy, rad in [(-78 * side, -22, 13), (78 * side, -18, 16), (94 * side, 20, 9)]:
            sx, sy = hx + ox * scale, hy + oy * scale
            rr = rad * scale
            vd.line([(sx - rr, sy), (sx + rr, sy)], fill=(0, 0, 0, 200), width=max(4, int(5 * scale)))
            vd.line([(sx, sy - rr), (sx, sy + rr)], fill=(0, 0, 0, 200), width=max(4, int(5 * scale)))
            vd.line([(sx - rr, sy), (sx + rr, sy)], fill=(*acc, 245), width=max(2, int(3 * scale)))
            vd.line([(sx, sy - rr), (sx, sy + rr)], fill=(*acc, 245), width=max(2, int(3 * scale)))
    else:  # clean_duo
        # Dynamic crackling electric lightning bolts flanking Pip's head!
        for bside in (-1, 1):
            lx = hx + bside * 78 * scale
            ly = hy - 10 * scale
            bolt = [
                (lx - bside * 10 * scale, ly - 32 * scale),
                (lx + bside * 10 * scale, ly - 4 * scale),
                (lx - bside * 2 * scale, ly),
                (lx + bside * 16 * scale, ly + 28 * scale),
            ]
            vd.line([(x + 2, y + 3) for x, y in bolt], fill=(0, 0, 0, 230), width=max(6, int(9 * scale)), joint="curve")
            vd.line(bolt, fill=(*palette["acc_top"], 255), width=max(3, int(5 * scale)), joint="curve")

    comp = Image.alpha_composite(comp, vfx).convert("RGB")
    img.paste(comp)


def _fit_editorial_font(
    role: str,
    text: str,
    max_width: int,
    max_font: int,
    min_font: int,
    stroke_w: int = 2,
) -> tuple[ImageFont.FreeTypeFont, tuple[int, int, int, int], int]:
    dummy = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    hard_floor = min(min_font, 24)
    for sz in range(max_font, hard_floor - 1, -2):
        f = _font(role, sz)
        bb = dummy.textbbox((0, 0), text, font=f, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_width:
            return f, bb, sz
    f = _font(role, hard_floor)
    return f, dummy.textbbox((0, 0), text, font=f, stroke_width=stroke_w), hard_floor


def _draw_editorial_headline(
    img: Image.Image,
    lines: list[str],
    *,
    style: str,
    palette: dict[str, Any],
    pillar_badge: str,
    align: str,  # "center" | "left" | "right"
    safe_min: int,
    safe_max: int,
    start_y: int,
    vertical: bool,
    size_boost: float = 1.0,
) -> int:
    """Render one of the 4 modern editorial headline styles strictly clamped within [safe_min, safe_max]."""
    n = len(lines)
    if n == 0:
        return start_y
    max_width = max(120, safe_max - safe_min)
    center_x = (safe_min + safe_max) // 2

    if style == "cinema_gradient":
        font_role = "anton"
        lead_max = (182 if n <= 2 else 150) if vertical else (138 if n <= 2 else 112)
        climax_max = (206 if n <= 2 else 172) if vertical else (154 if n <= 2 else 124)
        min_sz = 56 if vertical else 44
        gap = 20 if vertical else 13
    elif style == "vox_highlight":
        font_role = "barlow"
        lead_max = (138 if n <= 2 else 116) if vertical else (112 if n <= 2 else 90)
        climax_max = (158 if n <= 2 else 142) if vertical else (122 if n <= 2 else 102)
        min_sz = 52 if vertical else 42
        gap = 18 if vertical else 12
    elif style == "magazine_left":
        font_role = "display"
        lead_max = (126 if n <= 2 else 108) if vertical else (106 if n <= 2 else 82)
        climax_max = (138 if n <= 2 else 118) if vertical else (118 if n <= 2 else 92)
        min_sz = 46 if vertical else 38
        gap = 18 if vertical else 12
    else:  # clean_duo
        font_role = "bebas"
        lead_max = (176 if n <= 2 else 150) if vertical else (142 if n <= 2 else 110)
        climax_max = (196 if n <= 2 else 170) if vertical else (156 if n <= 2 else 122)
        min_sz = 56 if vertical else 46
        gap = 16 if vertical else 12

    lead_max = int(lead_max * size_boost)
    climax_max = int(climax_max * size_boost)
    hy = start_y

    # Subtle editorial ornament BEFORE title on magazine_left & clean_duo
    if style == "magazine_left" and pillar_badge:
        eye = pillar_badge.upper().strip()[:24]
        f_eye = _font("comic_semi", 26 if vertical else 22)
        bar_h = 34 if vertical else 28
        bar_w = 10 if vertical else 8
        d = ImageDraw.Draw(img)
        if align == "center":
            ew = d.textbbox((0, 0), eye, font=f_eye)[2]
            bx0 = center_x - (ew + bar_w + 14) // 2
        else:
            bx0 = safe_min
        d.rounded_rectangle([bx0, hy, bx0 + bar_w, hy + bar_h], radius=3, fill=palette["acc_solid"])
        draw_soft_shadow_text(d, (bx0 + bar_w + 14, hy + 1), eye, f_eye, palette["acc_solid"], shadow_offset=3)
        hy += bar_h + (22 if vertical else 16)
    elif style == "clean_duo":
        d = ImageDraw.Draw(img)
        rw = 96 if vertical else 84
        rh = 6 if vertical else 6
        rx0 = (center_x - rw // 2) if align == "center" else (safe_max - rw if align == "right" else safe_min)
        d.rounded_rectangle([rx0, hy, rx0 + rw, hy + rh], radius=3, fill=palette["acc_solid"])
        hy += rh + (24 if vertical else 16)

    fitted: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int, int], int, bool]] = []
    for li, ln in enumerate(lines):
        is_climax = (li == n - 1)
        is_tape = (style == "vox_highlight" and is_climax)
        avail_w = int(max_width * 0.84) if is_tape else max_width
        cap = climax_max if is_climax else lead_max
        f, bb, sz = _fit_editorial_font(font_role, ln, avail_w, cap, min_sz, stroke_w=2)
        fitted.append((ln, f, bb, sz, is_climax))

    min_chosen = min(x[3] for x in fitted)
    max_allowed = max(min_sz, int(min_chosen * 1.48))
    harmonized: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int, int], bool]] = []
    dummy = ImageDraw.Draw(img)
    for ln, f, bb, sz, is_climax in fitted:
        if sz > max_allowed:
            f = _font(font_role, max_allowed)
            bb = dummy.textbbox((0, 0), ln, font=f, stroke_width=2)
        harmonized.append((ln, f, bb, is_climax))

    for li, (ln, f, bb, is_climax) in enumerate(harmonized):
        th = bb[3] - bb[1]
        if style == "vox_highlight" and is_climax:
            hy = _draw_vox_highlight_tape(
                img,
                ln,
                f,
                anchor_center_x=center_x if align == "center" else None,
                anchor_left_x=safe_min if align == "left" else None,
                anchor_right_x=safe_max if align == "right" else None,
                top_y=hy + (8 if li > 0 else 0),
                safe_min=safe_min,
                safe_max=safe_max,
                bg_rgb=palette["tape_bg"],
                fg_rgb=palette["tape_fg"],
                angle_deg=-2.0 if vertical else (-1.8 if align != "right" else 1.8),
            )
            hy += gap
            continue

        if align == "center":
            tx = center_x - (bb[0] + bb[2]) // 2
        elif align == "right":
            tx = safe_max - bb[2]
        else:
            tx = safe_min - bb[0]
        if tx + bb[0] < safe_min:
            tx = safe_min - bb[0]
        if tx + bb[2] > safe_max:
            tx = safe_max - bb[2]
        ty = hy - bb[1]

        if is_climax:
            _draw_gradient_text(
                img,
                (tx, ty),
                ln,
                f,
                palette["acc_top"],
                palette["acc_bot"],
                shadow_blur=26 if vertical else 20,
                hairline_stroke=2,
                accent_glow=palette["acc_glow"],
            )
        else:
            _draw_gradient_text(
                img,
                (tx, ty),
                ln,
                f,
                palette["lead_top"],
                palette["lead_bot"],
                shadow_blur=24 if vertical else 18,
                hairline_stroke=2 if style != "vox_highlight" else 1,
                accent_glow=None,
            )
        hy += th + gap

    return hy


def generate_vertical_cover_1080x1920(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate a modern 9:16 Shorts Editorial Cover (v7.1: 4 varied layouts, Pip FX, saliency arrow ONLY on Style A!)."""
    W, H = 1080, 1920
    style = _pick_cover_style(script)
    palette = _get_editorial_palette(script)
    pillar = str(script.get("pillar") or "brain_body").lower()
    pillar_badge = str(script.get("pillar_badge") or PILLAR_BADGES.get(pillar, "STICKMIND FACTS"))

    has_photo = bool(hero_photo and hero_photo.exists())
    fitted_raw = _prepare_fitted_photo(W, H, hero_photo) if has_photo and hero_photo is not None else None
    pip_on_right = style in ("vox_highlight", "magazine_left")

    # Style C (`magazine_left`) uses Lower-Mid Poster band when a real photo is present (opens top 55% cleanly!)
    use_lower_poster = (style == "magazine_left" and has_photo)

    if fitted_raw is not None:
        scrim_mode = "vertical_lower" if use_lower_poster else "vertical_top"
        img = _apply_directional_scrim(fitted_raw, mode=scrim_mode, tint=palette["tint"])
    else:
        img = _build_editorial_studio_backdrop(
            W, H, palette, cx_ratio=0.34 if pip_on_right else 0.66, cy_ratio=0.64
        )

    max_chars = 14 if style in ("cinema_gradient", "vox_highlight", "clean_duo") else 13
    lines = _split_shock_lines(script.get("cover_headline") or "WAIT... IS THIS REAL?!", max_line_chars=max_chars)
    n_lines = len(lines)

    if use_lower_poster:
        # Vivid photo fills upper half (Y=0..960), editorial left headline sits cleanly in lower-mid safe band (`X=86..668`)!
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align="left",
            safe_min=86,
            safe_max=668,
            start_y=1010 if n_lines == 3 else 1075,
            vertical=True,
            size_boost=0.90,
        )
    else:
        start_y = 338 if n_lines == 3 else (385 if n_lines == 2 else 455)
        v_align = "right" if style == "clean_duo" else ("left" if style == "magazine_left" else "center")
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align=v_align,
            safe_min=90,
            safe_max=990,
            start_y=start_y,
            vertical=True,
        )

    sc1 = (script.get("scenes") or [{}])[0]
    pip_theme = {"dark_mode": True, "accent": palette["acc_solid"], "card_bg": palette["tint"]}

    if use_lower_poster:
        px, py, psc, pface, ppose, pexpr, plip = (875, 1615, 1.28, -1, "eureka_bulb", "amazed", 0.48)
    else:
        pip_configs = {
            "cinema_gradient": (245, 1620, 1.36, 1, "pointing_board", "curious", 0.35),
            "vox_highlight": (825, 1620, 1.35, -1, "thinking_chin", "shocked", 0.45),
            "magazine_left": (835, 1618, 1.35, -1, "eureka_bulb", "amazed", 0.50),
            "clean_duo": (240, 1618, 1.36, 1, "mind_blown", "mindblown", 0.60),
        }
        px, py, psc, pface, ppose, pexpr, plip = pip_configs[style]

    if not has_photo:
        prop_x = 325 if pip_on_right else 755
        draw_cartoon_prop_aa(
            img,
            sc1.get("prop", "lightbulb_idea"),
            prop_x,
            1165,
            scale=1.72,
            prop_text="",
            t=1.2,
            theme=pip_theme,
            font_label_path=resolve_font("comic_bold"),
            font_big_path=resolve_font("anton"),
            frameless=True,
        )

    _draw_pip_with_thumbnail_fx(
        img,
        px,
        py,
        scale=psc,
        pose=ppose,
        expression=pexpr,
        facing=pface,
        lip_open=plip,
        boil_tick=1 + (COVER_STYLES.index(style) % 3),
        style=style,
        palette=palette,
    )

    # Saliency-Targeted Arrow ONLY on Style A (`cinema_gradient`) — ZERO random arrows on Styles B, C, D!
    if style == "cinema_gradient":
        if fitted_raw is not None:
            focal = _find_visual_focal_point(fitted_raw, (440, 820, 960, 1420))
            if focal is not None:
                _draw_targeted_editorial_arrow(img, (360, 1345), focal, color=palette["acc_solid"], width=9, draw_reticle=True)
        else:
            _draw_targeted_editorial_arrow(img, (375, 1330), (700, 1170), color=palette["acc_solid"], width=9, draw_reticle=False)

    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_landscape_thumbnail_1280x720(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate a modern 1280x720 YouTube Landscape Thumbnail (v7.1: 4 COMPLETELY DIFFERENT layouts + Pip FX + Saliency Arrow!).

    All 4 layouts strictly protect YouTube's bottom-right timestamp overlay (`X >= 1065, Y >= 605`)!
      - Style A (`cinema_gradient`): Left-Split Bold Headline + Pip Bottom-Left + Saliency-Targeted Arrow -> Right Photo
      - Style B (`vox_highlight`)  : FLIPPED Right-Side Headline & Tilted Vox Tape + Bright Photo LEFT + Pip Bottom-Left (NO arrow)
      - Style C (`magazine_left`)  : Bottom-Band Cinema Poster (Vivid Photo TOP + Giant Lower Headline + Pip Bottom-Left, NO arrow)
      - Style D (`clean_duo`)      : Top Full-Width Documentary Banner + Vivid Center-Bottom Subject + Pip Right-Safe (NO arrow)
    """
    W, H = 1280, 720
    style = _pick_cover_style(script)
    palette = _get_editorial_palette(script)
    pillar = str(script.get("pillar") or "brain_body").lower()
    pillar_badge = str(script.get("pillar_badge") or PILLAR_BADGES.get(pillar, "STICKMIND FACTS"))

    has_photo = bool(hero_photo and hero_photo.exists())
    fitted_raw = _prepare_fitted_photo(W, H, hero_photo) if has_photo and hero_photo is not None else None
    sc1 = (script.get("scenes") or [{}])[0]
    pip_theme = {"dark_mode": True, "accent": palette["acc_solid"], "card_bg": palette["tint"]}
    raw_headline = script.get("cover_headline") or "WAIT... IS THIS REAL?!"

    # --- LAYOUT 1: LEFT-SPLIT CINEMA + SALIENCY-TARGETED ARROW (Style A) ---
    if style == "cinema_gradient":
        if fitted_raw is not None:
            img = _apply_directional_scrim(fitted_raw, mode="left", tint=palette["tint"])
        else:
            img = _build_editorial_studio_backdrop(W, H, palette, cx_ratio=0.76, cy_ratio=0.50)

        lines = _split_shock_lines(raw_headline, max_line_chars=13)
        n_l = len(lines)
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align="left",
            safe_min=66,
            safe_max=720,
            start_y=44 if n_l == 3 else (74 if n_l == 2 else 120),
            vertical=False,
        )
        if not has_photo:
            draw_cartoon_prop_aa(
                img, sc1.get("prop", "lightbulb_idea"), 985, 355, scale=1.62,
                prop_text="", t=1.2, theme=pip_theme,
                font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("anton"), frameless=True,
            )
        _draw_pip_with_thumbnail_fx(
            img, 195, 704, scale=0.72, pose="pointing_board", expression="curious",
            facing=1, lip_open=0.40, boil_tick=1, style=style, palette=palette,
        )
        # Saliency-guided arrow pointing AT the actual visual focal point on the right half!
        if fitted_raw is not None:
            focal = _find_visual_focal_point(fitted_raw, (720, 110, 1210, 560))
            if focal is not None:
                _draw_targeted_editorial_arrow(img, (295, 565), focal, color=palette["acc_solid"], width=7, draw_reticle=True)
        else:
            _draw_targeted_editorial_arrow(img, (295, 565), (920, 365), color=palette["acc_solid"], width=7, draw_reticle=False)

    # --- LAYOUT 2: FLIPPED RIGHT-SIDE VOX HIGHLIGHT TAPE + BRIGHT PHOTO LEFT (Style B — NO arrow!) ---
    elif style == "vox_highlight":
        if fitted_raw is not None:
            img = _apply_directional_scrim(fitted_raw, mode="right", tint=palette["tint"])
        else:
            img = _build_editorial_studio_backdrop(W, H, palette, cx_ratio=0.28, cy_ratio=0.50)

        lines = _split_shock_lines(raw_headline, max_line_chars=13)
        n_l = len(lines)
        # Strictly placed on UPPER-RIGHT (`X=545..1216`, `Y=52..440`) — 160px+ clear ABOVE YouTube's `3:37` badge!
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align="right",
            safe_min=530,
            safe_max=1216,
            start_y=56 if n_l == 3 else (96 if n_l == 2 else 148),
            vertical=False,
        )
        if not has_photo:
            draw_cartoon_prop_aa(
                img, sc1.get("prop", "lightbulb_idea"), 320, 315, scale=1.55,
                prop_text="", t=1.2, theme=pip_theme,
                font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("anton"), frameless=True,
            )
        # Pip tucked cleanly bottom-left facing RIGHT with crisp '?!' burst & rim halo (ZERO arrow!)
        _draw_pip_with_thumbnail_fx(
            img, 185, 704, scale=0.76, pose="thinking_chin", expression="shocked",
            facing=1, lip_open=0.45, boil_tick=2, style=style, palette=palette,
        )

    # --- LAYOUT 3: BOTTOM CINEMA POSTER — FULL-BLEED VIVID PHOTO TOP + GIANT LOWER HEADLINE (Style C — NO arrow!) ---
    elif style == "magazine_left":
        if fitted_raw is not None:
            img = _apply_directional_scrim(fitted_raw, mode="bottom", tint=palette["tint"])
        else:
            img = _build_editorial_studio_backdrop(W, H, palette, cx_ratio=0.52, cy_ratio=0.32)

        # Prefer crisp 2 massive poster lines across lower band (`X=300..1085`, `Y=380..670` — clear of Pip left & timestamp right!)
        lines = _split_shock_lines(raw_headline, max_line_chars=16, prefer_two_lines=True)
        n_l = len(lines)
        if not has_photo:
            draw_cartoon_prop_aa(
                img, sc1.get("prop", "lightbulb_idea"), 660, 220, scale=1.42,
                prop_text="", t=1.2, theme=pip_theme,
                font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("anton"), frameless=True,
            )
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align="left",
            safe_min=305,
            safe_max=1075,
            start_y=368 if n_l == 3 else 418,
            vertical=False,
            size_boost=0.96,
        )
        _draw_pip_with_thumbnail_fx(
            img, 160, 704, scale=0.74, pose="eureka_bulb", expression="amazed",
            facing=1, lip_open=0.50, boil_tick=3, style=style, palette=palette,
        )

    # --- LAYOUT 4: TOP FULL-WIDTH DOCUMENTARY BANNER + OPEN HERO + PIP RIGHT-SAFE (Style D — NO arrow!) ---
    else:
        if fitted_raw is not None:
            img = _apply_directional_scrim(fitted_raw, mode="top", tint=palette["tint"])
        else:
            img = _build_editorial_studio_backdrop(W, H, palette, cx_ratio=0.45, cy_ratio=0.64)

        # Wide centered 2-line documentary banner across top (`X=72..1208`, `Y=38..315`)!
        lines = _split_shock_lines(raw_headline, max_line_chars=18, prefer_two_lines=True)
        n_l = len(lines)
        _draw_editorial_headline(
            img,
            lines,
            style=style,
            palette=palette,
            pillar_badge=pillar_badge,
            align="center",
            safe_min=72,
            safe_max=1208,
            start_y=36 if n_l == 3 else 44,
            vertical=False,
            size_boost=0.98,
        )
        if not has_photo:
            draw_cartoon_prop_aa(
                img, sc1.get("prop", "lightbulb_idea"), 530, 505, scale=1.48,
                prop_text="", t=1.2, theme=pip_theme,
                font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("anton"), frameless=True,
            )
        # Pip on BOTTOM-RIGHT-SAFE (`x=955`, strictly left of YouTube timestamp at `x>=1085`!) with electric lightning VFX!
        _draw_pip_with_thumbnail_fx(
            img, 955, 704, scale=0.74, pose="shocked_jump", expression="mindblown",
            facing=-1, lip_open=0.58, boil_tick=2, style=style, palette=palette,
        )

    img.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
