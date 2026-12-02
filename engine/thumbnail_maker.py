"""Studio Pro v4 — Shared Cinematic Dark Backdrop Builder, Cinema Photo Cards, High-CTR Cover & Thumbnail.

Replaces legacy notebook-paper/Polaroid visuals with a unified, 100% centered, high-contrast
Kurzgesagt x Zack D. Films dark-studio aesthetic across Covers, Thumbnails, 9:16 Shorts & 16:9 Longs.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from config.settings import CHANNEL_HANDLE, VISUAL_THEMES, resolve_font
from engine.stickman_rig import (
    AMBER,
    COBALT,
    CORAL,
    INK_BLACK,
    WHITE,
    YELLOW,
    draw_cartoon_prop_aa,
    draw_stickman_aa,
)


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

    # 1) Smooth vertical ambient base
    img = top[None, None, :] * (1.0 - yy[:, :, None]) + bot[None, None, :] * yy[:, :, None]

    # 2) Soft radial studio spotlight behind main action
    dx = (xx - 0.50) * (1.0 if w <= h else 1.25)
    dy = (yy - spotlight_cy_ratio) * (1.35 if w <= h else 1.05)
    r2 = dx * dx + dy * dy
    spot = np.exp(-r2 * 4.4)[:, :, None]
    img = img + (glow[None, None, :] - top[None, None, :]) * (spot * 0.72)

    # 3) Subtle cinematic corner vignette
    vx = (xx - 0.50) * 2.0
    vy = (yy - 0.48) * 2.0
    vig = np.clip(1.0 - 0.30 * (vx * vx * 0.65 + vy * vy * 0.55), 0.62, 1.0)[:, :, None]
    img = img * vig

    # 4) Sleek elevated studio floor + glowing horizon line
    if 0 < floor_y < h:
        floor_rgb = np.array(theme.get("floor", (16, 22, 42)), dtype=np.float32)
        f_span = max(1, h - floor_y)
        fy = np.linspace(0.0, 1.0, f_span, dtype=np.float32)[:, None, None]
        floor_grad = floor_rgb[None, None, :] * (1.0 - fy * 0.52) + bot[None, None, :] * (fy * 0.52)
        # Subtle center floor reflection of the spotlight
        fx_center = np.exp(-((xx - 0.50) * 2.1) ** 2)[:, :, None]
        refl = np.exp(-fy * 4.8) * fx_center
        img[floor_y:, :, :] = floor_grad + glow[None, None, :] * (refl * 0.28)

        # Glowing horizon edge at floor_y (fades softly toward left/right edges)
        edge_fade = np.clip(1.0 - ((xx - 0.50) * 1.92) ** 2, 0.0, 1.0)[0]
        for dy_l in range(-3, 10):
            row = floor_y + dy_l
            if 0 <= row < h:
                alpha = 0.72 if dy_l in (0, 1) else (0.28 * math.exp(-abs(dy_l) * 0.42))
                w_row = (alpha * edge_fade)[:, None]
                img[row, :, :] = img[row, :, :] * (1.0 - w_row) + accent[None, :] * w_row

    rgb = np.clip(img, 0, 255).astype(np.uint8)
    out = Image.fromarray(rgb, mode="RGB")

    # 5) Subtle architectural dot matrix (soft low-contrast modern texture in upper stage)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    step = 56
    dot_max_y = floor_y - 24 if floor_y > 0 else h
    for gx in range(step // 2, w, step):
        for gy in range(step // 2, dot_max_y, step):
            # Fade dots smoothly away from center spotlight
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
    # Subtle studio color/contrast polish so documentary photos pop cleanly on dark backdrops
    raw = ImageEnhance.Contrast(raw).enhance(1.08)
    raw = ImageEnhance.Color(raw).enhance(1.12)
    raw = ImageEnhance.Sharpness(raw).enhance(1.14)

    fitted = ImageOps.fit(raw, (box_w, box_h), method=Image.Resampling.LANCZOS).convert("RGBA")

    # Dark bottom gradient scrim inside card for crisp editorial label readability
    if label:
        scrim = np.zeros((box_h, box_w, 4), dtype=np.uint8)
        scrim_h = int(box_h * 0.34)
        grad = np.linspace(0.0, 215.0, scrim_h, dtype=np.float32)[:, None]
        scrim[box_h - scrim_h :, :, 0] = 8
        scrim[box_h - scrim_h :, :, 1] = 12
        scrim[box_h - scrim_h :, :, 2] = 24
        scrim[box_h - scrim_h :, :, 3] = np.clip(grad, 0, 215).astype(np.uint8)
        fitted = Image.alpha_composite(fitted, Image.fromarray(scrim, mode="RGBA"))

    # Crisp anti-aliased rounded mask (2x supersampled mask -> silky corners!)
    rad = 30
    mask_hi = Image.new("L", (box_w * 2, box_h * 2), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle([0, 0, box_w * 2 - 1, box_h * 2 - 1], radius=rad * 2, fill=255)
    mask = mask_hi.resize((box_w, box_h), Image.Resampling.LANCZOS)
    fitted.putalpha(mask)

    # Outer soft blurred drop shadow + sleek glowing hairline rim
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

    # Crisp subtle border rim (1.5px glowing accent + inner white sheen)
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


def _draw_glow_arrow(
    img: Image.Image,
    p0: tuple[int, int],
    p1: tuple[int, int],
    color: tuple[int, int, int] = CORAL,
) -> None:
    """Draw a sleek modern bold red/amber attention arrow pointing toward hero subject."""
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0 = p0
    x1, y1 = p1
    ang = math.atan2(y1 - y0, x1 - x0)
    d.line([p0, p1], fill=(color[0], color[1], color[2], 70), width=28)
    d.line([p0, p1], fill=(color[0], color[1], color[2], 255), width=14)
    hl = 42
    left = (x1 - hl * math.cos(ang - 0.50), y1 - hl * math.sin(ang - 0.50))
    right = (x1 - hl * math.cos(ang + 0.50), y1 - hl * math.sin(ang + 0.50))
    d.polygon([p1, left, right], fill=color)


def _split_shock_lines(headline: str, max_line_chars: int = 13) -> list[str]:
    """Split a 4-7 word core-content clickbait headline into 2 or 3 character-balanced, frameless lines.

    Prevents long 18-22 char lines (like 'WRESTLING CHAMPION?!') from squeezing or overflowing safe margins.
    """
    words = (headline or "WAIT... IS THIS ACTUALLY REAL?!").upper().strip().split()[:7]
    n = len(words)
    if n <= 1:
        return [" ".join(words)] if words else ["WAIT?!"]
    if n == 2:
        joined = " ".join(words)
        return [joined] if len(joined) <= 10 else [words[0], words[1]]

    def _score_split(parts: list[str]) -> float:
        lens = [len(p) for p in parts]
        mx, mn = max(lens), min(lens)
        # Prefer compact, evenly balanced lines; gently penalize tiny 1-2 char orphan lines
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

    # Use 2 massive lines if BOTH lines are compact (<= max_line_chars) or only 3 short words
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


def _build_fullbleed_photo_backdrop(
    w: int,
    h: int,
    photo_path: Path,
    *,
    vertical: bool = True,
) -> Image.Image:
    """Create a 100% FRAMELESS high-contrast full-bleed photographic canvas with deep pitch-black contrast scrims."""
    raw = Image.open(photo_path).convert("RGB")
    raw = ImageEnhance.Contrast(raw).enhance(1.26)
    raw = ImageEnhance.Color(raw).enhance(1.24)
    raw = ImageEnhance.Sharpness(raw).enhance(1.18)
    fitted = ImageOps.fit(raw, (w, h), method=Image.Resampling.LANCZOS)
    arr = np.asarray(fitted, dtype=np.float32)

    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]

    if vertical:
        # Deep velvety dark scrim behind lowered upper-middle text band (y=0..56%) so 3D glowing text pops 21:1!
        # Bright vivid photo window below text (y=52%..80%), clean bottom scrim (y=78%..100%)!
        top_dark = np.clip((0.56 - yy) / 0.36, 0.0, 1.0) ** 1.30 * 0.90
        bot_dark = np.clip((yy - 0.72) / 0.24, 0.0, 1.0) ** 1.30 * 0.88
        side_vig = np.clip(np.abs(xx - 0.50) * 2.0 - 0.52, 0.0, 1.0) * 0.36
        dark_mask = np.clip(np.maximum(top_dark, bot_dark) + side_vig * 0.38, 0.0, 0.94)[:, :, None]
    else:
        # 16:9 landscape: deep pitch-black left half (x=0..58% -> massive text pops 21:1!), vivid photo right half!
        left_dark = np.clip((0.62 - xx) / 0.38, 0.0, 1.0) ** 1.32 * 0.95
        bot_dark = np.clip((yy - 0.80) / 0.20, 0.0, 1.0) * 0.62
        dark_mask = np.clip(np.maximum(left_dark, bot_dark), 0.0, 0.96)[:, :, None]

    # Blend smoothly into pure jet black (#03050A) for extreme mobile OLED contrast
    jet = np.array([3.0, 5.0, 10.0], dtype=np.float32)[None, None, :]
    out = arr * (1.0 - dark_mask) + jet * dark_mask
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB")


def _build_high_contrast_jet_backdrop(w: int, h: int, cx_ratio: float = 0.58, cy_ratio: float = 0.58) -> Image.Image:
    """Pure jet-black (#03050A) backdrop with blazing high-contrast radial spotlight (ZERO dull muddy brown!)."""
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    dx = (xx - cx_ratio) * (1.15 if w <= h else 1.35)
    dy = (yy - cy_ratio) * (1.25 if w <= h else 1.05)
    spot = np.exp(-(dx * dx + dy * dy) * 5.2)[:, :, None]
    base = np.array([3.0, 5.0, 10.0], dtype=np.float32)[None, None, :]
    glow = np.array([28.0, 54.0, 118.0], dtype=np.float32)[None, None, :]
    img = base + (glow - base) * spot
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), mode="RGB")


