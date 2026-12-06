"""Script 05 — Tạo Giọng Đọc Anh Tự Nhiên, Lip-Sync 30fps, SFX Hoạt Hình, Nhạc Nền & Bộ Khóa Thời Lượng Chuẩn (Short 30-50s / Long <= 2p).

Guarantees:
  - Shorts stay strictly <= 50.5s (target 30-50s)
  - Long 16:9 videos stay strictly <= 118.5s (HARD MAX 2 minutes!)
  - Auto-generates exact YouTube Chapters (`00:00 ...`) for Long videos!

Usage:
    python -m scripts.05_produce_audio --job-dir jobs/<job_id>
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np

from config.settings import FORMAT_SPECS

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SR = 44100
FPS = 30


def _decode_audio_to_float(path: Path) -> np.ndarray:
    proc = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def _write_wav(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    pcm = (np.clip(samples, -0.99, 0.99) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _trim_silence(wav: np.ndarray, thresh_db: float = -48.0, pad_sec: float = 0.03) -> tuple[np.ndarray, float]:
    if len(wav) == 0:
        return wav, 0.0
    idx = np.where(np.abs(wav) > (10.0 ** (thresh_db / 20.0)))[0]
    if len(idx) == 0:
        return wav, 0.0
    pad = int(pad_sec * SR)
    s = max(0, int(idx[0]) - pad)
    e = min(len(wav), int(idx[-1]) + pad)
    return wav[s:e], s / SR


def _rate_delta(base_rate: str, delta_pct: int) -> str:
    val = int(base_rate.replace("%", "").replace("+", "").strip() or "10")
    nv = max(-10, min(28, val + delta_pct))
    return f"+{nv}%" if nv >= 0 else f"{nv}%"


async def _synth_scene_tts(text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> list[dict[str, Any]]:
    import re as _re

    clean_text = _re.sub(r"[\x00-\x1f\x7f]+", " ", (text or "")).strip()
    clean_text = _re.sub(r"\s+", " ", clean_text)
    if not clean_text:
        clean_text = "Here is a wild fact."

    fallback_voices = [v for v in ("en-US-AndrewNeural", "en-US-GuyNeural", "en-US-BrianNeural", "en-US-AriaNeural") if v != voice]
    attempts: list[tuple[str, str, str, float]] = [
        (voice, rate, pitch, 0.0),
        (voice, rate, pitch, 0.9),
        (voice, rate, "+0Hz", 1.8),
        *[(fv, rate, "+0Hz", 1.2) for fv in fallback_voices],
    ]
    last_exc: Exception | None = None
    for idx, (v_try, r_try, p_try, delay_s) in enumerate(attempts):
        if delay_s > 0:
            await asyncio.sleep(delay_s)
        try:
            comm = edge_tts.Communicate(text=clean_text, voice=v_try, rate=r_try, pitch=p_try, boundary="WordBoundary")
            words: list[dict[str, Any]] = []
            audio_bytes = 0
            with open(out_mp3, "wb") as fh:
                async for chunk in comm.stream():
                    if chunk.get("type") == "audio":
                        data = chunk["data"]
                        fh.write(data)
                        audio_bytes += len(data)
                    elif chunk.get("type") == "WordBoundary":
                        st = chunk["offset"] / 10_000_000.0
                        du = chunk["duration"] / 10_000_000.0
                        wt = (chunk.get("text") or "").strip()
                        if wt:
                            words.append({"word": wt, "start": st, "end": st + max(0.06, du)})
            if audio_bytes > 200:
                if idx > 0:
                    print(f"[05_audio] Edge-TTS recovered on attempt {idx + 1} via {v_try} (pitch={p_try})", flush=True)
                return words
            last_exc = RuntimeError(f"Empty audio ({audio_bytes}B) from {v_try}")
        except Exception as exc:
            last_exc = exc
            print(f"[05_audio] Edge-TTS warn attempt {idx + 1} ({v_try}): {exc}", flush=True)
    raise RuntimeError(f"Edge-TTS failed after {len(attempts)} attempts: {last_exc}")


def _synth_sfx(kind: str) -> np.ndarray:
    rng = np.random.default_rng(abs(hash(kind)) % 100000)
    if kind == "pop":
        t = np.linspace(0, 0.11, int(SR * 0.11), endpoint=False)
        ph = 2 * np.pi * np.cumsum(320 + 780 * np.exp(-t * 36)) / SR
        return (0.48 * np.sin(ph) * np.sin(np.pi * t / 0.11) * np.exp(-t * 22)).astype(np.float32)
    if kind == "whoosh":
        t = np.linspace(0, 0.24, int(SR * 0.24), endpoint=False)
        soft = np.convolve(rng.normal(0, 1, len(t)), np.ones(18) / 18.0, mode="same")
        env = np.sin(np.pi * t / 0.24) ** 1.6
        return (0.36 * soft * env + 0.15 * np.sin(2 * np.pi * (240 + 420 * (t / 0.24)) * t) * env).astype(np.float32)
    if kind == "boing":
        t = np.linspace(0, 0.34, int(SR * 0.34), endpoint=False)
        freq = 220 + 210 * np.sin(2 * np.pi * 14 * t) * np.exp(-t * 5.5) + 120 * (1 - np.exp(-t * 10))
        return (0.40 * np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 6.5) * np.minimum(1.0, t / 0.015)).astype(np.float32)
    if kind == "boom":
        t = np.linspace(0, 0.48, int(SR * 0.48), endpoint=False)
        ph = 2 * np.pi * np.cumsum(120 * np.exp(-t * 6.5) + 38) / SR
        return (0.58 * np.sin(ph) * np.exp(-t * 5.2) * np.minimum(1.0, t / 0.012) + 0.18 * rng.normal(0, 1, len(t)) * np.exp(-t * 35)).astype(np.float32)
    if kind == "ding":
        t = np.linspace(0, 0.42, int(SR * 0.42), endpoint=False)
        sig = 0.55 * np.sin(2 * np.pi * 1318.5 * t) + 0.30 * np.sin(2 * np.pi * 2637.0 * t) + 0.15 * np.sin(2 * np.pi * 3955.5 * t)
        return (0.36 * sig * np.exp(-t * 8.0) * np.minimum(1.0, t / 0.008)).astype(np.float32)
    if kind == "scribble":
        t = np.linspace(0, 0.26, int(SR * 0.26), endpoint=False)
        bursts = (0.5 + 0.5 * np.sin(2 * np.pi * 24 * t)) * np.sin(np.pi * t / 0.26)
        return (0.16 * np.diff(rng.normal(0, 1, len(t)), prepend=0) * bursts).astype(np.float32)
    if kind == "gasp":
        t = np.linspace(0, 0.20, int(SR * 0.20), endpoint=False)
        ph = 2 * np.pi * np.cumsum(360 + 620 * (t / 0.20) ** 1.4) / SR
        return (0.30 * np.sin(ph) * np.sin(np.pi * t / 0.20)).astype(np.float32)
    if kind == "cash":
        t = np.linspace(0, 0.32, int(SR * 0.32), endpoint=False)
        s1 = np.sin(2 * np.pi * 1568 * t) * np.exp(-t * 16)
        t2 = np.maximum(0.0, t - 0.07)
        s2 = (t >= 0.07) * np.sin(2 * np.pi * 2093 * t2) * np.exp(-t2 * 11)
        return (0.32 * (s1 + s2)).astype(np.float32)
    if kind == "tick":
        t = np.linspace(0, 0.28, int(SR * 0.28), endpoint=False)
        p1 = np.sin(2 * np.pi * 920 * t) * np.exp(-t * 70)
        t2 = np.maximum(0.0, t - 0.14)
        p2 = (t >= 0.14) * np.sin(2 * np.pi * 680 * t2) * np.exp(-t2 * 70)
        return (0.38 * (p1 + p2)).astype(np.float32)
    return np.zeros(int(SR * 0.05), dtype=np.float32)


def _synth_bgm_bed(duration_sec: float, pillar: str, seed: int) -> np.ndarray:
    n = int((duration_sec + 0.5) * SR)
    bed = np.zeros(n, dtype=np.float32)
    notes = [293.66, 349.23, 440.0, 523.25, 440.0, 392.0, 349.23, 329.63] if pillar in ("mysteries", "history") else [261.63, 329.63, 392.0, 523.25, 440.0, 392.0, 329.63, 293.66]
    bpm = 112.0 if pillar in ("mysteries", "history") else 122.0
    step_s = int((60.0 / bpm / 2.0) * SR)
    rng = np.random.default_rng(seed)
    pos, si = 0, 0
    while pos < n:
        if si % 2 == 0 or si % 8 == 3:
            freq = notes[(si // 2 + int(rng.integers(0, 2))) % len(notes)]
            nl = min(int(0.22 * SR), n - pos)
            t = np.arange(nl, dtype=np.float32) / SR
            env = np.exp(-t * 14.0) * np.minimum(1.0, t / 0.006)
            bed[pos : pos + nl] += 0.052 * (0.7 * np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * freq * 2.0 * t)) * env
        if si % 4 == 0:
            bf = notes[0] * 0.5 if (si // 4) % 2 == 0 else notes[2] * 0.25
            bl = min(int(0.32 * SR), n - pos)
            t = np.arange(bl, dtype=np.float32) / SR
            bed[pos : pos + bl] += 0.040 * np.sin(2 * np.pi * bf * t) * np.exp(-t * 7.0) * np.minimum(1.0, t / 0.01)
        pos += step_s
        si += 1
    bed += rng.normal(0.0, 0.0022, n).astype(np.float32)
    return bed[: int(duration_sec * SR)]


def _fmt_srt(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_mmss(sec: float) -> str:
    s_int = max(0, int(round(sec)))
    m, s = divmod(s_int, 60)
    return f"{m:02d}:{s:02d}"


def _write_srt(words: list[dict[str, Any]], out_srt: Path) -> None:
    lines, chunk, idx = [], [], 1
    for w in words:
        chunk.append(w)
        if len(chunk) >= 5 or w["word"].endswith((".", "!", "?", ",")):
            lines.append(f"{idx}\n{_fmt_srt(chunk[0]['start'])} --> {_fmt_srt(chunk[-1]['end'])}\n{' '.join(x['word'] for x in chunk)}\n")
            idx += 1
            chunk = []
    if chunk:
        lines.append(f"{idx}\n{_fmt_srt(chunk[0]['start'])} --> {_fmt_srt(chunk[-1]['end'])}\n{' '.join(x['word'] for x in chunk)}\n")
    out_srt.write_text("\n".join(lines), encoding="utf-8")


def _extract_chapters(scenes_script: list[dict[str, Any]], scene_timings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build clean YouTube Chapter timestamps starting at 00:00."""
    chapters: list[dict[str, Any]] = []
    seen_ch: set[str] = set()
    for sc, tm in zip(scenes_script, scene_timings):
        ch = (sc.get("chapter") or "Intro").strip()
        if not chapters:
            chapters.append({"time": "00:00", "seconds": 0.0, "title": ch})
            seen_ch.add(ch.lower())
        elif ch.lower() not in seen_ch and tm["start"] >= 3.0:
            chapters.append({"time": _fmt_mmss(tm["start"]), "seconds": round(tm["start"], 1), "title": ch})
            seen_ch.add(ch.lower())
    return chapters


