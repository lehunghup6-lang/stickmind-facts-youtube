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


def generate_vertical_cover_1080x1920(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate high-CTR 9:16 Full-Bleed Dark Studio Shorts Cover (100% centered at x=540)."""
    W, H = 1080, 1920
    theme = VISUAL_THEMES.get(script.get("theme_id", "sketchbook"), VISUAL_THEMES["sketchbook"])
    accent = theme.get("accent", YELLOW)
    img = build_studio_backdrop(W, H, theme, floor_y=1455, spotlight_cy_ratio=0.42)
    d = ImageDraw.Draw(img, "RGBA")

    # Subtle radial spotlight beams behind hero area
    cx, cy = W // 2, 920
    for ri in range(16):
        a0 = math.radians(ri * 22.5)
        a1 = a0 + math.radians(8.0)
        d.polygon(
            [(cx, cy), (cx + math.cos(a0) * 1100, cy + math.sin(a0) * 1100), (cx + math.cos(a1) * 1100, cy + math.sin(a1) * 1100)],
            fill=(255, 255, 255, 11),
        )

    # Sleek tracked eyebrow kicker above headline (Netflix / Vox editorial style!)
    badge = script.get("pillar_badge", "FUN FACT").upper()
    f_eye = _font("comic_semi", 24)
    draw_tracked_text(d, W // 2, 188, badge, f_eye, (accent[0], accent[1], accent[2], 235), tracking=7)

    # Massive Razor-Sharp Editorial Display Headline (BeVietnamPro-ExtraBold, 100% centered!)
    words = (script.get("cover_headline") or "WAIT... REALLY?!").upper().split()
    lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) > 2 else [" ".join(words)]
    lines = [ln for ln in lines if ln]
    hy = 240
    for li, ln in enumerate(lines):
        f_cov = _font("display", 108)
        for sz in range(108, 62, -4):
            cand = _font("display", sz)
            bb = d.textbbox((0, 0), ln, font=cand)
            if (bb[2] - bb[0]) <= 920:
                f_cov = cand
                break
        lb = d.textbbox((0, 0), ln, font=f_cov)
        lw = lb[2] - lb[0]
        col = WHITE if li == 0 else YELLOW
        draw_soft_shadow_text(d, (W // 2 - lw // 2, hy), ln, f_cov, col, shadow_offset=8)
        hy += 118

    # Accent divider bar under headline
    d.rounded_rectangle([W // 2 - 48, hy + 14, W // 2 + 48, hy + 20], radius=3, fill=accent)

    # Center-Stage Visual: Cinema Photo Card OR 2x Studio Prop + Hero Pip!
    sc1 = script["scenes"][0]
    if hero_photo and hero_photo.exists():
        card = build_polaroid_photo(
            hero_photo, 800, 410,
            label=sc1.get("prop_text") or sc1.get("screen_label", ""),
            angle=0.0, accent=accent,
        )
        img.paste(card, ((W - card.width) // 2, 510), card)
        draw_stickman_aa(
            img, W // 2, 1455, scale=1.18,
            pose="shocked_jump", expression="shocked", t=0.45, lip_open=0.58,
            theme=theme, boil_tick=1, is_hero=True, facing=1,
            speech_bubble="", font_bubble_path=resolve_font("comic_bold"),
        )
    else:
        draw_cartoon_prop_aa(
            img, sc1.get("prop", "lightbulb_idea"), 730, 955,
            scale=1.18, prop_text=sc1.get("prop_text", ""), t=1.2, theme=theme,
            font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("bangers"),
        )
        draw_stickman_aa(
            img, 325, 1395, scale=1.42,
            pose="shocked_jump", expression="shocked", t=0.45, lip_open=0.58,
            theme=theme, boil_tick=1, is_hero=True, facing=1,
            speech_bubble=sc1.get("speech_bubble") or "WAIT?!",
            font_bubble_path=resolve_font("comic_bold"), font_bubble_size=36,
        )

    # Subtle bottom channel signature
    f_sm = _font("comic_semi", 30)
    sig = CHANNEL_HANDLE
    sb = d.textbbox((0, 0), sig, font=f_sm)
    sw = sb[2] - sb[0]
    d.text((W // 2 - sw // 2, 1745), sig, font=f_sm, fill=(203, 213, 225, 180))

    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_landscape_thumbnail_1280x720(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate crisp 1280x720 Full-Bleed Dark Studio YouTube Thumbnail (< 2MB JPG)."""
    W, H = 1280, 720
    theme = VISUAL_THEMES.get(script.get("theme_id", "sketchbook"), VISUAL_THEMES["sketchbook"])
    accent = theme.get("accent", YELLOW)
    img = build_studio_backdrop(W, H, theme, floor_y=640, spotlight_cy_ratio=0.48)
    d = ImageDraw.Draw(img, "RGBA")

    # Subtle radial burst behind right subject
    cx, cy = 910, 365
    for ri in range(14):
        a0 = math.radians(ri * (360 / 14))
        a1 = a0 + math.radians(10)
        d.polygon(
            [(cx, cy), (cx + math.cos(a0) * 900, cy + math.sin(a0) * 900), (cx + math.cos(a1) * 900, cy + math.sin(a1) * 900)],
            fill=(255, 255, 255, 11),
        )

    # Left Eyebrow + Huge Razor-Sharp Display Headline (BeVietnamPro-ExtraBold!)
    badge = script.get("pillar_badge", "FUN FACT").upper()
    f_eye = _font("comic_semi", 20)
    ex = 56
    for ch in badge:
        d.text((ex, 46), ch, font=f_eye, fill=(accent[0], accent[1], accent[2], 235))
        ex += d.textbbox((0, 0), ch, font=f_eye)[2] + 5

    words = (script.get("cover_headline") or "WAIT... REALLY?!").upper().split()
    lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) > 2 else [" ".join(words)]
    hy = 84
    for li, ln in enumerate([x for x in lines if x]):
        f_big = _font("display", 94)
        for sz in range(94, 56, -4):
            cand = _font("display", sz)
            if (d.textbbox((0, 0), ln, font=cand)[2]) <= 575:
                f_big = cand
                break
        col = WHITE if li == 0 else YELLOW
        draw_soft_shadow_text(d, (54, hy), ln, f_big, col, shadow_offset=7)
        hy += 102

    # Left-center Hero Stickman Pip cleanly below headline (2x AA!)
    sc1 = script["scenes"][0]
    draw_stickman_aa(
        img, 275, 642, scale=0.92,
        pose="pointing_board", expression="shocked", t=0.45, lip_open=0.55,
        theme=theme, boil_tick=2, is_hero=True, facing=1, speech_bubble="",
        font_bubble_path=resolve_font("comic_bold"),
    )

    # Right-side Cinema Photo Card OR 2x Glowing Studio Prop + Modern Arrow!
    if hero_photo and hero_photo.exists():
        card = build_polaroid_photo(
            hero_photo, 540, 440,
            label=sc1.get("prop_text") or sc1.get("screen_label", ""),
            angle=0.0, accent=accent,
        )
        img.paste(card, (660, 118), card)
        _draw_glow_arrow(img, (445, 455), (658, 375), CORAL)
    else:
        draw_cartoon_prop_aa(
            img, sc1.get("prop", "lightbulb_idea"), 945, 355,
            scale=1.18, prop_text=sc1.get("prop_text", ""), t=1.2, theme=theme,
            font_label_path=resolve_font("comic_bold"), font_big_path=resolve_font("bangers"),
        )
        _draw_glow_arrow(img, (445, 455), (725, 375), CORAL)

    # Bottom-left subtle channel handle
    f_sm = _font("comic_semi", 24)
    d.text((56, 668), CHANNEL_HANDLE, font=f_sm, fill=(203, 213, 225, 195))

    img.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