def _draw_giant_frameless_text(
    img: Image.Image,
    lines: list[str],
    *,
    center_x: int | None,
    left_x: int | None,
    start_y: int,
    max_width: int,
    max_font: int,
    min_font: int = 44,
    line_gap: int = 18,
    stroke_main: int = 8,
) -> int:
    """Draw ULTRA-POPPING 3D frameless 21:1 high-contrast text strictly clamped inside left/right safe zones.

    Layers (ZERO boxes / ZERO frames!):
      1. Diffused pitch-black ambient halo (GaussianBlur) separating glyphs cleanly from any busy photo
      2. Soft electric colored neon bloom matching each line's hue (White / Blazing Yellow / Electric Red)
      3. Chunky 3D solid black extrusion + thick razor-crisp outline (`stroke_main` + 2px outer shadow)
      4. Ultra-bright vivid foreground fill strictly locked inside `[safe_min, safe_max]`
    """
    n = len(lines)
    if n == 0:
        return start_y
    palette = (
        [(255, 244, 0)]
        if n == 1
        else ([(255, 255, 255), (255, 242, 0)] if n == 2 else [(255, 255, 255), (255, 242, 0), (255, 84, 56)])
    )
    glow_palette = (
        [(255, 230, 0, 165)]
        if n == 1
        else (
            [(235, 245, 255, 130), (255, 225, 0, 170)]
            if n == 2
            else [(235, 245, 255, 130), (255, 225, 0, 170), (255, 72, 40, 175)]
        )
    )
    stroke_shadow = stroke_main + 3
    hard_floor = min(min_font, 24)
    tmp_draw = ImageDraw.Draw(img, "RGBA")

    # Pass 1: find largest font per line that fits 100% inside max_width INCLUDING stroke_shadow!
    chosen_sizes: list[int] = []
    for ln in lines:
        best_sz = hard_floor
        for sz in range(max_font, hard_floor - 1, -2):
            cand = _font("display", sz)
            lb = tmp_draw.textbbox((0, 0), ln, font=cand, stroke_width=stroke_shadow)
            if (lb[2] - lb[0]) <= max_width:
                best_sz = sz
                break
        chosen_sizes.append(best_sz)

    # Pass 2: harmonize scale across lines while still letting punchy lines stay bold & dominant (up to 1.52x)
    min_chosen = min(chosen_sizes)
    cap_sz = max(min_font, int(min_chosen * 1.52))
    chosen_sizes = [min(sz, cap_sz) for sz in chosen_sizes]

    if center_x is not None:
        safe_min = center_x - max_width // 2
        safe_max = center_x + max_width // 2
    else:
        safe_min = int(left_x or 72)
        safe_max = safe_min + max_width

    # Pre-compute exact clamped layout per line
    W, H = img.size
    placed: list[tuple[str, ImageFont.FreeTypeFont, int, int, tuple[int, int, int], tuple[int, int, int, int]]] = []
    hy = start_y
    for li, (ln, sz) in enumerate(zip(lines, chosen_sizes)):
        f_cov = _font("display", sz)
        lb = tmp_draw.textbbox((0, 0), ln, font=f_cov, stroke_width=stroke_shadow)
        lh = lb[3] - lb[1]
        if center_x is not None:
            tx = center_x - (lb[0] + lb[2]) // 2
        else:
            tx = safe_min - lb[0]
        if tx + lb[0] < safe_min:
            tx = safe_min - lb[0]
        if tx + lb[2] > safe_max:
            tx = safe_max - lb[2]
        ty = hy - lb[1]
        col = palette[li % len(palette)]
        gcol = glow_palette[li % len(glow_palette)]
        placed.append((ln, f_cov, tx, ty, col, gcol))
        hy += lh + line_gap

    # Layer 1: Wide diffused pitch-black ambient halo directly behind letters (ZERO box, pure contrast lift!)
    halo_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo_layer)
    for ln, f_cov, tx, ty, _, _ in placed:
        hd.text((tx, ty + 12), ln, font=f_cov, fill=(0, 0, 0, 245), stroke_width=stroke_shadow + 14, stroke_fill=(0, 0, 0, 245))
    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(radius=22))

    # Layer 2: Strong electric colored bloom halo so WHITE / YELLOW / RED truly POP off mobile OLED screens!
    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    for ln, f_cov, tx, ty, _, gcol in placed:
        gd.text((tx, ty), ln, font=f_cov, fill=gcol, stroke_width=stroke_main + 6, stroke_fill=gcol)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=15))

    # Composite ambient halo + neon bloom cleanly onto img in-place
    base_rgba = Image.alpha_composite(img.convert("RGBA"), halo_layer)
    base_rgba = Image.alpha_composite(base_rgba, glow_layer)
    img.paste(base_rgba.convert("RGB"))

    # Layer 3 + 4: Solid chunky 3D black extrusion + razor-crisp outline + ultra-vivid foreground fill!
    d = ImageDraw.Draw(img, "RGBA")
    ext_steps = (14, 9, 5) if stroke_main >= 8 else (10, 6, 3)
    for ln, f_cov, tx, ty, col, _ in placed:
        for dy_e in ext_steps:
            d.text((tx, ty + dy_e), ln, font=f_cov, fill=(0, 0, 0, 255), stroke_width=stroke_shadow, stroke_fill=(0, 0, 0, 255))
        d.text((tx, ty), ln, font=f_cov, fill=col, stroke_width=stroke_main, stroke_fill=(0, 0, 0, 255))
    return hy


