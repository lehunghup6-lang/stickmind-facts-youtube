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
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config.settings import CHANNEL_HANDLE, VISUAL_THEMES, resolve_font
from engine.stickman_rig import (
    AMBER,
    CORAL,
    INK_BLACK,
    WHITE,
    YELLOW,
    animate_counter_text,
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


# ==================== CINEMA MOTION ENGINE v6 (FACTLAYER x ZACK D. FULL-SCREEN MOTION!) ====================

SHOCK_EMPHASIS_WORDS = {
    "NEVER", "DEAD", "KILL", "KILLS", "KILLED", "BANNED", "IMPOSSIBLE", "SECRET",
    "SECRETLY", "ONLY", "ZERO", "MILLION", "MILLIONS", "BILLION", "BILLIONS",
    "LITERALLY", "ACTUALLY", "EXPLODE", "EXPLODES", "TRAP", "FAKE", "REAL",
    "DANGEROUS", "FATAL", "POISON", "BLIND", "SHOCKING", "CRAZY", "INSANE",
    "FOREVER", "INSTANTLY", "SAVED", "DESTROY", "SHATTER", "FREEZE", "BURNS",
}


class _ClipFrameStreamer:
    """Zero-dependency high-speed FFmpeg RGB24 frame streamer for pre-normalized WxH @ 30fps MP4 clips."""

    def __init__(self, width: int, height: int) -> None:
        self.w = width
        self.h = height
        self.frame_bytes = width * height * 3
        self.current_path: str | None = None
        self.proc: subprocess.Popen[bytes] | None = None
        self.last_raw: bytes | None = None

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        self.current_path = None

    def _open(self, path_str: str) -> None:
        self.close()
        self.current_path = path_str
        self.last_raw = None
        self.proc = subprocess.Popen(
            [
                "ffmpeg", "-loglevel", "error",
                "-i", path_str,
                "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def read_frame(self, path_str: str) -> bytes | None:
        if self.current_path != path_str or self.proc is None:
            self._open(path_str)
        assert self.proc is not None and self.proc.stdout is not None
        buf = bytearray()
        need = self.frame_bytes
        while len(buf) < need:
            chunk = self.proc.stdout.read(need - len(buf))
            if not chunk:
                break
            buf.extend(chunk)
        if len(buf) == need:
            self.last_raw = bytes(buf)
            return self.last_raw
        # Smoothly hold final frame if clip ends slightly before scene end (no black flicker!)
        return self.last_raw


def _build_cinema_scrim_u16(h: int, is_long: bool) -> np.ndarray:
    """Pre-compute fast uint16 (0..256) vertical cinema scrim LUT so footage stays vivid & 3D subtitles pop 21:1."""
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)
    if is_long:
        top_d = np.clip((0.18 - yy) / 0.18, 0.0, 1.0) ** 1.35 * 0.50
        bot_d = np.clip((yy - 0.68) / 0.32, 0.0, 1.0) ** 1.25 * 0.72
    else:
        top_d = np.clip((0.20 - yy) / 0.20, 0.0, 1.0) ** 1.35 * 0.52
        bot_d = np.clip((yy - 0.54) / 0.42, 0.0, 1.0) ** 1.30 * 0.66
    keep = np.clip(1.0 - np.maximum(top_d, bot_d), 0.24, 1.0)
    return (keep * 256.0).astype(np.uint16)[:, None, None]


def _render_kenburns_fullbleed(
    src_img: Image.Image,
    w: int,
    h: int,
    prog: float,
    variant: int,
) -> Image.Image:
    """Render silky smooth full-bleed Ken Burns motion from an oversized 1.18x real HD photograph."""
    sw, sh = src_img.size
    p = min(1.0, max(0.0, prog))
    mode = variant % 4
    if mode == 0:  # Smooth zoom in
        scale = 1.02 + 0.14 * p
        dx_r, dy_r = 0.0, -0.01 * p
    elif mode == 1:  # Smooth zoom out
        scale = 1.16 - 0.14 * p
        dx_r, dy_r = 0.0, 0.01 * (1.0 - p)
    elif mode == 2:  # Cinema pan right
        scale = 1.12
        dx_r, dy_r = -0.04 + 0.08 * p, 0.0
    else:  # Cinema pan left
        scale = 1.12
        dx_r, dy_r = 0.04 - 0.08 * p, 0.0

    cw = min(sw, max(10, int(sw / scale)))
    ch = min(sh, max(10, int(sh / scale)))
    # Preserve exact target aspect ratio
    if cw / max(1, ch) > w / h:
        cw = int(ch * w / h)
    else:
        ch = int(cw * h / w)
    cx = sw * (0.5 + dx_r)
    cy = sh * (0.5 + dy_r)
    x0 = max(0, min(sw - cw, int(cx - cw / 2)))
    y0 = max(0, min(sh - ch, int(cy - ch / 2)))
    return src_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.Resampling.BILINEAR)


def _apply_cut_punch_and_scrim(
    frame_img: Image.Image,
    scrim_u16: np.ndarray,
    cut_t: float,
    cut_dur: float,
    *,
    is_video: bool,
    is_opening_hook: bool,
) -> Image.Image:
    """Apply Premiere-style zoom-punch cut transition + subtle push motion + fast NumPy cinema scrim."""
    w, h = frame_img.size
    p = min(1.0, max(0.0, cut_t / max(0.4, cut_dur)))
    zoom = 1.0
    if cut_t < 0.18:
        u = cut_t / 0.18
        ease = 1.0 - (1.0 - u) ** 3
        peak = 1.14 if is_opening_hook else 1.08
        zoom = peak - (peak - 1.01) * ease
    elif is_video:
        zoom = 1.01 + 0.055 * p

    if zoom > 1.002:
        cw, ch = int(w / zoom), int(h / zoom)
        x0, y0 = (w - cw) // 2, (h - ch) // 2
        frame_img = frame_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.Resampling.BILINEAR)

    arr = np.asarray(frame_img, dtype=np.uint32)
    # 2-frame subtle crisp cut flash on entry (CapCut / Premiere snap feel — uint32 prevents overflow!)
    if cut_t < 0.09:
        boost = int(256 + 34 * (1.0 - cut_t / 0.09))
        out_u8 = np.minimum(255, (arr * scrim_u16.astype(np.uint32) * boost) >> 16).astype(np.uint8)
    else:
        out_u8 = ((arr * scrim_u16.astype(np.uint32)) >> 8).astype(np.uint8)
    return Image.fromarray(out_u8)


