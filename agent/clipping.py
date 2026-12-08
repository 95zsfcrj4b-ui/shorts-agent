"""Clipping: turn long videos into vertical shorts for the clip channels.

Each entry in `clipping.campaigns` (config.yaml) is a *clip source* with a `type`:
  campaign     - a paid clipping campaign (e.g. Content Rewards). Adds #ad, marks paid promotion,
                 and reminds you to submit the link.
  own_footage  - footage you recorded yourself (e.g. your own GTA 6 gameplay).
  licensed     - footage you have WRITTEN permission to use. `permission_note` must say who gave it.
and a `content` style:
  speech       - talking streams/interviews: Claude reads the transcript to pick moments.
  gameplay     - little or no talking: loudness peaks + Claude looking at frames pick moments.

Flow: source video -> transcript + loud moments (+ frames) -> Claude picks self-contained moments ->
vertical 9:16 clip with captions + hook title -> pending review in Telegram -> posted to that source's
channel (`account`).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from pydantic import BaseModel, Field

from . import db, llm, notify
from .captions import build_ass
from .config import PATHS, Config, load_config
from .log import get_logger
from .media import duration as media_duration
from .retry import PermanentError, check_response, retry
from .transcribe import loud_moments, transcribe, words_between

log = get_logger(__name__)
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
# Downloading from these platforms breaks their Terms of Service, even with the streamer's permission.
BLOCKED_HOSTS = ("youtube.com", "youtu.be", "twitch.tv", "kick.com", "tiktok.com", "instagram.com")


# ---------------- campaigns ----------------

def campaigns(active_only: bool = True) -> list[Config]:
    cfg = load_config()
    out = [Config(c) for c in cfg.clipping.campaigns]
    return [c for c in out if c.active] if active_only else out


def campaign(cid: str) -> Config:
    for c in campaigns(active_only=False):
        if c.id == cid:
            return c
    raise ValueError(f"No campaign with id '{cid}' in config.yaml")


def source_type(camp: Config) -> str:
    return camp.get("type") or "campaign"


def check_rights(camp: Config) -> None:
    """Hard rule: only footage you own or have permission to use."""
    t = source_type(camp)
    if t not in ("campaign", "own_footage", "licensed"):
        raise PermanentError(f"'{camp.id}': type must be campaign, own_footage or licensed (got '{t}').")
    if t == "licensed" and not str(camp.get("permission_note") or "").strip():
        raise PermanentError(
            f"'{camp.id}' is type 'licensed' but permission_note is empty. Write down who gave you written "
            f"permission to post this footage (and when) before clipping it.")


def inbox(cid: str) -> Path:
    p = PATHS.data / "clip_inbox" / cid
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------- getting source footage ----------------

def ingest(cid: str, ref: str) -> int:
    """Add a source video (local file, direct file URL, or Google Drive share link). Returns source id."""
    check_rights(campaign(cid))
    dest_dir = PATHS.data / "clip_sources" / cid
    dest_dir.mkdir(parents=True, exist_ok=True)
    if re.match(r"https?://", ref):
        host = urlparse(ref).netloc.lower()
        if any(host == h or host.endswith("." + h) for h in BLOCKED_HOSTS):
            raise PermanentError(
                f"Downloading from {host} isn't allowed by that platform's terms. Use the source files/links the "
                f"campaign provides (e.g. a Google Drive folder), or save the VOD through the platform's own "
                f"download option and drop it in data/clip_inbox/{cid}/.")
        name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(urlparse(ref).path).name or "source")[:60]
        dest = dest_dir / f"{datetime.now():%Y%m%d%H%M%S}_{name}"
        if dest.suffix.lower() not in VIDEO_EXT:
            dest = dest.with_suffix(".mp4")
        _download(_drive_direct(ref), dest)
    else:
        src = Path(ref).expanduser()
        if not src.exists():
            raise PermanentError(f"File not found: {src}")
        dest = dest_dir / src.name
        if src.resolve() != dest.resolve():
            shutil.move(str(src), dest)
    return db.add_clip_source(cid, ref, str(dest))


def _drive_direct(url: str) -> str:
    """Turn a Google Drive share link into a direct download link."""
    u = urlparse(url)
    if "drive.google.com" not in u.netloc:
        return url
    m = re.search(r"/d/([A-Za-z0-9_-]+)", u.path)
    fid = m.group(1) if m else parse_qs(u.query).get("id", [None])[0]
    if not fid:
        raise PermanentError("Couldn't read the Google Drive file id - share a single file link, not a folder.")
    return f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"


@retry(attempts=3)
def _download(url: str, dest: Path) -> None:
    log.info("Downloading %s", url)
    with requests.get(url, stream=True, timeout=300) as r:
        check_response(r, "source download")
        if "text/html" in r.headers.get("content-type", ""):
            raise PermanentError("The link returned a web page, not a video. Make sure it is shared publicly "
                                 "('Anyone with the link') and points to a single file.")
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        tmp.rename(dest)


# ---------------- picking moments ----------------

class ClipPick(BaseModel):
    start: float = Field(description="Start time in seconds - begin right at the hook, no slow intro")
    end: float = Field(description="End time in seconds - after the payoff/punchline")
    hook_title: str = Field(description="On-screen text for the first 3 seconds, max 8 words, curiosity-driven")
    youtube_title: str = Field(description="<= 70 chars, no hashtags")
    caption: str = Field(description="1-2 line social caption without hashtags")
    why: str = Field(description="Why this moment works as a short")
    score: int = Field(description="1-10 how likely it is to perform well as a standalone short")


class ClipPlan(BaseModel):
    clips: list[ClipPick]


def _fmt_t(s: float) -> str:
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:04.1f}"


def _frames(src: Path, times: list[float], work: Path) -> list[tuple[float, Path]]:
    """Small JPEG frames at the given seconds, so Claude can see what happens on screen."""
    work.mkdir(parents=True, exist_ok=True)
    out = []
    for t in times:
        f = work / f"f_{t:08.1f}.jpg"
        proc = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(src),
                               "-frames:v", "1", "-vf", "scale=512:-2", "-q:v", "5", str(f)], capture_output=True)
        if proc.returncode == 0 and f.exists():
            out.append((t, f))
    return out


GAMEPLAY_RULES = (
    "- the first 7 seconds must NOT show graphic violence (blood, gore, close-up killing) - YouTube won't "
    "monetize that; open on the setup, a stunt, a chase, a funny glitch or a reaction instead;\n"
    "- no clips that are only a story cutscene, no story spoilers, no cheats/mod menus, no loading screens.\n")


def pick_moments(source_id: int, camp: Config, data: dict, hype: list[int], n: int,
                 src: Path | None = None, total: float = 0.0) -> list[ClipPick]:
    taken = db.clipped_ranges(source_id)
    transcript = "\n".join(f"[{s:.1f}-{e:.1f}] {t}" for s, e, t in data["segments"])
    gameplay = (camp.get("content") or "speech") == "gameplay"
    who = camp.get("streamer") or camp.get("name")
    t = source_type(camp)
    purpose = {"campaign": "a paid clipping campaign", "own_footage": "the creator's own gameplay channel",
               "licensed": "a channel that has written permission to post this footage"}[t]
    system = ("You are an expert short-form video editor who finds the most engaging moments in long videos "
              f"for {purpose}. You only pick moments that work on their own without context.")
    prompt = (
        f"Source: {who}\nName: {camp.name}\nNotes: {camp.get('notes') or '-'}\n\n"
        f"Pick up to {n + 3} moments, best first. Each must:\n"
        f"- be {camp.min_seconds}-{camp.max_seconds} seconds long;\n"
        f"- start right on the hook (funny line, surprising reaction, strong opinion, clutch play, crazy stunt) - "
        f"the first 2 seconds must grab attention;\n"
        f"- contain a payoff (punchline, reveal, reaction, outcome) and make sense to someone who never saw "
        f"the full video;\n"
        f"- NOT include hate, harassment, sexual content, dangerous acts, personal information, or anything "
        f"defamatory or embarrassing to the people shown;\n"
        + (GAMEPLAY_RULES if gameplay else "")
        + f"- not overlap these already-clipped ranges (seconds): {taken or 'none'}.\n\n"
        f"Loud/hype moments (seconds) worth checking: {hype or 'n/a'}\n\n"
        f"TRANSCRIPT ([start-end] seconds):\n{transcript or '(no speech)'}"
    )
    images = None
    if gameplay and src is not None:
        # look at the screen around the loudest moments (2 frames each, up to 12 moments)
        times = []
        for h in hype[:12]:
            times += [float(h) - 2, float(h) + 2]
        times = [x for x in times if 0 <= x <= max(total, 1)]
        frames = _frames(src, times, PATHS.work / f"frames-{source_id}")
        images = [(f"Frame at {ts:.0f}s", path) for ts, path in frames]
        prompt += ("\n\nFrames from around the loud moments are attached, each labelled with its time. "
                   "Use them to judge what is happening on screen.")
    plan = llm.structured(prompt=prompt, system=system, schema=ClipPlan, purpose="clip_picking",
                          effort=load_config().ai.research_effort, images=images)
    if images:
        shutil.rmtree(PATHS.work / f"frames-{source_id}", ignore_errors=True)
    return plan.clips


def snap(pick: ClipPick, data: dict, camp: Config, total: float) -> tuple[float, float] | None:
    """Snap to word boundaries, add a little padding, and enforce the campaign length limits."""
    words = data["words"]
    inside_pick = [w for w in words if pick.start - 0.3 <= w[1] <= pick.end]
    if len(inside_pick) < 4:   # gameplay / little talking: trust the picked times
        start = max(0.0, pick.start)
        end = min(total, pick.end, start + camp.max_seconds)
        if end - start < camp.min_seconds:
            end = min(total, start + camp.min_seconds)
        if end - start < camp.min_seconds:
            return None
        return round(start, 2), round(end, 2)
    starts = [w for w in words if w[1] >= pick.start - 0.3]
    if not starts:
        return None
    start = max(0.0, starts[0][1] - 0.15)
    inside = [w for w in words if start <= w[1] and w[2] <= min(pick.end + 0.4, start + camp.max_seconds - 0.5)]
    if not inside:
        return None
    end = min(total, inside[-1][2] + 0.45)
    if end - start < camp.min_seconds:
        return None
    return round(start, 2), round(end, 2)


def _overlaps(a: tuple[float, float], others: list[tuple[float, float]]) -> bool:
    for s, e in others:
        inter = max(0.0, min(a[1], e) - max(a[0], s))
        if inter > 0.3 * (a[1] - a[0]):
            return True
    return False


# ---------------- rendering ----------------

PROFANITY = {"fuck", "fucking", "fucked", "shit", "bitch", "asshole", "dick", "pussy", "cunt", "bastard"}


def _mask(words, allow: bool):
    if allow:
        return words
    for w in words:
        core = re.sub(r"[^A-Za-z]", "", w.text).lower()
        if core in PROFANITY or any(core.startswith(p) for p in ("fuck", "shit")):
            w.text = w.text[0] + "*" * max(1, len(w.text) - 2) + (w.text[-1] if len(w.text) > 2 else "")
    return words


def layout_filter(camp: Config) -> str:
    layout = camp.get("layout") or "blur_fill"
    if layout == "center_crop":
        return "[0:v]crop=ih*9/16:ih,scale=1080:1920,setsar=1[base]"
    if layout == "split":
        x, y, w, h = (float(v) for v in (camp.get("facecam_box") or [0, 0, 0.25, 0.25]))
        return ("[0:v]split=2[a][b];"
                f"[a]crop=iw*{w}:ih*{h}:iw*{x}:ih*{y},scale=1080:640:force_original_aspect_ratio=increase,"
                "crop=1080:640[top];"
                "[b]crop=ih*1080/1280:ih,scale=1080:1280[bot];[top][bot]vstack,setsar=1[base]")
    return ("[0:v]split=2[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            "gblur=sigma=30,eq=brightness=-0.15[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2,setsar=1[base]")


def render(src: Path, start: float, end: float, camp: Config, data: dict, pick: ClipPick, work: Path) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    words = _mask(words_between(data, start, end), bool(camp.get("allow_profanity")))
    build_ass(words, work / "captions.ass", y=int(camp.get("caption_y") or 1450), title=pick.hook_title,
              banner=camp.get("on_screen_disclosure") or None)
    fc = layout_filter(camp) + ";[base]ass=captions.ass,fps=30,format=yuv420p[v];" \
        "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{end - start:.2f}",
           "-i", str(src.resolve()), "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", "clip.mp4"]
    proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"clip render failed: {proc.stderr[-1500:]}")
    cover = work / "cover.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", "clip.mp4", "-frames:v", "1",
                    "cover.jpg"], cwd=work, check=True)
    return work / "clip.mp4"


def clip_metadata(video_id: str, camp: Config, pick: ClipPick, dur: float, start: float, end: float) -> dict:
    t = source_type(camp)
    tags = ["#" + h.lstrip("#").replace(" ", "") for h in (camp.get("required_hashtags") or [])]
    mentions = " ".join(camp.get("required_mentions") or [])
    disclosure = camp.get("disclosure") if t == "campaign" else (camp.get("disclosure") or "")
    extra = "\n".join(x for x in (camp.get("required_caption_text"), mentions, " ".join(tags), disclosure) if x)
    caption = (pick.caption.strip() + ("\n\n" + extra if extra else ""))[:2200]
    who = camp.get("streamer") or camp.get("name")
    credit = {
        "campaign": f"Clip of {who}, shared as part of an official paid clipping campaign.",
        "own_footage": camp.get("credit") or "Gameplay recorded and edited by this channel.",
        "licensed": camp.get("credit") or f"Footage used with permission. Credit: {who}.",
    }[t]
    paid = True if t == "campaign" else bool(camp.get("paid_promotion", False))
    category = str(camp.get("category_id") or "20")   # 20 = Gaming, 24 = Entertainment
    base_tags = list(camp.get("tags") or [who, "clips", "highlights"])
    return {
        "video_id": video_id, "kind": "clip", "campaign": camp.id, "source_type": t,
        "content": camp.get("content") or "speech", "duration": round(dur, 2),
        "hook": pick.hook_title,
        "youtube": {"title": pick.youtube_title.strip()[:95], "description": f"{caption}\n\n{credit}\n\n#Shorts",
                    "tags": [x for x in base_tags if x][:10] + [t2.lstrip("#") for t2 in tags][:10],
                    "category_id": category, "made_for_kids": False, "contains_synthetic_media": False,
                    "paid_promotion": paid},
        "instagram": {"caption": caption},
        "sources": [], "source_range": [start, end], "why": pick.why, "score": pick.score,
        "submit_window_minutes": camp.get("submit_window_minutes", 30), "platforms": list(camp.platforms),
    }


# ---------------- orchestration ----------------

def _clips_today() -> int:
    return db.count_videos_today(f"clip-{datetime.now():%Y%m%d}")


def process_source(source_id: int, max_clips: int | None = None) -> list[str]:
    cfg = load_config().clipping
    row = db.get_clip_source(source_id)
    camp = campaign(row["campaign"])
    src = Path(row["path"])
    budget = min(max_clips or int(cfg.clips_per_source), int(cfg.max_clips_per_day) - _clips_today())
    if budget <= 0:
        log.info("Daily clip limit reached; source %s will be processed tomorrow", source_id)
        return []
    check_rights(camp)
    total = media_duration(src)
    data = transcribe(src)
    gameplay = (camp.get("content") or "speech") == "gameplay"
    hype = loud_moments(src)
    if not data["words"] and not gameplay:
        db.set_clip_source_status(source_id, "failed")
        notify.alert(f"No speech found in {src.name} - can't pick clips. "
                     f"(For gameplay without talking, set content: gameplay for '{camp.id}'.)")
        return []
    picks = pick_moments(source_id, camp, data, hype, budget, src=src, total=total)
    made: list[str] = []
    used = db.clipped_ranges(source_id)
    for pick in sorted(picks, key=lambda p: -p.score):
        if len(made) >= budget:
            break
        if pick.score < int(cfg.min_score):
            continue
        rng = snap(pick, data, camp, total)
        if not rng or _overlaps(rng, used):
            continue
        video_id = f"clip-{datetime.now():%Y%m%d}-{_clips_today() + 1:02d}"
        db.create_clip_video(video_id, camp.id, source_id, rng[0], rng[1], pick.youtube_title)
        try:
            work = PATHS.work / video_id
            clip = render(src, rng[0], rng[1], camp, data, pick, work)
            meta = clip_metadata(video_id, camp, pick, rng[1] - rng[0], *rng)
            folder = PATHS.pending / video_id
            folder.mkdir(parents=True, exist_ok=True)
            shutil.move(str(clip), folder / "video.mp4")
            shutil.move(str(work / "cover.jpg"), folder / "cover.jpg")
            (folder / "metadata.json").write_text(json.dumps(meta, indent=2))
            shutil.rmtree(work, ignore_errors=True)
            db.update_video(video_id, status="pending_review", metadata_json=meta, duration=meta["duration"],
                            folder=str(folder), hook=pick.hook_title)
            notify.send_review(video_id, folder / "video.mp4", meta)
            from .publisher import auto_approve_if_enabled
            auto_approve_if_enabled(video_id)
            made.append(video_id)
            used.append(rng)
        except Exception as e:  # noqa: BLE001 - keep going with the other moments
            log.exception("Clip %s failed", video_id)
            db.update_video(video_id, status="failed", error=str(e)[:2000])
            notify.alert(f"Clip {video_id} failed: {str(e)[:300]}")
    db.set_clip_source_status(source_id, "done")
    log.info("Source %s: made %d clips", source_id, len(made))
    return made


def run_inbox() -> list[str]:
    """Pick up new files dropped into data/clip_inbox/<campaign>/ and clip them."""
    made: list[str] = []
    # higher `priority` first, so the most important channel gets the daily clip budget first
    camps = sorted(campaigns(), key=lambda c: -int(c.get("priority") or 0))
    rank = {c.id: i for i, c in enumerate(camps)}
    for camp in camps:
        for f in sorted(inbox(camp.id).iterdir()):
            # skip files modified in the last 2 minutes - they may still be uploading
            if f.suffix.lower() in VIDEO_EXT and time.time() - f.stat().st_mtime > 120:
                try:
                    ingest(camp.id, str(f))
                except Exception as e:  # noqa: BLE001
                    notify.alert(f"Couldn't add {f.name}: {e}")
    with db.connect() as c:
        pending = c.execute("SELECT id, campaign FROM clip_sources WHERE status='new' ORDER BY id").fetchall()
    pending = sorted(pending, key=lambda r: (rank.get(r["campaign"], 999), r["id"]))
    for r in pending:
        try:
            made += process_source(r["id"])
        except Exception as e:  # noqa: BLE001
            log.exception("Source %s failed", r["id"])
            db.set_clip_source_status(r["id"], "failed")
            notify.alert(f"Clipping source {r['id']} failed: {str(e)[:300]}")
    return made
