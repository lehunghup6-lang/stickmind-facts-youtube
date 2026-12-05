"""Editorial Thumbnail Engine v7 + Shared Cinematic Dark Backdrop Builder & Cinema Photo Cards.

Upgrades over v4/v6:
  - Eliminates formulaic 3-color "traffic light" text & chunky 9px cartoon black outlines!
  - Rotates deterministically across 4 modern Tier-1 Editorial Thumbnail Styles (zero consecutive repeats!):
      A. `cinema_gradient` — Netflix/Veritasium (Anton condensed, vertical silver + thematic metallic gradient, sleek curved arrow)
      B. `vox_highlight`   — Vox/Johnny Harris (Barlow Condensed, clean white lead + tilted editorial highlight tape, Pip right)
      C. `magazine_left`   — NatGeo/Atlantic (BeVietnamPro left-aligned, vertical accent eyebrow bar + single crimson/gold climax)
      D. `clean_duo`       — Cleo Abram/Magnates (Bebas Neue tall documentary, minimalist top rule + single glowing accent, Pip right)
  - Pairs with 5 refined Pillar Luxury Palettes (max 2 hues per thumbnail!) and silky exponential contrast scrims.
  - Preserves strict mobile safe-zone clamping across both 9:16 Covers (1080x1920) & 16:9 Thumbnails (1280x720).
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
    CORAL,
    draw_cartoon_prop_aa,
    draw_stickman_aa,
)

COVER_STYLES = (
    "cinema_gradient",
    "vox_highlight",
    "magazine_left",
    "clean_duo",
)

# 5 Refined Editorial Luxury Palettes (STRICTLY max 2 hues per thumbnail: Silver/Ivory Lead + 1 Thematic Accent!)
PILLAR_EDITORIAL_PALETTES: dict[str, dict[str, Any]] = {
    "brain_body": {
        "lead_top": (255, 255, 255),
        "lead_bot": (206, 216, 232),
        "acc_top": (254, 243, 180),      # Champagne gold highlight
        "acc_bot": (245, 168, 28),       # Warm burnished amber
        "acc_solid": (252, 211, 77),
        "acc_glow": (245, 178, 35, 68),
        "tape_bg": (250, 204, 21),
        "tape_fg": (10, 14, 24),
        "tint": (7, 10, 20),
    },
    "science": {
        "lead_top": (255, 255, 255),
        "lead_bot": (204, 222, 238),
        "acc_top": (186, 230, 253),      # Electric ice highlight
        "acc_bot": (14, 165, 233),       # Deep aerospace sky cyan
        "acc_solid": (56, 189, 248),
        "acc_glow": (56, 189, 248, 66),
        "tape_bg": (56, 189, 248),
        "tape_fg": (7, 14, 26),
        "tint": (5, 12, 22),
    },
    "mysteries": {
        "lead_top": (255, 255, 255),
        "lead_bot": (218, 218, 228),
        "acc_top": (255, 122, 145),      # Cinema rose highlight
        "acc_bot": (225, 29, 72),        # Deep documentary crimson
        "acc_solid": (244, 63, 94),
        "acc_glow": (244, 63, 94, 72),
        "tape_bg": (225, 29, 72),
        "tape_fg": (255, 255, 255),
        "tint": (11, 8, 15),
    },
    "history": {
        "lead_top": (255, 251, 235),     # Museum warm ivory
        "lead_bot": (226, 214, 192),
        "acc_top": (253, 230, 138),      # Antique gold leaf
        "acc_bot": (217, 119, 6),        # Warm bronze
        "acc_solid": (245, 158, 11),
        "acc_glow": (245, 158, 11, 66),
        "tape_bg": (245, 158, 11),
        "tape_fg": (14, 10, 6),
        "tint": (14, 10, 8),
    },
    "animals": {
        "lead_top": (255, 255, 255),
        "lead_bot": (212, 228, 220),
        "acc_top": (167, 243, 208),      # Luminous mint highlight
        "acc_bot": (16, 185, 129),       # Rich forest emerald
        "acc_solid": (52, 211, 153),
        "acc_glow": (52, 211, 153, 66),
        "tape_bg": (52, 211, 153),
        "tape_fg": (6, 18, 14),
        "tint": (5, 14, 12),
    },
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


# ==================== EDITORIAL THUMBNAIL ENGINE v7 (4 ROTATING MODERN STYLES) ====================

def _pick_cover_style(script: dict[str, Any]) -> str:
    """Deterministically rotate across all 4 modern styles so consecutive slots NEVER look cookie-cutter."""
    forced = str(script.get("cover_style") or "").strip().lower()
    if forced in COVER_STYLES:
        return forced

    job_id = str(script.get("job_id") or "")
    # Parse YYYYMMDD and slot number (`_s1_`..`_s5_` / `_long_`) so daily slots cycle cleanly A->B->C->D
    m_date = re.match(r"^(\d{8})_", job_id)
    m_slot = re.search(r"_s(\d)_", job_id)
    if m_date:
        day_num = int(m_date.group(1))
        if m_slot:
            slot_off = int(m_slot.group(1)) - 1
        elif "_long_" in job_id:
            slot_off = 2
        else:
            slot_off = zlib.crc32(job_id.encode("utf-8")) & 3
        return COVER_STYLES[(day_num + slot_off) % len(COVER_STYLES)]

    seed = f"{job_id}|{script.get('title', '')}|{script.get('cover_headline', '')}"
    return COVER_STYLES[zlib.crc32(seed.encode("utf-8")) % len(COVER_STYLES)]


def _get_editorial_palette(script: dict[str, Any]) -> dict[str, Any]:
    pillar = str(script.get("pillar") or "brain_body").strip().lower()
    return PILLAR_EDITORIAL_PALETTES.get(pillar, PILLAR_EDITORIAL_PALETTES["brain_body"])


def _split_shock_lines(headline: str, max_line_chars: int = 13) -> list[str]:
    """Split a 3-7 word headline into 2 or 3 character-balanced editorial lines (no cramped overflow!)."""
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

    if best_2 and max(len(x) for x in best_2) <= max_line_chars:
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


def _build_editorial_photo_backdrop(
    w: int,
    h: int,
    photo_path: Path,
    *,
    vertical: bool = True,
    tint: tuple[int, int, int] = (6, 10, 18),
) -> Image.Image:
    """Full-bleed photographic canvas with silky exponential cinema scrim (no harsh black bars!)."""
    raw = Image.open(photo_path).convert("RGB")
    raw = ImageEnhance.Contrast(raw).enhance(1.18)
    raw = ImageEnhance.Color(raw).enhance(1.14)
    raw = ImageEnhance.Sharpness(raw).enhance(1.15)
    fitted = ImageOps.fit(raw, (w, h), method=Image.Resampling.LANCZOS)
    arr = np.asarray(fitted, dtype=np.float32)

    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]

    if vertical:
        top_dark = np.clip((0.56 - yy) / 0.56, 0.0, 1.0) ** 1.62 * 0.82
        bot_dark = np.clip((yy - 0.65) / 0.35, 0.0, 1.0) ** 1.55 * 0.78
        side_vig = np.clip(np.abs(xx - 0.50) * 2.0 - 0.56, 0.0, 1.0) * 0.26
        dark_mask = np.clip(np.maximum(top_dark, bot_dark) + side_vig * 0.38, 0.0, 0.90)[:, :, None]
    else:
        left_dark = np.clip((0.64 - xx) / 0.44, 0.0, 1.0) ** 1.48 * 0.90
        bot_dark = np.clip((yy - 0.76) / 0.24, 0.0, 1.0) * 0.56
        dark_mask = np.clip(np.maximum(left_dark, bot_dark), 0.0, 0.92)[:, :, None]

    tint_arr = np.array(tint, dtype=np.float32)[None, None, :]
    out = arr * (1.0 - dark_mask) + tint_arr * dark_mask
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

    # 1) Soft deep cinematic ambient drop shadow (zero clunky 9px black meme outline!)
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

    # 2) Optional subtle thematic bloom ONLY on accent lines (clean, never muddy neon!)
    if accent_glow is not None:
        gl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        ImageDraw.Draw(gl).text((lx, ly), text, font=font, fill=accent_glow)
        gl = gl.filter(ImageFilter.GaussianBlur(radius=18))
        comp = Image.alpha_composite(comp, gl)

    # 3) Whisper-thin 1-2px dark hairline edge so white text stays crisp even over bright skies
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

    # 4) Smooth vertical metallic/light gradient masked to glyph alpha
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
    td.rounded_rectangle(
        [margin, margin, margin + tape_w, margin + tape_h],
        radius=rad,
        fill=(*bg_rgb, 255),
    )
    td.text((margin + pad_x - bb[0], margin + pad_y - bb[1]), text, font=font, fill=(*fg_rgb, 255))
    tape = tape.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)

    # Trim transparent border cleanly so placement & safe-zone clamping are exact
    bbox = tape.getbbox()
    if bbox:
        tape = tape.crop(bbox)

    # Soft cinema drop shadow beneath the highlight tape
    sh_pad = 22
    tsh = Image.new("RGBA", (tape.width + sh_pad * 2, tape.height + sh_pad * 2), (0, 0, 0, 0))
    tsh.paste((0, 0, 0, 175), (sh_pad, sh_pad), tape.split()[3])
    tsh = tsh.filter(ImageFilter.GaussianBlur(radius=14))

    if anchor_center_x is not None:
        px = anchor_center_x - tape.width // 2
    else:
        px = int(anchor_left_x or safe_min)
    px = max(safe_min, min(safe_max - tape.width, px))
    py = top_y - 4

    comp = img.convert("RGBA")
    comp.alpha_composite(tsh, (px - sh_pad, py - sh_pad + 12))
    comp.alpha_composite(tape, (px, py))
    img.paste(comp.convert("RGB"))
    return py + tape.height


def _draw_curved_editorial_arrow(
    img: Image.Image,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int] = (255, 255, 255),
    width: int = 9,
) -> None:
    """Sleek thin hand-drawn curved vector arrow (modern Vox/Veritasium look replacing chunky straight stick!)."""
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
    ImageDraw.Draw(sh).line([(x + 4, y + 6) for x, y in pts], fill=(0, 0, 0, 175), width=width + 5, joint="curve")
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.line(pts, fill=(*color, 240), width=width, joint="curve")
    tip, prev = pts[-1], pts[-3]
    ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
    hl = max(24, width * 3.5)
    a1 = (tip[0] - hl * math.cos(ang - 0.52), tip[1] - hl * math.sin(ang - 0.52))
    a2 = (tip[0] - hl * math.cos(ang + 0.52), tip[1] - hl * math.sin(ang + 0.52))
    ld.line([a1, tip, a2], fill=(*color, 245), width=width, joint="curve")

    out = Image.alpha_composite(img.convert("RGBA"), sh)
    out = Image.alpha_composite(out, layer).convert("RGB")
    img.paste(out)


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
    center_x: int | None,
    left_x: int | None,
    start_y: int,
    max_width: int,
    vertical: bool,
) -> int:
    """Render one of the 4 modern editorial headline styles strictly clamped within safe margins."""
    n = len(lines)
    if n == 0:
        return start_y

    if center_x is not None and style != "magazine_left":
        align_center = True
        safe_min = center_x - max_width // 2
        safe_max = center_x + max_width // 2
    else:
        align_center = False
        safe_min = int(left_x if left_x is not None else (center_x - max_width // 2 if center_x else 86))
        safe_max = safe_min + max_width

    # Style-specific font family, size budget & decorative editorial micro-accent
    if style == "cinema_gradient":
        font_role = "anton"
        lead_max = (182 if n <= 2 else 150) if vertical else (112 if n <= 2 else 88)
        climax_max = (206 if n <= 2 else 172) if vertical else (124 if n <= 2 else 98)
        min_sz = 56 if vertical else 38
        gap = 20 if vertical else 11
    elif style == "vox_highlight":
        font_role = "barlow"
        lead_max = (138 if n <= 2 else 116) if vertical else (92 if n <= 2 else 74)
        climax_max = (158 if n <= 2 else 142) if vertical else (100 if n <= 2 else 84)
        min_sz = 52 if vertical else 38
        gap = 18 if vertical else 10
    elif style == "magazine_left":
        font_role = "display"
        lead_max = (124 if n <= 2 else 108) if vertical else (80 if n <= 2 else 66)
        climax_max = (134 if n <= 2 else 118) if vertical else (88 if n <= 2 else 74)
        min_sz = 46 if vertical else 34
        gap = 18 if vertical else 10
    else:  # clean_duo
        font_role = "bebas"
        lead_max = (176 if n <= 2 else 150) if vertical else (110 if n <= 2 else 88)
        climax_max = (196 if n <= 2 else 170) if vertical else (120 if n <= 2 else 98)
        min_sz = 56 if vertical else 40
        gap = 16 if vertical else 10

    hy = start_y

    # Subtle editorial ornament BEFORE title on magazine_left & clean_duo (never cluttered!)
    if style == "magazine_left" and pillar_badge:
        eye = pillar_badge.upper().strip()[:24]
        f_eye = _font("comic_semi", 26 if vertical else 20)
        bar_h = 34 if vertical else 26
        bar_w = 10 if vertical else 8
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([safe_min, hy, safe_min + bar_w, hy + bar_h], radius=3, fill=palette["acc_solid"])
        draw_soft_shadow_text(d, (safe_min + bar_w + 14, hy + 1), eye, f_eye, palette["acc_solid"], shadow_offset=3)
        hy += bar_h + (24 if vertical else 16)
    elif style == "clean_duo":
        d = ImageDraw.Draw(img)
        rw = 92 if vertical else 68
        rh = 6 if vertical else 5
        rx0 = (center_x - rw // 2) if align_center and center_x is not None else safe_min
        d.rounded_rectangle([rx0, hy, rx0 + rw, hy + rh], radius=3, fill=palette["acc_solid"])
        hy += rh + (26 if vertical else 18)

    # Pass 1: fit each line inside safe width (reserve horizontal tape + rotation room on vox_highlight climax!)
    fitted: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int, int], int, bool]] = []
    for li, ln in enumerate(lines):
        is_climax = (li == n - 1)
        is_tape = (style == "vox_highlight" and is_climax)
        avail_w = int(max_width * 0.84) if is_tape else max_width
        cap = climax_max if is_climax else lead_max
        f, bb, sz = _fit_editorial_font(font_role, ln, avail_w, cap, min_sz, stroke_w=2)
        fitted.append((ln, f, bb, sz, is_climax))

    # Pass 2: harmonize visual scale across lines so no single word looks awkwardly microscopic
    min_chosen = min(x[3] for x in fitted)
    max_allowed = max(min_sz, int(min_chosen * 1.48))
    harmonized: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int, int], bool]] = []
    dummy = ImageDraw.Draw(img)
    for ln, f, bb, sz, is_climax in fitted:
        if sz > max_allowed:
            f = _font(font_role, max_allowed)
            bb = dummy.textbbox((0, 0), ln, font=f, stroke_width=2)
        harmonized.append((ln, f, bb, is_climax))

    # Render each line with zero heavy black cartoon stroke!
    for li, (ln, f, bb, is_climax) in enumerate(harmonized):
        th = bb[3] - bb[1]
        if style == "vox_highlight" and is_climax:
            hy = _draw_vox_highlight_tape(
                img,
                ln,
                f,
                anchor_center_x=center_x if align_center else None,
                anchor_left_x=safe_min if not align_center else None,
                top_y=hy + (8 if li > 0 else 0),
                safe_min=safe_min,
                safe_max=safe_max,
                bg_rgb=palette["tape_bg"],
                fg_rgb=palette["tape_fg"],
                angle_deg=-2.0 if vertical else -1.6,
            )
            hy += gap
            continue

        if align_center and center_x is not None:
            tx = center_x - (bb[0] + bb[2]) // 2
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
                shadow_blur=26 if vertical else 18,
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
                shadow_blur=24 if vertical else 16,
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
    """Generate a modern 9:16 Shorts Editorial Cover (v7: rotates 4 styles x 5 Pillar Palettes, locked at 0:00!)."""
    W, H = 1080, 1920
    style = _pick_cover_style(script)
    palette = _get_editorial_palette(script)
    pillar = str(script.get("pillar") or "brain_body").lower()
    pillar_badge = str(script.get("pillar_badge") or PILLAR_BADGES.get(pillar, "STICKMIND FACTS"))

    has_photo = bool(hero_photo and hero_photo.exists())
    pip_on_right = style in ("vox_highlight", "clean_duo")

    if has_photo:
        img = _build_editorial_photo_backdrop(W, H, hero_photo, vertical=True, tint=palette["tint"])
    else:
        img = _build_editorial_studio_backdrop(
            W, H, palette, cx_ratio=0.34 if pip_on_right else 0.66, cy_ratio=0.64
        )

    # 1) Editorial Headline strictly inside eye-level golden safe zone (x in [86..994], y in [335..820]!)
    max_chars = 14 if style in ("cinema_gradient", "vox_highlight", "clean_duo") else 13
    lines = _split_shock_lines(script.get("cover_headline") or "WAIT... IS THIS REAL?!", max_line_chars=max_chars)
    n_lines = len(lines)
    start_y = 338 if n_lines == 3 else (385 if n_lines == 2 else 455)
    _draw_editorial_headline(
        img,
        lines,
        style=style,
        palette=palette,
        pillar_badge=pillar_badge,
        center_x=W // 2 if style != "magazine_left" else None,
        left_x=90 if style == "magazine_left" else None,
        start_y=start_y,
        max_width=900,
        vertical=True,
    )

    # 2) Rotating Host Pip Choreography + Optional Thin Curved Editorial Arrow (zero cookie-cutter repeats!)
    sc1 = (script.get("scenes") or [{}])[0]
    pip_theme = {"dark_mode": True, "accent": palette["acc_solid"], "card_bg": palette["tint"]}

    pip_configs = {
        "cinema_gradient": (245, 1620, 1.38, 1, "pointing_board", "curious", 0.35),
        "vox_highlight": (825, 1620, 1.35, -1, "thinking_chin", "shocked", 0.45),
        "magazine_left": (248, 1618, 1.36, 1, "eureka_bulb", "amazed", 0.50),
        "clean_duo": (825, 1618, 1.38, -1, "mind_blown", "mindblown", 0.60),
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

    draw_stickman_aa(
        img,
        px,
        py,
        scale=psc,
        pose=ppose,
        expression=pexpr,
        t=0.45,
        lip_open=plip,
        theme=pip_theme,
        boil_tick=1 + (COVER_STYLES.index(style) % 3),
        is_hero=True,
        facing=pface,
        speech_bubble="",
        font_bubble_path=None,
    )

    # Sleek thin curved editorial arrow ONLY on Style A & Style D (Style B & C stay clean editorial!)
    if style == "cinema_gradient":
        _draw_curved_editorial_arrow(
            img, (370, 1340), (495, 1140), (645, 1020), color=palette["acc_solid"], width=9
        )
    elif style == "clean_duo":
        _draw_curved_editorial_arrow(
            img, (705, 1315), (600, 1105), (475, 995), color=(248, 250, 252), width=9
        )

    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_landscape_thumbnail_1280x720(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate a modern 1280x720 YouTube Landscape Thumbnail (v7: rotates 4 Editorial Styles x 5 Pillar Palettes)."""
    W, H = 1280, 720
    style = _pick_cover_style(script)
    palette = _get_editorial_palette(script)
    pillar = str(script.get("pillar") or "brain_body").lower()
    pillar_badge = str(script.get("pillar_badge") or PILLAR_BADGES.get(pillar, "STICKMIND FACTS"))

    has_photo = bool(hero_photo and hero_photo.exists())
    if has_photo:
        img = _build_editorial_photo_backdrop(W, H, hero_photo, vertical=False, tint=palette["tint"])
    else:
        img = _build_editorial_studio_backdrop(W, H, palette, cx_ratio=0.76, cy_ratio=0.52)

    # 1) Editorial Left-Zone Headline strictly clamped inside x in [72..682], y in [52..340] (90px+ clear above Pip!)
    max_chars = 14 if style in ("cinema_gradient", "vox_highlight", "clean_duo") else 13
    lines = _split_shock_lines(script.get("cover_headline") or "WAIT... IS THIS REAL?!", max_line_chars=max_chars)
    n_l = len(lines)
    start_y = 52 if n_l == 3 else (78 if n_l == 2 else 118)
    _draw_editorial_headline(
        img,
        lines,
        style=style,
        palette=palette,
        pillar_badge=pillar_badge,
        center_x=None,
        left_x=72,
        start_y=start_y,
        max_width=610,
        vertical=False,
    )

    # 2) Rotating Pip Pose bottom-left (grounded poses with zero overhead icons colliding with headline!)
    sc1 = (script.get("scenes") or [{}])[0]
    pip_theme = {"dark_mode": True, "accent": palette["acc_solid"], "card_bg": palette["tint"]}
    long_pip = {
        "cinema_gradient": ("pointing_board", "curious", 0.40),
        "vox_highlight": ("thinking_chin", "shocked", 0.45),
        "magazine_left": ("whisper_secret", "amazed", 0.48),
        "clean_duo": ("pointing_board", "mindblown", 0.56),
    }
    ppose, pexpr, plip = long_pip[style]

    if not has_photo:
        draw_cartoon_prop_aa(
            img,
            sc1.get("prop", "lightbulb_idea"),
            965,
            365,
            scale=1.62,
            prop_text="",
            t=1.2,
            theme=pip_theme,
            font_label_path=resolve_font("comic_bold"),
            font_big_path=resolve_font("anton"),
            frameless=True,
        )

    draw_stickman_aa(
        img,
        215,
        702,
        scale=0.72,
        pose=ppose,
        expression=pexpr,
        t=0.45,
        lip_open=plip,
        theme=pip_theme,
        boil_tick=2,
        is_hero=True,
        facing=1,
        speech_bubble="",
        font_bubble_path=None,
    )

    if style in ("cinema_gradient", "clean_duo"):
        arr_col = palette["acc_solid"] if style == "cinema_gradient" else (248, 250, 252)
        _draw_curved_editorial_arrow(img, (318, 562), (488, 452), (685, 385), color=arr_col, width=7)

    img.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