def _draw_cinema_pop_subtitles(
    d: ImageDraw.ImageDraw,
    chunks: list[dict[str, Any]],
    t: float,
    *,
    center_x: int,
    center_y: int,
    max_width: int,
    base_font_size: int,
    min_font_size: int,
    force_single_line: bool,
) -> None:
    """FactLayer x Hormozi 3D Bold Pop Subtitles directly over full-screen moving video (ZERO boxy rectangle!).

    - Crisp uppercase bold words with thick 8px black outline + solid 3D shadow
    - Active spoken word POPS 1.13x larger in Blazing Neon Yellow (#FFF200) or Electric Coral-Red (#FF5438) for numbers/shock triggers!
    """
    active = None
    for ch in chunks:
        end_bound = float(ch.get("display_end", ch["end"] + 0.16))
        if ch["start"] - 0.03 <= t <= end_bound:
            active = ch
            break
    if not active:
        return
    txt = active["text"].strip().upper()
    if not txt:
        return

    chunk_words: list[dict[str, Any]] = [
        {"word": w["word"].upper(), "start": w["start"], "end": w["end"]}
        for w in (active.get("words") or [{"word": x, "start": active["start"], "end": active["end"]} for x in txt.split()])
    ]
    stroke_w = 8 if base_font_size >= 60 else 6

    chosen_sz = min_font_size
    line_word_groups: list[list[dict[str, Any]]] = [chunk_words]

    if force_single_line or len(chunk_words) <= 2:
        for sz in range(base_font_size, min_font_size - 1, -2):
            f = _font("display", sz)
            bb = d.textbbox((0, 0), txt, font=f, stroke_width=stroke_w)
            if (bb[2] - bb[0]) <= max_width:
                chosen_sz = sz
                break
    else:
        f_try = _font("display", base_font_size)
        bb0 = d.textbbox((0, 0), txt, font=f_try, stroke_width=stroke_w)
        if (bb0[2] - bb0[0]) <= max_width:
            chosen_sz = base_font_size
        else:
            best_split = max(1, len(chunk_words) // 2)
            best_score = 10**9
            for sp in range(1, len(chunk_words)):
                l1 = " ".join(w["word"] for w in chunk_words[:sp])
                l2 = " ".join(w["word"] for w in chunk_words[sp:])
                w1 = d.textbbox((0, 0), l1, font=f_try, stroke_width=stroke_w)[2]
                w2 = d.textbbox((0, 0), l2, font=f_try, stroke_width=stroke_w)[2]
                sc = max(w1, w2) + abs(w1 - w2) * 0.25
                if sc < best_score:
                    best_score = sc
                    best_split = sp
            line_word_groups = [chunk_words[:best_split], chunk_words[best_split:]]
            for sz in range(base_font_size, min_font_size - 1, -2):
                f = _font("display", sz)
                widest = max(
                    (lambda bb: bb[2] - bb[0])(d.textbbox((0, 0), " ".join(w["word"] for w in grp), font=f, stroke_width=stroke_w))
                    for grp in line_word_groups
                )
                if widest <= max_width:
                    chosen_sz = sz
                    break

    active_idx = -1
    for gi, wobj in enumerate(chunk_words):
        if t >= (wobj["start"] - 0.02):
            active_idx = gi
    if active_idx == -1 and chunk_words:
        active_idx = 0

    f_base = _font("display", chosen_sz)
    pop_sz = min(int(chosen_sz * 1.13), chosen_sz + 12)
    f_pop = _font("display", pop_sz)
    sp_w = int(d.textbbox((0, 0), " ", font=f_base)[2] * 1.45)
    line_gap = 20 if not force_single_line else 12

    # Measure line widths using active pop font for the spoken word so total layout stays dead-centered!
    line_metrics = []
    total_h = 0
    g_idx = 0
    for grp in line_word_groups:
        w_info = []
        for wobj in grp:
            is_act = (g_idx == active_idx)
            wf = f_pop if is_act else f_base
            bb = d.textbbox((0, 0), wobj["word"], font=wf, stroke_width=stroke_w)
            w_info.append((wobj, wf, is_act, bb[2] - bb[0], bb[0]))
            g_idx += 1
        lw = sum(x[3] for x in w_info) + sp_w * max(0, len(w_info) - 1)
        ref = d.textbbox((0, 0), "AG", font=f_pop, stroke_width=stroke_w)
        lh = ref[3] - ref[1]
        line_metrics.append((w_info, lw, lh))
        total_h += lh
    total_h += line_gap * max(0, len(line_metrics) - 1)

    y_cur = center_y - total_h // 2
    for w_info, lw, lh in line_metrics:
        x_cur = center_x - lw // 2
        for wi, (wobj, wf, is_act, w_adv, lb0) in enumerate(w_info):
            wt = wobj["word"]
            clean_tok = re.sub(r"[^A-Z0-9]", "", wt)
            is_shock = any(c.isdigit() for c in wt) or (clean_tok in SHOCK_EMPHASIS_WORDS)
            y_draw = y_cur - (5 if is_act else 0)
            if is_act:
                col = (255, 84, 56) if is_shock else (255, 242, 0)
            else:
                col = (255, 255, 255)
            # Deep solid 3D shadow + razor-crisp black outline!
            d.text((x_cur - lb0, y_draw + 9), wt, font=wf, fill=(0, 0, 0), stroke_width=stroke_w + 2, stroke_fill=(0, 0, 0))
            d.text((x_cur - lb0, y_draw), wt, font=wf, fill=col, stroke_width=stroke_w, stroke_fill=(0, 0, 0))
            x_cur += w_adv + (sp_w if wi < len(w_info) - 1 else 0)
        y_cur += lh + line_gap


def _draw_cinema_top_hud(
    d: ImageDraw.ImageDraw,
    w: int,
    *,
    is_long: bool,
    pillar_badge: str,
    chapter: str,
    scene_id: int,
    total_scenes: int,
    accent: tuple[int, int, int],
) -> None:
    """Ultra-clean minimal top Cinema HUD (zero giant banners covering full-screen real video!)."""
    if is_long:
        ch_txt = (chapter or pillar_badge or "STICKMIND FACTS").upper()[:30]
        f_ch = _font("comic_bold", 24)
        d.text((66, 42 + 3), ch_txt, font=f_ch, fill=(0, 0, 0), stroke_width=4, stroke_fill=(0, 0, 0))
        d.text((66, 42), ch_txt, font=f_ch, fill=accent, stroke_width=2, stroke_fill=(0, 0, 0))
        cnt = f"{scene_id:02d} / {total_scenes:02d}"
        f_cnt = _font("mono", 22)
        cb = d.textbbox((0, 0), cnt, font=f_cnt)
        cx = w - 66 - (cb[2] - cb[0])
        d.text((cx, 44 + 2), cnt, font=f_cnt, fill=(0, 0, 0), stroke_width=4, stroke_fill=(0, 0, 0))
        d.text((cx, 44), cnt, font=f_cnt, fill=(241, 245, 249))
    else:
        # Subtle high-contrast micro-eyebrow high enough to never crowd footage (y=138)
        eye = (pillar_badge or "STICKMIND FACTS").upper().strip()
        f_eye = _font("comic_bold", 22)
        bb = d.textbbox((0, 0), eye, font=f_eye, stroke_width=4)
        tw = bb[2] - bb[0]
        tx = w // 2 - tw // 2 - bb[0]
        d.text((tx, 138 + 3), eye, font=f_eye, fill=(0, 0, 0), stroke_width=5, stroke_fill=(0, 0, 0))
        d.text((tx, 138), eye, font=f_eye, fill=accent, stroke_width=3, stroke_fill=(0, 0, 0))


# ==================== CINEMA MOTION v6.2: PIP SPRING VFX + GLOWING RED ARROW + 3D STAT BADGE ====================

def _ease_out_back(u: float) -> float:
    u = max(0.0, min(1.0, u))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)