def generate_vertical_cover_1080x1920(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate a 100% FRAMELESS, ULTRA-HIGH-CONTRAST 9:16 Shorts Shock Thumbnail (locked at Frame 0 / 0:00!)."""
    W, H = 1080, 1920
    has_photo = bool(hero_photo and hero_photo.exists())
    if has_photo:
        img = _build_fullbleed_photo_backdrop(W, H, hero_photo, vertical=True)
    else:
        img = _build_high_contrast_jet_backdrop(W, H, cx_ratio=0.66, cy_ratio=0.64)

    d = ImageDraw.Draw(img, "RGBA")
    # Crisp subtle high-contrast radial light streaks ONLY on dark non-photo background
    if not has_photo:
        cx, cy = 720, 1180
        for ri in range(16):
            a0 = math.radians(ri * 22.5)
            a1 = a0 + math.radians(6.5)
            d.polygon(
                [(cx, cy), (cx + math.cos(a0) * 1400, cy + math.sin(a0) * 1400), (cx + math.cos(a1) * 1400, cy + math.sin(a1) * 1400)],
                fill=(255, 230, 0, 18) if ri % 2 == 0 else (255, 255, 255, 11),
            )

    # 1) MASSIVE 3D GLOWING FRAMELESS HEADLINE in lower-safe upper-middle band (y=350..780, x in [90, 990]!)
    # Lowered into eye-level golden zone so text NEVER sits too high or gets clipped in 2:3 / 3:4 / 4:5 Shorts crops!
    lines = _split_shock_lines(script.get("cover_headline") or "WAIT... IS THIS REAL?!", max_line_chars=13)
    n_lines = len(lines)
    max_sz = 160 if n_lines <= 2 else 142
    start_y = 350 if n_lines == 3 else (395 if n_lines == 2 else 460)
    _draw_giant_frameless_text(
        img,
        lines,
        center_x=W // 2,
        left_x=None,
        start_y=start_y,
        max_width=900,
        max_font=max_sz,
        min_font=54,
        line_gap=18,
        stroke_main=9,
    )

    # 2) FRAMELESS HERO ACTION (Giant Shocked Pip + Open-Air Frameless Prop or Full-Bleed Photo + Bold Red Arrow!)
    sc1 = script["scenes"][0]
    jet_theme = {"dark_mode": True, "accent": (255, 230, 0), "card_bg": (12, 18, 34)}
    if has_photo:
        # Photo ALREADY fills full-bleed canvas cleanly with zero frame! Place Giant Shocked Pip bottom-left + Red Arrow pointing directly at the subject!
        draw_stickman_aa(
            img, 265, 1615, scale=1.48,
            pose="shocked_jump", expression="mindblown", t=0.45, lip_open=0.68,
            theme=jet_theme, boil_tick=1, is_hero=True, facing=1,
            speech_bubble="", font_bubble_path=None,
        )
        _draw_glow_arrow(img, (455, 1320), (705, 1045), (255, 42, 42))
    else:
        # Open-air HUGE frameless icon (NO dark circle frame, NO pill badge!) + Giant Shocked Pip + Red Arrow!
        draw_cartoon_prop_aa(
            img, sc1.get("prop", "lightbulb_idea"), 755, 1150,
            scale=1.78, prop_text="", t=1.2, theme=jet_theme,
            font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("bangers"),
            frameless=True,
        )
        draw_stickman_aa(
            img, 285, 1615, scale=1.55,
            pose="shocked_jump", expression="mindblown", t=0.45, lip_open=0.68,
            theme=jet_theme, boil_tick=1, is_hero=True, facing=1,
            speech_bubble="", font_bubble_path=None,
        )
        _draw_glow_arrow(img, (425, 1215), (565, 1155), (255, 42, 42))

    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_landscape_thumbnail_1280x720(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate a 100% FRAMELESS, ULTRA-HIGH-CONTRAST 1280x720 YouTube Thumbnail (< 2MB JPG)."""
    W, H = 1280, 720
    has_photo = bool(hero_photo and hero_photo.exists())
    if has_photo:
        img = _build_fullbleed_photo_backdrop(W, H, hero_photo, vertical=False)
    else:
        img = _build_high_contrast_jet_backdrop(W, H, cx_ratio=0.76, cy_ratio=0.52)

    d = ImageDraw.Draw(img, "RGBA")
    if not has_photo:
        cx, cy = 965, 370
        for ri in range(14):
            a0 = math.radians(ri * (360 / 14))
            a1 = a0 + math.radians(9.0)
            d.polygon(
                [(cx, cy), (cx + math.cos(a0) * 950, cy + math.sin(a0) * 950), (cx + math.cos(a1) * 950, cy + math.sin(a1) * 950)],
                fill=(255, 230, 0, 16) if ri % 2 == 0 else (255, 255, 255, 10),
            )

    # Massive 3D glowing frameless left-aligned headline lowered into golden-ratio band (x in [72, 672], y=95..390!)
    lines = _split_shock_lines(script.get("cover_headline") or "WAIT... IS THIS REAL?!", max_line_chars=13)
    n_l = len(lines)
    _draw_giant_frameless_text(
        img,
        lines,
        center_x=None,
        left_x=72,
        start_y=92 if n_l == 3 else 124,
        max_width=600,
        max_font=106 if n_l <= 2 else 88,
        min_font=44,
        line_gap=14,
        stroke_main=7,
    )

    sc1 = script["scenes"][0]
    jet_theme = {"dark_mode": True, "accent": (255, 230, 0), "card_bg": (12, 18, 34)}
    draw_stickman_aa(
        img, 245, 695, scale=0.88,
        pose="pointing_board", expression="mindblown", t=0.45, lip_open=0.62,
        theme=jet_theme, boil_tick=2, is_hero=True, facing=1,
        speech_bubble="", font_bubble_path=None,
    )

    if has_photo:
        _draw_glow_arrow(img, (415, 495), (725, 385), (255, 42, 42))
    else:
        draw_cartoon_prop_aa(
            img, sc1.get("prop", "lightbulb_idea"), 965, 365,
            scale=1.65, prop_text="", t=1.2, theme=jet_theme,
            font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("bangers"),
            frameless=True,
        )
        _draw_glow_arrow(img, (425, 495), (710, 385), (255, 42, 42))

    img.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
