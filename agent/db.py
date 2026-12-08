"""SQLite storage: ideas, videos, posts, metrics, costs, insights."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import PATHS, current_channel

SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    title TEXT NOT NULL,
    subject TEXT NOT NULL,          -- company / product the idea is about
    angle TEXT NOT NULL,            -- the point of view / takeaway
    format TEXT NOT NULL,
    hook_style TEXT NOT NULL,
    why_now TEXT,
    status TEXT NOT NULL DEFAULT 'new'   -- new | used | discarded
);
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    idea_id INTEGER,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,           -- producing | pending_review | approved | rejected | failed | published
    subject TEXT, format TEXT, hook_style TEXT,
    title TEXT,
    hook TEXT,
    script_text TEXT,
    script_json TEXT,
    metadata_json TEXT,
    duration REAL,
    word_count INTEGER,
    folder TEXT,
    error TEXT,
    reject_reason TEXT,
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    platform TEXT NOT NULL,         -- youtube | instagram
    platform_video_id TEXT,
    url TEXT,
    scheduled_for TEXT,
    posted_at TEXT,
    title TEXT,
    tags TEXT,
    status TEXT NOT NULL,           -- scheduled | posted | failed
    error TEXT
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER,
    avg_view_seconds REAL, avg_view_pct REAL, followers_gained INTEGER
);
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    service TEXT NOT NULL,
    units REAL, unit_label TEXT,
    usd REAL NOT NULL,
    video_id TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS insights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    text TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS stock_usage (
    provider TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    video_id TEXT,
    used_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clip_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign TEXT NOT NULL,
    ref TEXT NOT NULL,              -- original file name or URL
    path TEXT NOT NULL,             -- local copy
    added_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new'   -- new | done | failed
);
CREATE TABLE IF NOT EXISTS payouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    campaign TEXT,
    usd REAL NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    PATHS.ensure()
    conn = sqlite3.connect(PATHS.db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


_VIDEO_EXTRA_COLS = {"channel": "TEXT DEFAULT 'main'", "kind": "TEXT DEFAULT 'original'", "campaign": "TEXT", "source_id": "INTEGER",
                     "clip_start": "REAL", "clip_end": "REAL"}


_POST_EXTRA_COLS = {"account": "TEXT", "slot": "TEXT", "attempts": "INTEGER DEFAULT 0",
                    "mode": "TEXT", "updated_at": "TEXT"}


def _migrate(conn) -> None:
    for table, cols in (("videos", _VIDEO_EXTRA_COLS), ("posts", _POST_EXTRA_COLS),
                        ("ideas", {"channel": "TEXT DEFAULT 'main'"})):
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


# ---------- ideas ----------

def add_idea(title, subject, angle, fmt, hook_style, why_now="") -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO ideas(created_at,title,subject,angle,format,hook_style,why_now,channel) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (now_iso(), title, subject, angle, fmt, hook_style, why_now, current_channel()))
        return cur.lastrowid


def fresh_ideas() -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM ideas WHERE status='new' AND channel=? ORDER BY id",
                         (current_channel(),)).fetchall()


def set_idea_status(idea_id: int, status: str) -> None:
    with connect() as c:
        c.execute("UPDATE ideas SET status=? WHERE id=?", (status, idea_id))


def all_titles_and_subjects(limit: int = 300) -> list[sqlite3.Row]:
    """Past ideas and videos, newest first - used to avoid repeats."""
    with connect() as c:
        return c.execute(
            """SELECT title, subject, created_at, 'idea' AS kind FROM ideas WHERE channel=?
               UNION ALL
               SELECT title, subject, created_at, 'video' AS kind FROM videos
               WHERE title IS NOT NULL AND kind='original' AND channel=?
               ORDER BY created_at DESC LIMIT ?""", (current_channel(), current_channel(), limit)).fetchall()


# ---------- videos ----------

def create_video(video_id: str, idea) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO videos(id,idea_id,created_at,status,subject,format,hook_style,title,channel) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (video_id, idea["id"], now_iso(), "producing", idea["subject"], idea["format"],
             idea["hook_style"], idea["title"], current_channel()))


def update_video(video_id: str, **fields) -> None:
    if not fields:
        return
    for k, v in list(fields.items()):
        if isinstance(v, (dict, list)):
            fields[k] = json.dumps(v)
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE videos SET {cols} WHERE id=?", (*fields.values(), video_id))


def get_video(video_id: str):
    with connect() as c:
        return c.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()


def videos_with_status(status: str) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM videos WHERE status=? ORDER BY created_at", (status,)).fetchall()


def recent_scripts(limit: int = 100) -> list[str]:
    with connect() as c:
        rows = c.execute("SELECT script_text FROM videos WHERE script_text IS NOT NULL AND kind='original' "
                         "AND channel=? ORDER BY created_at DESC LIMIT ?", (current_channel(), limit)).fetchall()
        return [r["script_text"] for r in rows]


def recent_variants(limit: int = 12) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT format, hook_style FROM videos WHERE status!='failed' AND kind='original' "
                         "AND channel=? ORDER BY created_at DESC LIMIT ?", (current_channel(), limit)).fetchall()


def count_videos_today(prefix: str) -> int:
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM videos WHERE id LIKE ?", (prefix + "%",)).fetchone()[0]


# ---------- costs ----------

def add_cost(service: str, usd: float, units: float | None = None, unit_label: str = "",
             video_id: str | None = None, note: str = "") -> None:
    with connect() as c:
        c.execute("INSERT INTO costs(at,service,units,unit_label,usd,video_id,note) VALUES(?,?,?,?,?,?,?)",
                  (now_iso(), service, units, unit_label, round(usd, 5), video_id, note))


def costs_since(iso: str) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT service, SUM(usd) AS usd, SUM(units) AS units, unit_label "
                         "FROM costs WHERE at>=? GROUP BY service, unit_label", (iso,)).fetchall()


# ---------- insights / stock ----------

def active_insights(limit: int = 15) -> list[str]:
    with connect() as c:
        rows = c.execute("SELECT text FROM insights WHERE active=1 ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [r["text"] for r in rows]


def stock_used_recently(provider: str, days: int = 60) -> set[str]:
    with connect() as c:
        rows = c.execute("SELECT asset_id FROM stock_usage WHERE provider=? AND used_at>=datetime('now', ?)",
                         (provider, f"-{days} days")).fetchall()
        return {r["asset_id"] for r in rows}


def mark_stock_used(provider: str, asset_id: str, video_id: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO stock_usage(provider,asset_id,video_id,used_at) VALUES(?,?,?,datetime('now'))",
                  (provider, asset_id, video_id))


# ---------- key/value (small state like telegram edit mode) ----------

def kv_get(key: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None


def kv_set(key: str, value: str | None) -> None:
    with connect() as c:
        if value is None:
            c.execute("DELETE FROM kv WHERE key=?", (key,))
        else:
            c.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, value))


# ---------- clipping ----------

def add_clip_source(campaign: str, ref: str, path: str) -> int:
    with connect() as c:
        row = c.execute("SELECT id FROM clip_sources WHERE campaign=? AND ref=?", (campaign, ref)).fetchone()
        if row:
            return row["id"]
        return c.execute("INSERT INTO clip_sources(campaign,ref,path,added_at) VALUES(?,?,?,?)",
                         (campaign, ref, path, now_iso())).lastrowid


def get_clip_source(source_id: int):
    with connect() as c:
        return c.execute("SELECT * FROM clip_sources WHERE id=?", (source_id,)).fetchone()


def set_clip_source_status(source_id: int, status: str) -> None:
    with connect() as c:
        c.execute("UPDATE clip_sources SET status=? WHERE id=?", (status, source_id))


def clipped_ranges(source_id: int) -> list[tuple[float, float]]:
    with connect() as c:
        rows = c.execute("SELECT clip_start, clip_end FROM videos WHERE source_id=? AND status!='failed'",
                         (source_id,)).fetchall()
        return [(r["clip_start"], r["clip_end"]) for r in rows]


def create_clip_video(video_id: str, campaign: str, source_id: int, start: float, end: float, title: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO videos(id,created_at,status,kind,campaign,source_id,clip_start,clip_end,subject,title) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (video_id, now_iso(), "producing", "clip", campaign, source_id, start, end, campaign, title))


def add_payout(usd: float, campaign: str | None = None, note: str = "") -> None:
    with connect() as c:
        c.execute("INSERT INTO payouts(at,campaign,usd,note) VALUES(?,?,?,?)", (now_iso(), campaign, usd, note))


def payouts_since(iso: str) -> float:
    with connect() as c:
        return c.execute("SELECT COALESCE(SUM(usd),0) FROM payouts WHERE at>=?", (iso,)).fetchone()[0]


# ---------- posts (publishing) ----------
# status: posting | posted | failed | waiting_manual | skipped

def create_post(video_id: str, platform: str, account: str, slot: str, mode: str, title: str,
                tags: str = "") -> int:
    with connect() as c:
        return c.execute(
            "INSERT INTO posts(video_id,platform,account,slot,mode,scheduled_for,title,tags,status,attempts,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (video_id, platform, account, slot, mode, slot, title, tags, "posting", 1, now_iso())).lastrowid


def update_post(post_id: int, **fields) -> None:
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE posts SET {cols} WHERE id=?", (*fields.values(), post_id))


def get_post(post_id: int):
    with connect() as c:
        return c.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()


def posts_for_slot(account: str, platform: str, slot: str) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM posts WHERE account=? AND platform=? AND slot=? ORDER BY id",
                         (account, platform, slot)).fetchall()


def posts_for_video(video_id: str) -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM posts WHERE video_id=? ORDER BY id", (video_id,)).fetchall()


def approved_videos() -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT * FROM videos WHERE status='approved' ORDER BY reviewed_at, created_at").fetchall()