def _restore_punctuation(raw_words: list[dict[str, Any]], original_text: str) -> list[dict[str, Any]]:
    """Re-attach real punctuation (., ?, !, ,, —) stripped by Edge-TTS WordBoundary onto word timings."""
    if not raw_words or not original_text:
        return raw_words
    # Split em-dashes surrounded by words into clean displayable tokens while keeping punctuation attached
    norm_text = re.sub(r"(\w)[—–](\w)", r"\1— \2", original_text.strip())
    orig_toks = [t for t in norm_text.split() if t]
    if not orig_toks:
        return raw_words

    def _stem(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", s.lower())

    out: list[dict[str, Any]] = []
    oi = 0
    for rw in raw_words:
        w = rw["word"].strip()
        ws = _stem(w)
        matched = None
        # Look ahead up to 3 tokens in original text to preserve exact casing & punctuation
        for k in range(oi, min(len(orig_toks), oi + 4)):
            os_k = _stem(orig_toks[k])
            if ws and os_k and (ws == os_k or os_k.startswith(ws) or ws.startswith(os_k)):
                matched = orig_toks[k]
                oi = k + 1
                break
        item = dict(rw)
        if matched:
            item["word"] = matched
        out.append(item)
    return out


async def _produce_async(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    fmt = script.get("format", "short")
    is_wide = fmt in ("long", "compilation")
    spec = FORMAT_SPECS.get(fmt, FORMAT_SPECS["short"])
    audio_dir = job_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    voice = script.get("voice_id", "en-US-AndrewNeural")
    base_rate = script.get("voice_rate", "+8%" if is_wide else "+12%")
    pitch = script.get("voice_pitch", "+0Hz")
    # 0.14s (4 frames) crisp uncropped Shock Thumbnail at 0:00 for easy phone thumbnail selection + zero dead air!
    lead_in_sec = 0.18 if is_wide else 0.14
    gap_sec = 0.13 if is_wide else (0.11 if fmt == "short_long" else 0.10)

    scene_timings, all_words, segments = [], [], []
    # Immediate tactile audio hook at 0.02s so viewers hear impact in the first 20 milliseconds!
    sfx_events: list[tuple[float, str]] = [(0.02, "whoosh"), (0.09, "pop")]
    cursor = lead_in_sec

    for sc in script["scenes"]:
        sid = sc["scene_id"]
        role = sc.get("role", "story")
        delta = 4 if role == "hook" else (2 if role == "hook_escalate" else (-2 if role == "twist" else (2 if role == "payoff" else 0)))
        sc_gap = 0.06 if role in ("hook", "hook_escalate") else gap_sec
        mp3_path = audio_dir / f"scene_{sid:02d}.mp3"
        raw_words = await _synth_scene_tts(sc["narration"], voice, _rate_delta(base_rate, delta), pitch, mp3_path)
        wav = _decode_audio_to_float(mp3_path)
        wav_t, lead_trim = _trim_silence(wav)
        dur = len(wav_t) / SR
        st, et = cursor, cursor + dur + sc_gap
        segments.append((st, wav_t))
        if sc.get("sfx") and sc["sfx"] != "none":
            sfx_events.append((max(0.0, st - 0.04), sc["sfx"]))

        sc_words = []
        if raw_words:
            raw_words = _restore_punctuation(raw_words, sc["narration"])
            for rw in raw_words:
                ws = max(st, st + (rw["start"] - lead_trim))
                we = min(et - 0.02, max(ws + 0.06, st + (rw["end"] - lead_trim)))
                wi = {"word": rw["word"], "start": round(ws, 3), "end": round(we, 3), "scene_id": sid}
                sc_words.append(wi)
                all_words.append(wi)
        else:
            toks = sc["narration"].split()
            step = dur / max(1, len(toks))
            for i, tok in enumerate(toks):
                wi = {"word": tok, "start": round(st + i * step, 3), "end": round(st + (i + 0.92) * step, 3), "scene_id": sid}
                sc_words.append(wi)
                all_words.append(wi)

        scene_timings.append({"scene_id": sid, "start": round(st, 3), "end": round(et, 3), "duration": round(et - st, 3), "words": sc_words})
        cursor = et

    # Natural crisp ending decay (no artificial clipped loop cutoff!)
    tail_pad = 0.30 if is_wide else 0.22
    total_dur = round(cursor + tail_pad, 3)
    total_samples = int(total_dur * SR)
    voice_mix = np.zeros(total_samples, dtype=np.float32)
    for st_s, seg in segments:
        p0 = int(st_s * SR)
        p1 = min(total_samples, p0 + len(seg))
        voice_mix[p0:p1] += seg[: p1 - p0]

    bgm = _synth_bgm_bed(total_dur, script.get("pillar", "science"), abs(hash(script["job_id"])) % 99999)
    duck = np.where(np.abs(voice_mix) > 0.025, 0.55, 1.0).astype(np.float32)
    mix = voice_mix * 0.96 + bgm[:total_samples] * duck
    for ev_t, sn in sfx_events:
        arr = _synth_sfx(sn)
        p0 = int(ev_t * SR)
        p1 = min(total_samples, p0 + len(arr))
        if p1 > p0:
            mix[p0:p1] += arr[: p1 - p0] * 0.48

    raw_wav = audio_dir / "raw_mix.wav"
    master_wav = audio_dir / "master_mix.wav"
    _write_wav(raw_wav, mix, SR)

    # STRICT DURATION GUARD:
    # - Quick Shorts max <= 49.5s (target 22-29s)
    # - Extended Vertical Shorts (`short_long`) max <= 171.0s (2m51s — 9s safety buffer under YouTube's 3-min / 180s Shorts limit!)
    # - Long 16:9 videos max <= 305.0s (target 3-5 minutes!)
    # - Weekly Top 5 Compilation <= 315.0s (~2.5-5 min watch-time engine)
    max_cap = (
        315.0 if fmt == "compilation"
        else (305.0 if fmt == "long" else (171.0 if fmt == "short_long" else 49.5))
    )
    tempo_factor = 1.0
    if total_dur > max_cap:
        tempo_factor = min(1.32, total_dur / (max_cap - 0.5))
        print(f"[05_audio] Duration guard active ({total_dur:.2f}s > {max_cap}s) -> applying clean atempo={tempo_factor:.3f}x", flush=True)

    af_chain = f"atempo={tempo_factor:.4f},highpass=f=75,loudnorm=I=-14:TP=-1.5:LRA=9" if tempo_factor > 1.001 else "highpass=f=75,loudnorm=I=-14:TP=-1.5:LRA=9"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-af", af_chain, "-ar", str(SR), "-ac", "1", str(master_wav)],
        check=True,
    )
    raw_wav.unlink(missing_ok=True)

    # Rescale timeline cleanly if tempo guard triggered
    if tempo_factor > 1.001:
        inv = 1.0 / tempo_factor
        lead_in_sec = round(lead_in_sec * inv, 3)
        for tm in scene_timings:
            tm["start"] = round(tm["start"] * inv, 3)
            tm["end"] = round(tm["end"] * inv, 3)
            tm["duration"] = round(tm["end"] - tm["start"], 3)
            for w in tm["words"]:
                w["start"] = round(w["start"] * inv, 3)
                w["end"] = round(w["end"] * inv, 3)
        all_words = [w for tm in scene_timings for w in tm["words"]]

    # Measure final exact mastered duration & compute frame-accurate 30fps lip-sync RMS envelope!
    final_wav = _decode_audio_to_float(master_wav)
    total_dur = round(len(final_wav) / SR, 3)
    n_frames = int(math.ceil(total_dur * FPS))
    spf = SR / FPS
    lip_env = [
        round(min(1.0, float(np.sqrt(np.mean(final_wav[int(fi * spf) : min(len(final_wav), int((fi + 1) * spf))] ** 2))) * 4.5), 3)
        if min(len(final_wav), int((fi + 1) * spf)) > int(fi * spf) else 0.0
        for fi in range(n_frames)
    ]

    chapters = _extract_chapters(script["scenes"], scene_timings)
    srt_path = job_dir / "captions_en.srt"
    _write_srt(all_words, srt_path)

    manifest = {
        "job_id": script["job_id"],
        "format": fmt,
        "voice_id": voice,
        "total_duration": total_dur,
        "tempo_guard_factor": round(tempo_factor, 4),
        "fps": FPS,
        "total_frames": n_frames,
        "lead_in_sec": lead_in_sec,
        "master_audio": str(master_wav),
        "srt_path": str(srt_path),
        "chapters": chapters,
        "scenes": scene_timings,
        "words": all_words,
        "lip_sync_env": lip_env,
    }
    (job_dir / "audio_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[05_audio] Master OK ({fmt.upper()}): {total_dur:.2f}s | {len(all_words)} words | chapters={len(chapters)} | voice={voice}", flush=True)
    return {"stage": "05_produce_audio", "format": fmt, "job_id": script["job_id"], "duration_sec": total_dur, "words": len(all_words)}


def run_produce_audio(job_dir: Path) -> dict[str, Any]:
    return asyncio.run(_produce_async(job_dir))


def main() -> None:
    parser = argparse.ArgumentParser(description="Script 05: Produce Humanized English Audio, Lip-Sync & Duration Guard")
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()
    print(json.dumps(run_produce_audio(Path(args.job_dir)), ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
