"""Posting schedule: approved videos -> YouTube / Instagram, per account, at the configured times.

Run every ~10 minutes by cron (`main.py publish`). Each (account, platform, post time) slot is used at
most once per day. Failures are retried in later runs, up to publishing.max_attempts, then you get an alert.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import db, notify
from .config import PATHS, Config, load_config
from .log import get_logger
from .retry import PermanentError

log = get_logger(__name__)
PLATFORMS = ("youtube", "instagram")
ACTIVE = ("posted", "posting", "waiting_manual", "skipped")


# ---------------- targets ----------------

def account_cfg(account: str) -> Config:
    accts = load_config().publishing.accounts
    if account not in accts:
        raise PermanentError(f"Account '{account}' is not in publishing.accounts in config.yaml")
    return Config(accts[account])


def targets(row) -> tuple[str, list[str]]:
    """Which account and platforms a video should be posted to."""
    if (row["kind"] or "original") == "clip":
        from .clipping import campaign
        camp = campaign(row["campaign"])
        account = camp.get("account", "streams")
        wanted = list(camp.get("platforms", PLATFORMS))
    else:
        account, wanted = (row["channel"] if "channel" in row.keys() and row["channel"] else "main"), list(PLATFORMS)
    acfg = account_cfg(account)
    return account, [p for p in wanted if Config(acfg.get(p, {})).get("enabled")]


def load_meta(row) -> tuple[Path, dict]:
    folder = Path(row["folder"])
    return folder, json.loads((folder / "metadata.json").read_text())


# ---------------- schedule ----------------

def due_slots(now_utc: datetime | None = None) -> list[tuple[str, str, Config, str]]:
    cfg = load_config().publishing
    tz = ZoneInfo(cfg.timezone)
    now = (now_utc or datetime.now(timezone.utc)).astimezone(tz)
    window = timedelta(hours=float(cfg.get("window_hours", 3)))
    out = []
    for account, acfg in cfg.accounts.items():
        for platform in PLATFORMS:
            pcfg = Config(acfg.get(platform) or {})
            if not pcfg.get("enabled"):
                continue
            for t in list(pcfg.post_times)[: int(pcfg.posts_per_day)]:
                h, m = (int(x) for x in t.split(":"))
                slot_dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
                if slot_dt <= now < slot_dt + window:
                    out.append((account, platform, pcfg, f"{slot_dt:%Y-%m-%d %H:%M}"))
    return out


def _stale(row) -> bool:
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(row["updated_at"]) > timedelta(minutes=60)
    except (TypeError, ValueError):
        return True


def next_video(account: str, platform: str):
    for row in db.approved_videos():
        acct, plats = targets(row)
        if acct != account or platform not in plats:
            continue
        rows = [r for r in db.posts_for_video(row["id"]) if r["platform"] == platform]
        if any(r["status"] in ACTIVE for r in rows):
            continue
        return row
    return None


def run(now_utc: datetime | None = None) -> int:
    """Post everything that is due. Returns number of posts made/started."""
    max_attempts = int(load_config().publishing.get("max_attempts", 3))
    done = 0
    for account, platform, pcfg, slot in due_slots(now_utc):
        rows = db.posts_for_slot(account, platform, slot)
        for r in rows:  # a crashed run can leave a row stuck in 'posting'
            if r["status"] == "posting" and _stale(r):
                db.update_post(r["id"], status="failed", error="interrupted")
        rows = db.posts_for_slot(account, platform, slot)
        if any(r["status"] in ("posted", "posting", "waiting_manual") for r in rows):
            continue
        retry_row = rows[-1] if rows and rows[-1]["status"] == "failed" else None
        if retry_row and retry_row["attempts"] >= max_attempts:
            continue
        video = db.get_video(retry_row["video_id"]) if retry_row else next_video(account, platform)
        if not video or video["status"] != "approved":
            continue
        post(video, platform, account, slot, pcfg, retry_row)
        done += 1
    return done


# ---------------- posting ----------------

def post(video, platform: str, account: str, slot: str, pcfg: Config, retry_row=None) -> None:
    from . import instagram, youtube

    folder, meta = load_meta(video)
    mode = pcfg.get("mode", "api")
    title = meta["youtube"]["title"]
    max_attempts = int(load_config().publishing.get("max_attempts", 3))
    if retry_row:
        post_id = retry_row["id"]
        db.update_post(post_id, status="posting", attempts=(retry_row["attempts"] or 0) + 1, error=None)
        attempts = (retry_row["attempts"] or 0) + 1
    else:
        post_id = db.create_post(video["id"], platform, account, slot, mode, title,
                                 ",".join(meta["youtube"].get("tags", [])))
        attempts = 1

    if mode == "manual":
        db.update_post(post_id, status="waiting_manual")
        notify.send_manual_post(post_id, platform, account, folder / "video.mp4", meta)
        log.info("Manual %s post for %s sent to Telegram (post %s)", platform, video["id"], post_id)
        return

    try:
        if platform == "youtube":
            res = youtube.upload(account, folder / "video.mp4", meta, privacy=pcfg.get("privacy", "public"))
            if res["privacy"] != pcfg.get("privacy", "public"):
                notify.alert(f"YouTube kept {video['id']} as '{res['privacy']}'. Until Google's audit is approved, "
                             f"API uploads stay private - set youtube mode: manual (docs/PHASE3_SETUP.md).")
            if res.get("note"):
                notify.send_text(f"ℹ️ {video['id']}: {res['note']}")
        else:
            ai = bool(meta["youtube"].get("contains_synthetic_media"))
            res = instagram.publish_reel(account, folder / "video.mp4", folder / "cover.jpg",
                                         meta["instagram"]["caption"], ai_label=ai)
        mark_posted(post_id, res["id"], res["url"])
    except PermanentError as e:
        db.update_post(post_id, status="skipped", error=str(e)[:1000])
        notify.alert(f"Could not post {video['id']} to {platform} ({account}): {e}")
    except Exception as e:  # noqa: BLE001
        log.exception("Posting %s to %s failed", video["id"], platform)
        final = attempts >= max_attempts
        db.update_post(post_id, status="skipped" if final else "failed", error=str(e)[:1000])
        if final:
            notify.alert(f"Gave up posting {video['id']} to {platform} ({account}) after {attempts} tries: "
                         f"{str(e)[:300]}")


def mark_posted(post_id: int, platform_id: str | None, url: str) -> None:
    p = db.get_post(post_id)
    db.update_post(post_id, status="posted", platform_video_id=platform_id, url=url, posted_at=db.now_iso(),
                   error=None)
    video = db.get_video(p["video_id"])
    log.info("Posted %s to %s (%s): %s", p["video_id"], p["platform"], p["account"], url)
    notify.send_text(f"📤 Posted {p['video_id']} to {p['platform']} ({p['account']}): {url}")
    if (video["kind"] or "") == "clip":
        from .clipping import campaign, source_type
        if source_type(campaign(video["campaign"])) == "campaign":
            _submission_reminder(video, p["platform"], url)
    finalize(p["video_id"])


def _submission_reminder(video, platform: str, url: str) -> None:
    from .clipping import campaign
    camp = campaign(video["campaign"])
    notify.send_text(f"🔗 SUBMIT NOW to Content Rewards - '{camp.name}' ({platform})\n"
                     f"Deadline: within {camp.get('submit_window_minutes', 30)} minutes of posting.\n{url}")


def finalize(video_id: str) -> None:
    """When a video is on all its platforms, move it to data/published."""
    row = db.get_video(video_id)
    _account, plats = targets(row)
    posts = db.posts_for_video(video_id)
    done = {p["platform"] for p in posts if p["status"] in ("posted", "skipped")}
    if set(plats) <= done:
        src = Path(row["folder"])
        dest = PATHS.published / video_id
        if src.exists() and src != dest:
            shutil.move(str(src), dest)
        db.update_video(video_id, status="published", folder=str(dest))


def auto_approve_if_enabled(video_id: str) -> bool:
    if not load_config().publishing.get("auto_publish"):
        return False
    from .pipeline import move_video
    dest = move_video(video_id, "approved")
    db.update_video(video_id, status="approved", folder=str(dest), reviewed_at=db.now_iso())
    notify.send_text(f"🤖 Auto-publish is on: {video_id} was approved automatically.")
    return True


def publish_now(video_id: str, platform: str) -> None:
    """Post one approved video right away (for testing), ignoring the schedule."""
    row = db.get_video(video_id)
    if not row or row["status"] != "approved":
        raise PermanentError(f"{video_id} must be approved first (status is {row['status'] if row else 'missing'})")
    account, plats = targets(row)
    if platform not in plats:
        raise PermanentError(f"{platform} is not enabled for account '{account}'")
    pcfg = Config(account_cfg(account)[platform])
    post(row, platform, account, f"now {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}", pcfg)
