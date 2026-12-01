"""Procedural 2D Stickman Character Rig v2 + 32 Animated Props + Close-Up Cut-Ins + Counters + Ambience.

Upgrades in v2:
  - 12 articulated stickman poses + 8 expressions + audio-driven lip sync + natural blinking + 8fps boiling line
  - Dramatic Anime/Comic Close-Up Reaction Cut-In (`draw_stickman_closeup`) for twist/payoff pattern interrupts!
  - Animated Rolling Number Counter (`animate_counter_text`) for metrics like `39 TRILLION KG`, `+175 METERS`, `450M YRS`!
  - 5 Dynamic Ambient Environment VFX (`space_stars`, `ocean_bubbles`, `mystery_dust`, `electric_sparks`, `history_halftone`)!
  - Expanded 32 crisp flat-cartoon explainer props!
"""
from __future__ import annotations

import math
import re
from typing import Any

from PIL import Image, ImageDraw, ImageFont

WHITE = (255, 255, 255)
INK_BLACK = (24, 24, 27)
YELLOW = (253, 224, 71)
AMBER = (245, 158, 11)
COBALT = (37, 99, 235)
SKY = (56, 189, 248)
CORAL = (239, 68, 68)
MINT = (16, 185, 129)
PURPLE = (139, 92, 246)
SLATE = (100, 116, 139)
PEACH_BLUSH = (254, 196, 196)


def _wobble(seed: int, boil_tick: int, amp: float = 1.6) -> float:
    v = math.sin(seed * 12.9898 + boil_tick * 78.233) * 43758.5453
    return ((v - math.floor(v)) * 2.0 - 1.0) * amp


def _draw_thick_limb(d: ImageDraw.ImageDraw, pts: list[tuple[float, float]], color: tuple[int, int, int], width: int) -> None:
    if len(pts) < 2:
        return
    d.line(pts, fill=color, width=width, joint="curve")
    r = width // 2
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def animate_counter_text(raw_text: str, t: float, ramp_sec: float = 0.45) -> str:
    """Smoothly roll numeric values from 0 -> target during first 0.45s (e.g. '+175 METERS' -> '+142 METERS' -> '+175 METERS')."""
    if not raw_text or t >= ramp_sec:
        return raw_text
    m = re.search(r"(\d+(?:[.,]\d+)?)", raw_text)
    if not m:
        return raw_text
    num_str = m.group(1)
    # Skip years (1000..2099 without decimals/commas) so '1941' doesn't oddly count from 0
    if re.fullmatch(r"(1\d{3}|20\d{2})", num_str):
        return raw_text
    try:
        clean = num_str.replace(",", "")
        target = float(clean)
        if target <= 1.0 and "." not in clean:
            return raw_text
        prog = 1.0 - (1.0 - max(0.0, min(1.0, t / ramp_sec))) ** 3
        cur = target * prog
        if "." in clean:
            dec = len(clean.split(".")[1])
            fmt_num = f"{cur:.{dec}f}"
        elif "," in num_str:
            fmt_num = f"{int(round(cur)):,}"
        else:
            fmt_num = str(int(round(cur)))
        return raw_text[: m.start(1)] + fmt_num + raw_text[m.end(1) :]
    except Exception:
        return raw_text


def draw_ambient_environment(
    d: ImageDraw.ImageDraw,
    w: int,
    h: int,
    *,
    pillar: str,
    prop: str,
    t: float,
    theme: dict[str, Any],
) -> None:
    """Draw subtle, non-distracting animated environmental life behind stickman & props."""
    dark = bool(theme.get("dark_mode"))
    # Auto-pick environmental mood from prop & pillar
    if prop in ("rocket_space", "telescope_stars", "earth_globe"):
        env = "space_stars"
    elif prop in ("ocean_deep", "dam_water", "submarine_deep", "iceberg_tip"):
        env = "ocean_bubbles"
    elif prop in ("lightning_bolt", "magnet_field", "brain_gears", "dna_helix"):
        env = "electric_sparks"
    elif pillar == "mysteries":
        env = "mystery_dust"
    else:
        env = "comic_sparkles"

    if env == "space_stars":
        col = YELLOW if dark else COBALT
        for i in range(14):
            sx = int((i * 173 + 57) % max(100, w - 40)) + 20
            sy = int((i * 97 + 35) % max(100, int(h * 0.65))) + 18
            tw = 3 + int(abs(math.sin(t * 3.5 + i * 1.1)) * 5)
            d.line([(sx - tw, sy), (sx + tw, sy)], fill=col, width=2)
            d.line([(sx, sy - tw), (sx, sy + tw)], fill=col, width=2)
        # Shooting star streak every ~3.2s
        cyc = (t % 3.2) / 0.55
        if cyc < 1.0:
            x0 = int(w * 0.15 + cyc * w * 0.65)
            y0 = int(h * 0.08 + cyc * h * 0.22)
            d.line([(x0 - 48, y0 - 16), (x0, y0)], fill=AMBER, width=4)

    elif env == "ocean_bubbles":
        col = SKY if dark else (147, 197, 253)
        for i in range(12):
            bx = int((i * 151 + 40) % max(100, w - 60)) + 30 + int(math.sin(t * 2.2 + i) * 14)
            by = int(h - ((t * (55 + (i % 4) * 18) + i * 83) % max(120, h)))
            br = 7 + (i % 4) * 4
            d.ellipse([bx - br, by - br, bx + br, by + br], outline=col, width=3)

    elif env == "electric_sparks":
        col = YELLOW if dark else (251, 191, 36)
        for i in range(7):
            sx = int((i * 211 + 60) % max(120, w - 80)) + 40
            sy = int((i * 103 + 40) % max(120, int(h * 0.58))) + 25
            ph = math.sin(t * 9.0 + i * 2.0)
            if ph > 0.25:
                d.line([(sx, sy), (sx + 10, sy - 12), (sx + 4, sy - 12), (sx + 14, sy - 26)], fill=col, width=3)

    elif env == "mystery_dust":
        col = (250, 204, 21) if dark else (217, 119, 6)
        for i in range(14):
            mx = int((i * 163 + t * (12 + (i % 3) * 6)) % max(100, w - 20))
            my = int((i * 119 + math.sin(t * 1.8 + i) * 28) % max(100, int(h * 0.72))) + 20
            mr = 3 + (i % 3) * 2
            d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=col)

    else:  # comic_sparkles
        col = (254, 215, 170) if not dark else (71, 85, 105)
        for i in range(10):
            cx = int((i * 197 + 45) % max(100, w - 60)) + 30
            cy = int((i * 89 + 30) % max(100, int(h * 0.55))) + 20
            r = 5 + int(abs(math.sin(t * 2.6 + i)) * 5)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=2)


