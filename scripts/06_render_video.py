"""Script 06 — Render Video Hoạt Hình Hình Que 30fps (Hỗ Trợ Cả Shorts Dọc 1080x1920 & Video Dài Ngang 1920x1080 <= 2 Phút).

Combines:
  - Script 03 (`script.json`)
  - Script 04 (`cover_1080x1920.png`, `thumbnail_1280x720.jpg`, online Polaroid cutouts)
  - Script 05 (`audio_manifest.json`, `audio/master_mix.wav`, 30fps lip-sync envelope)
Outputs: `jobs/<job_id>/<job_id>.mp4` (H.264 yuv420p CFR 30fps AAC 192k +faststart)

Usage:
    python -m scripts.06_render_video --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from functools import lru_cache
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
    draw_cartoon_prop,
    draw_secondary_character,
    draw_stickman,
    draw_stickman_closeup,
)
from storage.store import export_git_registries, mark_item_status, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FPS = 30


@lru_cache(maxsize=64)
def _font(role: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(role), size)


def _build_backdrop(W: int, H: int, theme: dict[str, Any]) -> Image.Image:
    img = Image.new("RGB", (W, H), theme["bg_top"])
    d = ImageDraw.Draw(img)
    r0, g0, b0 = theme["bg_top"]
    r1, g1, b1 = theme["bg_bot"]
    for y in range(0, H, 8):
        f = y / H
        d.rectangle([0, y, W, y + 8], fill=(int(r0 + (r1 - r0) * f), int(g0 + (g1 - g0) * f), int(b0 + (b1 - b0) * f)))
    for x in range(0, W, 48):
        d.line([(x, 0), (x, H)], fill=theme["grid"], width=2)
    for y in range(0, H, 48):
        d.line([(0, y), (W, y)], fill=theme["grid"], width=2)
    hole_col = (15, 19, 28) if theme["dark_mode"] else (210, 200, 180)
    for hx in range(72, W - 40, 78):
        d.ellipse([hx - 11, 18, hx + 11, 40], fill=hole_col, outline=theme["ink"], width=3)
        d.arc([hx - 13, -4, hx + 13, 34], 200, 340, fill=theme["ink"], width=5)
    return img


def _build_phrase_chunks(words: list[dict[str, Any]], max_words: int = 9, max_chars: int = 54) -> list[dict[str, Any]]:
    """Group narration into full natural phrases shown all at once (steady layout + per-word active highlight!)."""
    chunks, cur, cur_len = [], [], 0
    for w in words:
        wt = w["word"]
        if cur and (len(cur) >= max_words or cur_len + len(wt) + 1 > max_chars or cur[-1]["scene_id"] != w["scene_id"]):
            chunks.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur), "words": list(cur)})
            cur, cur_len = [], 0
        cur.append(w)
        cur_len += len(wt) + 1
        if wt.endswith((".", "!", "?", ";", "—")) or (wt.endswith(",") and cur_len >= int(max_chars * 0.55)):
            chunks.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur), "words": list(cur)})
            cur, cur_len = [], 0
    if cur:
        chunks.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur), "words": list(cur)})
    # Bridge tiny micro-gaps cleanly so subtitle strip stays steady
    for i in range(len(chunks) - 1):
        if chunks[i + 1]["start"] - chunks[i]["end"] <= 0.30:
            chunks[i]["end"] = chunks[i + 1]["start"]
    return chunks


def _apply_camera(stage_img: Image.Image, camera: str, scene_t: float, scene_dur: float) -> Image.Image:
    w, h = stage_img.size
    zoom, dx, dy, rot = 1.0, 0.0, 0.0, 0.0
    prog = min(1.0, max(0.0, scene_t / max(0.1, scene_dur)))
    if camera == "hook_slam":
        # Aggressive 0.26s opening camera slam (1.20 -> 1.02) + micro-drift for instant 0-2s scroll-stop!
        u = min(1.0, scene_t / 0.26)
        ease = 1.0 - (1.0 - u) ** 3
        zoom = 1.20 - 0.17 * ease + 0.03 * prog
    elif camera == "zoom_in":
        zoom = 1.0 + 0.08 * prog
    elif camera == "zoom_punch":
        zoom = 1.12 - 0.06 * min(1.0, scene_t / 0.35)
    elif camera == "shake":
        decay = math.exp(-scene_t * 3.8)
        dx, dy, zoom = math.sin(scene_t * 58.0) * 15.0 * decay, math.cos(scene_t * 47.0) * 11.0 * decay, 1.04
    elif camera == "pan_right":
        zoom, dx = 1.07, -26.0 + 52.0 * prog
    elif camera == "dutch_pop":
        zoom, rot = 1.06, 2.2 * math.sin(min(1.0, scene_t / 0.4) * math.pi * 0.5)
    if abs(zoom - 1.0) < 0.002 and abs(dx) < 0.5 and abs(dy) < 0.5 and abs(rot) < 0.1:
        return stage_img
    out = stage_img.rotate(rot, resample=Image.Resampling.BILINEAR, expand=False) if abs(rot) >= 0.1 else stage_img
    cw, ch = int(w / zoom), int(h / zoom)
    x0 = max(0, min(w - cw, int(w / 2.0 + dx - cw / 2.0)))
    y0 = max(0, min(h - ch, int(h / 2.0 + dy - ch / 2.0)))
    return out.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.Resampling.BILINEAR)


def _draw_hook_speedlines(
    sd: ImageDraw.ImageDraw,
    stage_w: int,
    stage_h: int,
    sc_t: float,
    theme: dict[str, Any],
) -> None:
    """High-energy 0-1.15s kinetic radial speedlines behind stage actors on Scene 1 hook."""
    if sc_t < 1.15:
        cx, cy = stage_w // 2, stage_h // 2 - 40
        ray_col = (44, 54, 78) if theme["dark_mode"] else (254, 243, 199)
        for ri in range(18):
            ang = math.radians(ri * 20.0 + sc_t * 28.0)
            r_in = max(stage_w, stage_h) * 0.34
            r_out = max(stage_w, stage_h) * 0.82
            sd.line(
                [
                    (cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in),
                    (cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out),
                ],
                fill=ray_col,
                width=5,
            )


def _draw_hook_stamp(
    sd: ImageDraw.ImageDraw,
    stage_w: int,
    headline: str,
    sc_t: float,
    base_font_size: int = 44,
) -> None:
    """Crisp silent-viewer hook curiosity stamp drawn after camera crop so it never clips."""
    hl = (headline or "").strip().upper()[:32]
    if not hl or sc_t >= 1.95:
        return
    if sc_t < 0.16:
        slide = 1.0 - (1.0 - sc_t / 0.16) ** 3
    elif sc_t > 1.75:
        slide = max(0.0, (1.95 - sc_t) / 0.20)
    else:
        slide = 1.0
    max_tw = stage_w - 110
    chosen_f = _font("comic_bold", base_font_size)
    for sz in range(base_font_size, 25, -2):
        cand = _font("comic_bold", sz)
        bb = sd.textbbox((0, 0), hl, font=cand)
        if (bb[2] - bb[0]) <= max_tw:
            chosen_f = cand
            break
    bb = sd.textbbox((0, 0), hl, font=chosen_f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw = min(stage_w - 64, tw + 56)
    bh = th + 24
    bx0 = (stage_w - bw) // 2
    by0 = int(-bh + (bh + 20) * slide)
    sd.rounded_rectangle([bx0 + 6, by0 + 7, bx0 + bw + 6, by0 + bh + 7], radius=20, fill=INK_BLACK)
    sd.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=20, fill=CORAL, outline=INK_BLACK, width=5)
    sd.text((bx0 + (bw - tw) // 2, by0 + 10), hl, font=chosen_f, fill=YELLOW, stroke_width=2, stroke_fill=INK_BLACK)


def _draw_sticky_note(d: ImageDraw.ImageDraw, x: int, y: int, text: str, font: ImageFont.FreeTypeFont, sc_t: float) -> None:
    """Crisp pinned comic sticky-note takeaway card for 16:9 widescreen explainer."""
    if not text:
        return
    u = min(1.0, max(0.01, (sc_t - 0.18) / 0.28))
    if u < 0.1:
        return
    words = text.upper().split()
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + len(w) + 1 > 15:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    lines = lines[:3]
    bw, bh = 360, 54 + len(lines) * 44
    x0, y0 = x - bw // 2, y - bh // 2
    d.rounded_rectangle([x0 + 8, y0 + 10, x0 + bw + 8, y0 + bh + 10], radius=18, fill=INK_BLACK)
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=18, fill=(254, 240, 138), outline=INK_BLACK, width=5)
    # Red pushpin at top center
    d.ellipse([x - 14, y0 - 12, x + 14, y0 + 16], fill=CORAL, outline=INK_BLACK, width=4)
    ly = y0 + 28
    for ln in lines:
        bb = d.textbbox((0, 0), ln, font=font)
        d.text((x - (bb[2] - bb[0]) // 2, ly), ln, font=font, fill=INK_BLACK)
        ly += 44


def _draw_phrase_subtitles(
    d: ImageDraw.ImageDraw,
    chunks: list[dict[str, Any]],
    t: float,
    *,
    center_x: int,
    center_y: int,
    max_width: int,
    base_font_size: int,
    min_font_size: int,
    force_single_line: bool = True,
) -> None:
    """Render full-phrase subtitle all at once inside a crisp single-line cinema comic pill (no word-by-word jumping!)."""
    active = next((ch for ch in chunks if ch["start"] <= t <= ch["end"] + 0.08), None)
    if not active:
        return
    txt = active["text"].strip()
    if not txt:
        return

    # Auto-fit onto 1 clean single line first (shrinking font gently down to min_font_size)
    chosen_font = _font("comic_bold", base_font_size)
    chunk_words: list[dict[str, Any]] = active.get("words") or [{"word": w, "start": active["start"], "end": active["end"]} for w in txt.split()]
    line_word_groups: list[list[dict[str, Any]]] = [chunk_words]
    fit_ok = False
    for sz in range(base_font_size, min_font_size - 1, -2):
        f = _font("comic_bold", sz)
        bb = d.textbbox((0, 0), txt, font=f)
        if (bb[2] - bb[0]) <= max_width:
            chosen_font = f
            fit_ok = True
            break

    if not fit_ok:
        chosen_font = _font("comic_bold", min_font_size)
        if not force_single_line and len(chunk_words) >= 4:
            mid = len(chunk_words) // 2
            line_word_groups = [chunk_words[:mid], chunk_words[mid:]]

    line_metrics = []
    max_lw = 0
    total_th = 0
    for grp in line_word_groups:
        ln = " ".join(w["word"] for w in grp)
        bb = d.textbbox((0, 0), ln, font=chosen_font)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        line_metrics.append((grp, ln, lw, lh))
        max_lw = max(max_lw, lw)
        total_th += lh
    line_gap = 10
    total_h = total_th + line_gap * max(0, len(line_metrics) - 1)
    pad_x, pad_y = 32, 18
    bx0 = center_x - max_lw // 2 - pad_x
    bx1 = center_x + max_lw // 2 + pad_x
    by0 = center_y - total_h // 2 - pad_y
    by1 = center_y + total_h // 2 + pad_y

    # Crisp dark charcoal cinema comic pill with subtle amber edge (100% readable on both light & dark themes!)
    d.rounded_rectangle([bx0 + 5, by0 + 6, bx1 + 5, by1 + 6], radius=24, fill=(10, 12, 18))
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=(24, 24, 27), outline=YELLOW, width=4)

    # Highlight strictly ONE active word at a time for crisp karaoke glide (zero dual-word flicker)
    active_idx = -1
    for gi, wobj in enumerate(chunk_words):
        if t >= (wobj["start"] - 0.02):
            active_idx = gi
    if active_idx == -1 and chunk_words:
        active_idx = 0

    sp_w = d.textbbox((0, 0), " ", font=chosen_font)[2]
    y_cur = by0 + pad_y - 4
    global_wi = 0
    for grp, _ln, lw, lh in line_metrics:
        x_cur = center_x - lw // 2
        for wi, wobj in enumerate(grp):
            wt = wobj["word"]
            is_spoken = (global_wi == active_idx)
            is_num = any(c.isdigit() for c in wt)
            col = YELLOW if is_spoken else ((253, 230, 138) if is_num else WHITE)
            d.text((x_cur, y_cur), wt, font=chosen_font, fill=col)
            w_adv = d.textbbox((0, 0), wt, font=chosen_font)[2]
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
    if is_long:
        STAGE_X0, STAGE_Y0, STAGE_X1, STAGE_Y1 = 68, 148, 1852, 892
        ground_y_local = 638
    else:
        STAGE_X0, STAGE_Y0, STAGE_X1, STAGE_Y1 = 44, 286, 944, 1176
        ground_y_local = 745
    STAGE_W, STAGE_H = STAGE_X1 - STAGE_X0, STAGE_Y1 - STAGE_Y0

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
    base_bg = _build_backdrop(W, H, theme)
    chunks = _build_phrase_chunks(
        audio_m.get("words", []),
        max_words=10 if is_long else 6,
        max_chars=58 if is_long else 32,
    )
    lip_env: list[float] = audio_m.get("lip_sync_env", [])

    fonts = {
        "pill": _font("comic_bold", 30 if is_long else 34),
        "header": _font("comic_bold", 48 if is_long else 52),
        "bubble": _font("comic_bold", 34 if is_long else 36),
        "prop_lbl": _font("comic_bold", 32 if is_long else 34),
        "prop_big": _font("bangers", 90 if is_long else 94),
        "caption": _font("comic_bold", 54 if is_long else 64),
        "sticky": _font("comic_bold", 30),
        "small": _font("comic_semi", 26 if is_long else 28),
    }

    scene_map = {s["scene_id"]: s for s in script["scenes"]}
    timings = audio_m["scenes"]
    total_dur = float(audio_m["total_duration"])
    total_frames = int(audio_m["total_frames"])
    lead_in = float(audio_m.get("lead_in_sec", 0.38))
    out_mp4 = job_dir / f"{script['job_id']}.mp4"

    proc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "-",
            "-i", audio_m["master_audio"],
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-vsync", "cfr",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None

    stage_bg = Image.new("RGB", (STAGE_W, STAGE_H), theme["card_bg"])
    sd_bg = ImageDraw.Draw(stage_bg)
    for gx in range(0, STAGE_W, 45):
        sd_bg.line([(gx, 0), (gx, STAGE_H)], fill=theme["grid"], width=1)
    for gy in range(0, STAGE_H, 45):
        sd_bg.line([(0, gy), (STAGE_W, gy)], fill=theme["grid"], width=1)
    floor_col = (31, 38, 54) if theme["dark_mode"] else (246, 239, 222)
    sd_bg.rectangle([0, ground_y_local, STAGE_W, STAGE_H], fill=floor_col)
    sd_bg.line([(0, ground_y_local), (STAGE_W, ground_y_local)], fill=theme["ink"], width=6)

    for fi in range(total_frames):
        t = fi / FPS
        boil_tick = int(t * 8.0)
        lip = lip_env[fi] if fi < len(lip_env) else 0.0

        if t < lead_in and lead_img is not None:
            zf = 1.0 + 0.04 * (t / max(0.01, lead_in))
            cw, ch = int(W / zf), int(H / zf)
            x0, y0 = (W - cw) // 2, (H - ch) // 2
            frame = lead_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.Resampling.BILINEAR)
        else:
            active_tm = next((tm for tm in timings if tm["start"] <= t <= tm["end"] + 0.02), timings[-1])
            sc = scene_map[active_tm["scene_id"]]
            sc_t = max(0.0, t - active_tm["start"])
            sc_dur = max(0.5, active_tm["duration"])

            frame = base_bg.copy()
            d = ImageDraw.Draw(frame)

            # 1) Top Header Bar (Clean adaptive layout for 16:9 Long vs 9:16 Short!)
            badge = script.get("pillar_badge", "FUN FACT")
            bb_p = d.textbbox((0, 0), badge, font=fonts["pill"])
            bpw = (bb_p[2] - bb_p[0]) + 40
            if is_long:
                d.rounded_rectangle([STAGE_X0 + 4, 66, STAGE_X0 + bpw + 4, 118], radius=24, fill=INK_BLACK)
                d.rounded_rectangle([STAGE_X0, 62, STAGE_X0 + bpw, 114], radius=24, fill=theme["accent2"], outline=INK_BLACK, width=4)
                d.text((STAGE_X0 + 20, 69), badge, font=fonts["pill"], fill=WHITE)

                # Chapter chip next to pillar pill (compact so it never crowds center header!)
                ch_right = STAGE_X0 + bpw
                ch_txt = (sc.get("chapter") or "").upper()[:18].rstrip(" -—")
                if ch_txt:
                    cb_ch = d.textbbox((0, 0), ch_txt, font=fonts["small"])
                    chw = (cb_ch[2] - cb_ch[0]) + 32
                    cx0 = STAGE_X0 + bpw + 16
                    d.rounded_rectangle([cx0, 66, cx0 + chw, 112], radius=22, fill=YELLOW, outline=INK_BLACK, width=3)
                    d.text((cx0 + 16, 73), ch_txt, font=fonts["small"], fill=INK_BLACK)
                    ch_right = cx0 + chw

                # Scene counter chip top-right
                cnt_txt = f"{sc['scene_id']:02d}/{len(timings):02d}"
                cb = d.textbbox((0, 0), cnt_txt, font=fonts["small"])
                cw_chip = (cb[2] - cb[0]) + 30
                cnt_left = STAGE_X1 - cw_chip
                d.rounded_rectangle([cnt_left, 66, STAGE_X1, 110], radius=20, fill=theme["card_bg"], outline=theme["ink"], width=3)
                d.text((cnt_left + 15, 73), cnt_txt, font=fonts["small"], fill=theme["ink"])

                # Centered Comic Scene Header guaranteed inside safe gap [ch_right + 28 .. cnt_left - 28]
                s_lbl = sc.get("screen_label", "").upper()
                if s_lbl:
                    safe_l, safe_r = ch_right + 28, cnt_left - 28
                    avail_w = max(200, safe_r - safe_l)
                    h_font = fonts["header"]
                    for sz in (46, 42, 38, 34, 30):
                        cand_f = _font("comic_bold", sz)
                        bb_c = d.textbbox((0, 0), s_lbl, font=cand_f)
                        if (bb_c[2] - bb_c[0]) <= avail_w:
                            h_font = cand_f
                            break
                    sb = d.textbbox((0, 0), s_lbl, font=h_font)
                    lw_h = sb[2] - sb[0]
                    hx = max(safe_l, min(safe_r - lw_h, safe_l + (avail_w - lw_h) // 2))
                    hy_h = 62 + (46 - (sb[3] - sb[1])) // 2
                    d.text((hx + 3, hy_h + 4), s_lbl, font=h_font, fill=INK_BLACK if not theme["dark_mode"] else (10, 12, 18))
                    d.text((hx, hy_h), s_lbl, font=h_font, fill=theme["accent"] if theme["dark_mode"] else theme["ink"])
            else:
                d.rounded_rectangle([STAGE_X0 + 4, 114, STAGE_X0 + bpw + 4, 166], radius=26, fill=INK_BLACK)
                d.rounded_rectangle([STAGE_X0, 110, STAGE_X0 + bpw, 162], radius=26, fill=theme["accent2"], outline=INK_BLACK, width=4)
                d.text((STAGE_X0 + 20, 117), badge, font=fonts["pill"], fill=WHITE)

                cnt_txt = f"{sc['scene_id']:02d}/{len(timings):02d}"
                cb = d.textbbox((0, 0), cnt_txt, font=fonts["small"])
                cw_chip = (cb[2] - cb[0]) + 30
                d.rounded_rectangle([STAGE_X1 - cw_chip, 114, STAGE_X1, 158], radius=20, fill=theme["card_bg"], outline=theme["ink"], width=3)
                d.text((STAGE_X1 - cw_chip + 15, 121), cnt_txt, font=fonts["small"], fill=theme["ink"])

                s_lbl = sc.get("screen_label", "").upper()
                if s_lbl:
                    sb = d.textbbox((0, 0), s_lbl, font=fonts["header"])
                    hx = STAGE_X0 + (STAGE_W - (sb[2] - sb[0])) // 2
                    d.text((hx + 3, 193), s_lbl, font=fonts["header"], fill=INK_BLACK if not theme["dark_mode"] else (10, 12, 18))
                    d.text((hx, 189), s_lbl, font=fonts["header"], fill=theme["accent"] if theme["dark_mode"] else theme["ink"])

            # 2) Animated Stage Panel (with Ambient Environment VFX + Opening Hook Kinetic Burst + Close-Up Cut-Ins!)
            st = stage_bg.copy()
            sd = ImageDraw.Draw(st)
            draw_ambient_environment(
                sd, STAGE_W, STAGE_H,
                pillar=script.get("pillar", "science"),
                prop=sc.get("prop", "lightbulb_idea"),
                t=t, theme=theme,
            )
            is_opening_hook = (sc["scene_id"] == 1 and sc.get("role") == "hook")
            if is_opening_hook:
                _draw_hook_speedlines(sd, STAGE_W, STAGE_H, sc_t=sc_t, theme=theme)

            # Dramatic Close-Up Cut-In for 1.15s on key twist/mind_blown shock beats (huge visual retention spike!)
            use_closeup = (
                sc.get("role") == "twist"
                and sc.get("expression") in ("shocked", "mindblown", "scared")
                and sc_t < 1.15
                and sc["scene_id"] not in polaroid_cache
            )
            if sc.get("role") == "countdown_bumper":
                # Full-stage bold comic countdown card (#5 -> #1) for Weekly Top 5 Compilations!
                cx_b, cy_b = STAGE_W // 2 + 120, STAGE_H // 2 - 40
                ray_col = (46, 56, 80) if theme["dark_mode"] else (254, 240, 184)
                for ri in range(16):
                    a0 = math.radians(ri * 22.5 + sc_t * 14.0)
                    a1 = a0 + math.radians(10.0)
                    sd.polygon(
                        [
                            (cx_b, cy_b),
                            (cx_b + math.cos(a0) * 1400, cy_b + math.sin(a0) * 1400),
                            (cx_b + math.cos(a1) * 1400, cy_b + math.sin(a1) * 1400),
                        ],
                        fill=ray_col,
                    )
                pop_u = min(1.0, sc_t / 0.28)
                rank_sz = int(170 + 60 * (1.0 - (1.0 - pop_u) ** 3))
                f_rank = _font("bangers", rank_sz)
                rk_txt = (sc.get("prop_text") or "#5").upper()
                rb = sd.textbbox((0, 0), rk_txt, font=f_rank)
                rw, rh = rb[2] - rb[0], rb[3] - rb[1]
                sd.text((cx_b - rw // 2 + 10, cy_b - rh // 2 - 42 + 10), rk_txt, font=f_rank, fill=INK_BLACK)
                sd.text((cx_b - rw // 2, cy_b - rh // 2 - 42), rk_txt, font=f_rank, fill=YELLOW, stroke_width=10, stroke_fill=INK_BLACK)

                ft_txt = (sc.get("fact_note") or sc.get("screen_label") or "").upper()[:44]
                if ft_txt:
                    f_sub = _font("comic_bold", 44)
                    fb = sd.textbbox((0, 0), ft_txt, font=f_sub)
                    fw = fb[2] - fb[0]
                    bx0, bx1 = cx_b - fw // 2 - 32, cx_b + fw // 2 + 32
                    by0, by1 = cy_b + 115, cy_b + 195
                    sd.rounded_rectangle([bx0 + 6, by0 + 8, bx1 + 6, by1 + 8], radius=24, fill=INK_BLACK)
                    sd.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=CORAL, outline=INK_BLACK, width=5)
                    sd.text((cx_b - fw // 2, by0 + 14), ft_txt, font=f_sub, fill=WHITE)

                draw_stickman(
                    sd, 340, ground_y_local, scale=1.34,
                    pose=sc.get("stickman_pose", "shocked_jump"),
                    expression=sc.get("expression", "shocked"),
                    t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                    is_hero=True, facing=1,
                    speech_bubble=sc.get("speech_bubble", "NEXT UP!"),
                    font_bubble=fonts["bubble"],
                )
            elif use_closeup:
                draw_stickman_closeup(
                    sd, STAGE_W, STAGE_H,
                    expression=sc.get("expression", "shocked"),
                    t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                    callout=sc.get("speech_bubble") or sc.get("screen_label", "WAIT WHAT?!"),
                    font_big=fonts["prop_big"],
                )
            else:
                pip_left = (sc["scene_id"] % 2 == 1)
                facing = 1 if pip_left else -1
                sec_char = sc.get("secondary_character", "none")

                if is_long:
                    pip_x = 340 if pip_left else 1445
                    prop_x = 920 if pip_left else 860
                    prop_y = 335
                    note_x = 1495 if pip_left else 295
                    note_y = 250
                    if sc["stickman_pose"] == "walk_in":
                        ent = min(1.0, sc_t / 0.55)
                        pip_x += (-240 if pip_left else 240) * ((1.0 - ent) ** 3)
                    if sc.get("fact_note"):
                        _draw_sticky_note(sd, note_x, note_y, sc["fact_note"], fonts["sticky"], sc_t)
                    if sec_char != "none":
                        draw_secondary_character(sd, sec_char, note_x, ground_y_local, sc_t, theme, boil_tick)
                else:
                    pip_x = 240 if pip_left else 660
                    prop_x = 640 if pip_left else 270
                    prop_y = 370
                    if sc["stickman_pose"] == "walk_in":
                        ent = min(1.0, sc_t / 0.55)
                        pip_x += (-190 if pip_left else 190) * ((1.0 - ent) ** 3)
                    if sec_char != "none":
                        draw_secondary_character(sd, sec_char, 695 if pip_left else 210, ground_y_local, sc_t, theme, boil_tick)
                        prop_y = 215

                if sc["scene_id"] in polaroid_cache:
                    pol = polaroid_cache[sc["scene_id"]]
                    u = min(1.0, max(0.08, sc_t / 0.30))
                    scale_p = max(0.2, min(1.05, 1.0 + 2.2 * ((u - 1.0) ** 3) + 1.2 * ((u - 1.0) ** 2)))
                    if (not is_long) and sec_char != "none":
                        scale_p *= 0.84
                    pw_s, ph_s = int(pol.width * scale_p), int(pol.height * scale_p)
                    pol_s = pol.resize((pw_s, ph_s), Image.Resampling.BILINEAR)
                    fy = int(math.sin(sc_t * 3.5) * 7.0)
                    st.paste(pol_s, (int(prop_x - pw_s // 2), int(prop_y - ph_s // 2 + fy)), pol_s)
                else:
                    draw_cartoon_prop(
                        sd, sc.get("prop", "lightbulb_idea"), prop_x, prop_y,
                        prop_text=sc.get("prop_text", ""), t=sc_t, theme=theme,
                        font_label=fonts["prop_lbl"], font_big=fonts["prop_big"],
                    )

                draw_stickman(
                    sd, pip_x, ground_y_local, scale=1.22 if is_long else 1.28,
                    pose=sc.get("stickman_pose", "pointing_board"),
                    expression=sc.get("expression", "curious"),
                    t=sc_t, lip_open=lip, theme=theme, boil_tick=boil_tick,
                    is_hero=True, facing=facing,
                    speech_bubble=sc.get("speech_bubble", ""),
                    font_bubble=fonts["bubble"],
                )

            cam_mode = "hook_slam" if is_opening_hook else sc.get("camera", "steady")
            st = _apply_camera(st, cam_mode, sc_t, sc_dur)
            if is_opening_hook:
                _draw_hook_stamp(
                    ImageDraw.Draw(st), STAGE_W,
                    headline=script.get("cover_headline", ""),
                    sc_t=sc_t,
                    base_font_size=44 if is_long else 46,
                )

            if sc_t < 0.14:
                s_pop = 0.95 + 0.05 * (1.0 - (1.0 - sc_t / 0.14) ** 3)
                nw, nh = int(STAGE_W * s_pop), int(STAGE_H * s_pop)
                ox, oy = STAGE_X0 + (STAGE_W - nw) // 2, STAGE_Y0 + (STAGE_H - nh) // 2
                d.rounded_rectangle([ox + 10, oy + 12, ox + nw + 10, oy + nh + 12], radius=28, fill=INK_BLACK)
                frame.paste(st.resize((nw, nh), Image.Resampling.BILINEAR), (ox, oy))
                d.rounded_rectangle([ox, oy, ox + nw, oy + nh], radius=28, outline=theme["ink"], width=8)
            else:
                d.rounded_rectangle([STAGE_X0 + 10, STAGE_Y0 + 12, STAGE_X1 + 10, STAGE_Y1 + 12], radius=28, fill=INK_BLACK)
                frame.paste(st, (STAGE_X0, STAGE_Y0))
                d.rounded_rectangle([STAGE_X0, STAGE_Y0, STAGE_X1, STAGE_Y1], radius=28, outline=theme["ink"], width=8)

            # 3) Clean Whole-Phrase Subtitles (Single-Line First + Active-Word Yellow Highlight!)
            prog_visual = min(1.0, (t / max(0.1, total_dur)) ** 0.82)
            if is_long:
                _draw_phrase_subtitles(
                    d, chunks, t,
                    center_x=W // 2, center_y=962, max_width=1720,
                    base_font_size=46, min_font_size=30, force_single_line=True,
                )
                bar_y = 1028
                d.rounded_rectangle([STAGE_X0, bar_y, STAGE_X1, bar_y + 10], radius=5, fill=theme["grid"], outline=theme["ink"], width=2)
                fill_w = max(14, int(STAGE_W * prog_visual))
                d.rounded_rectangle([STAGE_X0, bar_y, STAGE_X0 + fill_w, bar_y + 10], radius=5, fill=theme["accent"])
                d.text((STAGE_X0, bar_y + 15), CHANNEL_HANDLE, font=fonts["small"], fill=theme["ink"])
            else:
                _draw_phrase_subtitles(
                    d, chunks, t,
                    center_x=494, center_y=1335, max_width=840,
                    base_font_size=48, min_font_size=34, force_single_line=False,
                )
                bar_y = 1524
                d.rounded_rectangle([STAGE_X0, bar_y, STAGE_X1, bar_y + 12], radius=6, fill=theme["grid"], outline=theme["ink"], width=2)
                fill_w = max(14, int(STAGE_W * prog_visual))
                d.rounded_rectangle([STAGE_X0, bar_y, STAGE_X0 + fill_w, bar_y + 12], radius=6, fill=theme["accent"])
                d.text((STAGE_X0, bar_y + 22), CHANNEL_HANDLE, font=fonts["small"], fill=theme["ink"])

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg encode failed")

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    upsert_video_record({"job_id": script["job_id"], "format": fmt, "duration_sec": total_dur, "status": "rendered"})
    if script.get("item_id"):
        mark_item_status(int(script["item_id"]), "rendered")
    export_git_registries()

    print(f"[06_render] Rendered {fmt.upper()} {out_mp4.name} ({W}x{H} | {size_mb:.2f} MB | {total_dur:.2f}s @ 30fps | polaroids={len(polaroid_cache)})", flush=True)
    return {"stage": "06_render_video", "format": fmt, "job_id": script["job_id"], "mp4": str(out_mp4), "size_mb": round(size_mb, 2), "duration_sec": total_dur}


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 06: Render 30fps Stickman Video (9:16 Short or 16:9 <=2m Long)")
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_render_video(Path(args.job_dir)), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
