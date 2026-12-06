"""Shared SQLite + Git-Synced JSON Store for StickMind Facts.

Tracks:
  - `items`: Scraped articles/facts with 3-layer anti-duplication + Topic Viral Evaluation Score (0..100)
  - `videos`: End-to-end job records with Viral QC Score, CTR/Retention tier forecast, and YouTube upload state
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from config.settings import DB_PATH, REGISTRY_ITEMS_JSON, REGISTRY_VIDEOS_JSON, TOPIC_EVAL_JSON

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "for", "from", "by",
    "with", "about", "that", "this", "is", "are", "was", "were", "be", "why", "how",
    "what", "when", "where", "who", "actually", "really", "secret", "mystery", "facts",
    "fact", "weird", "crazy", "true", "story", "stories", "people", "world", "never",
    "you", "your", "they", "their", "did", "know", "vì", "sao", "tại", "bí", "ẩn",
    "sự", "thật", "những", "của", "trong", "trên", "một", "các", "và", "về",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text: str, max_len: int = 44) -> str:
    s = re.sub(r"[^a-zA-Z0-9\s-]", "", text.lower())
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return (s[:max_len].strip("-")) or "fact"


def fingerprint(text: str) -> str:
    tokens = [w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in STOPWORDS]
    return "|".join(sorted(set(tokens))[:8])


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE,
            source TEXT NOT NULL,
            pillar TEXT NOT NULL,
            title TEXT NOT NULL,
            title_orig TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            url TEXT DEFAULT '',
            lang TEXT DEFAULT 'en',
            popularity INTEGER DEFAULT 0,
            viral_topic_score INTEGER DEFAULT -1,
            topic_verdict TEXT DEFAULT 'pending',
            topic_eval_json TEXT DEFAULT '',
            fingerprint TEXT DEFAULT '',
            status TEXT DEFAULT 'new',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS videos (
            job_id TEXT PRIMARY KEY,
            item_id INTEGER,
            format TEXT DEFAULT 'short',
            slot INTEGER DEFAULT 1,
            pillar TEXT NOT NULL,
            hook_id TEXT DEFAULT '',
            voice_id TEXT DEFAULT '',
            video_title TEXT DEFAULT '',
            youtube_video_id TEXT DEFAULT '',
            youtube_url TEXT DEFAULT '',
            publish_mode TEXT DEFAULT 'scheduled',
            scheduled_for TEXT DEFAULT '',
            topic_score INTEGER DEFAULT 0,
            viral_qc_score INTEGER DEFAULT 0,
            viral_tier TEXT DEFAULT '',
            duration_sec REAL DEFAULT 0.0,
            status TEXT DEFAULT 'planned',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    # Safe schema migration for existing DBs created before format/analytics columns existed
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "format" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN format TEXT DEFAULT 'short'")
    if "views" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN views INTEGER DEFAULT 0")
    if "likes" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN likes INTEGER DEFAULT 0")
    if "comments" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN comments INTEGER DEFAULT 0")
    if "last_synced_at" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN last_synced_at TEXT DEFAULT ''")
    conn.commit()
    return conn


def init_db() -> None:
    conn = get_conn()
    conn.close()


def _is_duplicate(conn: sqlite3.Connection, title: str, url: str, fp: str) -> tuple[bool, str]:
    if url:
        if conn.execute("SELECT id FROM items WHERE url = ? LIMIT 1", (url,)).fetchone():
            return True, "exact_url"
    if conn.execute("SELECT id FROM items WHERE slug = ? LIMIT 1", (slugify(title),)).fetchone():
        return True, "exact_slug"
    if fp and len(fp.split("|")) >= 3:
        if conn.execute("SELECT id FROM items WHERE fingerprint = ? LIMIT 1", (fp,)).fetchone():
            return True, "entity_fingerprint"
    low_t = title.lower().strip()
    for r in conn.execute("SELECT title FROM items ORDER BY id DESC LIMIT 800"):
        ex = (r["title"] or "").lower().strip()
        if ex and SequenceMatcher(None, low_t, ex).ratio() >= 0.76:
            return True, "fuzzy_title"
    return False, ""


def insert_item(
    *,
    source: str,
    pillar: str,
    title: str,
    summary: str = "",
    url: str = "",
    title_orig: str = "",
    lang: str = "en",
    popularity: int = 0,
) -> tuple[bool, int | str]:
    init_db()
    clean_title = re.sub(r"\s+", " ", title).strip()
    if len(clean_title) < 12:
        return False, "too_short"
    fp = fingerprint(clean_title + " " + title_orig)
    conn = get_conn()
    try:
        dup, reason = _is_duplicate(conn, clean_title, url.strip(), fp)
        if dup:
            return False, reason
        ts = now_iso()
        cur = conn.execute(
            """
            INSERT INTO items (
                slug, source, pillar, title, title_orig, summary, url, lang,
                popularity, fingerprint, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
            """,
            (slugify(clean_title), source, pillar, clean_title, title_orig.strip(), summary.strip()[:1200], url.strip(), lang, int(popularity), fp, ts, ts),
        )
        conn.commit()
        return True, int(cur.lastrowid)
    finally:
        conn.close()


def fetch_unevaluated_items(pillar: str | None = None, limit: int = 12) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        if pillar:
            rows = conn.execute(
                """
                SELECT * FROM items
                WHERE status = 'new' AND viral_topic_score < 0 AND pillar = ?
                ORDER BY popularity DESC, id ASC LIMIT ?
                """,
                (pillar, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM items
                WHERE status = 'new' AND viral_topic_score < 0
                ORDER BY popularity DESC, id ASC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_topic_evaluation(item_id: int, score: int, verdict: str, eval_payload: dict[str, Any]) -> None:
    conn = get_conn()
    try:
        new_status = "rejected" if verdict == "reject" else "approved"
        conn.execute(
            """
            UPDATE items
            SET viral_topic_score = ?, topic_verdict = ?, topic_eval_json = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (int(score), verdict, json.dumps(eval_payload, ensure_ascii=False), new_status, now_iso(), int(item_id)),
        )
        conn.commit()
    finally:
        conn.close()


