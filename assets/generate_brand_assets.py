"""Generate crisp hand-crafted Stickman Comic brand assets for StickMind Facts.

Outputs:
  - assets/avatar_800x800.png      (800x800 YouTube Profile Picture)
  - assets/banner_2560x1440.png    (2560x1440 YouTube Banner, 1546x423 mobile-safe core)
  - assets/watermark_150x150.png   (150x150 Transparent Video Watermark)
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS_DIR = Path(__file__).resolve().parent
FONTS_DIR = ASSETS_DIR / "fonts"

# Cohesive StickMind Facts Comic-Editorial Palette
CREAM = (255, 250, 238)
CREAM_DEEP = (249, 240, 218)
GRID_LINE = (232, 222, 198)
INK = (24, 24, 27)          # Charcoal black ink
AMBER = (245, 158, 11)      # Electric curiosity amber
YELLOW = (253, 224, 71)     # Glowing lightbulb yellow
COBALT = (37, 99, 235)      # Science cobalt blue
CORAL = (239, 68, 68)       # Alert / shock coral red
MINT = (16, 185, 129)       # Fresh fun-fact emerald
WHITE = (255, 255, 255)


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    p = FONTS_DIR / name
    if p.exists():
        return ImageFont.truetype(str(p), size)
    return ImageFont.truetype(str(FONTS_DIR / "BeVietnamPro-ExtraBold.ttf"), size)


def draw_paper_grid(img: Image.Image, step: int = 44) -> None:
    d = ImageDraw.Draw(img)
    w, h = img.size
    for x in range(0, w, step):
        d.line([(x, 0), (x, h)], fill=GRID_LINE, width=2)
    for y in range(0, h, step):
        d.line([(0, y), (w, y)], fill=GRID_LINE, width=2)


def draw_stickman_mascot(
    d: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    scale: float = 1.0,
    pose: str = "eureka",
    with_bulb: bool = True,
    with_legs: bool = True,
) -> None:
    """Draw expressive hand-inked mascot Pip (thick rounded ink, cartoon eyes, lightbulb)."""
    s = scale
    sw = max(4, int(11 * s))

    # Optional glowing lightbulb above head
    if with_bulb:
        bx, by = int(cx + 8 * s), int(cy - 148 * s)
        # Soft radial halo rings
        d.ellipse([bx - int(58 * s), by - int(58 * s), bx + int(58 * s), by + int(58 * s)], fill=(254, 243, 199))
        d.ellipse([bx - int(42 * s), by - int(42 * s), bx + int(42 * s), by + int(42 * s)], fill=YELLOW, outline=INK, width=max(3, int(6 * s)))
        # Rays around bulb
        for deg in (-150, -115, -65, -30, 10, 170):
            rad = math.radians(deg)
            r1, r2 = 52 * s, 72 * s
            d.line(
                [(bx + math.cos(rad) * r1, by + math.sin(rad) * r1), (bx + math.cos(rad) * r2, by + math.sin(rad) * r2)],
                fill=AMBER,
                width=max(3, int(7 * s)),
            )
        # Bulb screw base
        d.rounded_rectangle(
            [bx - int(16 * s), by + int(34 * s), bx + int(16 * s), by + int(54 * s)],
            radius=int(5 * s),
            fill=(148, 163, 184),
            outline=INK,
            width=max(2, int(5 * s)),
        )
        # Filament lightning spark inside bulb
        d.line(
            [(bx - int(10 * s), by + int(10 * s)), (bx, by - int(12 * s)), (bx + int(10 * s), by + int(10 * s))],
            fill=INK,
            width=max(2, int(4 * s)),
        )

    # Head (slightly comic-oval white fill with bold charcoal outline)
    hrx, hry = int(66 * s), int(62 * s)
    hx, hy = cx, int(cy - 18 * s)
    d.ellipse([hx - hrx + int(5 * s), hy - hry + int(6 * s), hx + hrx + int(5 * s), hy + hry + int(6 * s)], fill=(214, 206, 186))
    d.ellipse([hx - hrx, hy - hry, hx + hrx, hy + hry], fill=WHITE, outline=INK, width=sw)

    # Cheeky expressive eyes (big cartoon eyes!)
    ey = hy - int(6 * s)
    # Left eye bigger than right for quirky inquisitive expression
    for ex, er, pr in [(hx - int(22 * s), int(16 * s), int(7 * s)), (hx + int(22 * s), int(13 * s), int(6 * s))]:
        d.ellipse([ex - er, ey - er, ex + er, ey + er], fill=WHITE, outline=INK, width=max(3, int(5 * s)))
        d.ellipse([ex - pr + int(3 * s), ey - pr - int(2 * s), ex + pr + int(3 * s), ey + pr - int(2 * s)], fill=INK)
        # Eye sparkle dot
        sp = max(2, int(2.5 * s))
        d.ellipse([ex + int(5 * s) - sp, ey - int(5 * s) - sp, ex + int(5 * s) + sp, ey - int(5 * s) + sp], fill=WHITE)

    # Eyebrows (raised curious arch!)
    d.arc([hx - int(42 * s), hy - int(44 * s), hx - int(4 * s), hy - int(16 * s)], 200, 340, fill=INK, width=max(3, int(6 * s)))
    d.line([(hx + int(8 * s), hy - int(26 * s)), (hx + int(38 * s), hy - int(32 * s))], fill=INK, width=max(3, int(6 * s)))

    # Mouth (excited open grin / "Whoa!" O-smile)
    if pose == "shock":
        d.ellipse([hx - int(14 * s), hy + int(16 * s), hx + int(14 * s), hy + int(42 * s)], fill=CORAL, outline=INK, width=max(3, int(5 * s)))
    else:
        d.chord([hx - int(24 * s), hy + int(10 * s), hx + int(24 * s), hy + int(44 * s)], 0, 180, fill=CORAL, outline=INK, width=max(3, int(5 * s)))

    # Rosy comic blush ovals
    d.ellipse([hx - int(46 * s), hy + int(10 * s), hx - int(28 * s), hy + int(22 * s)], fill=(254, 202, 202))
    d.ellipse([hx + int(28 * s), hy + int(10 * s), hx + int(46 * s), hy + int(22 * s)], fill=(254, 202, 202))

    # Torso + Dynamic Arms (only if scale/room allows — nice stick body below head)
    neck_y = hy + hry
    hip_y = neck_y + int(112 * s)
    d.line([(cx, neck_y), (cx, hip_y)], fill=INK, width=sw)
    # Cute bright cobalt bowtie / accent scarf at neck for brand recognizability!
    d.polygon(
        [
            (cx, neck_y + int(14 * s)),
            (cx - int(26 * s), neck_y + int(2 * s)),
            (cx - int(26 * s), neck_y + int(28 * s)),
        ],
        fill=COBALT,
        outline=INK,
    )
    d.polygon(
        [
            (cx, neck_y + int(14 * s)),
            (cx + int(26 * s), neck_y + int(2 * s)),
            (cx + int(26 * s), neck_y + int(28 * s)),
        ],
        fill=COBALT,
        outline=INK,
    )
    d.ellipse([cx - int(7 * s), neck_y + int(7 * s), cx + int(7 * s), neck_y + int(21 * s)], fill=AMBER, outline=INK, width=max(2, int(3 * s)))

    # Arms
    sh_y = neck_y + int(24 * s)
    if pose == "eureka":
        # Left arm on hip, right arm pointing excitedly up toward lightbulb!
        d.line([(cx, sh_y), (cx - int(55 * s), sh_y + int(36 * s)), (cx - int(22 * s), sh_y + int(72 * s))], fill=INK, width=sw, joint="curve")
        d.line([(cx, sh_y), (cx + int(56 * s), sh_y - int(20 * s)), (cx + int(82 * s), sh_y - int(84 * s))], fill=INK, width=sw, joint="curve")
        d.ellipse([cx + int(70 * s), sh_y - int(96 * s), cx + int(94 * s), sh_y - int(72 * s)], fill=WHITE, outline=INK, width=max(3, int(5 * s)))
    else:
        # Both arms raised in "WAIT WHAT?!" amazement
        d.line([(cx, sh_y), (cx - int(54 * s), sh_y - int(18 * s)), (cx - int(78 * s), sh_y - int(66 * s))], fill=INK, width=sw, joint="curve")
        d.line([(cx, sh_y), (cx + int(54 * s), sh_y - int(18 * s)), (cx + int(78 * s), sh_y - int(66 * s))], fill=INK, width=sw, joint="curve")

    # Legs
    if with_legs:
        d.line([(cx, hip_y), (cx - int(38 * s), hip_y + int(76 * s))], fill=INK, width=sw)
        d.line([(cx, hip_y), (cx + int(38 * s), hip_y + int(76 * s))], fill=INK, width=sw)


def make_avatar() -> Path:
    img = Image.new("RGB", (800, 800), CREAM)
    draw_paper_grid(img, step=48)
    d = ImageDraw.Draw(img)

    # Bold outer circular comic ring + amber halftone burst feel
    d.ellipse([38, 38, 762, 762], fill=CREAM_DEEP, outline=INK, width=18)
    d.ellipse([64, 64, 736, 736], fill=CREAM, outline=AMBER, width=10)

    # Floating comic symbols (? and !)
    f_sym = load_font("Bangers-Regular.ttf", 122)
    d.text((125, 165), "?", font=f_sym, fill=COBALT, stroke_width=6, stroke_fill=INK)
    d.text((610, 155), "!", font=f_sym, fill=CORAL, stroke_width=6, stroke_fill=INK)

    # Mascot centered proudly (clean bust above badge, zero bleed below pill)
    draw_stickman_mascot(d, 400, 485, scale=2.10, pose="eureka", with_bulb=True, with_legs=False)

    # Mask outside outer cream ring lightly so zero stray limb pixels ever poke below badge
    d.rectangle([280, 660, 520, 799], fill=CREAM)
    for x in range(288, 520, 48):
        d.line([(x, 660), (x, 799)], fill=GRID_LINE, width=2)
    for y in range(672, 799, 48):
        d.line([(280, y), (520, y)], fill=GRID_LINE, width=2)
    d.arc([38, 38, 762, 762], 55, 125, fill=INK, width=18)
    d.arc([64, 64, 736, 736], 55, 125, fill=AMBER, width=10)

    # Bottom clean pill badge drawn LAST so it sits crisply above everything
    d.rounded_rectangle([148, 632, 652, 724], radius=46, fill=INK, outline=WHITE, width=6)
    f_lbl = load_font("Fredoka-Bold.ttf", 52)
    bbox = d.textbbox((0, 0), "STICKMIND", font=f_lbl)
    tw = bbox[2] - bbox[0]
    d.text((400 - tw // 2, 645), "STICKMIND", font=f_lbl, fill=YELLOW)

    out = ASSETS_DIR / "avatar_800x800.png"
    img.save(out, "PNG", optimize=True)
    return out


def make_banner() -> Path:
    W, H = 2560, 1440
    img = Image.new("RGB", (W, H), CREAM)
    draw_paper_grid(img, step=56)
    d = ImageDraw.Draw(img)

    # Decorative outer comic stripes (visible on TV, subtle frame)
    d.rectangle([0, 0, W, 110], fill=INK)
    d.rectangle([0, H - 110, W, H], fill=INK)
    d.rectangle([0, 110, W, 128], fill=AMBER)
    d.rectangle([0, H - 128, W, H - 110], fill=AMBER)

    # Subtle comic accent cards outside safe area for desktop/TV richness
    d.rounded_rectangle([140, 520, 440, 920], radius=32, fill=CREAM_DEEP, outline=INK, width=8)
    d.rounded_rectangle([2120, 520, 2420, 920], radius=32, fill=CREAM_DEEP, outline=INK, width=8)
    f_side = load_font("Bangers-Regular.ttf", 140)
    d.text((255, 625), "?", font=f_side, fill=COBALT, stroke_width=6, stroke_fill=INK)
    d.text((2245, 625), "!", font=f_side, fill=CORAL, stroke_width=6, stroke_fill=INK)

    # --- MOBILE SAFE AREA: 1546 x 423 centered => x: 507..2053, y: 508..931 ---
    sx0, sy0, sx1, sy1 = 507, 508, 2053, 931
    # Clean crisp editorial comic panel spanning safe area
    d.rounded_rectangle([sx0 + 18, sy0 + 16, sx1 - 10, sy1 - 4], radius=36, fill=INK)
    d.rounded_rectangle([sx0 + 8, sy0 + 6, sx1 - 20, sy1 - 14], radius=36, fill=WHITE, outline=INK, width=10)

    # Left mascot standing cleanly INSIDE safe area panel (zero overlap with center text!)
    draw_stickman_mascot(d, sx0 + 148, sy0 + 218, scale=0.82, pose="eureka", with_bulb=True, with_legs=True)

    # Right secondary shocked stickman doodle cleanly INSIDE safe area panel
    draw_stickman_mascot(d, sx1 - 152, sy0 + 224, scale=0.80, pose="shock", with_bulb=False, with_legs=True)
    f_mini = load_font("Bangers-Regular.ttf", 56)
    d.text((sx1 - 216, sy0 + 42), "WAIT?!", font=f_mini, fill=CORAL, stroke_width=4, stroke_fill=INK)

    # Center Brand Title + Tagline + 3 Pillar Pills (ample padding from mascots!)
    cx = (sx0 + sx1) // 2
    f_title = load_font("Fredoka-Bold.ttf", 104)
    title_txt = "STICKMIND FACTS"
    tb = d.textbbox((0, 0), title_txt, font=f_title)
    tw = tb[2] - tb[0]
    d.text((cx - tw // 2 + 5, sy0 + 66), title_txt, font=f_title, fill=AMBER)
    d.text((cx - tw // 2, sy0 + 60), title_txt, font=f_title, fill=INK)

    f_sub = load_font("Nunito-ExtraBold.ttf", 35)
    sub_txt = "Mysteries  •  Weird Science  •  Animated Fun Facts"
    sb = d.textbbox((0, 0), sub_txt, font=f_sub)
    sw = sb[2] - sb[0]
    d.text((cx - sw // 2, sy0 + 196), sub_txt, font=f_sub, fill=(63, 63, 70))

    # Pill badges for daily schedule promise
    pills = [
        ("5 SHORTS DAILY", COBALT, WHITE),
        ("REAL FACTS", MINT, WHITE),
        ("HAND-ANIMATED", CORAL, WHITE),
    ]
    f_pill = load_font("Fredoka-Bold.ttf", 28)
    total_pw = 0
    pill_boxes = []
    for txt, bg, fg in pills:
        bb = d.textbbox((0, 0), txt, font=f_pill)
        pw = (bb[2] - bb[0]) + 42
        pill_boxes.append((txt, bg, fg, pw))
        total_pw += pw + 18
    total_pw -= 18
    px = cx - total_pw // 2
    py = sy0 + 278
    for txt, bg, fg, pw in pill_boxes:
        d.rounded_rectangle([px, py, px + pw, py + 56], radius=28, fill=bg, outline=INK, width=4)
        bb = d.textbbox((0, 0), txt, font=f_pill)
        d.text((px + (pw - (bb[2] - bb[0])) // 2, py + 10), txt, font=f_pill, fill=fg)
        px += pw + 18

    out = ASSETS_DIR / "banner_2560x1440.png"
    img.save(out, "PNG", optimize=True)
    return out


def make_watermark() -> Path:
    img = Image.new("RGBA", (150, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Crisp circular sticker badge
    d.ellipse([8, 8, 142, 142], fill=(255, 250, 238, 240), outline=(24, 24, 27, 255), width=6)
    # Mini Pip face + mini spark
    d.ellipse([38, 44, 112, 116], fill=(255, 255, 255, 255), outline=(24, 24, 27, 255), width=5)
    # Eyes
    d.ellipse([52, 62, 68, 78], fill=(24, 24, 27, 255))
    d.ellipse([82, 64, 96, 78], fill=(24, 24, 27, 255))
    d.ellipse([56, 65, 61, 70], fill=(255, 255, 255, 255))
    d.ellipse([86, 67, 90, 71], fill=(255, 255, 255, 255))
    # Smile
    d.chord([58, 82, 92, 104], 0, 180, fill=(239, 68, 68, 255), outline=(24, 24, 27, 255), width=3)
    # Little yellow bulb dot on top
    d.ellipse([62, 15, 88, 41], fill=(253, 224, 71, 255), outline=(24, 24, 27, 255), width=4)

    out = ASSETS_DIR / "watermark_150x150.png"
    img.save(out, "PNG", optimize=True)
    return out


if __name__ == "__main__":
    a = make_avatar()
    b = make_banner()
    w = make_watermark()
    print("Generated brand assets:")
    for p in (a, b, w):
        print(f" - {p} ({p.stat().st_size:,} bytes)")