def _draw_cinema_edge_speedlines(
    d: ImageDraw.ImageDraw,
    w: int,
    h: int,
    sc_t: float,
    accent: tuple[int, int, int],
) -> None:
    """Crisp outer-edge comic action speedlines on opening 0.85s of Hook scene (keeps center video 100% clear!)."""
    if sc_t >= 0.85:
        return
    strength = 1.0 - sc_t / 0.85
    cx, cy = w // 2, int(h * 0.44)
    r_in = max(w, h) * (0.37 + 0.08 * (1.0 - strength))
    r_out = max(w, h) * 0.78
    col = _blend_rgb((255, 255, 255), accent, 0.45)
    for ri in range(16):
        deg = (ri * 22.5 + sc_t * 36.0) % 360.0
        # Keep bottom watermark & progress bar 100% spotless (skip downward cone 58..122 deg)
        if 58.0 <= deg <= 122.0:
            continue
        ang = math.radians(deg)
        x0, y0 = cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in
        x1, y1 = cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out
        d.line([(x0, y0), (x1, y1)], fill=(0, 0, 0), width=5)
        d.line([(x0, y0), (x1, y1)], fill=col, width=2)


def _draw_cinema_red_arrow(
    d: ImageDraw.ImageDraw,
    sc_t: float,
    *,
    is_long: bool,
    role: str,
) -> None:
    """Animated glowing red viral attention arrow sweeping from Pip toward the focal video zone on Hook & Twist scenes."""
    if role not in ("hook", "twist"):
        return
    if sc_t < 0.22 or sc_t > 1.88:
        return

    # Smooth draw-in (0.22 -> 0.50s) and graceful exit (1.68 -> 1.88s)
    if sc_t < 0.50:
        u_end = max(0.06, (sc_t - 0.22) / 0.28)
        u_start = 0.0
    elif sc_t > 1.68:
        u_start = min(0.94, (sc_t - 1.68) / 0.20)
        u_end = 1.0
    else:
        u_start = 0.0
        u_end = 1.0

    # Quadratic Bezier curving cleanly along open left corridor ABOVE Pip & subtitles into vivid focal video!
    if is_long:
        p0, p1, p2 = (265.0, 815.0), (385.0, 560.0), (650.0, 455.0)
    else:
        p0, p1, p2 = (108.0, 1298.0), (66.0, 975.0), (415.0, 755.0)

    def _bz(s: float) -> tuple[float, float]:
        inv = 1.0 - s
        return (
            inv * inv * p0[0] + 2.0 * inv * s * p1[0] + s * s * p2[0],
            inv * inv * p0[1] + 2.0 * inv * s * p1[1] + s * s * p2[1],
        )

    steps = 18
    pts = [_bz(u_start + (u_end - u_start) * (i / steps)) for i in range(steps + 1)]
    if len(pts) < 2:
        return

    pulse = 1.0 + 0.07 * math.sin(sc_t * 16.0)
    # 4-layer neon glow stroke: drop shadow -> dark red halo -> bright coral-red core -> hot highlight
    sh_pts = [(x + 5, y + 7) for x, y in pts]
    d.line(sh_pts, fill=(0, 0, 0), width=int(20 * pulse), joint="curve")
    d.line(pts, fill=(145, 16, 22), width=int(20 * pulse), joint="curve")
    d.line(pts, fill=(255, 59, 48), width=int(12 * pulse), joint="curve")
    d.line(pts, fill=(255, 175, 165), width=3, joint="curve")

    # Crisp bold arrowhead at the tip once >= 45% drawn
    if u_end >= 0.45:
        tip = pts[-1]
        prev = pts[-3] if len(pts) >= 3 else pts[-2]
        ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
        head_len = (42.0 if not is_long else 46.0) * pulse
        spread = 0.56
        a_l = (tip[0] - head_len * math.cos(ang - spread), tip[1] - head_len * math.sin(ang - spread))
        a_r = (tip[0] - head_len * math.cos(ang + spread), tip[1] - head_len * math.sin(ang + spread))
        tri_sh = [(tip[0] + 5, tip[1] + 7), (a_l[0] + 5, a_l[1] + 7), (a_r[0] + 5, a_r[1] + 7)]
        d.polygon(tri_sh, fill=(0, 0, 0))
        d.polygon([tip, a_l, a_r], fill=(255, 59, 48), outline=(120, 10, 14))
        # Subtle pulsing focus ring right beyond the arrow tip once fully landed!
        if u_end >= 0.98 and sc_t <= 1.68:
            rx = tip[0] + math.cos(ang) * 34.0
            ry = tip[1] + math.sin(ang) * 34.0
            rr = int((22 + 8 * math.sin(sc_t * 12.0)))
            d.ellipse([rx - rr, ry - rr, rx + rr, ry + rr], outline=(255, 59, 48), width=5)
            d.ellipse([rx - rr - 3, ry - rr - 3, rx + rr + 3, ry + rr + 3], outline=(255, 242, 0), width=2)


