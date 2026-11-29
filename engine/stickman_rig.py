"""Procedural 2D Stickman Character Rig & 22 Animated Cartoon Props Engine.

Designed to look genuinely hand-animated (like Casually Explained / TheOdd1sOut / Ted-Ed):
  - Articulated 2D Stickman Rig ("Pip") with 12 animated poses, 8 expressions, audio-driven lip sync,
    natural eye blinking, signature cobalt bowtie, and subtle 8fps "boiling line" hand-drawn jitter
  - Secondary characters (`crowd`, `skeptic`, `scientist`, `tiny_animal`) for 2-character visual gags
  - 22 rich animated flat-cartoon explainer props with squash-and-stretch entrance & live motion
"""
from __future__ import annotations

import math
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
    """Authentic 8fps indie-animation hand-drawn line boil."""
    v = math.sin(seed * 12.9898 + boil_tick * 78.233) * 43758.5453
    return ((v - math.floor(v)) * 2.0 - 1.0) * amp


def _draw_thick_limb(
    d: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    color: tuple[int, int, int],
    width: int,
) -> None:
    if len(pts) < 2:
        return
    d.line(pts, fill=color, width=width, joint="curve")
    r = width // 2
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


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
    """Render an expressive, smoothly animated 2D stickman character."""
    dark = bool(theme and theme.get("dark_mode"))
    ink = (248, 250, 252) if dark else INK_BLACK
    head_fill = (30, 41, 59) if dark else WHITE
    stroke_outline = (248, 250, 252) if dark else INK_BLACK
    s = scale
    sw = max(5, int(11 * s))

    # Motion math per pose
    bob = math.sin(t * 5.2) * 5.5 * s
    lean_x = 0.0
    jump_y = 0.0
    walk_phase = 0.0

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

    # Soft ground shadow
    sh_rx = int((56 - abs(jump_y) * 0.25) * s)
    sh_col = (15, 19, 28) if dark else (218, 209, 189)
    d.ellipse([cx - sh_rx, ground_y - int(10 * s), cx + sh_rx, ground_y + int(12 * s)], fill=sh_col)

    # Joint coordinates
    foot_y = ground_y + jump_y
    hip_y = foot_y - 122 * s + bob
    hip_x = cx + _wobble(1, boil_tick, 1.2)
    neck_y = hip_y - 128 * s
    neck_x = hip_x + lean_x + _wobble(2, boil_tick, 1.4)
    head_r = 62 * s
    head_x = neck_x + lean_x * 0.25
    head_y = neck_y - head_r + 4 * s

    # --- LEGS ---
    if pose in ("walk_in", "running_panic"):
        stride = (52 if pose == "running_panic" else 38) * s
        sw1 = math.sin(walk_phase) * stride
        sw2 = -sw1
        lift1 = max(0.0, math.cos(walk_phase)) * 24 * s
        lift2 = max(0.0, -math.cos(walk_phase)) * 24 * s
        k1 = (hip_x + sw1 * 0.55, hip_y + 62 * s - lift1 * 0.6)
        f1 = (hip_x + sw1, foot_y - lift1)
        k2 = (hip_x + sw2 * 0.55, hip_y + 62 * s - lift2 * 0.6)
        f2 = (hip_x + sw2, foot_y - lift2)
    elif pose == "shocked_jump":
        k1 = (hip_x - 36 * s, hip_y + 52 * s)
        f1 = (hip_x - 58 * s, foot_y - 14 * s)
        k2 = (hip_x + 36 * s, hip_y + 52 * s)
        f2 = (hip_x + 58 * s, foot_y - 14 * s)
    else:
        spread = 36 * s
        k1 = (hip_x - spread * 0.6, hip_y + 62 * s)
        f1 = (hip_x - spread, foot_y)
        k2 = (hip_x + spread * 0.6, hip_y + 62 * s)
        f2 = (hip_x + spread, foot_y)

    _draw_thick_limb(d, [(hip_x, hip_y), k1, f1], ink, sw)
    _draw_thick_limb(d, [(hip_x, hip_y), k2, f2], ink, sw)
    # Cute rounded sneaker feet
    for fx, fy in (f1, f2):
        d.ellipse([fx - 13 * s, fy - 7 * s, fx + 18 * s * facing if facing > 0 else fx + 13 * s, fy + 8 * s], fill=ink)

    # --- TORSO ---
    mid_x = (hip_x + neck_x) * 0.5 + math.sin(t * 3.2) * 3 * s
    mid_y = (hip_y + neck_y) * 0.5
    _draw_thick_limb(d, [(hip_x, hip_y), (mid_x, mid_y), (neck_x, neck_y)], ink, sw + 1)

    # Signature Cobalt Bowtie for Hero "Pip" (instant channel brand mascot!)
    if is_hero:
        by = neck_y + 16 * s
        d.polygon([(neck_x, by), (neck_x - 24 * s, by - 11 * s), (neck_x - 24 * s, by + 11 * s)], fill=COBALT, outline=stroke_outline)
        d.polygon([(neck_x, by), (neck_x + 24 * s, by - 11 * s), (neck_x + 24 * s, by + 11 * s)], fill=COBALT, outline=stroke_outline)
        d.ellipse([neck_x - 6 * s, by - 6 * s, neck_x + 6 * s, by + 6 * s], fill=AMBER, outline=stroke_outline, width=2)

    # --- ARMS (12 Dynamic Expressive Poses!) ---
    sh_x = neck_x
    sh_y = neck_y + 26 * s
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
    else:  # walk_in / idle_talk
        sw_a = math.sin(walk_phase if walk_phase else t * 5.0) * 32 * s
        l_arm = [(sh_x, sh_y), (sh_x - 36 * s, sh_y + 36 * s + sw_a * 0.4), (sh_x - 44 * s, sh_y + 76 * s + sw_a * 0.6)]
        r_arm = [(sh_x, sh_y), (sh_x + 46 * s, sh_y + 18 * s - sw_a * 0.4), (sh_x + 76 * s, sh_y - 12 * s - sw_a * 0.6)]

    _draw_thick_limb(d, l_arm, ink, sw)
    _draw_thick_limb(d, r_arm, ink, sw)
    # Expressive cartoon mitten hands
    for hx_p, hy_p in (l_arm[-1], r_arm[-1]):
        hr = 10 * s
        d.ellipse([hx_p - hr, hy_p - hr, hx_p + hr, hy_p + hr], fill=head_fill, outline=ink, width=max(3, int(4 * s)))

    # --- HEAD ---
    hrx = head_r * 1.04 + _wobble(3, boil_tick, 1.3)
    hry = head_r * 0.96 + _wobble(4, boil_tick, 1.3)
    d.ellipse([head_x - hrx, head_y - hry, head_x + hrx, head_y + hry], fill=head_fill, outline=ink, width=sw)

    # --- EYES (with organic blink every ~2.8s!) ---
    blink_cycle = t % 2.85
    is_blinking = 2.70 <= blink_cycle <= 2.82
    ey = head_y - 8 * s
    eye_dx = 21 * s
    look_x = 4 * s * f

    if is_blinking:
        for ex in (head_x - eye_dx, head_x + eye_dx):
            d.line([(ex - 12 * s, ey), (ex + 12 * s, ey)], fill=ink, width=max(3, int(5 * s)))
    elif expression in ("shocked", "mindblown", "scared"):
        for ex, er in [(head_x - eye_dx, 17 * s), (head_x + eye_dx, 15 * s)]:
            d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=ink, width=max(3, int(4 * s)))
            pr = 4.5 * s
            d.ellipse([ex - pr + look_x * 0.5, ey - pr, ex + pr + look_x * 0.5, ey + pr], fill=INK_BLACK)
    elif expression == "happy":
        for ex in (head_x - eye_dx, head_x + eye_dx):
            d.arc([ex - 13 * s, ey - 10 * s, ex + 13 * s, ey + 14 * s], 195, 345, fill=ink, width=max(3, int(5 * s)))
    else:
        for ex, er, pr in [(head_x - eye_dx, 15 * s, 6.5 * s), (head_x + eye_dx, 12.5 * s, 5.5 * s)]:
            d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=ink, width=max(3, int(4 * s)))
            d.ellipse([ex - pr + look_x, ey - pr - 1 * s, ex + pr + look_x, ey + pr - 1 * s], fill=INK_BLACK)
            sp = max(2, int(2.2 * s))
            d.ellipse([ex + look_x + 2 * s - sp, ey - 4 * s - sp, ex + look_x + 2 * s + sp, ey - 4 * s + sp], fill=WHITE)

    # --- EYEBROWS ---
    bw = max(3, int(5 * s))
    if expression == "angry":
        d.line([(head_x - 36 * s, ey - 24 * s), (head_x - 8 * s, ey - 12 * s)], fill=ink, width=bw)
        d.line([(head_x + 36 * s, ey - 24 * s), (head_x + 8 * s, ey - 12 * s)], fill=ink, width=bw)
    elif expression in ("shocked", "mindblown", "scared"):
        d.arc([head_x - 38 * s, ey - 42 * s, head_x - 4 * s, ey - 16 * s], 200, 340, fill=ink, width=bw)
        d.arc([head_x + 4 * s, ey - 42 * s, head_x + 38 * s, ey - 16 * s], 200, 340, fill=ink, width=bw)
    elif expression == "deadpan":
        d.line([(head_x - 36 * s, ey - 17 * s), (head_x - 6 * s, ey - 17 * s)], fill=ink, width=bw)
        d.line([(head_x + 6 * s, ey - 17 * s), (head_x + 36 * s, ey - 17 * s)], fill=ink, width=bw)
    else:  # curious / smug / happy
        d.arc([head_x - 38 * s, ey - 36 * s, head_x - 4 * s, ey - 12 * s], 200, 340, fill=ink, width=bw)
        d.line([(head_x + 6 * s, ey - 20 * s), (head_x + 36 * s, ey - 26 * s)], fill=ink, width=bw)

    # Subtle comic rosy blush
    if not dark:
        d.ellipse([head_x - 44 * s, head_y + 8 * s, head_x - 27 * s, head_y + 18 * s], fill=PEACH_BLUSH)
        d.ellipse([head_x + 27 * s, head_y + 8 * s, head_x + 44 * s, head_y + 18 * s], fill=PEACH_BLUSH)

    # --- AUDIO-DRIVEN LIP-SYNCED MOUTH ---
    my = head_y + 24 * s
    mouth_h = max(4.0, (6.0 + lip_open * 24.0)) * s
    mouth_w = (16.0 + lip_open * 7.0) * s
    if expression in ("shocked", "mindblown", "scared"):
        oh = max(12 * s, mouth_h * 1.15)
        ow = 13 * s
        d.ellipse([head_x - ow, my - oh * 0.45, head_x + ow, my + oh * 0.75], fill=CORAL, outline=ink, width=max(3, int(4 * s)))
    elif expression == "deadpan" and lip_open < 0.15:
        d.line([(head_x - 16 * s, my + 4 * s), (head_x + 16 * s, my + 4 * s)], fill=ink, width=max(3, int(5 * s)))
    elif lip_open > 0.14:
        # Talking open comic mouth!
        d.chord([head_x - mouth_w, my - mouth_h * 0.55, head_x + mouth_w, my + mouth_h * 0.75], 0, 180, fill=CORAL, outline=ink, width=max(3, int(4 * s)))
        d.line([(head_x - mouth_w, my + mouth_h * 0.10), (head_x + mouth_w, my + mouth_h * 0.10)], fill=ink, width=max(2, int(3.5 * s)))
    else:
        # Resting confident smile
        d.arc([head_x - 19 * s, my - 10 * s, head_x + 19 * s, my + 16 * s], 15, 165, fill=ink, width=max(3, int(4.5 * s)))

    # --- EXTRA VFX AROUND HEAD FOR SPECIAL POSES ---
    if pose == "eureka_bulb":
        bx, by = head_x + 8 * s, head_y - head_r - 58 * s + math.sin(t * 6) * 4 * s
        d.ellipse([bx - 30 * s, by - 30 * s, bx + 30 * s, by + 30 * s], fill=YELLOW, outline=ink, width=max(3, int(4 * s)))
        d.rectangle([bx - 11 * s, by + 25 * s, bx + 11 * s, by + 38 * s], fill=SLATE, outline=ink, width=2)
        for deg in (-150, -110, -70, -30, 15, 165):
            rad = math.radians(deg)
            d.line(
                [(bx + math.cos(rad) * 36 * s, by + math.sin(rad) * 36 * s),
                 (bx + math.cos(rad) * 52 * s, by + math.sin(rad) * 52 * s)],
                fill=AMBER, width=max(3, int(5 * s)),
            )
    elif pose == "mind_blown":
        burst_cols = [AMBER, CORAL, SKY, YELLOW, MINT]
        for bi in range(8):
            ang = math.radians(-165 + bi * 22 + math.sin(t * 8 + bi) * 8)
            dist = (76 + ((t * 110 + bi * 19) % 45)) * s
            px = head_x + math.cos(ang) * dist
            py = head_y - 25 * s + math.sin(ang) * dist
            r_p = (9 + (bi % 3) * 3) * s
            d.ellipse([px - r_p, py - r_p, px + r_p, py + r_p], fill=burst_cols[bi % len(burst_cols)], outline=ink, width=2)
    elif pose in ("shocked_jump", "running_panic"):
        # Flying comic sweat drop!
        sx = head_x - 74 * s * f
        sy = head_y - 26 * s + math.sin(t * 10) * 6 * s
        d.polygon([(sx, sy - 16 * s), (sx - 10 * s, sy + 6 * s), (sx + 10 * s, sy + 6 * s)], fill=SKY, outline=ink)
        d.ellipse([sx - 10 * s, sy - 2 * s, sx + 10 * s, sy + 14 * s], fill=SKY, outline=ink, width=2)

    # --- OPTIONAL COMIC SPEECH BUBBLE ---
    if speech_bubble and font_bubble:
        pop_scale = min(1.0, max(0.01, (t - 0.15) * 4.5))
        if pop_scale > 0.1:
            bb = d.textbbox((0, 0), speech_bubble, font=font_bubble)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            bw_box = int((tw + 44) * pop_scale)
            bh_box = int((th + 30) * pop_scale)
            canvas_w = getattr(getattr(d, "_image", None), "width", 900)
            bx0 = int(head_x - bw_box // 2 + 25 * f)
            bx0 = max(36, min(canvas_w - 36 - bw_box, bx0))
            by0 = int(head_y - head_r - bh_box - (108 if pose == "eureka_bulb" else 30) * s)
            by0 = max(18, by0)
            # Shadow + crisp speech pill + pointer triangle
            d.rounded_rectangle([bx0 + 5, by0 + 5, bx0 + bw_box + 5, by0 + bh_box + 5], radius=24, fill=INK_BLACK)
            d.rounded_rectangle([bx0, by0, bx0 + bw_box, by0 + bh_box], radius=24, fill=YELLOW, outline=INK_BLACK, width=5)
            tip_x = max(bx0 + 24, min(bx0 + bw_box - 24, int(head_x)))
            d.polygon([(tip_x - 12, by0 + bh_box - 2), (tip_x + 12, by0 + bh_box - 2), (tip_x, by0 + bh_box + 18)], fill=YELLOW, outline=INK_BLACK)
            if pop_scale > 0.7:
                d.text((bx0 + (bw_box - tw) // 2, by0 + (bh_box - th) // 2 - 4), speech_bubble, font=font_bubble, fill=INK_BLACK)


def draw_secondary_character(
    d: ImageDraw.ImageDraw,
    kind: str,
    x: float,
    ground_y: float,
    t: float,
    theme: dict[str, Any],
    boil_tick: int,
) -> None:
    if kind == "none":
        return
    if kind == "crowd":
        for idx, dx in enumerate((-70, 0, 70)):
            draw_stickman(
                d, x + dx, ground_y - 10, scale=0.62, pose="shocked_jump" if idx == 1 else "shrug_confused",
                expression="shocked", t=t + idx * 0.4, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1,
            )
    elif kind == "skeptic":
        draw_stickman(
            d, x, ground_y, scale=0.72, pose="shrug_confused", expression="deadpan",
            t=t + 0.3, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1,
        )
    elif kind == "scientist":
        draw_stickman(
            d, x, ground_y, scale=0.72, pose="eureka_bulb", expression="smug",
            t=t + 0.5, lip_open=0.0, theme=theme, boil_tick=boil_tick, is_hero=False, facing=-1,
        )
    elif kind == "tiny_animal":
        # Cute animated cartoon creature (octopus/crab/bird silhouette) bouncing next to Pip!
        bob = abs(math.sin(t * 7.0)) * 18
        cy = ground_y - 42 - bob
        d.ellipse([x - 42, cy - 34, x + 42, cy + 34], fill=CORAL, outline=INK_BLACK, width=6)
        d.ellipse([x - 22, cy - 12, x - 6, cy + 4], fill=WHITE, outline=INK_BLACK, width=3)
        d.ellipse([x + 6, cy - 12, x + 22, cy + 4], fill=WHITE, outline=INK_BLACK, width=3)
        d.ellipse([x - 16, cy - 8, x - 10, cy - 2], fill=INK_BLACK)
        d.ellipse([x + 10, cy - 8, x + 16, cy - 2], fill=INK_BLACK)
        for leg_i in range(-2, 3):
            lx = x + leg_i * 15
            wiggle = math.sin(t * 10 + leg_i) * 8
            d.line([(lx, cy + 28), (lx + wiggle, cy + 54)], fill=CORAL, width=8)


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
) -> None:
    """Draw one of 22 crisp animated flat-cartoon explainer props with pop-in bounce."""
    # Elastic pop-in scale during first 0.35s of scene
    u = min(1.0, max(0.05, t / 0.32))
    s = 1.0 + 2.4 * ((u - 1.0) ** 3) + 1.4 * ((u - 1.0) ** 2)
    s = max(0.15, min(1.08, s))
    float_y = math.sin(t * 3.8) * 7.0
    y = cy + float_y
    dark = bool(theme.get("dark_mode"))
    ink = (248, 250, 252) if dark else INK_BLACK
    sw = max(4, int(7 * s))

    # Draw a crisp circular/card spotlight behind prop so it ALWAYS reads cleanly
    rad = int(155 * s)
    spot_bg = (45, 55, 78) if dark else (255, 255, 255)
    d.ellipse([cx - rad + 8, y - rad + 10, cx + rad + 8, y + rad + 10], fill=(15, 20, 30) if dark else (225, 216, 196))
    d.ellipse([cx - rad, y - rad, cx + rad, y + rad], fill=spot_bg, outline=ink, width=sw)

    if prop == "earth_globe":
        r = int(102 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=SKY, outline=ink, width=sw)
        # Rotating cartoon continents
        shift = math.sin(t * 1.8) * 26 * s
        d.ellipse([cx - 56 * s + shift, y - 55 * s, cx + 10 * s + shift, y + 10 * s], fill=MINT, outline=ink, width=3)
        d.ellipse([cx + 12 * s + shift * 0.7, y + 8 * s, cx + 68 * s + shift * 0.7, y + 60 * s], fill=MINT, outline=ink, width=3)
        # Orbit speed arrows
        d.arc([cx - r - 24 * s, y - r - 18 * s, cx + r + 24 * s, y + r + 18 * s], 200, 340, fill=AMBER, width=max(4, int(7 * s)))

    elif prop == "dam_water":
        # Massive curved dam + animated rushing water!
        d.rectangle([cx - 108 * s, y - 55 * s, cx + 108 * s, y + 80 * s], fill=SKY, outline=ink, width=4)
        d.polygon([(cx - 95 * s, y - 60 * s), (cx + 95 * s, y - 60 * s), (cx + 112 * s, y + 85 * s), (cx - 112 * s, y + 85 * s)], fill=(203, 213, 225), outline=ink)
        # Water spill jets animating downward
        for wi in (-55, -18, 18, 55):
            drop = ((t * 120 + abs(wi)) % 55) * s
            d.rectangle([cx + (wi - 10) * s, y - 15 * s, cx + (wi + 10) * s, y + 75 * s], fill=COBALT)
            d.ellipse([cx + (wi - 14) * s, y + 20 * s + drop * 0.8, cx + (wi + 14) * s, y + 48 * s + drop * 0.8], fill=WHITE)

    elif prop == "airplane_runway":
        # Tarmac runway + dashed yellow centerline + tiny jet zooming + 2 gravestones!
        d.polygon([(cx - 115 * s, y + 78 * s), (cx - 52 * s, y - 78 * s), (cx + 52 * s, y - 78 * s), (cx + 115 * s, y + 78 * s)], fill=(71, 85, 105), outline=ink)
        for di in range(-2, 3):
            dy = y + di * 28 * s + ((t * 40) % 28) * s
            d.line([(cx, dy - 8 * s), (cx, dy + 8 * s)], fill=YELLOW, width=max(3, int(6 * s)))
        # Two tiny tombstones embedded on runway
        for gx in (-28, 28):
            d.rounded_rectangle([cx + gx * s - 14 * s, y + 18 * s, cx + gx * s + 14 * s, y + 54 * s], radius=10, fill=(226, 232, 240), outline=ink, width=3)
        # Cartoon plane gliding across top
        px = cx - 80 * s + ((t * 70) % 160) * s
        py = y - 65 * s
        d.polygon([(px - 36 * s, py), (px + 34 * s, py - 10 * s), (px + 42 * s, py + 4 * s), (px - 28 * s, py + 10 * s)], fill=WHITE, outline=ink)
        d.polygon([(px - 6 * s, py - 6 * s), (px - 22 * s, py - 32 * s), (px + 12 * s, py - 6 * s)], fill=CORAL, outline=ink)

    elif prop == "brain_gears":
        # Pink cartoon brain + spinning golden gears inside!
        d.ellipse([cx - 95 * s, y - 72 * s, cx + 15 * s, y + 66 * s], fill=(244, 114, 182), outline=ink, width=sw)
        d.ellipse([cx - 15 * s, y - 72 * s, cx + 95 * s, y + 66 * s], fill=(244, 114, 182), outline=ink, width=sw)
        # Spinning gear
        ang = t * 2.5
        gx, gy = cx, y - 4 * s
        d.ellipse([gx - 34 * s, gy - 34 * s, gx + 34 * s, gy + 34 * s], fill=YELLOW, outline=ink, width=4)
        for ti in range(8):
            a = ang + ti * (math.pi / 4)
            d.line([(gx + math.cos(a) * 28 * s, gy + math.sin(a) * 28 * s), (gx + math.cos(a) * 46 * s, gy + math.sin(a) * 46 * s)], fill=AMBER, width=max(5, int(9 * s)))
        d.ellipse([gx - 12 * s, gy - 12 * s, gx + 12 * s, gy + 12 * s], fill=spot_bg, outline=ink, width=3)

    elif prop == "clock_fast":
        r = int(96 * s)
        d.ellipse([cx - r, y - r, cx + r, y + r], fill=WHITE, outline=ink, width=sw)
        d.ellipse([cx - r + 14 * s, y - r + 14 * s, cx + r - 14 * s, y + r - 14 * s], outline=AMBER, width=4)
        a_min = t * 6.0
        a_hr = t * 0.9
        d.line([(cx, y), (cx + math.cos(a_min) * 70 * s, y + math.sin(a_min) * 70 * s)], fill=CORAL, width=max(4, int(7 * s)))
        d.line([(cx, y), (cx + math.cos(a_hr) * 48 * s, y + math.sin(a_hr) * 48 * s)], fill=INK_BLACK, width=max(5, int(9 * s)))
        d.ellipse([cx - 10 * s, y - 10 * s, cx + 10 * s, y + 10 * s], fill=INK_BLACK)

    elif prop == "magnifying_glass":
        ox = math.sin(t * 3.5) * 18 * s
        oy = math.cos(t * 3.5) * 12 * s
        lx, ly = cx - 12 * s + ox, y - 14 * s + oy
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
        # Eye / mystery glow beam at apex
        d.ellipse([cx - 22 * s, y - 108 * s, cx + 22 * s, y - 64 * s], fill=YELLOW, outline=ink, width=3)

    elif prop == "ocean_deep":
        d.ellipse([cx - 105 * s, y - 105 * s, cx + 105 * s, y + 105 * s], fill=(30, 64, 175), outline=ink, width=sw)
        for wi in range(3):
            wy = y - 40 * s + wi * 42 * s
            pts = [(cx - 88 * s + xi * 16 * s, wy + math.sin(t * 4 + xi + wi) * 9 * s) for xi in range(12)]
            d.line(pts, fill=SKY if wi == 0 else (96, 165, 250), width=max(4, int(7 * s)))
        # Cute little glowing fish
        fx = cx - 35 * s + math.sin(t * 2.5) * 40 * s
        fy = y + 32 * s
        d.ellipse([fx - 26 * s, fy - 16 * s, fx + 26 * s, fy + 16 * s], fill=YELLOW, outline=ink, width=3)
        d.polygon([(fx - 24 * s, fy), (fx - 44 * s, fy - 14 * s), (fx - 44 * s, fy + 14 * s)], fill=AMBER, outline=ink)

    elif prop == "rocket_space":
        ry = y + math.sin(t * 9) * 8 * s
        # Exhaust flame
        fl = (32 + abs(math.sin(t * 20)) * 26) * s
        d.polygon([(cx - 20 * s, ry + 52 * s), (cx + 20 * s, ry + 52 * s), (cx, ry + 52 * s + fl)], fill=AMBER, outline=CORAL)
        # Rocket hull + fins + porthole
        d.polygon([(cx - 46 * s, ry + 58 * s), (cx - 24 * s, ry + 12 * s), (cx - 24 * s, ry + 58 * s)], fill=CORAL, outline=ink)
        d.polygon([(cx + 46 * s, ry + 58 * s), (cx + 24 * s, ry + 12 * s), (cx + 24 * s, ry + 58 * s)], fill=CORAL, outline=ink)
        d.ellipse([cx - 32 * s, ry - 86 * s, cx + 32 * s, ry + 62 * s], fill=WHITE, outline=ink, width=sw)
        d.ellipse([cx - 16 * s, ry - 34 * s, cx + 16 * s, ry - 2 * s], fill=SKY, outline=ink, width=4)

    elif prop == "heart_beat":
        pulse = 1.0 + 0.14 * (max(0.0, math.sin(t * 8.5)) ** 4)
        hs = s * pulse
        d.ellipse([cx - 72 * hs, y - 62 * hs, cx + 4 * hs, y + 18 * hs], fill=CORAL, outline=ink, width=sw)
        d.ellipse([cx - 4 * hs, y - 62 * hs, cx + 72 * hs, y + 18 * hs], fill=CORAL, outline=ink, width=sw)
        d.polygon([(cx - 70 * hs, y - 8 * hs), (cx + 70 * hs, y - 8 * hs), (cx, y + 86 * hs)], fill=CORAL, outline=ink)
        # ECG line across
        d.line([(cx - 88 * s, y + 10 * s), (cx - 25 * s, y + 10 * s), (cx - 10 * s, y - 28 * s), (cx + 8 * s, y + 36 * s), (cx + 24 * s, y + 10 * s), (cx + 88 * s, y + 10 * s)], fill=WHITE, width=max(4, int(6 * s)))

    elif prop == "bar_chart":
        vals = [0.35, 0.58, 0.95]
        cols = [SKY, AMBER, CORAL]
        grow = min(1.0, t / 0.65)
        for bi, (v, c) in enumerate(zip(vals, cols)):
            bx0 = cx - 84 * s + bi * 62 * s
            bh = 148 * v * grow * s
            d.rounded_rectangle([bx0, y + 72 * s - bh, bx0 + 44 * s, y + 72 * s], radius=8, fill=c, outline=ink, width=4)
        d.line([(cx - 100 * s, y + 74 * s), (cx + 100 * s, y + 74 * s)], fill=ink, width=sw)

    elif prop == "lightning_bolt":
        jitter = math.sin(t * 28) * 4 * s
        pts = [
            (cx + 18 * s + jitter, y - 96 * s),
            (cx - 56 * s + jitter, y + 6 * s),
            (cx - 4 * s + jitter, y + 6 * s),
            (cx - 26 * s + jitter, y + 98 * s),
            (cx + 58 * s + jitter, y - 14 * s),
            (cx + 4 * s + jitter, y - 14 * s),
        ]
        d.polygon(pts, fill=YELLOW, outline=ink)

    elif prop == "warning_sign" or prop == "skull_danger":
        pts = [(cx, y - 96 * s), (cx - 104 * s, y + 78 * s), (cx + 104 * s, y + 78 * s)]
        d.polygon(pts, fill=YELLOW, outline=ink)
        d.line([pts[0], pts[1], pts[2], pts[0]], fill=ink, width=sw, joint="curve")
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
            ly = y - 6 * s + li * 20 * s
            d.line([(cx - 80 * s, ly), (cx + 76 * s, ly)], fill=SLATE, width=max(4, int(7 * s)))

    elif prop == "map_pin":
        py = y - abs(math.sin(t * 5.0)) * 16 * s
        d.ellipse([cx - 58 * s, py - 84 * s, cx + 58 * s, py + 28 * s], fill=CORAL, outline=ink, width=sw)
        d.polygon([(cx - 52 * s, py - 4 * s), (cx + 52 * s, py - 4 * s), (cx, py + 88 * s)], fill=CORAL, outline=ink)
        d.ellipse([cx - 24 * s, py - 52 * s, cx + 24 * s, py - 4 * s], fill=WHITE, outline=ink, width=4)

    elif prop == "trophy_crown":
        pts = [
            (cx - 88 * s, y + 52 * s),
            (cx - 96 * s, y - 46 * s),
            (cx - 38 * s, y + 2 * s),
            (cx, y - 78 * s),
            (cx + 38 * s, y + 2 * s),
            (cx + 96 * s, y - 46 * s),
            (cx + 88 * s, y + 52 * s),
        ]
        d.polygon(pts, fill=YELLOW, outline=ink)
        d.line(pts + [pts[0]], fill=ink, width=sw, joint="curve")
        for jx, jc in [(-45, CORAL), (0, COBALT), (45, MINT)]:
            d.ellipse([cx + jx * s - 12 * s, y + 18 * s, cx + jx * s + 12 * s, y + 42 * s], fill=jc, outline=ink, width=3)

    elif prop == "microscope":
        d.rounded_rectangle([cx - 76 * s, y + 58 * s, cx + 76 * s, y + 84 * s], radius=10, fill=SLATE, outline=ink, width=sw)
        d.arc([cx - 48 * s, y - 54 * s, cx + 78 * s, y + 72 * s], -80, 95, fill=COBALT, width=max(10, int(18 * s)))
        d.line([(cx - 42 * s, y - 76 * s), (cx + 8 * s, y + 14 * s)], fill=ink, width=max(14, int(24 * s)))
        d.line([(cx - 46 * s, y + 36 * s), (cx + 28 * s, y + 36 * s)], fill=AMBER, width=max(6, int(10 * s)))

    elif prop == "lightbulb_idea":
        glow = 1.0 + 0.08 * math.sin(t * 7.0)
        d.ellipse([cx - 68 * s * glow, y - 82 * s * glow, cx + 68 * s * glow, y + 48 * s * glow], fill=YELLOW, outline=ink, width=sw)
        d.rounded_rectangle([cx - 28 * s, y + 44 * s, cx + 28 * s, y + 82 * s], radius=8, fill=SLATE, outline=ink, width=4)
        for deg in (-150, -110, -70, -30, 10, 170):
            rad = math.radians(deg)
            d.line([(cx + math.cos(rad) * 82 * s, y - 16 * s + math.sin(rad) * 82 * s), (cx + math.cos(rad) * 108 * s, y - 16 * s + math.sin(rad) * 108 * s)], fill=AMBER, width=max(4, int(7 * s)))

    else:  # question_marks default
        for qi, (dx, dy, col) in enumerate([(-48, -16, COBALT), (0, -32, CORAL), (48, -10, AMBER)]):
            wob = math.sin(t * 6.0 + qi * 1.4) * 12 * s
            d.text((cx + dx * s - 22 * s, y + dy * s - 32 * s + wob), "?", font=font_big, fill=col, stroke_width=5, stroke_fill=INK_BLACK)

    # Crisp metric / callout ribbon beneath prop!
    if prop_text:
        bb = d.textbbox((0, 0), prop_text, font=font_label)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pw = tw + 40
        ph = th + 22
        px0 = int(cx - pw // 2)
        py0 = int(y + rad - 18 * s)
        d.rounded_rectangle([px0 + 4, py0 + 5, px0 + pw + 4, py0 + ph + 5], radius=18, fill=INK_BLACK)
        d.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=18, fill=AMBER if not dark else YELLOW, outline=INK_BLACK, width=4)
        d.text((px0 + 20, py0 + 8), prop_text, font=font_label, fill=INK_BLACK)