def pick_best_approved_item(preferred_pillars: list[str], prefer_english_ratio: float = 0.65) -> dict[str, Any] | None:
    """Pick the highest viral-scored approved topic matching slot pillars (keeping ~65% EN / ~35% curated sheet mix)."""
    init_db()
    conn = get_conn()
    try:
        recent_src = [
            r["source"]
            for r in conn.execute(
                "SELECT i.source FROM videos v JOIN items i ON v.item_id = i.id ORDER BY v.created_at DESC LIMIT 10"
            ).fetchall()
        ]
        sheet_recent = sum(1 for s in recent_src if s == "khoahocfull_sheet")
        prefer_lang = "vi" if (recent_src and sheet_recent / max(1, len(recent_src)) < (1.0 - prefer_english_ratio)) else "en"

        for status_filter in ("approved", "new"):
            for pillar in preferred_pillars:
                row = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE status = ? AND pillar = ? AND lang = ?
                    ORDER BY viral_topic_score DESC, popularity DESC, id ASC LIMIT 1
                    """,
                    (status_filter, pillar, prefer_lang),
                ).fetchone()
                if row:
                    return dict(row)
                row = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE status = ? AND pillar = ?
                    ORDER BY viral_topic_score DESC, popularity DESC, id ASC LIMIT 1
                    """,
                    (status_filter, pillar),
                ).fetchone()
                if row:
                    return dict(row)

        row = conn.execute(
            """
            SELECT * FROM items
            WHERE status IN ('approved', 'new')
            ORDER BY viral_topic_score DESC, popularity DESC, id ASC LIMIT 1
            """
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_recent_hooks_and_voices(limit: int = 6) -> tuple[list[str], list[str]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT hook_id, voice_id FROM videos ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [r["hook_id"] for r in rows if r["hook_id"]], [r["voice_id"] for r in rows if r["voice_id"]]
    finally:
        conn.close()


def mark_item_status(item_id: int, status: str) -> None:
    conn = get_conn()
    try:
        conn.execute("UPDATE items SET status = ?, updated_at = ? WHERE id = ?", (status, now_iso(), int(item_id)))
        conn.commit()
    finally:
        conn.close()


def upsert_video_record(rec: dict[str, Any]) -> None:
    init_db()
    conn = get_conn()
    ts = now_iso()
    try:
        existing = conn.execute("SELECT * FROM videos WHERE job_id = ?", (rec["job_id"],)).fetchone()
        if existing:
            m = dict(existing)
            m.update({k: v for k, v in rec.items() if v is not None})
            conn.execute(
                """
                UPDATE videos SET
                    item_id=?, format=?, slot=?, pillar=?, hook_id=?, voice_id=?, video_title=?,
                    youtube_video_id=?, youtube_url=?, publish_mode=?, scheduled_for=?,
                    topic_score=?, viral_qc_score=?, viral_tier=?, duration_sec=?, status=?, updated_at=?
                WHERE job_id=?
                """,
                (
                    m.get("item_id"), m.get("format", "short"), m.get("slot", 1), m.get("pillar", "mysteries"),
                    m.get("hook_id", ""), m.get("voice_id", ""), m.get("video_title", ""),
                    m.get("youtube_video_id", ""), m.get("youtube_url", ""),
                    m.get("publish_mode", "scheduled"), m.get("scheduled_for", ""),
                    m.get("topic_score", 0), m.get("viral_qc_score", 0), m.get("viral_tier", ""),
                    m.get("duration_sec", 0.0), m.get("status", "planned"), ts, rec["job_id"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO videos (
                    job_id, item_id, format, slot, pillar, hook_id, voice_id, video_title,
                    youtube_video_id, youtube_url, publish_mode, scheduled_for,
                    topic_score, viral_qc_score, viral_tier, duration_sec, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["job_id"], rec.get("item_id"), rec.get("format", "short"), rec.get("slot", 1), rec.get("pillar", "mysteries"),
                    rec.get("hook_id", ""), rec.get("voice_id", ""), rec.get("video_title", ""),
                    rec.get("youtube_video_id", ""), rec.get("youtube_url", ""),
                    rec.get("publish_mode", "scheduled"), rec.get("scheduled_for", ""),
                    rec.get("topic_score", 0), rec.get("viral_qc_score", 0), rec.get("viral_tier", ""),
                    rec.get("duration_sec", 0.0), rec.get("status", "planned"), ts, ts,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def list_uploaded_videos(limit: int = 100) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM videos
            WHERE youtube_video_id IS NOT NULL AND youtube_video_id != ''
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def resolve_next_short_format(pending_offset: int = 0) -> str:
    """Alternate vertical Shorts cleanly: 2 quick Shorts -> 1 Extended Vertical Short (2m20-2m45s) -> 3 quick -> 1 Extended.

    Reads persisted uploaded vertical Shorts from SQLite so the 2/3 cadence holds across restarts & skipped slots.
    `pending_offset` allows batch (`--daily-full`) runs to plan multiple slots sequentially before upload.
    """
    init_db()
    conn = get_conn()
    try:
        total_ext = int(
            conn.execute(
                "SELECT COUNT(*) FROM videos WHERE status = 'uploaded' AND format = 'short_long'"
            ).fetchone()[0]
        )
        rows = conn.execute(
            """
            SELECT format FROM videos
            WHERE status = 'uploaded' AND format IN ('short', 'short_long')
            ORDER BY created_at DESC LIMIT 12
            """
        ).fetchall()
    finally:
        conn.close()

    since_last = 0
    for r in rows:
        if r["format"] == "short_long":
            break
        since_last += 1

    # Simulate pending batch steps if called from --daily-full
    for _ in range(max(0, pending_offset)):
        need_gap = 2 if (total_ext % 2 == 0) else 3
        if since_last >= need_gap:
            total_ext += 1
            since_last = 0
        else:
            since_last += 1

    need_gap = 2 if (total_ext % 2 == 0) else 3
    return "short_long" if since_last >= need_gap else "short"


def update_video_metrics(youtube_video_id: str, views: int, likes: int, comments: int) -> None:
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE videos
            SET views = ?, likes = ?, comments = ?, last_synced_at = ?
            WHERE youtube_video_id = ?
            """,
            (int(views), int(likes), int(comments), now_iso(), youtube_video_id),
        )
        conn.commit()
    finally:
        conn.close()


def count_ready_by_pillar() -> dict[str, dict[str, int]]:
    init_db()
    conn = get_conn()
    try:
        out: dict[str, dict[str, int]] = {}
        for r in conn.execute("SELECT pillar, status, COUNT(*) AS cnt FROM items GROUP BY pillar, status"):
            out.setdefault(r["pillar"], {})[r["status"]] = int(r["cnt"])
        return out
    finally:
        conn.close()


def export_git_registries() -> None:
    init_db()
    conn = get_conn()
    try:
        items = [
            dict(r)
            for r in conn.execute(
                "SELECT id, slug, source, pillar, title, lang, popularity, viral_topic_score, topic_verdict, status, updated_at "
                "FROM items ORDER BY viral_topic_score DESC, id DESC LIMIT 2500"
            ).fetchall()
        ]
        evals = [
            {
                "id": r["id"],
                "pillar": r["pillar"],
                "title": r["title"],
                "source": r["source"],
                "viral_topic_score": r["viral_topic_score"],
                "verdict": r["topic_verdict"],
                "details": json.loads(r["topic_eval_json"]) if r["topic_eval_json"] else {},
            }
            for r in conn.execute(
                "SELECT id, pillar, title, source, viral_topic_score, topic_verdict, topic_eval_json "
                "FROM items WHERE viral_topic_score >= 0 ORDER BY viral_topic_score DESC LIMIT 500"
            ).fetchall()
        ]
        videos = [dict(r) for r in conn.execute("SELECT * FROM videos ORDER BY created_at DESC LIMIT 2000").fetchall()]
        REGISTRY_ITEMS_JSON.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        TOPIC_EVAL_JSON.write_text(json.dumps(evals, ensure_ascii=False, indent=2), encoding="utf-8")
        REGISTRY_VIDEOS_JSON.write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        conn.close()