def _draw_pip_cinema_vfx(
    d: ImageDraw.ImageDraw,
    pip_x: float,
    pip_y: float,
    scale: float,
    *,
    sc_t: float,
    role: str,
    sfx: str,
    expression: str,
    accent: tuple[int, int, int],
) -> None:
    """Dynamic comic VFX around Brand Host Pip synced to scene SFX & emotion (100% clear below subtitles!)."""
    if sc_t > 1.70:
        return
    pop = _ease_out_back(min(1.0, sc_t / 0.24))
    # Exact Pip head center derived from stickman_rig.py geometry (head_y = foot_y - 308 * scale)
    hx = pip_x
    hy = pip_y - 308.0 * scale

    is_shock = (
        role in ("hook", "twist")
        or sfx in ("boom", "gasp", "record_scratch", "whoosh")
        or expression in ("shocked", "mindblown", "scared")
    )
    if is_shock:
        jitter = math.sin(sc_t * 30.0) * 3.0
        # 1) Crackling Electric Yellow Lightning Bolt on Pip's LEFT temple
        lx = hx - 74.0 * scale * pop + jitter
        ly = hy - 14.0 * scale
        bolt = [
            (lx - 14, ly - 32),
            (lx + 10, ly - 6),
            (lx - 4, ly - 2),
            (lx + 18, ly + 26),
        ]
        d.line([(x + 3, y + 4) for x, y in bolt], fill=(0, 0, 0), width=9, joint="curve")
        d.line(bolt, fill=(255, 242, 0), width=5, joint="curve")

        # 2) Sharp Comic Shock Pop Emblem ('?!' on hook/twist, '!' otherwise) cleanly to Pip's RIGHT temple
        emblem = "?!" if role in ("hook", "twist") else "!"
        em_sz = max(36, int(56 * scale * min(1.08, pop)))
        f_em = _font("bangers", em_sz)
        ex = int(hx + 62.0 * scale + jitter)
        ey = int(hy - 30.0 * scale)
        em_col = (255, 84, 56) if role == "hook" else (255, 242, 0)
        d.text((ex + 4, ey + 5), emblem, font=f_em, fill=(0, 0, 0), stroke_width=6, stroke_fill=(0, 0, 0))
        d.text((ex, ey), emblem, font=f_em, fill=em_col, stroke_width=4, stroke_fill=(0, 0, 0))

        # 3) Short kinetic impact ticks radiating from Pip's upper-left crown
        for ang_deg in (148, 170, 194):
            a = math.radians(ang_deg)
            r0 = 64.0 * scale
            r1 = (84.0 + 8.0 * math.sin(sc_t * 18.0)) * scale
            p_a = (hx + math.cos(a) * r0, hy + math.sin(a) * r0)
            p_b = (hx + math.cos(a) * r1, hy + math.sin(a) * r1)
            d.line([p_a, p_b], fill=(0, 0, 0), width=7)
            d.line([p_a, p_b], fill=(255, 242, 0), width=3)
    else:
        # Crisp Golden/Cyan Comic Sparkles twinkling cleanly beside Pip's temples on Mechanism / Proof / Payoff beats!
        spark_pts = [
            (hx - 74.0 * scale, hy - 18.0 * scale, (255, 242, 0), 14.0),
            (hx + 76.0 * scale, hy - 22.0 * scale, accent, 16.0),
            (hx + 94.0 * scale, hy + 14.0 * scale, (255, 255, 255), 10.0),
        ]
        for idx, (sx, sy, col, rad) in enumerate(spark_pts):
            rr = rad * pop * (0.80 + 0.25 * abs(math.sin(sc_t * 9.0 + idx * 1.4)))
            d.line([(sx - rr, sy), (sx + rr, sy)], fill=(0, 0, 0), width=6)
            d.line([(sx, sy - rr), (sx, sy + rr)], fill=(0, 0, 0), width=6)
            d.line([(sx - rr, sy), (sx + rr, sy)], fill=col, width=3)
            d.line([(sx, sy - rr), (sx, sy + rr)], fill=col, width=3)