def draw_stickman_closeup(
    d: ImageDraw.ImageDraw,
    w: int,
    h: int,
    *,
    expression: str = "shocked",
    t: float = 0.0,
    lip_open: float = 0.5,
    theme: dict[str, Any],
    boil_tick: int = 0,
    callout: str = "",
    font_big: ImageFont.FreeTypeFont,
) -> None:
    """Dramatic anime/cartoon close-up reaction cut-in (massive visual retention spike on twist beats!)."""
    dark = bool(theme.get("dark_mode"))
    ink = (248, 250, 252) if dark else INK_BLACK
    cx, cy = w // 2, int(h * 0.52)

    # Radial comic action speed-lines pulsing behind Pip's giant face!
    ray_col = (54, 65, 92) if dark else (254, 240, 184)
    for ri in range(20):
        a0 = math.radians(ri * 18 + t * 28)
        a1 = a0 + math.radians(8.5)
        rad = max(w, h)
        d.polygon([(cx, cy), (cx + math.cos(a0) * rad, cy + math.sin(a0) * rad), (cx + math.cos(a1) * rad, cy + math.sin(a1) * rad)], fill=ray_col)

    # Slight excited screen jitter
    jx = math.sin(t * 36.0) * 5.0
    jy = math.cos(t * 29.0) * 4.0
    hx, hy = cx + jx, cy + jy - 10
    hr = int(min(w, h) * 0.28)
    sw = 15

    # Giant Stickman shoulders + cobalt bowtie at bottom
    d.line([(hx, hy + hr), (hx, h + 20)], fill=ink, width=sw + 2)
    by = hy + hr + 36
    d.polygon([(hx, by), (hx - 58, by - 26), (hx - 58, by + 26)], fill=COBALT, outline=ink)
    d.polygon([(hx, by), (hx + 58, by - 26), (hx + 58, by + 26)], fill=COBALT, outline=ink)
    d.ellipse([hx - 15, by - 15, hx + 15, by + 15], fill=AMBER, outline=ink, width=4)

    # Giant expressive head (luminous white studio style on dark themes!)
    head_fill = (248, 250, 252)
    feat_ink = (15, 23, 42)
    d.ellipse([hx - hr * 1.05, hy - hr * 0.96, hx + hr * 1.05, hy + hr * 0.96], fill=head_fill, outline=feat_ink, width=sw)

    # Giant cartoon shocked / mindblown eyes
    ey = hy - hr * 0.14
    edx = hr * 0.36
    for ex, er in [(hx - edx, hr * 0.27), (hx + edx, hr * 0.24)]:
        d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=feat_ink, width=9)
        pr = hr * (0.075 if expression in ("shocked", "mindblown", "scared") else 0.11)
        d.ellipse([ex - pr, ey - pr, ex + pr, ey + pr], fill=feat_ink)
        d.ellipse([ex + pr * 0.5, ey - pr * 0.8, ex + pr * 1.1, ey - pr * 0.2], fill=WHITE)

    # High dramatic eyebrows
    d.arc([hx - hr * 0.65, ey - hr * 0.58, hx - hr * 0.08, ey - hr * 0.22], 200, 340, fill=feat_ink, width=10)
    d.arc([hx + hr * 0.08, ey - hr * 0.58, hx + hr * 0.65, ey - hr * 0.22], 200, 340, fill=feat_ink, width=10)

    # Rosy blush
    d.ellipse([hx - hr * 0.72, hy + hr * 0.12, hx - hr * 0.42, hy + hr * 0.28], fill=PEACH_BLUSH)
    d.ellipse([hx + hr * 0.42, hy + hr * 0.12, hx + hr * 0.72, hy + hr * 0.28], fill=PEACH_BLUSH)

    # Giant lip-synced shocked/talking mouth
    my = hy + hr * 0.38
    mh = max(hr * 0.18, hr * (0.16 + lip_open * 0.30))
    mw = hr * 0.24
    d.ellipse([hx - mw, my - mh * 0.55, hx + mw, my + mh * 0.65], fill=CORAL, outline=feat_ink, width=9)

    # Exploding stars / sweat drops
    for bi in range(6):
        ang = math.radians(-165 + bi * 32 + t * 25)
        dist = hr * 1.28 + ((t * 140 + bi * 29) % 55)
        px = hx + math.cos(ang) * dist
        py = hy + math.sin(ang) * dist
        r_p = 14 + (bi % 3) * 5
        d.ellipse([px - r_p, py - r_p, px + r_p, py + r_p], fill=[YELLOW, CORAL, SKY, AMBER, MINT][bi % 5], outline=ink, width=3)

    # Bold comic callout stamped at top-center
    if callout:
        txt = callout.upper()[:22]
        bb = d.textbbox((0, 0), txt, font=font_big)
        tw = bb[2] - bb[0]
        tx = cx - tw // 2
        ty = 26
        d.text((tx + 6, ty + 6), txt, font=font_big, fill=INK_BLACK)
        d.text((tx, ty), txt, font=font_big, fill=YELLOW, stroke_width=7, stroke_fill=INK_BLACK)


