"""Script 06 — Full-Bleed Dark Studio Pro v4 Video Renderer (9:16 Shorts 1080x1920 & 16:9 Long 1920x1080 @ 30fps).

Visual Architecture v4 PRO:
  - 100% FULL-BLEED dark cinematic studio stage (zero cramped box, zero spiral notebook, zero lopsided margins!)
  - Smooth NumPy radial spotlight backdrop + architectural dot matrix + glowing perspective studio floor
  - 2x supersampled anti-aliased Hero Stickman Pip + glowing glassmorphic Studio Prop Orbs + rounded Cinema Photo Cards
  - Hormozi / Zack D. Films open kinetic subtitles (no clunky black pill box, crisp 8px stroke + drop shadow,
    single active word popping bright yellow, real punctuation & semantic clause splitting, zero blank-screen flicker!)
  - Full-bleed camera motion (hook slam, smooth zoom, pan, shake) behind locked crystal-clear typography & progress bar
  - Seamless support for 9:16 Shorts, 16:9 Mini-Explainers (<= 2m), and Weekly Top 5 Compilations!

Usage:
    python -m scripts.06_render_video --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from config.settings import CHANNEL_HANDLE, VISUAL_THEMES, resolve_font
from engine.stickman_rig import (
    AMBER,
    CORAL,
    INK_BLACK,
    WHITE,
    YELLOW,
    draw_ambient_environment,
    draw_secondary_character,
    draw_stickman_closeup,
    render_prop_sprite_aa,
    render_stickman_sprite_aa,
)
from engine.thumbnail_maker import build_studio_backdrop, draw_soft_shadow_text, draw_tracked_text
from storage.store import export_git_registries, mark_item_status, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FPS = 30
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(role: str, size: int) -> ImageFont.FreeTypeFont:
    key = (role, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(resolve_font(role), size)
    return _FONT_CACHE[key]


def _build_phrase_chunks(
    words: list[dict[str, Any]],
    max_words: int = 6,
    max_chars: int = 34,
) -> list[dict[str, Any]]:
    """Group timed words into natural semantic phrases preserving real punctuation & scene boundaries."""
    chunks: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []

    def _flush() -> None:
        nonlocal cur
        if not cur:
            return
        chunks.append(
            {
                "text": " ".join(x["word"] for x in cur),
                "start": float(cur[0]["start"]),
                "end": float(cur[-1]["end"]),
                "scene_id": cur[0].get("scene_id"),
                "words": [
                    {"word": x["word"], "start": float(x["start"]), "end": float(x["end"])}
                    for x in cur
                ],
            }
        )
        cur = []

    for w in words:
        wt = (w.get("word") or "").strip()
        if not wt:
            continue
        # Never merge words from two different scenes into one subtitle phrase!
        if cur and w.get("scene_id") != cur[0].get("scene_id"):
            _flush()
        # Flush before appending if phrase would grow too long
        cand_len = len(" ".join([x["word"] for x in cur] + [wt]))
        if cur and (len(cur) >= max_words or cand_len > max_chars):
            _flush()
        cur.append(w)
        # Always break cleanly right after hard sentence punctuation; break on comma/em-dash only after >= 3 words!
        if wt.endswith((".", "!", "?", ";")):
            _flush()
        elif wt.endswith((",", "—", "–")) and len(cur) >= 3:
            _flush()
    _flush()

    # Smoothly bridge natural breath gaps (<= 0.90s) within the same scene so subtitles NEVER flash blank!
    for i in range(len(chunks) - 1):
        c0, c1 = chunks[i], chunks[i + 1]
        if c0.get("scene_id") == c1.get("scene_id"):
            gap = c1["start"] - c0["end"]
            if 0.0 < gap <= 0.90:
                c0["display_end"] = round(c1["start"] - 0.02, 3)
            else:
                c0["display_end"] = round(c0["end"] + 0.16, 3)
        else:
            c0["display_end"] = round(min(c1["start"] - 0.02, c0["end"] + 0.14), 3)
    if chunks:
        chunks[-1]["display_end"] = round(chunks[-1]["end"] + 0.25, 3)
    return chunks


def _apply_camera(img: Image.Image, mode: str, sc_t: float, sc_dur: float) -> Image.Image:
    """Apply smooth full-bleed cinematic camera motion (hook_slam, zoom, pan, shake)."""
    p = min(1.0, max(0.0, sc_t / max(0.5, sc_dur)))
    w, h = img.size
    zoom, dx, dy = 1.0, 0.0, 0.0
    if mode == "hook_slam":
        # Explosive 0.0-1.5s scroll-stopping motion punch (fast zoom-in impact -> smooth kinetic push!)
        if sc_t < 0.24:
            u = sc_t / 0.24
            zoom = 1.18 - 0.15 * (1.0 - (1.0 - u) ** 3)
        else:
            zoom = 1.03 + 0.065 * p
    elif mode == "zoom_in":
        zoom = 1.00 + 0.075 * p
    elif mode == "zoom_punch":
        zoom = 1.10 - 0.07 * min(1.0, sc_t / 0.22)
    elif mode == "pan_right":
        zoom = 1.045
        dx = -w * 0.018 + w * 0.036 * p
    elif mode == "pan_left":
        zoom = 1.045
        dx = w * 0.018 - w * 0.036 * p
    elif mode == "shake":
        zoom = 1.045
        decay = max(0.0, 1.0 - sc_t * 1.3)
        dx = math.sin(sc_t * 44.0) * 10.0 * decay
        dy = math.cos(sc_t * 37.0) * 8.0 * decay
    else:
        return img

    if zoom <= 1.001 and abs(dx) < 0.5 and abs(dy) < 0.5:
        return img
    cw, ch = int(w / zoom), int(h / zoom)
    x0 = max(0, min(w - cw, int(w / 2.0 + dx - cw / 2.0)))
    y0 = max(0, min(h - ch, int(h / 2.0 + dy - ch / 2.0)))
    return img.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.Resampling.BILINEAR)


def _blend_rgb(base: tuple[int, int, int], fg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return (
        int(base[0] * (1.0 - alpha) + fg[0] * alpha),
        int(base[1] * (1.0 - alpha) + fg[1] * alpha),
        int(base[2] * (1.0 - alpha) + fg[2] * alpha),
    )


def _draw_hook_speedlines(
    d: ImageDraw.ImageDraw,
    w: int,
    h: int,
    sc_t: float,
    cy: int,
    bg_rgb: tuple[int, int, int],
) -> None:
    """Subtle kinetic radial action lines on opening 1.15s of Scene 1 (native RGB for 20x speed)."""
    if sc_t >= 1.15:
        return
    a = 0.14 * (1.0 - sc_t / 1.15)
    if a <= 0.01:
        return
    col = _blend_rgb(bg_rgb, (255, 255, 255), a)
    cx = w // 2
    for ri in range(18):
        ang = math.radians(ri * 20.0 + sc_t * 28.0)
        r_in = min(w, h) * 0.30
        r_out = max(w, h) * 0.85
        d.line(
            [
                (cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in),
                (cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out),
            ],
            fill=col,
            width=4,
        )


def _draw_editorial_header(
    d: ImageDraw.ImageDraw,
    w: int,
    *,
    is_long: bool,
    is_opening_hook: bool,
    pillar_badge: str,
    cover_headline: str,
    screen_label: str,
    chapter: str,
    scene_id: int,
    total_scenes: int,
    sc_t: float,
    theme: dict[str, Any],
) -> None:
    """Draw Netflix/Vox-grade centered editorial typography: tracked eyebrow + crisp BeVietnamPro display headline."""
    accent = theme.get("accent", YELLOW)

    if is_long:
        if chapter:
            ch_txt = chapter.upper()[:22]
            f_ch = _font("comic_semi", 20)
            cx_ch = 68
            for ch_c in ch_txt:
                d.text((cx_ch, 46), ch_c, font=f_ch, fill=(accent[0], accent[1], accent[2], 225))
                cx_ch += d.textbbox((0, 0), ch_c, font=f_ch)[2] + 4

        cnt_txt = f"{scene_id:02d} / {total_scenes:02d}"
        f_cnt = _font("mono", 20)
        cb = d.textbbox((0, 0), cnt_txt, font=f_cnt)
        d.text((w - 68 - (cb[2] - cb[0]), 46), cnt_txt, font=f_cnt, fill=(148, 163, 184, 180))

        title_txt = (cover_headline if (is_opening_hook and sc_t < 2.2 and cover_headline) else screen_label).upper().strip()
        if title_txt:
            f_h = _font("display", 26)
            for sz in range(46, 25, -2):
                cand = _font("display", sz)
                tb_c = d.textbbox((0, 0), title_txt, font=cand)
                if (tb_c[2] - tb_c[0]) <= 1120:
                    f_h = cand
                    break
            tb = d.textbbox((0, 0), title_txt, font=f_h)
            tw = tb[2] - tb[0]
            tx, ty = (w - tw) // 2 - tb[0], 34
            draw_soft_shadow_text(d, (tx, ty), title_txt, f_h, YELLOW if (is_opening_hook and sc_t < 2.2) else WHITE, shadow_offset=5)
            bar_w = min(96, max(48, tw // 4))
            bar_y = ty + tb[3] + 16
            d.rounded_rectangle([w // 2 - bar_w // 2, bar_y, w // 2 + bar_w // 2, bar_y + 4], radius=2, fill=accent)
        return

    # 9:16 SHORT — Tracked Editorial Eyebrow + Razor-Sharp BeVietnamPro-ExtraBold Display Title (100% centered!)
    eye_txt = (pillar_badge or "STICKMIND FACTS").upper().strip()
    f_eye = _font("comic_semi", 21)
    draw_tracked_text(d, w // 2, 152, eye_txt, f_eye, accent, tracking=7)

    if is_opening_hook and sc_t < 2.15 and cover_headline:
        slide = 1.0 - (1.0 - min(1.0, sc_t / 0.16)) ** 3
        y_off = int(-22 * (1.0 - slide))
        hl_words = cover_headline.upper().strip().split()
        if len(hl_words) >= 3:
            mid = (len(hl_words) + 1) // 2
            h_lines = [" ".join(hl_words[:mid]), " ".join(hl_words[mid:])]
        else:
            h_lines = [" ".join(hl_words)]
        hy = 186 + y_off
        last_bot = hy + 60
        for li, ln in enumerate(h_lines):
            start_sz = 64 if len(h_lines) == 1 else 56
            f_hk = _font("display", 28)
            for sz in range(start_sz, 27, -2):
                cand = _font("display", sz)
                bb_c = d.textbbox((0, 0), ln, font=cand)
                if (bb_c[2] - bb_c[0]) <= 860:
                    f_hk = cand
                    break
            bb = d.textbbox((0, 0), ln, font=f_hk)
            lw = bb[2] - bb[0]
            col = WHITE if li == 0 else YELLOW
            draw_soft_shadow_text(d, (w // 2 - (bb[0] + bb[2]) // 2, hy), ln, f_hk, col, shadow_offset=6)
            last_bot = hy + bb[3]
            hy += (bb[3] - bb[1]) + 16
        d.rounded_rectangle([w // 2 - 42, last_bot + 14, w // 2 + 42, last_bot + 19], radius=3, fill=accent)
    else:
        lbl = (screen_label or "").upper().strip()
        if lbl:
            fade_u = min(1.0, sc_t / 0.18)
            y_off = int(10 * (1.0 - fade_u))
            f_h = _font("display", 26)
            for sz in range(52, 25, -2):
                cand = _font("display", sz)
                bb_c = d.textbbox((0, 0), lbl, font=cand)
                if (bb_c[2] - bb_c[0]) <= 860:
                    f_h = cand
                    break
            bb = d.textbbox((0, 0), lbl, font=f_h)
            lw = bb[2] - bb[0]
            tx, ty = w // 2 - (bb[0] + bb[2]) // 2, 194 + y_off
            draw_soft_shadow_text(d, (tx, ty), lbl, f_h, WHITE, shadow_offset=5)
            bar_w = min(84, max(44, lw // 4))
            bar_y = ty + bb[3] + 18
            d.rounded_rectangle([w // 2 - bar_w // 2, bar_y, w // 2 + bar_w // 2, bar_y + 5], radius=3, fill=accent)


def _draw_glass_fact_card(
    d: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    sc_t: float,
    accent: tuple[int, int, int],
) -> None:
    """Sleek frosted dark-glass editorial takeaway card for 16:9 widescreen explainers (replaces sticky note!)."""
    if not text:
        return
    u = min(1.0, max(0.0, (sc_t - 0.14) / 0.26))
    if u < 0.08:
        return
    ease = 1.0 - (1.0 - u) ** 3
    words = text.strip().split()
    lines, cur = [], ""
    for w_tok in words:
        if cur and len(cur) + len(w_tok) + 1 > 18:
            lines.append(cur)
            cur = w_tok
        else:
            cur = f"{cur} {w_tok}".strip()
    if cur:
        lines.append(cur)
    lines = lines[:3]

    bw = 380
    bh = 62 + len(lines) * 44
    x0 = int(x - bw // 2 + (1.0 - ease) * 32)
    y0 = int(y - bh // 2)

    d.rounded_rectangle([x0 + 6, y0 + 10, x0 + bw + 6, y0 + bh + 10], radius=22, fill=(5, 8, 18))
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=22, fill=(22, 31, 56), outline=(58, 72, 108), width=2)
    # Left glowing accent stripe
    d.rounded_rectangle([x0 + 14, y0 + 20, x0 + 22, y0 + bh - 20], radius=4, fill=accent)

    ly = y0 + 28
    for ln in lines:
        d.text((x0 + 40, ly), ln, font=font, fill=WHITE)
        ly += 44


def _draw_open_kinetic_subtitles(
    d: ImageDraw.ImageDraw,
    chunks: list[dict[str, Any]],
    t: float,
    *,
    center_x: int,
    center_y: int,
    max_width: int,
    base_font_size: int,
    min_font_size: int,
    force_single_line: bool = False,
    accent: tuple[int, int, int] = YELLOW,
    floor_rgb: tuple[int, int, int] = (14, 18, 36),
) -> None:
    """Pro Editorial Kinetic Subtitles: razor-sharp BeVietnamPro-ExtraBold, soft drop shadow, subtle glowing active-word capsule!"""
    active = next((ch for ch in chunks if ch["start"] <= t <= ch.get("display_end", ch["end"] + 0.14)), None)
    if not active:
        return
    txt = active["text"].strip()
    if not txt:
        return

    chunk_words: list[dict[str, Any]] = active.get("words") or [
        {"word": w, "start": active["start"], "end": active["end"]} for w in txt.split()
    ]

    chosen_font = _font("display", base_font_size)
    line_word_groups: list[list[dict[str, Any]]] = [chunk_words]

    if force_single_line or len(chunk_words) <= 3:
        for sz in range(base_font_size, min_font_size - 1, -2):
            f = _font("display", sz)
            if d.textbbox((0, 0), txt, font=f)[2] <= max_width:
                chosen_font = f
                break
        else:
            chosen_font = _font("display", min_font_size)
    else:
        f_try = _font("display", base_font_size)
        if d.textbbox((0, 0), txt, font=f_try)[2] <= max_width:
            chosen_font = f_try
        else:
            best_split = max(1, len(chunk_words) // 2)
            best_score = 10**9
            for sp in range(1, len(chunk_words)):
                if len(chunk_words) >= 4 and (sp == 1 or sp == len(chunk_words) - 1):
                    continue
                l1 = " ".join(w["word"] for w in chunk_words[:sp])
                l2 = " ".join(w["word"] for w in chunk_words[sp:])
                w1 = d.textbbox((0, 0), l1, font=f_try)[2]
                w2 = d.textbbox((0, 0), l2, font=f_try)[2]
                sc = max(w1, w2) + abs(w1 - w2) * 0.25
                if sc < best_score:
                    best_score = sc
                    best_split = sp
            line_word_groups = [chunk_words[:best_split], chunk_words[best_split:]]
            for sz in range(base_font_size, min_font_size - 1, -2):
                f = _font("display", sz)
                widest = max(d.textbbox((0, 0), " ".join(w["word"] for w in grp), font=f)[2] for grp in line_word_groups)
                if widest <= max_width:
                    chosen_font = f
                    break
            else:
                chosen_font = _font("display", min_font_size)

    active_idx = -1
    for gi, wobj in enumerate(chunk_words):
        if t >= (wobj["start"] - 0.02):
            active_idx = gi
    if active_idx == -1 and chunk_words:
        active_idx = 0

    sp_w = int(d.textbbox((0, 0), " ", font=chosen_font)[2] * 1.38)
    line_gap = 26 if not force_single_line else 14

    # Measure exact glyph boxes per line for pinpoint alignment
    line_metrics = []
    total_h = 0
    for grp in line_word_groups:
        w_widths = [d.textbbox((0, 0), w["word"], font=chosen_font)[2] for w in grp]
        lw = sum(w_widths) + sp_w * max(0, len(grp) - 1)
        bb_ref = d.textbbox((0, 0), "Ag", font=chosen_font)
        lh = bb_ref[3] - bb_ref[1]
        line_metrics.append((grp, w_widths, lw, lh, bb_ref[1]))
        total_h += lh
    total_h += line_gap * max(0, len(line_metrics) - 1)

    y_cur = center_y - total_h // 2
    global_wi = 0
    for grp, w_widths, lw, lh, y_top_pad in line_metrics:
        x_cur = center_x - lw // 2
        for wi, (wobj, w_adv) in enumerate(zip(grp, w_widths)):
            wt = wobj["word"]
            is_spoken = (global_wi == active_idx)
            is_num = any(c.isdigit() for c in wt)

            if is_spoken:
                # Sleek subtle glowing capsule behind ONLY the active word (clean breathing gap!)
                px0 = x_cur - 10
                px1 = x_cur + w_adv + 10
                py0 = y_cur + y_top_pad - 7
                py1 = y_cur + y_top_pad + lh + 9
                d.rounded_rectangle(
                    [px0, py0, px1, py1],
                    radius=15,
                    fill=_blend_rgb(floor_rgb, accent, 0.19),
                    outline=_blend_rgb(floor_rgb, accent, 0.56),
                    width=2,
                )
                draw_soft_shadow_text(d, (x_cur, y_cur), wt, chosen_font, YELLOW, shadow_offset=4)
            else:
                col = (253, 230, 138) if is_num else (241, 245, 249)
                draw_soft_shadow_text(d, (x_cur, y_cur), wt, chosen_font, col, shadow_offset=5)

            x_cur += w_adv + (sp_w if wi < len(grp) - 1 else 0)
            global_wi += 1
        y_cur += lh + line_gap


def run_render_video(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    audio_m = json.loads((job_dir / "audio_manifest.json").read_text(encoding="utf-8"))
    vis_m_path = job_dir / "visuals" / "visuals_manifest.json"
    vis_m = json.loads(vis_m_path.read_text(encoding="utf-8")) if vis_m_path.exists() else {"scenes": {}}

    fmt = script.get("format", "short")
    is_long = fmt in ("long", "compilation")
    W, H = (1920, 1080) if is_long else (1080, 1920)
    floor_y = 788 if is_long else 1142

    polaroid_cache: dict[int, Image.Image] = {}
    for sid_str, sv in (vis_m.get("scenes") or {}).items():
        if sv.get("mode") == "online_polaroid" and sv.get("polaroid_path") and Path(sv["polaroid_path"]).exists():
            polaroid_cache[int(sid_str)] = Image.open(sv["polaroid_path"]).convert("RGBA")

    if is_long:
        tp = job_dir / "thumbnail_1280x720.jpg"
        lead_img = Image.open(tp).convert("RGB").resize((W, H), Image.Resampling.LANCZOS) if tp.exists() else None
    else:
        cp = job_dir / "cover_1080x1920.png"
        lead_img = Image.open(cp).convert("RGB") if cp.exists() else None

    theme = VISUAL_THEMES.get(script.get("theme_id", "sketchbook"), VISUAL_THEMES["sketchbook"])
    accent = theme.get("accent", YELLOW)
    base_bg = build_studio_backdrop(
        W, H, theme,
        floor_y=floor_y,
        spotlight_cy_ratio=0.42 if is_long else 0.36,
    )

    chunks = _build_phrase_chunks(
        audio_m.get("words", []),
        max_words=9 if is_long else 6,
        max_chars=56 if is_long else 34,
    )
    lip_env: list[float] = audio_m.get("lip_sync_env", [])

    font_comic_bold = resolve_font("comic_bold")
    font_bangers = resolve_font("bangers")
    fonts = {
        "sticky": _font("comic_bold", 30),
        "small": _font("comic_semi", 26 if is_long else 28),
        "prop_big": _font("bangers", 96 if is_long else 104),
    }

    scene_map = {s["scene_id"]: s for s in script["scenes"]}
    timings = audio_m["scenes"]
    total_dur = float(audio_m["total_duration"])
    total_frames = int(audio_m["total_frames"])
    lead_in = float(audio_m.get("lead_in_sec", 0.10))
    out_mp4 = job_dir / f"{script['job_id']}.mp4"

    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "-",
            "-i", audio_m["master_audio"],
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20" if is_long else "19",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-vsync", "cfr",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None

    # Sprite cadence cache: 15fps on Shorts, 10fps on 3-5m Longs (camera, subtitles & progress stay silky 30fps!)
    pip_cache: dict[str, Any] = {"key": None, "sprite": None}
    prop_cache: dict[str, Any] = {"key": None, "sprite": None}
    pol_cache: dict[str, Any] = {"key": None, "img": None}

    def _paste_pip_cached(target: Image.Image, cx: float, gy: float, *, key_tag: tuple[Any, ...], **kw: Any) -> None:
        if pip_cache["key"] != key_tag:
            pip_cache["sprite"] = render_stickman_sprite_aa(**kw)
            pip_cache["key"] = key_tag
        lo, ax, ay = pip_cache["sprite"]
        target.paste(lo, (int(cx - ax), int(gy - ay)), lo)

    def _paste_prop_cached(target: Image.Image, prop_name: str, cx: float, cy: float, *, key_tag: tuple[Any, ...], **kw: Any) -> None:
        if prop_cache["key"] != key_tag:
            prop_cache["sprite"] = render_prop_sprite_aa(prop_name, **kw)
            prop_cache["key"] = key_tag
        lo, ax, ay = prop_cache["sprite"]
        target.paste(lo, (int(cx - ax), int(cy - ay)), lo)

    def _get_pol_cached(sid: int, step: int, pol_src: Image.Image, scale_p: float) -> Image.Image:
        k = (sid, step)
        if pol_cache["key"] != k:
            pw_s, ph_s = int(pol_src.width * scale_p), int(pol_src.height * scale_p)
            pol_cache["img"] = pol_src.resize((pw_s, ph_s), Image.Resampling.BILINEAR)
            pol_cache["key"] = k
        return pol_cache["img"]

    bumper_ray_col = _blend_rgb(theme.get("bg_top", (14, 18, 36)), WHITE, 0.08)

    for fi in range(total_frames):
        t = fi / FPS
        anim_step = (fi // 3) if is_long else (fi // 2)
        boil_tick = int(t * 8.0)
        lip = lip_env[fi] if fi < len(lip_env) else 0.0

        if t < lead_in and lead_img is not None:
            # Hold frames 0..1 at exact 1.0x uncropped so phone thumbnail scrubber at 0:00 grabs the crisp Shock Cover!
            if fi < 2:
                frame = lead_img.copy()
            else:
                zf = 1.0 + 0.11 * ((t - 0.04) / max(0.01, lead_in - 0.04))
                cw, ch = int(W / zf), int(H / zf)
                x0, y0 = (W - cw) // 2, (H - ch) // 2
                frame = lead_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.Resampling.BILINEAR)
        else:
            active_tm = next((tm for tm in timings if tm["start"] <= t <= tm["end"] + 0.02), timings[-1])
            sc = scene_map[active_tm["scene_id"]]
            sc_t = max(0.0, t - active_tm["start"])
            sc_dur = max(0.5, active_tm["duration"])
            is_opening_hook = (sc["scene_id"] == 1 and sc.get("role") == "hook")

            # 1) FULL-BLEED ANIMATED STAGE LAYER (native RGB for 20x speed + 2x AA RGBA sprites!)
            stage = base_bg.copy()
            sd = ImageDraw.Draw(stage)
            draw_ambient_environment(
                sd, W, floor_y,
                pillar=script.get("pillar", "science"),
                prop=sc.get("prop", "lightbulb_idea"),
                t=t, theme=theme,
            )
            if is_opening_hook:
                _draw_hook_speedlines(sd, W, H, sc_t=sc_t, cy=460 if is_long else 720, bg_rgb=theme.get("bg_top", (14, 18, 36)))

            use_closeup = (
                sc.get("role") == "twist"
                and sc.get("expression") in ("shocked", "mindblown", "scared")
                and sc_t < 1.15
                and sc["scene_id"] not in polaroid_cache
            )

            if sc.get("role") == "countdown_bumper":
                cx_b, cy_b = (W // 2 + 120, H // 2 - 40) if is_long else (W // 2, 720)
                for ri in range(16):
                    a0 = math.radians(ri * 22.5 + sc_t * 14.0)
                    a1 = a0 + math.radians(9.0)
                    sd.polygon(
                        [
                            (cx_b, cy_b),
                            (cx_b + math.cos(a0) * 1600, cy_b + math.sin(a0) * 1600),
                            (cx_b + math.cos(a1) * 1600, cy_b + math.sin(a1) * 1600),
                        ],
                        fill=bumper_ray_col,
                    )
                pop_u = min(1.0, sc_t / 0.28)
                rank_sz = int(190 + 60 * (1.0 - (1.0 - pop_u) ** 3))
                f_rank = _font("bangers", rank_sz)
                rk_txt = (sc.get("prop_text") or "#5").upper()
                rb = sd.textbbox((0, 0), rk_txt, font=f_rank)
                rw, rh = rb[2] - rb[0], rb[3] - rb[1]
                sd.text((cx_b - rw // 2, cy_b - rh // 2 - 32 + 10), rk_txt, font=f_rank, fill=(5, 8, 18))
                sd.text((cx_b - rw // 2, cy_b - rh // 2 - 32), rk_txt, font=f_rank, fill=YELLOW, stroke_width=10, stroke_fill=(8, 12, 24))

                ft_txt = (sc.get("fact_note") or sc.get("screen_label") or "").upper()[:44]
                if ft_txt:
                    f_sub = _font("comic_bold", 42)
                    fb = sd.textbbox((0, 0), ft_txt, font=f_sub)
                    fw = fb[2] - fb[0]
                    bx0, bx1 = cx_b - fw // 2 - 34, cx_b + fw // 2 + 34
                    by0, by1 = cy_b + 120, cy_b + 196
                    sd.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=CORAL)
                    sd.text((cx_b - fw // 2, by0 + 14), ft_txt, font=f_sub, fill=WHITE)

                _paste_pip_cached(
                    stage, 340 if is_long else 280, floor_y,
                    key_tag=("bumper", sc["scene_id"], anim_step),
                    scale=1.28,
                    pose=sc.get("stickman_pose", "shocked_jump"),
                    expression=sc.get("expression", "shocked"),
                    t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                    is_hero=True, facing=1,
                    speech_bubble=sc.get("speech_bubble", "NEXT UP!"),
                    font_bubble_path=font_comic_bold, font_bubble_size=34,
                )
            elif use_closeup:
                draw_stickman_closeup(
                    sd, W, floor_y + 120,
                    expression=sc.get("expression", "shocked"),
                    t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                    callout="",
                    font_big=fonts["prop_big"],
                )
            else:
                pip_left = (sc["scene_id"] % 2 == 1)
                facing = 1 if pip_left else -1
                sec_char = sc.get("secondary_character", "none")
                has_photo = sc["scene_id"] in polaroid_cache

                if is_long:
                    pip_x = 360 if pip_left else 1560
                    prop_x = 960
                    prop_y = 460
                    note_x = 1555 if pip_left else 365
                    note_y = 375
                    if sc.get("stickman_pose") == "walk_in":
                        ent = min(1.0, sc_t / 0.55)
                        pip_x += (-240 if pip_left else 240) * ((1.0 - ent) ** 3)
                    if sc.get("fact_note"):
                        _draw_glass_fact_card(sd, note_x, note_y, sc["fact_note"], fonts["sticky"], sc_t, accent)
                    if sec_char != "none":
                        draw_secondary_character(sd, sec_char, note_x, floor_y, sc_t, theme, boil_tick)
                    if has_photo:
                        pol = polaroid_cache[sc["scene_id"]]
                        u = min(1.0, max(0.10, sc_t / 0.28))
                        ease = 1.0 - (1.0 - u) ** 3
                        scale_p = 0.88 + 0.12 * ease + 0.03 * (sc_t / sc_dur)
                        pol_s = _get_pol_cached(sc["scene_id"], anim_step, pol, scale_p)
                        fy = int(math.sin(sc_t * 2.6) * 5.0)
                        stage.paste(pol_s, (int(prop_x - pol_s.width // 2), int(prop_y - pol_s.height // 2 + fy)), pol_s)
                    else:
                        _paste_prop_cached(
                            stage, sc.get("prop", "lightbulb_idea"), prop_x, prop_y,
                            key_tag=("prop_l", sc["scene_id"], anim_step),
                            scale=1.12, prop_text=sc.get("prop_text", ""), t=sc_t, theme=theme,
                            font_label_path=font_comic_bold, font_big_path=font_bangers,
                        )
                    _paste_pip_cached(
                        stage, pip_x, floor_y,
                        key_tag=("pip_l", sc["scene_id"], anim_step),
                        scale=1.22,
                        pose=sc.get("stickman_pose", "pointing_board"),
                        expression=sc.get("expression", "curious"),
                        t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                        is_hero=True, facing=facing,
                        speech_bubble=sc.get("speech_bubble", ""),
                        font_bubble_path=font_comic_bold, font_bubble_size=32,
                    )
                else:
                    # 9:16 FULL-BLEED VERTICAL COMPOSITION (100% centered at x=540, ZERO cramped box!)
                    if has_photo:
                        # BIGGER Hero Cinema Photo Card (880x500) with energetic spring pop + alternating Ken Burns motion!
                        pol = polaroid_cache[sc["scene_id"]]
                        prog = min(1.0, sc_t / sc_dur)
                        if is_opening_hook:
                            # Fast scroll-stop spring slam (0.82 -> 1.02 in 0.22s) + steady punch-in (1.02 -> 1.11)!
                            u = min(1.0, sc_t / 0.22)
                            c1 = 1.70158
                            ease_pop = 1.0 + (c1 + 1.0) * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)
                            scale_p = (0.82 + 0.20 * ease_pop) + 0.08 * prog
                            drift_x = int(math.sin(sc_t * 3.0) * 6.0)
                        else:
                            u = min(1.0, max(0.08, sc_t / 0.22))
                            ease = 1.0 - (1.0 - u) ** 3
                            # Alternate Ken Burns zoom-in vs zoom-out across scenes for non-stop visual freshness
                            kb = (0.09 * prog) if (sc["scene_id"] % 2 == 0) else (0.09 * (1.0 - prog))
                            scale_p = (0.88 + 0.12 * ease) + kb
                            drift_x = int((-16 + 32 * prog) if (sc["scene_id"] % 2 == 0) else (16 - 32 * prog))
                        pw_s, ph_s = int(pol.width * scale_p), int(pol.height * scale_p)
                        pol_s = pol.resize((pw_s, ph_s), Image.Resampling.BILINEAR)
                        fy = int(math.sin(sc_t * 2.8) * 5.0)
                        stage.paste(pol_s, (int(W // 2 - pw_s // 2 + drift_x), int(585 - ph_s // 2 + fy)), pol_s)

                        pip_x = 340 if pip_left else 740
                        if sec_char != "none":
                            draw_secondary_character(sd, sec_char, 740 if pip_left else 340, floor_y, sc_t, theme, boil_tick)
                        _paste_pip_cached(
                            stage, pip_x, floor_y,
                            key_tag=("pip_sp", sc["scene_id"], anim_step),
                            scale=0.98,
                            pose="shocked_jump" if is_opening_hook else sc.get("stickman_pose", "pointing_board"),
                            expression="mindblown" if is_opening_hook else sc.get("expression", "curious"),
                            t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                            is_hero=True, facing=facing,
                            speech_bubble="",
                            font_bubble_path=font_comic_bold, font_bubble_size=32,
                        )
                    else:
                        # Classic wide full-bleed Pip + Glowing Studio Prop Orb across full 1080px width!
                        pip_x = 305 if pip_left else 775
                        prop_x = 765 if pip_left else 315
                        prop_y = 755
                        prop_sc = 1.08
                        if sc.get("stickman_pose") == "walk_in":
                            ent = min(1.0, sc_t / 0.55)
                            pip_x += (-220 if pip_left else 220) * ((1.0 - ent) ** 3)
                        if sec_char != "none":
                            draw_secondary_character(sd, sec_char, 775 if pip_left else 305, floor_y, sc_t, theme, boil_tick)
                            prop_y = 545
                            prop_sc = 0.92
                        _paste_prop_cached(
                            stage, sc.get("prop", "lightbulb_idea"), prop_x, prop_y,
                            key_tag=("prop_s", sc["scene_id"], anim_step),
                            scale=prop_sc, prop_text=sc.get("prop_text", ""), t=sc_t, theme=theme,
                            font_label_path=font_comic_bold, font_big_path=font_bangers,
                        )
                        _paste_pip_cached(
                            stage, pip_x, floor_y,
                            key_tag=("pip_s", sc["scene_id"], anim_step),
                            scale=1.34,
                            pose=sc.get("stickman_pose", "pointing_board"),
                            expression=sc.get("expression", "curious"),
                            t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                            is_hero=True, facing=facing,
                            speech_bubble=sc.get("speech_bubble", ""),
                            font_bubble_path=font_comic_bold, font_bubble_size=34,
                        )

            cam_mode = "hook_slam" if is_opening_hook else sc.get("camera", "steady")
            frame = _apply_camera(stage, cam_mode, sc_t, sc_dur)

            # 2) LOCKED CRISP TYPOGRAPHY OVERLAYS (native RGB -> silky fast 20x speedup!)
            d = ImageDraw.Draw(frame)
            _draw_editorial_header(
                d, W,
                is_long=is_long,
                is_opening_hook=is_opening_hook,
                pillar_badge=script.get("pillar_badge", "FUN FACT"),
                cover_headline=script.get("cover_headline", ""),
                screen_label=sc.get("screen_label", ""),
                chapter=sc.get("chapter", ""),
                scene_id=sc["scene_id"],
                total_scenes=len(timings),
                sc_t=sc_t,
                theme=theme,
            )

            prog_visual = min(1.0, (t / max(0.1, total_dur)) ** 0.82)
            floor_rgb = theme.get("floor", (14, 18, 36))
            track_col = _blend_rgb(floor_rgb, WHITE, 0.14)
            wm_col = _blend_rgb(floor_rgb, WHITE, 0.50)
            if is_long:
                _draw_open_kinetic_subtitles(
                    d, chunks, t,
                    center_x=W // 2, center_y=915, max_width=1620,
                    base_font_size=52, min_font_size=34, force_single_line=True,
                    accent=accent, floor_rgb=floor_rgb,
                )
                bar_x0, bar_x1, bar_y = 80, W - 80, 1040
                d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], radius=3, fill=track_col)
                fill_w = max(14, int((bar_x1 - bar_x0) * prog_visual))
                d.rounded_rectangle([bar_x0, bar_y, bar_x0 + fill_w, bar_y + 6], radius=3, fill=accent)
                d.text((bar_x0, bar_y - 32), CHANNEL_HANDLE.upper(), font=_font("comic_semi", 18), fill=wm_col)
            else:
                _draw_open_kinetic_subtitles(
                    d, chunks, t,
                    center_x=W // 2, center_y=1395, max_width=880,
                    base_font_size=66, min_font_size=44, force_single_line=False,
                    accent=accent, floor_rgb=floor_rgb,
                )
                draw_tracked_text(d, W // 2, 1802, CHANNEL_HANDLE.upper(), _font("comic_semi", 19), wm_col, tracking=5)
                bar_x0, bar_x1, bar_y = 160, W - 160, 1848
                d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], radius=3, fill=track_col)
                fill_w = max(14, int((bar_x1 - bar_x0) * prog_visual))
                d.rounded_rectangle([bar_x0, bar_y, bar_x0 + fill_w, bar_y + 6], radius=3, fill=accent)

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg encode failed")

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    upsert_video_record({"job_id": script["job_id"], "format": fmt, "duration_sec": total_dur, "status": "rendered"})
    if script.get("item_id"):
        mark_item_status(int(script["item_id"]), "rendered")
    export_git_registries()

    print(
        f"[06_render] Rendered PRO v4 {fmt.upper()} {out_mp4.name} "
        f"({W}x{H} | {size_mb:.2f} MB | {total_dur:.2f}s @ 30fps | cinema_cards={len(polaroid_cache)})",
        flush=True,
    )
    return {
        "stage": "06_render_video",
        "format": fmt,
        "job_id": script["job_id"],
        "mp4": str(out_mp4),
        "size_mb": round(size_mb, 2),
        "duration_sec": total_dur,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 06: Render Full-Bleed Pro v4 30fps Stickman Video (9:16 Short or 16:9 Long)")
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_render_video(Path(args.job_dir)), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
