"""Dedicated Viral Thumbnail (1280x720) & Vertical Shorts Cover (1080x1920) Generator.

Combines:
  - Real fetched Wikimedia/online reference photo styled as a tilted taped comic Polaroid (when available!)
  - OR crisp animated hero cartoon prop fallback
  - Hero Stickman mascot Pip reacting with bold shock/eureka expression + comic red arrow pointing at subject
  - Massive high-contrast 2-4 word stroke headline readable even at tiny 160px mobile shelf size!
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from config.settings import CHANNEL_HANDLE, VISUAL_THEMES, resolve_font
from engine.stickman_rig import (
    AMBER,
    COBALT,
    CORAL,
    INK_BLACK,
    WHITE,
    YELLOW,
    draw_cartoon_prop,
    draw_stickman,
)


def _font(role: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(role), size)


def build_polaroid_photo(photo_path: Path, box_w: int, box_h: int, label: str = "", angle: float = -4.0) -> Image.Image:
    """Style any real online photo into a hand-taped sketchbook Polaroid comic cutout with crisp ink outline."""
    raw = Image.open(photo_path).convert("RGB")
    fitted = ImageOps.fit(raw, (box_w - 28, box_h - 68), method=Image.Resampling.LANCZOS)

    card = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    # Polaroid outer paper frame
    d.rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=16, fill=(255, 255, 255, 255), outline=(24, 24, 27, 255), width=7)
    card.paste(fitted, (14, 14))
    d.rectangle([14, 14, box_w - 15, box_h - 55], outline=(24, 24, 27, 255), width=4)

    # Translucent yellow masking tape strip at top center
    tx0, tx1 = box_w // 2 - 58, box_w // 2 + 58
    d.rectangle([tx0, -2, tx1, 24], fill=(253, 224, 71, 215), outline=(24, 24, 27, 220), width=3)

    if label:
        f_hand = _font("comic_bold", 26)
        lbl = label.upper()[:24]
        bb = d.textbbox((0, 0), lbl, font=f_hand)
        tw = bb[2] - bb[0]
        d.text(((box_w - tw) // 2, box_h - 46), lbl, font=f_hand, fill=INK_BLACK)

    if abs(angle) > 0.2:
        card = card.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    return card


def _draw_comic_arrow(d: ImageDraw.ImageDraw, p0: tuple[int, int], p1: tuple[int, int], color: tuple[int, int, int] = CORAL) -> None:
    """Draw a bold attention-grabbing comic red arrow from Pip toward the key mystery photo/prop."""
    x0, y0 = p0
    x1, y1 = p1
    ang = math.atan2(y1 - y0, x1 - x0)
    # Thick black outline + bright fill shaft
    d.line([p0, p1], fill=INK_BLACK, width=24)
    d.line([p0, p1], fill=color, width=14)
    # Arrowhead triangle
    hl = 42
    left = (x1 - hl * math.cos(ang - 0.52), y1 - hl * math.sin(ang - 0.52))
    right = (x1 - hl * math.cos(ang + 0.52), y1 - hl * math.sin(ang + 0.52))
    d.polygon([p1, left, right], fill=color, outline=INK_BLACK)
    d.line([p1, left, right, p1], fill=INK_BLACK, width=6, joint="curve")


def generate_vertical_cover_1080x1920(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate high-CTR 9:16 vertical Shorts Cover (also rendered as Frame 0..11 of the Short!)."""
    W, H = 1080, 1920
    theme = VISUAL_THEMES.get(script.get("theme_id", "sketchbook"), VISUAL_THEMES["sketchbook"])
    dark = theme["dark_mode"]
    img = Image.new("RGB", (W, H), theme["bg_top"])
    d = ImageDraw.Draw(img)

    # Notebook grid + comic radial starburst rays
    for x in range(0, W, 48):
        d.line([(x, 0), (x, H)], fill=theme["grid"], width=2)
    for y in range(0, H, 48):
        d.line([(0, y), (W, y)], fill=theme["grid"], width=2)

    cx, cy = 495, 860
    ray_col = (46, 56, 80) if dark else (254, 240, 184)
    for ri in range(16):
        a0 = math.radians(ri * 22.5)
        a1 = a0 + math.radians(10.5)
        d.polygon([(cx, cy), (cx + math.cos(a0) * 950, cy + math.sin(a0) * 950), (cx + math.cos(a1) * 950, cy + math.sin(a1) * 950)], fill=ray_col)

    # Top Pillar Pill
    f_pill = _font("comic_bold", 34)
    badge = script.get("pillar_badge", "FUN FACT")
    bb = d.textbbox((0, 0), badge, font=f_pill)
    pw, ph = (bb[2] - bb[0]) + 56, (bb[3] - bb[1]) + 28
    px0 = 495 - pw // 2
    d.rounded_rectangle([px0 + 6, 178, px0 + pw + 6, 178 + ph], radius=32, fill=INK_BLACK)
    d.rounded_rectangle([px0, 172, px0 + pw, 172 + ph], radius=32, fill=COBALT, outline=INK_BLACK, width=5)
    d.text((px0 + 28, 181), badge, font=f_pill, fill=WHITE)

    # Giant High-Contrast Cover Headline (2 lines max)
    f_cov = _font("bangers", 118)
    words = (script.get("cover_headline") or "WAIT... REALLY?!").upper().split()
    lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) > 2 else [" ".join(words)]
    hy = 282
    for li, ln in enumerate([x for x in lines if x]):
        lb = d.textbbox((0, 0), ln, font=f_cov)
        lw = lb[2] - lb[0]
        col = YELLOW if li == 0 else (WHITE if dark else CORAL)
        d.text((495 - lw // 2 + 7, hy + 7), ln, font=f_cov, fill=INK_BLACK)
        d.text((495 - lw // 2, hy), ln, font=f_cov, fill=col, stroke_width=8, stroke_fill=INK_BLACK)
        hy += 132

    # Right Hero Subject: Real Online Polaroid Photo (preferred!) OR Cartoon Prop
    sc1 = script["scenes"][0]
    if hero_photo and hero_photo.exists():
        pol = build_polaroid_photo(hero_photo, 440, 440, label=sc1.get("prop_text") or sc1.get("screen_label", ""), angle=4.5)
        img.paste(pol, (490, 650), pol)
        _draw_comic_arrow(d, (395, 790), (505, 760), CORAL)
    else:
        draw_cartoon_prop(
            d, sc1.get("prop", "lightbulb_idea"), 680, 875,
            prop_text=sc1.get("prop_text", ""), t=0.45, theme=theme,
            font_label=_font("comic_bold", 34), font_big=_font("bangers", 94),
        )

    # Left Hero Stickman Pip reacting (clean shocked_jump so speech bubble never collides with bulb!)
    draw_stickman(
        d, 265, 1215, scale=1.48,
        pose="shocked_jump",
        expression="shocked", t=0.55, lip_open=0.58, theme=theme, boil_tick=1,
        is_hero=True, facing=1,
        speech_bubble=sc1.get("speech_bubble") or "WAIT?!",
        font_bubble=_font("comic_bold", 38),
    )

    # Bottom Signature Badge
    f_sm = _font("comic_semi", 28)
    sig = f"{CHANNEL_HANDLE}  •  DAILY ANIMATED FACTS"
    sb = d.textbbox((0, 0), sig, font=f_sm)
    sw = sb[2] - sb[0]
    d.rounded_rectangle([495 - sw // 2 - 28, 1345, 495 + sw // 2 + 28, 1412], radius=34, fill=INK_BLACK, outline=YELLOW, width=4)
    d.text((495 - sw // 2, 1360), sig, font=f_sm, fill=YELLOW)

    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_landscape_thumbnail_1280x720(
    script: dict[str, Any],
    out_path: Path,
    hero_photo: Path | None = None,
) -> Path:
    """Generate crisp 1280x720 high-CTR YouTube Thumbnail (< 2MB JPG)."""
    W, H = 1280, 720
    theme = VISUAL_THEMES.get(script.get("theme_id", "sketchbook"), VISUAL_THEMES["sketchbook"])
    dark = theme["dark_mode"]
    img = Image.new("RGB", (W, H), theme["bg_top"])
    d = ImageDraw.Draw(img)

    for x in range(0, W, 40):
        d.line([(x, 0), (x, H)], fill=theme["grid"], width=2)
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill=theme["grid"], width=2)

    # Comic burst rays centered behind subject
    cx, cy = 890, 380
    ray_col = (46, 56, 80) if dark else (254, 240, 184)
    for ri in range(14):
        a0 = math.radians(ri * (360 / 14))
        a1 = a0 + math.radians(12)
        d.polygon([(cx, cy), (cx + math.cos(a0) * 900, cy + math.sin(a0) * 900), (cx + math.cos(a1) * 900, cy + math.sin(a1) * 900)], fill=ray_col)

    # Outer bold comic panel frame
    d.rectangle([10, 10, W - 10, H - 10], outline=INK_BLACK, width=12)

    # Top-left Pillar Pill
    f_pill = _font("comic_bold", 28)
    badge = script.get("pillar_badge", "FUN FACT")
    bb = d.textbbox((0, 0), badge, font=f_pill)
    pw = (bb[2] - bb[0]) + 42
    d.rounded_rectangle([46, 42, 46 + pw, 94], radius=26, fill=COBALT, outline=INK_BLACK, width=4)
    d.text((67, 51), badge, font=f_pill, fill=WHITE)

    # Huge Left-Side Impact Headline (max 2 lines)
    f_big = _font("bangers", 104)
    words = (script.get("cover_headline") or "WAIT... REALLY?!").upper().split()
    lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) > 2 else [" ".join(words)]
    hy = 112
    for li, ln in enumerate([x for x in lines if x]):
        col = YELLOW if li == 0 else (WHITE if dark else CORAL)
        d.text((54, hy + 6), ln, font=f_big, fill=INK_BLACK)
        d.text((48, hy), ln, font=f_big, fill=col, stroke_width=7, stroke_fill=INK_BLACK)
        hy += 108

    # Hero Stickman Pip bottom-left/center cleanly BELOW headline (zero overlap with text!)
    sc1 = script["scenes"][0]
    draw_stickman(
        d, 250, 682, scale=0.92,
        pose="pointing_board",
        expression="shocked", t=0.55, lip_open=0.55, theme=theme, boil_tick=2,
        is_hero=True, facing=1, speech_bubble="",
    )

    # Right-side Hero Real Photo Polaroid OR Animated Prop + Dramatic Red Comic Arrow!
    if hero_photo and hero_photo.exists():
        pol = build_polaroid_photo(hero_photo, 470, 470, label=sc1.get("prop_text") or sc1.get("screen_label", ""), angle=3.5)
        img.paste(pol, (735, 118), pol)
        _draw_comic_arrow(d, (430, 475), (720, 385), CORAL)
    else:
        draw_cartoon_prop(
            d, sc1.get("prop", "lightbulb_idea"), 960, 370,
            prop_text=sc1.get("prop_text", ""), t=0.45, theme=theme,
            font_label=_font("comic_bold", 34), font_big=_font("bangers", 94),
        )
        _draw_comic_arrow(d, (430, 475), (745, 385), CORAL)

    # Bottom-left subtle brand pill (auto-sized to exact handle width!)
    f_sm = _font("comic_bold", 24)
    hb = d.textbbox((0, 0), CHANNEL_HANDLE, font=f_sm)
    hw = (hb[2] - hb[0]) + 44
    d.rounded_rectangle([44, 646, 44 + hw, 690], radius=22, fill=INK_BLACK, outline=YELLOW, width=3)
    d.text((66, 654), CHANNEL_HANDLE, font=f_sm, fill=YELLOW)

    img.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