def draw_stickman(
    d: ImageDraw.ImageDraw,
    cx: float,
    ground_y: float,
    *,
    scale: float = 1.0,
    pose: str = "pointing_board",
    expression: str = "curious",
    t: float = 0.0,
    lip_open: float = 0.0,
    theme: dict[str, Any] | None = None,
    boil_tick: int = 0,
    is_hero: bool = True,
    facing: int = 1,
    speech_bubble: str = "",
    font_bubble: ImageFont.FreeTypeFont | None = None,
) -> None:
    dark = bool(theme and theme.get("dark_mode"))
    # Pro Studio v4: crisp luminous pure-white character with dark inner features on dark cinematic studios!
    ink = WHITE if dark else INK_BLACK
    head_fill = (248, 250, 252) if dark else WHITE
    head_shade = (224, 232, 245) if dark else (241, 245, 249)
    feat_ink = (15, 23, 42)
    head_outline = (15, 23, 42) if dark else INK_BLACK
    stroke_outline = (15, 23, 42) if dark else INK_BLACK
    s = scale
    sw = max(5, int(11 * s))

    bob = math.sin(t * 5.2) * 5.5 * s
    lean_x, jump_y, walk_phase = 0.0, 0.0, 0.0
    if pose == "shocked_jump":
        jump_y = -abs(math.sin(t * 7.5)) * 42 * s - 12 * s
        bob = 0.0
    elif pose == "walk_in":
        walk_phase = t * 9.0
        bob = abs(math.sin(walk_phase)) * -10 * s
    elif pose == "running_panic":
        walk_phase = t * 15.0
        bob = abs(math.sin(walk_phase)) * -14 * s
        lean_x = 18 * s * facing
    elif pose == "laughing":
        bob = math.sin(t * 16.0) * 8 * s
    elif pose == "whisper_secret":
        lean_x = 14 * s * facing
    elif pose == "mind_blown":
        jump_y = -abs(math.sin(t * 6.0)) * 18 * s

    # Soft layered ground contact shadow (studio depth!)
    sh_rx = int((62 - abs(jump_y) * 0.28) * s)
    sh_ry = max(6, int(13 * s))
    if dark:
        d.ellipse([cx - sh_rx * 1.18, ground_y - sh_ry * 1.1, cx + sh_rx * 1.18, ground_y + sh_ry * 1.1], fill=(5, 8, 18, 120))
        d.ellipse([cx - sh_rx * 0.85, ground_y - sh_ry * 0.75, cx + sh_rx * 0.85, ground_y + sh_ry * 0.75], fill=(3, 5, 12, 185))
    else:
        d.ellipse([cx - sh_rx, ground_y - int(10 * s), cx + sh_rx, ground_y + int(12 * s)], fill=(218, 209, 189))

    foot_y = ground_y + jump_y
    hip_y = foot_y - 122 * s + bob
    hip_x = cx + _wobble(1, boil_tick, 1.2)
    neck_y = hip_y - 128 * s
    neck_x = hip_x + lean_x + _wobble(2, boil_tick, 1.4)
    head_r = 62 * s
    head_x = neck_x + lean_x * 0.25
    head_y = neck_y - head_r + 4 * s

    # LEGS
    if pose in ("walk_in", "running_panic"):
        stride = (52 if pose == "running_panic" else 38) * s
        sw1 = math.sin(walk_phase) * stride
        sw2 = -sw1
        lift1 = max(0.0, math.cos(walk_phase)) * 24 * s
        lift2 = max(0.0, -math.cos(walk_phase)) * 24 * s
        k1, f1 = (hip_x + sw1 * 0.55, hip_y + 62 * s - lift1 * 0.6), (hip_x + sw1, foot_y - lift1)
        k2, f2 = (hip_x + sw2 * 0.55, hip_y + 62 * s - lift2 * 0.6), (hip_x + sw2, foot_y - lift2)
    elif pose == "shocked_jump":
        k1, f1 = (hip_x - 36 * s, hip_y + 52 * s), (hip_x - 58 * s, foot_y - 14 * s)
        k2, f2 = (hip_x + 36 * s, hip_y + 52 * s), (hip_x + 58 * s, foot_y - 14 * s)
    else:
        spread = 36 * s
        k1, f1 = (hip_x - spread * 0.6, hip_y + 62 * s), (hip_x - spread, foot_y)
        k2, f2 = (hip_x + spread * 0.6, hip_y + 62 * s), (hip_x + spread, foot_y)

    _draw_thick_limb(d, [(hip_x, hip_y), k1, f1], ink, sw)
    _draw_thick_limb(d, [(hip_x, hip_y), k2, f2], ink, sw)
    for fx, fy in (f1, f2):
        d.ellipse([fx - 13 * s, fy - 7 * s, fx + (18 if facing > 0 else 13) * s, fy + 8 * s], fill=ink)

    # TORSO + BOWTIE
    mid_x = (hip_x + neck_x) * 0.5 + math.sin(t * 3.2) * 3 * s
    _draw_thick_limb(d, [(hip_x, hip_y), (mid_x, (hip_y + neck_y) * 0.5), (neck_x, neck_y)], ink, sw + 1)
    if is_hero:
        by = neck_y + 16 * s
        d.polygon([(neck_x, by), (neck_x - 24 * s, by - 11 * s), (neck_x - 24 * s, by + 11 * s)], fill=COBALT, outline=stroke_outline)
        d.polygon([(neck_x, by), (neck_x + 24 * s, by - 11 * s), (neck_x + 24 * s, by + 11 * s)], fill=COBALT, outline=stroke_outline)
        d.ellipse([neck_x - 6 * s, by - 6 * s, neck_x + 6 * s, by + 6 * s], fill=AMBER, outline=stroke_outline, width=2)

    # ARMS
    sh_x, sh_y = neck_x, neck_y + 26 * s
    wave = math.sin(t * 7.5) * 14 * s
    f = facing
    if pose == "pointing_board":
        l_arm = [(sh_x, sh_y), (sh_x - 42 * s * f, sh_y + 34 * s), (sh_x - 16 * s * f, sh_y + 68 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 56 * s * f, sh_y - 10 * s), (sh_x + 118 * s * f, sh_y - 38 * s + wave * 0.5)]
    elif pose in ("shocked_jump", "mind_blown"):
        l_arm = [(sh_x, sh_y), (sh_x - 56 * s, sh_y - 24 * s), (sh_x - 80 * s, sh_y - 82 * s + wave)]
        r_arm = [(sh_x, sh_y), (sh_x + 56 * s, sh_y - 24 * s), (sh_x + 80 * s, sh_y - 82 * s - wave)]
    elif pose == "thinking_scratch":
        l_arm = [(sh_x, sh_y), (sh_x - 44 * s * f, sh_y + 38 * s), (sh_x - 18 * s * f, sh_y + 74 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 54 * s * f, sh_y - 12 * s), (head_x + 36 * s * f, head_y - 36 * s + wave * 0.4)]
    elif pose == "eureka_bulb":
        l_arm = [(sh_x, sh_y), (sh_x - 46 * s * f, sh_y + 32 * s), (sh_x - 20 * s * f, sh_y + 66 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 54 * s * f, sh_y - 24 * s), (sh_x + 76 * s * f, sh_y - 96 * s + wave * 0.35)]
    elif pose == "shrug_confused":
        l_arm = [(sh_x, sh_y), (sh_x - 52 * s, sh_y + 24 * s), (sh_x - 84 * s, sh_y - 14 * s + wave * 0.5)]
        r_arm = [(sh_x, sh_y), (sh_x + 52 * s, sh_y + 24 * s), (sh_x + 84 * s, sh_y - 14 * s + wave * 0.5)]
    elif pose == "running_panic":
        l_arm = [(sh_x, sh_y), (sh_x - 58 * s * f, sh_y - 22 * s + wave), (sh_x - 74 * s * f, sh_y - 74 * s - wave)]
        r_arm = [(sh_x, sh_y), (sh_x + 54 * s * f, sh_y - 26 * s - wave), (sh_x + 76 * s * f, sh_y - 78 * s + wave)]
    elif pose == "whisper_secret":
        l_arm = [(sh_x, sh_y), (sh_x - 36 * s * f, sh_y + 44 * s), (sh_x - 18 * s * f, sh_y + 82 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 48 * s * f, sh_y + 8 * s), (head_x + 28 * s * f, head_y + 22 * s)]
    elif pose == "facepalm":
        l_arm = [(sh_x, sh_y), (sh_x - 42 * s, sh_y + 44 * s), (sh_x - 26 * s, sh_y + 84 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 46 * s, sh_y - 8 * s), (head_x + 10 * s, head_y - 4 * s)]
    elif pose == "measuring_inspect":
        l_arm = [(sh_x, sh_y), (sh_x - 38 * s * f, sh_y + 38 * s), (sh_x - 12 * s * f, sh_y + 72 * s)]
        r_arm = [(sh_x, sh_y), (sh_x + 62 * s * f, sh_y + 6 * s), (sh_x + 96 * s * f, sh_y - 20 * s + wave * 0.4)]
    elif pose == "laughing":
        l_arm = [(sh_x, sh_y), (sh_x - 48 * s, sh_y + 22 * s), (sh_x - 16 * s, sh_y + 52 * s + wave * 0.4)]
        r_arm = [(sh_x, sh_y), (sh_x + 48 * s, sh_y + 22 * s), (sh_x + 16 * s, sh_y + 52 * s - wave * 0.4)]
    else:
        sw_a = math.sin(walk_phase if walk_phase else t * 5.0) * 32 * s
        l_arm = [(sh_x, sh_y), (sh_x - 36 * s, sh_y + 36 * s + sw_a * 0.4), (sh_x - 44 * s, sh_y + 76 * s + sw_a * 0.6)]
        r_arm = [(sh_x, sh_y), (sh_x + 46 * s, sh_y + 18 * s - sw_a * 0.4), (sh_x + 76 * s, sh_y - 12 * s - sw_a * 0.6)]

    _draw_thick_limb(d, l_arm, ink, sw)
    _draw_thick_limb(d, r_arm, ink, sw)
    for hx_p, hy_p in (l_arm[-1], r_arm[-1]):
        hr = 10 * s
        d.ellipse([hx_p - hr, hy_p - hr, hx_p + hr, hy_p + hr], fill=head_fill, outline=head_outline, width=max(3, int(3.5 * s)))

    # HEAD (soft 2-tone studio shading + crisp anti-aliased edge)
    hrx = head_r * 1.04 + _wobble(3, boil_tick, 1.0)
    hry = head_r * 0.96 + _wobble(4, boil_tick, 1.0)
    if dark:
        # Subtle outer glow/shadow ring so Pip pops off dark studio backdrops
        d.ellipse([head_x - hrx - 3 * s, head_y - hry - 3 * s, head_x + hrx + 3 * s, head_y + hry + 3 * s], fill=(8, 12, 26, 170))
    d.ellipse([head_x - hrx, head_y - hry, head_x + hrx, head_y + hry], fill=head_shade, outline=head_outline, width=max(4, int(5.5 * s)))
    # Inner bright highlight oval shifted slightly up-left for smooth 3D cartoon volume
    d.ellipse(
        [head_x - hrx * 0.90, head_y - hry * 0.92, head_x + hrx * 0.78, head_y + hry * 0.74],
        fill=head_fill,
    )

    # EYES + NATURAL BLINK (drawn in crisp deep navy ink on bright studio head!)
    is_blinking = 2.70 <= (t % 2.85) <= 2.82
    ey, eye_dx, look_x = head_y - 8 * s, 21 * s, 4 * s * f
    if is_blinking:
        for ex in (head_x - eye_dx, head_x + eye_dx):
            d.line([(ex - 12 * s, ey), (ex + 12 * s, ey)], fill=feat_ink, width=max(3, int(5 * s)))
    elif expression in ("shocked", "mindblown", "scared"):
        for ex, er in [(head_x - eye_dx, 17 * s), (head_x + eye_dx, 15 * s)]:
            d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=feat_ink, width=max(3, int(4 * s)))
            pr = 4.5 * s
            d.ellipse([ex - pr + look_x * 0.5, ey - pr, ex + pr + look_x * 0.5, ey + pr], fill=feat_ink)
    elif expression == "happy":
        for ex in (head_x - eye_dx, head_x + eye_dx):
            d.arc([ex - 13 * s, ey - 10 * s, ex + 13 * s, ey + 14 * s], 195, 345, fill=feat_ink, width=max(3, int(5 * s)))
    else:
        for ex, er, pr in [(head_x - eye_dx, 15 * s, 6.5 * s), (head_x + eye_dx, 12.5 * s, 5.5 * s)]:
            d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=feat_ink, width=max(3, int(4 * s)))
            d.ellipse([ex - pr + look_x, ey - pr - 1 * s, ex + pr + look_x, ey + pr - 1 * s], fill=feat_ink)
            sp = max(2, int(2.4 * s))
            d.ellipse([ex + look_x + 2 * s - sp, ey - 4 * s - sp, ex + look_x + 2 * s + sp, ey - 4 * s + sp], fill=WHITE)

    # EYEBROWS
    bw = max(3, int(5 * s))
    if expression == "angry":
        d.line([(head_x - 36 * s, ey - 24 * s), (head_x - 8 * s, ey - 12 * s)], fill=feat_ink, width=bw)
        d.line([(head_x + 36 * s, ey - 24 * s), (head_x + 8 * s, ey - 12 * s)], fill=feat_ink, width=bw)
    elif expression in ("shocked", "mindblown", "scared"):
        d.arc([head_x - 38 * s, ey - 42 * s, head_x - 4 * s, ey - 16 * s], 200, 340, fill=feat_ink, width=bw)
        d.arc([head_x + 4 * s, ey - 42 * s, head_x + 38 * s, ey - 16 * s], 200, 340, fill=feat_ink, width=bw)
    elif expression == "deadpan":
        d.line([(head_x - 36 * s, ey - 17 * s), (head_x - 6 * s, ey - 17 * s)], fill=feat_ink, width=bw)
        d.line([(head_x + 6 * s, ey - 17 * s), (head_x + 36 * s, ey - 17 * s)], fill=feat_ink, width=bw)
    else:
        d.arc([head_x - 38 * s, ey - 36 * s, head_x - 4 * s, ey - 12 * s], 200, 340, fill=feat_ink, width=bw)
        d.line([(head_x + 6 * s, ey - 20 * s), (head_x + 36 * s, ey - 26 * s)], fill=feat_ink, width=bw)

    d.ellipse([head_x - 44 * s, head_y + 8 * s, head_x - 27 * s, head_y + 18 * s], fill=PEACH_BLUSH)
    d.ellipse([head_x + 27 * s, head_y + 8 * s, head_x + 44 * s, head_y + 18 * s], fill=PEACH_BLUSH)

    # LIP-SYNCED MOUTH
    my = head_y + 24 * s
    mouth_h = max(4.0, (6.0 + lip_open * 24.0)) * s
    mouth_w = (16.0 + lip_open * 7.0) * s
    if expression in ("shocked", "mindblown", "scared"):
        oh, ow = max(12 * s, mouth_h * 1.15), 13 * s
        d.ellipse([head_x - ow, my - oh * 0.45, head_x + ow, my + oh * 0.75], fill=CORAL, outline=feat_ink, width=max(3, int(4 * s)))
    elif expression == "deadpan" and lip_open < 0.15:
        d.line([(head_x - 16 * s, my + 4 * s), (head_x + 16 * s, my + 4 * s)], fill=feat_ink, width=max(3, int(5 * s)))
    elif lip_open > 0.14:
        d.chord([head_x - mouth_w, my - mouth_h * 0.55, head_x + mouth_w, my + mouth_h * 0.75], 0, 180, fill=CORAL, outline=feat_ink, width=max(3, int(4 * s)))
        d.line([(head_x - mouth_w, my + mouth_h * 0.10), (head_x + mouth_w, my + mouth_h * 0.10)], fill=feat_ink, width=max(2, int(3.5 * s)))
    else:
        d.arc([head_x - 19 * s, my - 10 * s, head_x + 19 * s, my + 16 * s], 15, 165, fill=feat_ink, width=max(3, int(4.5 * s)))

    # POSE VFX
    if pose == "eureka_bulb":
        bx, by = head_x + 8 * s, head_y - head_r - 58 * s + math.sin(t * 6) * 4 * s
        d.ellipse([bx - 30 * s, by - 30 * s, bx + 30 * s, by + 30 * s], fill=YELLOW, outline=feat_ink, width=max(3, int(4 * s)))
        d.rectangle([bx - 11 * s, by + 25 * s, bx + 11 * s, by + 38 * s], fill=SLATE, outline=feat_ink, width=2)
        for deg in (-150, -110, -70, -30, 15, 165):
            rad = math.radians(deg)
            d.line([(bx + math.cos(rad) * 36 * s, by + math.sin(rad) * 36 * s), (bx + math.cos(rad) * 52 * s, by + math.sin(rad) * 52 * s)], fill=AMBER, width=max(3, int(5 * s)))
    elif pose == "mind_blown":
        for bi in range(8):
            ang = math.radians(-165 + bi * 22 + math.sin(t * 8 + bi) * 8)
            dist = (76 + ((t * 110 + bi * 19) % 45)) * s
            px, py = head_x + math.cos(ang) * dist, head_y - 25 * s + math.sin(ang) * dist
            r_p = (9 + (bi % 3) * 3) * s
            d.ellipse([px - r_p, py - r_p, px + r_p, py + r_p], fill=[AMBER, CORAL, SKY, YELLOW, MINT][bi % 5], outline=feat_ink, width=2)
    elif pose in ("shocked_jump", "running_panic"):
        sx, sy = head_x - 74 * s * f, head_y - 26 * s + math.sin(t * 10) * 6 * s
        d.polygon([(sx, sy - 16 * s), (sx - 10 * s, sy + 6 * s), (sx + 10 * s, sy + 6 * s)], fill=SKY, outline=feat_ink)
        d.ellipse([sx - 10 * s, sy - 2 * s, sx + 10 * s, sy + 14 * s], fill=SKY, outline=feat_ink, width=2)

    # SLEEK MODERN SPEECH BUBBLE (crisp white bubble + soft shadow, zero harsh cartoon clutter!)
    if speech_bubble and font_bubble:
        pop_scale = min(1.0, max(0.01, (t - 0.12) * 5.0))
        if pop_scale > 0.15:
            bb = d.textbbox((0, 0), speech_bubble, font=font_bubble)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            bw_box, bh_box = int((tw + 46) * pop_scale), int((th + 28) * pop_scale)
            canvas_w = getattr(getattr(d, "_image", None), "width", 1080)
            bx0 = max(36, min(canvas_w - 36 - bw_box, int(head_x - bw_box // 2 + 18 * f)))
            by0 = max(24, int(head_y - head_r - bh_box - (108 if pose == "eureka_bulb" else 34) * s))
            d.rounded_rectangle([bx0 + 6, by0 + 8, bx0 + bw_box + 6, by0 + bh_box + 8], radius=24, fill=(6, 10, 22, 165))
            tip_x = max(bx0 + 26, min(bx0 + bw_box - 26, int(head_x)))
            d.polygon([(tip_x - 11, by0 + bh_box - 4), (tip_x + 11, by0 + bh_box - 4), (tip_x, by0 + bh_box + 15)], fill=WHITE)
            d.rounded_rectangle([bx0, by0, bx0 + bw_box, by0 + bh_box], radius=24, fill=WHITE)
            if pop_scale > 0.7:
                d.text((bx0 + (bw_box - tw) // 2, by0 + (bh_box - th) // 2 - 4), speech_bubble, font=font_bubble, fill=feat_ink)


def draw_secondary_character(d: ImageDraw.ImageDraw, kind: str, x: float, ground_y: float, t: float, theme: dict[str, Any], boil_tick: int) -> None:
    if kind == "none":
        return
    if kind == "crowd":
        for idx, dx in enumerate((-70, 0, 70)):
            draw_stickman(d, x + dx, ground_y - 10, scale=0.60, pose="shocked_jump" if idx == 1 else "shrug_confused", expression="shocked", t=t + idx * 0.4, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1)
    elif kind == "skeptic":
        draw_stickman(d, x, ground_y, scale=0.72, pose="shrug_confused", expression="deadpan", t=t + 0.3, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1)
    elif kind == "scientist":
        draw_stickman(d, x, ground_y, scale=0.72, pose="eureka_bulb", expression="smug", t=t + 0.5, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1)
    elif kind == "tiny_animal":
        cy = ground_y - 42 - abs(math.sin(t * 7.0)) * 18
        d.ellipse([x - 42, cy - 34, x + 42, cy + 34], fill=CORAL, outline=INK_BLACK, width=6)
        d.ellipse([x - 22, cy - 12, x - 6, cy + 4], fill=WHITE, outline=INK_BLACK, width=3)
        d.ellipse([x + 6, cy - 12, x + 22, cy + 4], fill=WHITE, outline=INK_BLACK, width=3)
        d.ellipse([x - 16, cy - 8, x - 10, cy - 2], fill=INK_BLACK)
        d.ellipse([x + 10, cy - 8, x + 16, cy - 2], fill=INK_BLACK)
        for leg_i in range(-2, 3):
            lx = x + leg_i * 15
            d.line([(lx, cy + 28), (lx + math.sin(t * 10 + leg_i) * 8, cy + 54)], fill=CORAL, width=8)


def draw_cartoon_prop(
    d: ImageDraw.ImageDraw,
    prop: str,
    cx: float,
    cy: float,
    *,
    prop_text: str = "",
    t: float = 0.0,
    theme: dict[str, Any],
    font_label: ImageFont.FreeTypeFont,
    font_big: ImageFont.FreeTypeFont,
    scale: float = 1.0,
    frameless: bool = False,
) -> None:
    """Draw one of 32 crisp animated flat-cartoon explainer props (with optional frameless open-air thumbnail mode)."""
    u = min(1.0, max(0.05, t / 0.32))
    s = max(0.15, min(1.08, 1.0 + 2.4 * ((u - 1.0) ** 3) + 1.4 * ((u - 1.0) ** 2))) * scale
    y = cy + math.sin(t * 3.8) * 7.0 * scale
    dark = bool(theme.get("dark_mode"))
    ink = (15, 23, 42) if dark else INK_BLACK
    accent = theme.get("accent", YELLOW)
    sw = max(3, int(6 * s))

    rad = int(164 * s)
    spot_bg = theme.get("card_bg", (24, 34, 60)) if dark else WHITE
    if not frameless:
        if dark:
            is_rgba = getattr(d, "mode", "RGB") == "RGBA"
            if is_rgba:
                d.ellipse([cx - rad - int(18 * scale), y - rad - int(18 * scale), cx + rad + int(18 * scale), y + rad + int(18 * scale)], fill=(accent[0], accent[1], accent[2], 34))
                d.ellipse([cx - rad - int(8 * scale), y - rad - int(8 * scale), cx + rad + int(8 * scale), y + rad + int(8 * scale)], fill=(accent[0], accent[1], accent[2], 52))
                d.ellipse([cx - rad + int(8 * scale), y - rad + int(16 * scale), cx + rad + int(8 * scale), y + rad + int(16 * scale)], fill=(4, 7, 16, 175))
            d.ellipse([cx - rad, y - rad, cx + rad, y + rad], fill=spot_bg, outline=accent, width=max(4, int(5 * s)))
            if is_rgba:
                d.ellipse([cx - rad + int(10 * scale), y - rad + int(10 * scale), cx + rad - int(10 * scale), y + rad - int(10 * scale)], outline=(255, 255, 255, 40), width=max(2, int(2 * scale)))
        else:
            d.ellipse([cx - rad + 8, y - rad + 10, cx + rad + 8, y + rad + 10], fill=(225, 216, 196))
            d.ellipse([cx - rad, y - rad, cx + rad, y + rad], fill=spot_bg, outline=ink, width=sw)

    if prop == "earth_globe":
        r = int(102 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=SKY, outline=ink, width=sw)
        sh = math.sin(t * 1.8) * 26 * s
        d.ellipse([cx - 56 * s + sh, y - 55 * s, cx + 10 * s + sh, y + 10 * s], fill=MINT, outline=ink, width=3)
        d.ellipse([cx + 12 * s + sh * 0.7, y + 8 * s, cx + 68 * s + sh * 0.7, y + 60 * s], fill=MINT, outline=ink, width=3)
        d.arc([cx - r - 24 * s, y - r - 18 * s, cx + r + 24 * s, y + r + 18 * s], 200, 340, fill=AMBER, width=max(4, int(7 * s)))
    elif prop == "dam_water":
        d.rectangle([cx - 108 * s, y - 55 * s, cx + 108 * s, y + 80 * s], fill=SKY, outline=ink, width=4)
        d.polygon([(cx - 95 * s, y - 60 * s), (cx + 95 * s, y - 60 * s), (cx + 112 * s, y + 85 * s), (cx - 112 * s, y + 85 * s)], fill=(203, 213, 225), outline=ink)
        for wi in (-55, -18, 18, 55):
            drop = ((t * 120 + abs(wi)) % 55) * s
            d.rectangle([cx + (wi - 10) * s, y - 15 * s, cx + (wi + 10) * s, y + 75 * s], fill=COBALT)
            d.ellipse([cx + (wi - 14) * s, y + 20 * s + drop * 0.8, cx + (wi + 14) * s, y + 48 * s + drop * 0.8], fill=WHITE)
    elif prop == "airplane_runway":
        d.polygon([(cx - 115 * s, y + 78 * s), (cx - 52 * s, y - 78 * s), (cx + 52 * s, y - 78 * s), (cx + 115 * s, y + 78 * s)], fill=(71, 85, 105), outline=ink)
        for di in range(-2, 3):
            dy = y + di * 28 * s + ((t * 40) % 28) * s
            d.line([(cx, dy - 8 * s), (cx, dy + 8 * s)], fill=YELLOW, width=max(3, int(6 * s)))
        for gx in (-28, 28):
            d.rounded_rectangle([cx + gx * s - 14 * s, y + 18 * s, cx + gx * s + 14 * s, y + 54 * s], radius=10, fill=(226, 232, 240), outline=ink, width=3)
        px, py = cx - 80 * s + ((t * 70) % 160) * s, y - 65 * s
        d.polygon([(px - 36 * s, py), (px + 34 * s, py - 10 * s), (px + 42 * s, py + 4 * s), (px - 28 * s, py + 10 * s)], fill=WHITE, outline=ink)
        d.polygon([(px - 6 * s, py - 6 * s), (px - 22 * s, py - 32 * s), (px + 12 * s, py - 6 * s)], fill=CORAL, outline=ink)
    elif prop == "brain_gears":
        d.ellipse([cx - 95 * s, y - 72 * s, cx + 15 * s, y + 66 * s], fill=(244, 114, 182), outline=ink, width=sw)
        d.ellipse([cx - 15 * s, y - 72 * s, cx + 95 * s, y + 66 * s], fill=(244, 114, 182), outline=ink, width=sw)
        ang, gx, gy = t * 2.5, cx, y - 4 * s
        d.ellipse([gx - 34 * s, gy - 34 * s, gx + 34 * s, gy + 34 * s], fill=YELLOW, outline=ink, width=4)
        for ti in range(8):
            a = ang + ti * (math.pi / 4)
            d.line([(gx + math.cos(a) * 28 * s, gy + math.sin(a) * 28 * s), (gx + math.cos(a) * 46 * s, gy + math.sin(a) * 46 * s)], fill=AMBER, width=max(5, int(9 * s)))
        d.ellipse([gx - 12 * s, gy - 12 * s, gx + 12 * s, gy + 12 * s], fill=spot_bg, outline=ink, width=3)
    elif prop == "clock_fast":
        r = int(96 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=WHITE, outline=ink, width=sw)
        d.ellipse([cx - r + 14 * s, y - r + 14 * s, cx + r - 14 * s, y + r - 14 * s], outline=AMBER, width=4)
        d.line([(cx, y), (cx + math.cos(t * 6.0) * 70 * s, y + math.sin(t * 6.0) * 70 * s)], fill=CORAL, width=max(4, int(7 * s)))
        d.line([(cx, y), (cx + math.cos(t * 0.9) * 48 * s, y + math.sin(t * 0.9) * 48 * s)], fill=INK_BLACK, width=max(5, int(9 * s)))
        d.ellipse([cx - 10 * s, y - 10 * s, cx + 10 * s, y + 10 * s], fill=INK_BLACK)
    elif prop == "magnifying_glass":
        lx, ly = cx - 12 * s + math.sin(t * 3.5) * 18 * s, y - 14 * s + math.cos(t * 3.5) * 12 * s
        d.line([(lx + 42 * s, ly + 42 * s), (lx + 96 * s, ly + 96 * s)], fill=AMBER, width=max(10, int(18 * s)))
        d.ellipse([lx - 66 * s, ly - 66 * s, lx + 66 * s, ly + 66 * s], fill=(219, 234, 254), outline=ink, width=sw + 2)
        d.arc([lx - 46 * s, ly - 46 * s, lx + 46 * s, ly + 46 * s], 200, 265, fill=WHITE, width=max(5, int(9 * s)))
    elif prop == "money_stack":
        for bi in range(3):
            by = y + 30 * s - bi * 32 * s
            d.rounded_rectangle([cx - 95 * s, by - 26 * s, cx + 95 * s, by + 26 * s], radius=12, fill=MINT, outline=ink, width=sw)
            d.rectangle([cx - 22 * s, by - 26 * s, cx + 22 * s, by + 26 * s], fill=YELLOW, outline=ink, width=3)
        d.text((cx - 18 * s, y - 62 * s), "$", font=font_big, fill=WHITE, stroke_width=4, stroke_fill=INK_BLACK)
    elif prop == "pyramid":
        d.polygon([(cx, y - 92 * s), (cx - 110 * s, y + 76 * s), (cx + 110 * s, y + 76 * s)], fill=AMBER, outline=ink)
        d.polygon([(cx, y - 92 * s), (cx + 22 * s, y + 76 * s), (cx + 110 * s, y + 76 * s)], fill=(217, 119, 6), outline=ink)
        d.ellipse([cx - 22 * s, y - 108 * s, cx + 22 * s, y - 64 * s], fill=YELLOW, outline=ink, width=3)
    elif prop == "ocean_deep":
        d.ellipse([cx - 105 * s, y - 105 * s, cx + 105 * s, y + 105 * s], fill=(30, 64, 175), outline=ink, width=sw)
        for wi in range(3):
            wy = y - 40 * s + wi * 42 * s
            d.line([(cx - 88 * s + xi * 16 * s, wy + math.sin(t * 4 + xi + wi) * 9 * s) for xi in range(12)], fill=SKY if wi == 0 else (96, 165, 250), width=max(4, int(7 * s)))
        fx, fy = cx - 35 * s + math.sin(t * 2.5) * 40 * s, y + 32 * s
        d.ellipse([fx - 26 * s, fy - 16 * s, fx + 26 * s, fy + 16 * s], fill=YELLOW, outline=ink, width=3)
        d.polygon([(fx - 24 * s, fy), (fx - 44 * s, fy - 14 * s), (fx - 44 * s, fy + 14 * s)], fill=AMBER, outline=ink)
    elif prop == "rocket_space":
        ry = y + math.sin(t * 9) * 8 * s
        fl = (32 + abs(math.sin(t * 20)) * 26) * s
        d.polygon([(cx - 20 * s, ry + 52 * s), (cx + 20 * s, ry + 52 * s), (cx, ry + 52 * s + fl)], fill=AMBER, outline=CORAL)
        d.polygon([(cx - 46 * s, ry + 58 * s), (cx - 24 * s, ry + 12 * s), (cx - 24 * s, ry + 58 * s)], fill=CORAL, outline=ink)
        d.polygon([(cx + 46 * s, ry + 58 * s), (cx + 24 * s, ry + 12 * s), (cx + 24 * s, ry + 58 * s)], fill=CORAL, outline=ink)
        d.ellipse([cx - 32 * s, ry - 86 * s, cx + 32 * s, ry + 62 * s], fill=WHITE, outline=ink, width=sw)
        d.ellipse([cx - 16 * s, ry - 34 * s, cx + 16 * s, ry - 2 * s], fill=SKY, outline=ink, width=4)
    elif prop == "heart_beat":
        hs = s * (1.0 + 0.14 * (max(0.0, math.sin(t * 8.5)) ** 4))
        d.ellipse([cx - 72 * hs, y - 62 * hs, cx + 4 * hs, y + 18 * hs], fill=CORAL, outline=ink, width=sw)
        d.ellipse([cx - 4 * hs, y - 62 * hs, cx + 72 * hs, y + 18 * hs], fill=CORAL, outline=ink, width=sw)
        d.polygon([(cx - 70 * hs, y - 8 * hs), (cx + 70 * hs, y - 8 * hs), (cx, y + 86 * hs)], fill=CORAL, outline=ink)
        d.line([(cx - 88 * s, y + 10 * s), (cx - 25 * s, y + 10 * s), (cx - 10 * s, y - 28 * s), (cx + 8 * s, y + 36 * s), (cx + 24 * s, y + 10 * s), (cx + 88 * s, y + 10 * s)], fill=WHITE, width=max(4, int(6 * s)))
    elif prop == "bar_chart":
        grow = min(1.0, t / 0.65)
        for bi, (v, c) in enumerate([(0.35, SKY), (0.58, AMBER), (0.95, CORAL)]):
            bx0, bh = cx - 84 * s + bi * 62 * s, 148 * v * grow * s
            d.rounded_rectangle([bx0, y + 72 * s - bh, bx0 + 44 * s, y + 72 * s], radius=8, fill=c, outline=ink, width=4)
        d.line([(cx - 100 * s, y + 74 * s), (cx + 100 * s, y + 74 * s)], fill=ink, width=sw)
    elif prop == "lightning_bolt":
        jit = math.sin(t * 28) * 4 * s
        d.polygon([(cx + 18 * s + jit, y - 96 * s), (cx - 56 * s + jit, y + 6 * s), (cx - 4 * s + jit, y + 6 * s), (cx - 26 * s + jit, y + 98 * s), (cx + 58 * s + jit, y - 14 * s), (cx + 4 * s + jit, y - 14 * s)], fill=YELLOW, outline=ink)
    elif prop in ("warning_sign", "skull_danger"):
        pts = [(cx, y - 96 * s), (cx - 104 * s, y + 78 * s), (cx + 104 * s, y + 78 * s)]
        d.polygon(pts, fill=YELLOW, outline=ink)
        d.line(pts + [pts[0]], fill=ink, width=sw, joint="curve")
        d.text((cx - 18 * s, y - 34 * s), "!", font=font_big, fill=CORAL, stroke_width=4, stroke_fill=INK_BLACK)
    elif prop == "vs_split":
        d.rounded_rectangle([cx - 110 * s, y - 62 * s, cx - 8 * s, y + 62 * s], radius=18, fill=COBALT, outline=ink, width=sw)
        d.rounded_rectangle([cx + 8 * s, y - 62 * s, cx + 110 * s, y + 62 * s], radius=18, fill=CORAL, outline=ink, width=sw)
        d.ellipse([cx - 42 * s, y - 42 * s, cx + 42 * s, y + 42 * s], fill=YELLOW, outline=ink, width=sw)
        d.text((cx - 28 * s, y - 24 * s), "VS", font=font_label, fill=INK_BLACK)
    elif prop == "newspaper_clip":
        d.rounded_rectangle([cx - 98 * s, y - 78 * s, cx + 98 * s, y + 78 * s], radius=14, fill=(254, 249, 195), outline=ink, width=sw)
        d.rectangle([cx - 82 * s, y - 62 * s, cx + 82 * s, y - 24 * s], fill=INK_BLACK)
        for li in range(4):
            d.line([(cx - 80 * s, y - 6 * s + li * 20 * s), (cx + 76 * s, y - 6 * s + li * 20 * s)], fill=SLATE, width=max(4, int(7 * s)))
    elif prop == "map_pin":
        py = y - abs(math.sin(t * 5.0)) * 16 * s
        d.ellipse([cx - 58 * s, py - 84 * s, cx + 58 * s, py + 28 * s], fill=CORAL, outline=ink, width=sw)
        d.polygon([(cx - 52 * s, py - 4 * s), (cx + 52 * s, py - 4 * s), (cx, py + 88 * s)], fill=CORAL, outline=ink)
        d.ellipse([cx - 24 * s, py - 52 * s, cx + 24 * s, py - 4 * s], fill=WHITE, outline=ink, width=4)
    elif prop == "trophy_crown":
        pts = [(cx - 88 * s, y + 52 * s), (cx - 96 * s, y - 46 * s), (cx - 38 * s, y + 2 * s), (cx, y - 78 * s), (cx + 38 * s, y + 2 * s), (cx + 96 * s, y - 46 * s), (cx + 88 * s, y + 52 * s)]
        d.polygon(pts, fill=YELLOW, outline=ink)
        d.line(pts + [pts[0]], fill=ink, width=sw, joint="curve")
    elif prop == "microscope":
        d.rounded_rectangle([cx - 76 * s, y + 58 * s, cx + 76 * s, y + 84 * s], radius=10, fill=SLATE, outline=ink, width=sw)
        d.arc([cx - 48 * s, y - 54 * s, cx + 78 * s, y + 72 * s], -80, 95, fill=COBALT, width=max(10, int(18 * s)))
        d.line([(cx - 42 * s, y - 76 * s), (cx + 8 * s, y + 14 * s)], fill=ink, width=max(14, int(24 * s)))
    elif prop == "dna_helix":
        for i in range(-4, 5):
            yy = y + i * 20 * s
            dx = math.sin(t * 4.5 + i * 0.7) * 58 * s
            d.line([(cx - dx, yy), (cx + dx, yy)], fill=AMBER, width=max(4, int(6 * s)))
            d.ellipse([cx - dx - 10 * s, yy - 10 * s, cx - dx + 10 * s, yy + 10 * s], fill=COBALT, outline=ink, width=3)
            d.ellipse([cx + dx - 10 * s, yy - 10 * s, cx + dx + 10 * s, yy + 10 * s], fill=CORAL, outline=ink, width=3)
    elif prop == "volcano_lava":
        d.polygon([(cx - 110 * s, y + 82 * s), (cx - 34 * s, y - 56 * s), (cx + 34 * s, y - 56 * s), (cx + 110 * s, y + 82 * s)], fill=(120, 113, 108), outline=ink)
        d.polygon([(cx - 32 * s, y - 56 * s), (cx + 32 * s, y - 56 * s), (cx + 12 * s, y + 12 * s), (cx - 18 * s, y + 4 * s)], fill=CORAL, outline=ink)
        for bi in range(4):
            by = y - 62 * s - ((t * 95 + bi * 28) % 60) * s
            bx = cx + (bi - 1.5) * 24 * s
            d.ellipse([bx - 12 * s, by - 12 * s, bx + 12 * s, by + 12 * s], fill=AMBER, outline=ink, width=3)
    elif prop == "submarine_deep":
        d.ellipse([cx - 94 * s, y - 28 * s, cx + 94 * s, y + 58 * s], fill=YELLOW, outline=ink, width=sw)
        d.rounded_rectangle([cx - 24 * s, y - 68 * s, cx + 24 * s, y - 20 * s], radius=10, fill=AMBER, outline=ink, width=4)
        for px in (-45, 0, 45):
            d.ellipse([cx + px * s - 16 * s, y - 2 * s, cx + px * s + 16 * s, y + 30 * s], fill=SKY, outline=ink, width=4)
    elif prop == "coin_ridges":
        r = int(92 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=(226, 232, 240), outline=ink, width=sw)
        d.ellipse([cx - r + 16 * s, y - r + 16 * s, cx + r - 16 * s, y + r - 16 * s], outline=SLATE, width=5)
        for ri in range(24):
            a = ri * (2 * math.pi / 24) + t * 0.6
            d.line([(cx + math.cos(a) * (r - 12 * s), y + math.sin(a) * (r - 12 * s)), (cx + math.cos(a) * r, y + math.sin(a) * r)], fill=ink, width=3)
        d.text((cx - 24 * s, y - 48 * s), "25¢", font=font_label, fill=INK_BLACK)
    elif prop == "iceberg_tip":
        d.rectangle([cx - 110 * s, y - 16 * s, cx + 110 * s, y + 92 * s], fill=(37, 99, 235))
        d.polygon([(cx, y - 92 * s), (cx - 48 * s, y - 16 * s), (cx + 52 * s, y - 16 * s)], fill=WHITE, outline=ink)
        d.polygon([(cx - 48 * s, y - 16 * s), (cx + 52 * s, y - 16 * s), (cx + 88 * s, y + 84 * s), (cx - 86 * s, y + 84 * s)], fill=(191, 219, 254), outline=ink)
    elif prop == "hourglass_sand":
        d.polygon([(cx - 64 * s, y - 82 * s), (cx + 64 * s, y - 82 * s), (cx, y)], fill=(254, 243, 199), outline=ink)
        d.polygon([(cx - 64 * s, y + 82 * s), (cx + 64 * s, y + 82 * s), (cx, y)], fill=AMBER, outline=ink)
        d.line([(cx - 72 * s, y - 84 * s), (cx + 72 * s, y - 84 * s)], fill=ink, width=sw + 2)
        d.line([(cx - 72 * s, y + 84 * s), (cx + 72 * s, y + 84 * s)], fill=ink, width=sw + 2)
    elif prop == "magnet_field":
        d.arc([cx - 68 * s, y - 68 * s, cx + 68 * s, y + 76 * s], 180, 360, fill=CORAL, width=max(16, int(28 * s)))
        d.rectangle([cx - 80 * s, y + 4 * s, cx - 52 * s, y + 64 * s], fill=CORAL, outline=ink, width=4)
        d.rectangle([cx + 52 * s, y + 4 * s, cx + 80 * s, y + 64 * s], fill=COBALT, outline=ink, width=4)
    elif prop == "castle_tower":
        d.rectangle([cx - 64 * s, y - 56 * s, cx + 64 * s, y + 82 * s], fill=(203, 213, 225), outline=ink, width=sw)
        for bx in (-64, -18, 28):
            d.rectangle([cx + bx * s, y - 82 * s, cx + (bx + 36) * s, y - 54 * s], fill=(203, 213, 225), outline=ink, width=4)
        d.chord([cx - 28 * s, y + 20 * s, cx + 28 * s, y + 106 * s], 180, 360, fill=(120, 53, 15), outline=ink, width=4)
    elif prop == "telescope_stars":
        d.line([(cx - 74 * s, y + 18 * s), (cx + 76 * s, y - 54 * s)], fill=COBALT, width=max(16, int(28 * s)))
        d.line([(cx, y - 16 * s), (cx - 48 * s, y + 82 * s)], fill=ink, width=sw)
        d.line([(cx, y - 16 * s), (cx + 48 * s, y + 82 * s)], fill=ink, width=sw)
    elif prop == "compass_map":
        r = int(92 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=(254, 249, 195), outline=ink, width=sw)
        a = math.sin(t * 2.5) * 0.7 - 0.8
        d.polygon([(cx + math.cos(a) * 68 * s, y + math.sin(a) * 68 * s), (cx - math.sin(a) * 14 * s, y + math.cos(a) * 14 * s), (cx + math.sin(a) * 14 * s, y - math.cos(a) * 14 * s)], fill=CORAL, outline=ink)
    elif prop == "lightbulb_idea":
        glow = 1.0 + 0.08 * math.sin(t * 7.0)
        d.ellipse([cx - 68 * s * glow, y - 82 * s * glow, cx + 68 * s * glow, y + 48 * s * glow], fill=YELLOW, outline=ink, width=sw)
        d.rounded_rectangle([cx - 28 * s, y + 44 * s, cx + 28 * s, y + 82 * s], radius=8, fill=SLATE, outline=ink, width=4)
        for deg in (-150, -110, -70, -30, 10, 170):
            rad = math.radians(deg)
            d.line([(cx + math.cos(rad) * 82 * s, y - 16 * s + math.sin(rad) * 82 * s), (cx + math.cos(rad) * 108 * s, y - 16 * s + math.sin(rad) * 108 * s)], fill=AMBER, width=max(4, int(7 * s)))
    else:
        for qi, (dx, dy, col) in enumerate([(-48, -16, COBALT), (0, -32, CORAL), (48, -10, AMBER)]):
            d.text((cx + dx * s - 22 * s, y + dy * s - 32 * s + math.sin(t * 6.0 + qi * 1.4) * 12 * s), "?", font=font_big, fill=col, stroke_width=5, stroke_fill=INK_BLACK)

    # Animated Rolling Counter Studio Stat Badge beneath prop (skipped in frameless thumbnail mode!)
    if prop_text and not frameless:
        disp_txt = animate_counter_text(prop_text, t, ramp_sec=0.78)
        bb = d.textbbox((0, 0), disp_txt, font=font_label)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pw, ph = tw + int(44 * scale), th + int(24 * scale)
        px0, py0 = int(cx - pw // 2), int(y + rad - 14 * s)
        r_pill = max(12, int(18 * scale))
        if dark:
            d.rounded_rectangle([px0 + int(3 * scale), py0 + int(6 * scale), px0 + pw + int(3 * scale), py0 + ph + int(6 * scale)], radius=r_pill, fill=(3, 6, 14, 175))
            d.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=r_pill, fill=(13, 19, 36, 240), outline=(accent[0], accent[1], accent[2], 195), width=max(2, int(2.5 * scale)))
            d.text((px0 + int(22 * scale), py0 + int(10 * scale)), disp_txt, font=font_label, fill=WHITE)
        else:
            d.rounded_rectangle([px0 + 4, py0 + 5, px0 + pw + 4, py0 + ph + 5], radius=18, fill=INK_BLACK)
            d.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=18, fill=AMBER, outline=INK_BLACK, width=4)
            d.text((px0 + 22, py0 + 9), disp_txt, font=font_label, fill=INK_BLACK)


_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _cached_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def render_stickman_sprite_aa(
    *,
    scale: float = 1.0,
    ss: int = 2,
    font_bubble_path: str | None = None,
    font_bubble_size: int = 34,
    **kwargs: Any,
) -> tuple[Image.Image, int, int]:
    """Build a tight 2x supersampled RGBA sprite of Pip; returns (sprite, anchor_x, anchor_ground_y)."""
    s_box = max(0.85, scale)
    box_w = int(380 * s_box)
    box_h = int(560 * s_box)
    local_cx = box_w // 2
    local_gy = int(box_h - 42 * s_box)
    hi = Image.new("RGBA", (box_w * ss, box_h * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    kwargs.pop("font_bubble", None)
    fb = _cached_font(font_bubble_path, int(font_bubble_size * ss)) if font_bubble_path else None
    draw_stickman(hd, local_cx * ss, local_gy * ss, scale=scale * ss, font_bubble=fb, **kwargs)
    lo = hi.resize((box_w, box_h), Image.Resampling.BILINEAR)
    return lo, local_cx, local_gy


def draw_stickman_aa(
    canvas: Image.Image,
    cx: float,
    ground_y: float,
    **kwargs: Any,
) -> None:
    """Render Pip on a tight 2x supersampled RGBA sprite for silky anti-aliased vector quality."""
    lo, local_cx, local_gy = render_stickman_sprite_aa(**kwargs)
    canvas.paste(lo, (int(cx - local_cx), int(ground_y - local_gy)), lo)


def render_prop_sprite_aa(
    prop: str,
    *,
    scale: float = 1.0,
    ss: int = 2,
    font_label_path: str,
    font_big_path: str,
    label_size: int = 32,
    big_size: int = 92,
    **kwargs: Any,
) -> tuple[Image.Image, int, int]:
    """Build a tight 2x supersampled RGBA sprite of a glowing glassmorphic studio prop."""
    s_box = max(0.85, scale)
    box_w = int(430 * s_box)
    box_h = int(470 * s_box)
    anchor_x = box_w // 2
    anchor_y = box_h // 2 - int(22 * s_box)
    hi = Image.new("RGBA", (box_w * ss, box_h * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    fl = _cached_font(font_label_path, int(label_size * scale * ss))
    fb = _cached_font(font_big_path, int(big_size * scale * ss))
    draw_cartoon_prop(
        hd,
        prop,
        anchor_x * ss,
        anchor_y * ss,
        font_label=fl,
        font_big=fb,
        scale=scale * ss,
        **kwargs,
    )
    lo = hi.resize((box_w, box_h), Image.Resampling.BILINEAR)
    return lo, anchor_x, anchor_y


def draw_cartoon_prop_aa(
    canvas: Image.Image,
    prop: str,
    cx: float,
    cy: float,
    **kwargs: Any,
) -> None:
    """Render glowing glassmorphic studio prop at 2x supersampling for crisp vector edges."""
    lo, anchor_x, anchor_y = render_prop_sprite_aa(prop, **kwargs)
    canvas.paste(lo, (int(cx - anchor_x), int(cy - anchor_y)), lo)