def _draw_3d_stat_badge(
    d: ImageDraw.ImageDraw,
    raw_text: str,
    *,
    sc_t: float,
    is_long: bool,
    w: int,
    accent: tuple[int, int, int],
) -> None:
    """Spring-bouncing 3D Neon Glassmorphic Stat/Fact Callout Badge in safe non-overlapping focal zone!

    - 9:16 Shorts: centered around X=635, Y=1495 (strictly X in [365..895], Y in [1440..1550] -> 100% clear of
      Pip on left, Subtitles above, Shorts right UI buttons >= 935, and bottom Shorts caption >= 1630!)
    - 16:9 Long: anchored top-right (X_right=1852, Y_center=148) cleanly below scene counter.
    """
    clean = re.sub(r"\s+", " ", (raw_text or "").strip())
    if not clean or sc_t < 0.14:
        return
    clean = clean[:24].upper()
    display_txt = animate_counter_text(clean, max(0.0, sc_t - 0.16), ramp_sec=0.52)

    u = min(1.0, (sc_t - 0.14) / 0.26)
    ent = _ease_out_back(u)
    float_y = math.sin(sc_t * 3.8) * 3.0

    max_inner_w = 430 if not is_long else 410
    chosen_f = _font("display", 26)
    for sz in (42, 38, 34, 30, 26):
        cand = _font("display", sz)
        bb = d.textbbox((0, 0), display_txt, font=cand, stroke_width=2)
        if (bb[2] - bb[0]) <= max_inner_w:
            chosen_f = cand
            break

    bb = d.textbbox((0, 0), display_txt, font=chosen_f, stroke_width=2)
    tw = bb[2] - bb[0]
    th = bb[3] - bb[1]
    pad_l, pad_r, pad_y = 44, 28, 20
    bw = min(520, max(195, tw + pad_l + pad_r))
    bh = max(78, th + pad_y * 2)

    has_digit = any(c.isdigit() for c in clean)
    border_col = (255, 242, 0) if has_digit else accent
    text_col = (255, 242, 0) if has_digit else (255, 255, 255)

    if is_long:
        slide_x = int((1.0 - ent) * 48.0)
        x1 = w - 68 + slide_x
        x0 = x1 - bw
        y0 = int(112 + float_y)
    else:
        slide_x = int((1.0 - ent) * 42.0)
        cx_badge = 632 + slide_x
        x0 = max(365, min(895 - bw, cx_badge - bw // 2))
        x1 = x0 + bw
        y0 = int(1495 - bh // 2 + float_y)
    y1 = y0 + bh

    # 3D depth extrusion shadow + dark frosted glass pill + bright neon rim + glowing accent stripe
    d.rounded_rectangle([x0 + 6, y0 + 9, x1 + 6, y1 + 9], radius=22, fill=(3, 6, 14))
    d.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=(13, 19, 36), outline=border_col, width=3)
    d.rounded_rectangle([x0 + 14, y0 + 16, x0 + 24, y1 - 16], radius=5, fill=border_col)

    # Tiny live pulsing accent dot above/beside stripe for motion polish
    tx = x0 + pad_l - bb[0]
    ty = y0 + (bh - th) // 2 - bb[1]
    d.text((tx + 2, ty + 3), display_txt, font=chosen_f, fill=(0, 0, 0), stroke_width=3, stroke_fill=(0, 0, 0))
    d.text((tx, ty), display_txt, font=chosen_f, fill=text_col, stroke_width=2, stroke_fill=(0, 0, 0))


def run_render_video(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    audio_m = json.loads((job_dir / "audio_manifest.json").read_text(encoding="utf-8"))
    vis_m_path = job_dir / "visuals" / "visuals_manifest.json"
    vis_m = json.loads(vis_m_path.read_text(encoding="utf-8")) if vis_m_path.exists() else {"scenes": {}}

    fmt = script.get("format", "short")
    is_long = fmt in ("long", "compilation")
    is_extended_dur = fmt in ("long", "compilation", "short_long")
    W, H = (1920, 1080) if is_long else (1080, 1920)
    floor_y = 788 if is_long else 1142

    # Cinema Motion v6 detection: check if full-screen moving B-roll/photo cuts are present!
    cinema_cuts_map: dict[int, list[dict[str, Any]]] = {}
    fullphoto_cache: dict[str, Image.Image] = {}
    polaroid_cache: dict[int, Image.Image] = {}
    for sid_str, sv in (vis_m.get("scenes") or {}).items():
        sid_i = int(sid_str)
        if sv.get("mode") == "cinema_cuts" and sv.get("cuts"):
            valid_cuts = [c for c in sv["cuts"] if c.get("path") and Path(c["path"]).exists()]
            if valid_cuts:
                cinema_cuts_map[sid_i] = valid_cuts
                for c in valid_cuts:
                    if c["type"] == "photo":
                        fullphoto_cache[c["path"]] = Image.open(c["path"]).convert("RGB")
        elif sv.get("mode") == "online_polaroid" and sv.get("polaroid_path") and Path(sv["polaroid_path"]).exists():
            polaroid_cache[sid_i] = Image.open(sv["polaroid_path"]).convert("RGBA")

    use_cinema_v6 = len(cinema_cuts_map) > 0
    scrim_u16 = _build_cinema_scrim_u16(H, is_long) if use_cinema_v6 else None
    streamer = _ClipFrameStreamer(W, H) if use_cinema_v6 else None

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
        max_words=8 if is_long else (3 if use_cinema_v6 else 6),
        max_chars=52 if is_long else (22 if use_cinema_v6 else 34),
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
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20" if is_extended_dur else "19",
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

    try:
      for fi in range(total_frames):
        t = fi / FPS
        anim_step = (fi // 3) if is_extended_dur else (fi // 2)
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
            sc_cuts = cinema_cuts_map.get(sc["scene_id"])

            if sc_cuts and sc.get("role") != "countdown_bumper" and scrim_u16 is not None and streamer is not None:
                # ===== CINEMA MOTION ENGINE v6: 100% FULL-SCREEN REAL MOVING VIDEO / HD KEN BURNS =====
                # Split scene evenly across 2 distinct cuts when >= 2.8s so viewers get a fresh visual every 2.0-3.5s!
                if len(sc_cuts) >= 2 and sc_dur >= 2.8:
                    half = sc_dur * 0.50
                    c_idx = 0 if sc_t < half else 1
                    cut = sc_cuts[c_idx]
                    cut_t = sc_t if c_idx == 0 else (sc_t - half)
                    cut_dur = half
                else:
                    c_idx = 0
                    cut = sc_cuts[0]
                    cut_t = sc_t
                    cut_dur = sc_dur

                if cut["type"] == "video":
                    raw_f = streamer.read_frame(cut["path"])
                    raw_img = Image.frombytes("RGB", (W, H), raw_f) if raw_f else base_bg.copy()
                else:
                    src_ph = fullphoto_cache.get(cut["path"])
                    raw_img = (
                        _render_kenburns_fullbleed(src_ph, W, H, cut_t / max(0.4, cut_dur), sc["scene_id"] * 2 + c_idx)
                        if src_ph is not None
                        else base_bg.copy()
                    )

                frame = _apply_cut_punch_and_scrim(
                    raw_img,
                    scrim_u16,
                    cut_t,
                    cut_dur,
                    is_video=(cut["type"] == "video"),
                    is_opening_hook=(is_opening_hook and c_idx == 0),
                )
                d = ImageDraw.Draw(frame)
                sc_role = (sc.get("role") or "").lower()
                sc_sfx = (sc.get("sfx") or "").lower()
                sc_expr = "mindblown" if is_opening_hook else sc.get("expression", "curious")
                sc_pose = "shocked_jump" if is_opening_hook else sc.get("stickman_pose", "pointing_board")

                # 1) Opening Hook subtle outer-edge comic speedlines (0.0-0.85s)
                if is_opening_hook:
                    _draw_cinema_edge_speedlines(d, W, H, sc_t=sc_t, accent=accent)

                # 2) Glowing Red Viral Attention Arrow on Hook & Twist scenes (drawn BEFORE subtitles so text stays 100% crisp!)
                _draw_cinema_red_arrow(d, sc_t=sc_t, is_long=is_long, role=sc_role)

                _draw_cinema_top_hud(
                    d, W,
                    is_long=is_long,
                    pillar_badge=script.get("pillar_badge", "FUN FACT"),
                    chapter=sc.get("chapter", ""),
                    scene_id=sc["scene_id"],
                    total_scenes=len(timings),
                    accent=accent,
                )

                prog_visual = min(1.0, (t / max(0.1, total_dur)) ** 0.82)
                # 3) Brand Signature Host Pip v6.2: Spring-bouncing live lip-synced host + synced Comic VFX + 3D Stat Badge!
                pip_ent = _ease_out_back(min(1.0, sc_t / 0.30))
                pip_host_bubble = ""
                if is_long:
                    pip_x = 185.0 - 50.0 * (1.0 - pip_ent)
                    pip_y = 1015.0 + 110.0 * (1.0 - pip_ent)
                    pip_sc = 0.84
                    _paste_pip_cached(
                        frame, pip_x, pip_y,
                        key_tag=("pip_c6_l", sc["scene_id"], anim_step),
                        scale=pip_sc,
                        pose=sc_pose,
                        expression=sc_expr,
                        t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                        is_hero=True, facing=1,
                        speech_bubble=pip_host_bubble,
                        font_bubble_path=font_comic_bold, font_bubble_size=26,
                    )
                    d = ImageDraw.Draw(frame)
                    _draw_pip_cinema_vfx(
                        d, pip_x, pip_y, pip_sc,
                        sc_t=sc_t, role=sc_role, sfx=sc_sfx, expression=sc_expr, accent=accent,
                    )
                    _draw_3d_stat_badge(
                        d, sc.get("prop_text", ""),
                        sc_t=sc_t, is_long=True, w=W, accent=accent,
                    )
                    _draw_cinema_pop_subtitles(
                        d, chunks, t,
                        center_x=1075, center_y=925, max_width=1360,
                        base_font_size=54, min_font_size=36, force_single_line=True,
                    )
                    bar_x0, bar_x1, bar_y = 80, W - 80, 1044
                    d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], radius=3, fill=(45, 52, 70))
                    fill_w = max(14, int((bar_x1 - bar_x0) * prog_visual))
                    d.rounded_rectangle([bar_x0, bar_y, bar_x0 + fill_w, bar_y + 6], radius=3, fill=accent)
                    d.text((bar_x0, bar_y - 30), CHANNEL_HANDLE.upper(), font=_font("comic_semi", 18), fill=(220, 228, 240))
                else:
                    pip_x = 190.0 - 48.0 * (1.0 - pip_ent)
                    pip_y = 1624.0 + 125.0 * (1.0 - pip_ent)
                    pip_sc = 0.76
                    _paste_pip_cached(
                        frame, pip_x, pip_y,
                        key_tag=("pip_c6_s", sc["scene_id"], anim_step),
                        scale=pip_sc,
                        pose=sc_pose,
                        expression=sc_expr,
                        t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                        is_hero=True, facing=1,
                        speech_bubble=pip_host_bubble,
                        font_bubble_path=font_comic_bold, font_bubble_size=26,
                    )
                    d = ImageDraw.Draw(frame)
                    _draw_pip_cinema_vfx(
                        d, pip_x, pip_y, pip_sc,
                        sc_t=sc_t, role=sc_role, sfx=sc_sfx, expression=sc_expr, accent=accent,
                    )
                    _draw_3d_stat_badge(
                        d, sc.get("prop_text", ""),
                        sc_t=sc_t, is_long=False, w=W, accent=accent,
                    )
                    _draw_cinema_pop_subtitles(
                        d, chunks, t,
                        center_x=W // 2, center_y=1185, max_width=860,
                        base_font_size=78, min_font_size=50, force_single_line=False,
                    )
                    draw_tracked_text(d, W // 2, 1802, CHANNEL_HANDLE.upper(), _font("comic_semi", 19), (210, 220, 235), tracking=5)
                    bar_x0, bar_x1, bar_y = 160, W - 160, 1848
                    d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], radius=3, fill=(45, 52, 70))
                    fill_w = max(14, int((bar_x1 - bar_x0) * prog_visual))
                    d.rounded_rectangle([bar_x0, bar_y, bar_x0 + fill_w, bar_y + 6], radius=3, fill=accent)
                proc.stdin.write(frame.tobytes())
                continue

            # 1) LEGACY FULL-BLEED STUDIO STAGE (used for countdown bumpers or offline fallback!)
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
    finally:
        if streamer is not None:
            streamer.close()

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg encode failed")

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    upsert_video_record({"job_id": script["job_id"], "format": fmt, "duration_sec": total_dur, "status": "rendered"})
    if script.get("item_id"):
        mark_item_status(int(script["item_id"]), "rendered")
    export_git_registries()

    mode_lbl = "CINEMA v6.2" if use_cinema_v6 else "PRO v4"
    print(
        f"[06_render] Rendered {mode_lbl} {fmt.upper()} {out_mp4.name} "
        f"({W}x{H} | {size_mb:.2f} MB | {total_dur:.2f}s @ 30fps | broll_scenes={len(cinema_cuts_map)} | cinema_cards={len(polaroid_cache)})",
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
