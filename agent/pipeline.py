"""End-to-end: idea -> research -> script -> voice -> visuals -> video -> pending review."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from . import db, ideas, notify, tts
from .assemble import build
from .config import PATHS, ROOT, current_channel, load_config, secret, use_channel
from .log import get_logger
from .schemas import Script
from .scriptwriter import full_text, word_count, write_script

log = get_logger(__name__)
DEMO_SCRIPT = ROOT / "fixtures" / "demo_script.json"


def new_video_id() -> str:
    prefix = datetime.now().strftime("%Y%m%d")
    return f"{prefix}-{db.count_videos_today(prefix) + 1:02d}"


def build_metadata(script: Script, video_id: str, duration: float, extra: dict) -> dict:
    cfg = load_config()
    yt_cfg = cfg.publishing.youtube
    tags = [t.strip().lstrip("#") for t in script.youtube_tags if t.strip()][:15]
    hashtags = ["#" + h.strip().lstrip("#").replace(" ", "") for h in script.instagram_hashtags if h.strip()][:10]
    desc = script.youtube_description.strip()
    # AI voice is realistic synthetic audio -> disclose (config switch, on by default)
    synthetic = bool(yt_cfg.synthetic_media_disclosure) or script.uses_realistic_ai_imagery
    return {
        "video_id": video_id,
        "channel": current_channel(),
        "channel_name": cfg.channel.name,
        "duration": duration,
        "hook": script.hook,
        "youtube": {
            "title": script.youtube_title.strip()[:100],
            "description": (desc + "\n\n#Shorts")[:4900],
            "tags": tags,
            "category_id": str(cfg.channel.get("youtube_category") or "27"),  # 27 Education, 24 Entertainment
            "made_for_kids": bool(yt_cfg.made_for_kids),
            "contains_synthetic_media": synthetic,
        },
        "instagram": {
            "caption": (script.instagram_caption.strip() + "\n\n" + " ".join(hashtags))[:2200],
        },
        "thumbnail_text": script.thumbnail_text,
        "sources": [s.model_dump() for s in script.sources],
        "production": extra,
    }


def produce_one(demo: bool = False) -> str | None:
    """Make one video. Returns its id, or None on failure (failure is logged + alerted, not raised)."""
    PATHS.ensure()
    video_id = new_video_id()
    try:
        if demo:
            script = Script.model_validate_json(DEMO_SCRIPT.read_text())
            idea_id = db.add_idea(script.youtube_title, "Costco (demo)", "Demo video", "hidden_strategy",
                                  "shocking_number", "demo")
            idea = {"id": idea_id, "title": script.youtube_title, "subject": "Costco (demo)",
                    "format": "hidden_strategy", "hook_style": "shocking_number"}
            research = "Demo fixture - no live research."
        else:
            idea = ideas.next_idea()
            script = None
            research = ""
        db.create_video(video_id, idea)
        db.set_idea_status(idea["id"], "used")
        log.info("=== Producing %s: %s", video_id, idea["title"])
        work = PATHS.work / video_id
        work.mkdir(parents=True, exist_ok=True)

        if script is None:
            script, research = write_script(idea, video_id)
        text = full_text(script)
        db.update_video(video_id, title=script.youtube_title, hook=script.hook, script_text=text,
                        script_json=script.model_dump(), word_count=word_count(script))

        provider = None
        if demo and not secret("GOOGLE_TTS_API_KEY", required=False) and load_config().tts.provider == "google":
            provider = "espeak"  # offline demo voice when no TTS key yet
        speech = tts.synthesize(text, work, video_id, provider=provider)
        result = build(script, speech, work, video_id)

        meta = build_metadata(script, video_id, result["duration"],
                              {"scenes": result["scenes"], "music": result["music"],
                               "tts": provider or load_config().tts.provider, "format": idea["format"],
                               "hook_style": idea["hook_style"], "demo": demo})
        folder = PATHS.pending / video_id
        folder.mkdir(parents=True, exist_ok=True)
        shutil.move(str(result["final"]), folder / "video.mp4")
        shutil.move(str(result["cover"]), folder / "cover.jpg")
        (folder / "metadata.json").write_text(json.dumps(meta, indent=2))
        (folder / "script.json").write_text(script.model_dump_json(indent=2))
        (folder / "research.md").write_text(research)
        shutil.rmtree(work, ignore_errors=True)

        db.update_video(video_id, status="pending_review", metadata_json=meta, duration=result["duration"],
                        folder=str(folder))
        notify.send_review(video_id, folder / "video.mp4", meta)
        from .publisher import auto_approve_if_enabled
        auto_approve_if_enabled(video_id)
        log.info("=== %s ready for review in %s", video_id, folder)
        return video_id
    except Exception as e:  # noqa: BLE001 - one bad video must not stop the run
        log.exception("Production of %s failed", video_id)
        try:
            db.update_video(video_id, status="failed", error=str(e)[:2000])
        except Exception:  # noqa: BLE001
            pass
        notify.alert(f"Video {video_id} failed: {str(e)[:500]}")
        return None


def produce(count: int, demo: bool = False, channel: str = "main") -> list[str]:
    made = []
    with use_channel(channel):
        for _ in range(count):
            vid = produce_one(demo=demo)
            if vid:
                made.append(vid)
    return made


def move_video(video_id: str, status: str) -> Path:
    """Move a reviewed video folder to approved/ or rejected/."""
    target_root = {"approved": PATHS.approved, "rejected": PATHS.rejected}[status]
    row = db.get_video(video_id)
    src = Path(row["folder"]) if row and row["folder"] else PATHS.pending / video_id
    dest = target_root / video_id
    if src.exists() and src != dest:
        shutil.move(str(src), dest)
    return dest
