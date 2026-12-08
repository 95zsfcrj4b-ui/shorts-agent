"""Clipping pipeline with a synthetic 16:9 'stream'; transcription and Claude are faked."""
import json
import subprocess

import pytest

from agent import clipping, config, db, llm, pipeline
from agent.clipping import ClipPick, ClipPlan
from agent.config import Config
from agent.retry import PermanentError
from agent.tts import estimate_timings

TEXT = ("okay chat welcome back to the stream today we are trying the hardest level again "
        "no way did that just happen I cannot believe I hit that shot from across the map "
        "that was the craziest thing I have ever done on stream honestly I am shaking right now "
        "anyway let's keep going and see if we can beat the boss before the end of the night")


EXTRA: list[dict] = []
CALLS: list[dict] = []   # extra clip sources a test can add


@pytest.fixture
def env(tmp_path, monkeypatch):
    EXTRA.clear()
    paths = config.Paths(data=tmp_path, pending=tmp_path / "pending", approved=tmp_path / "approved",
                         published=tmp_path / "published", rejected=tmp_path / "rejected",
                         work=tmp_path / "work", cache=tmp_path / "cache", logs=tmp_path / "logs",
                         db=tmp_path / "agent.db")
    for mod in (config, db, pipeline, clipping):
        monkeypatch.setattr(mod, "PATHS", paths)
    camp = dict(id="test", name="Test campaign", active=True, streamer="Streamer", cpm_usd=1.0,
                max_payout_views=100000, platforms=["youtube"], min_seconds=8, max_seconds=20,
                layout="split", facecam_box=[0.0, 0.0, 0.3, 0.3], caption_y=700,
                required_hashtags=["streamerclips"], required_mentions=["@streamer"],
                required_caption_text="", disclosure="#ad", on_screen_disclosure="Sponsored clip",
                allow_profanity=False, submit_window_minutes=30, notes="")
    real_load = config.load_config

    def fake_load(path=None):
        c = real_load(path)
        c["clipping"] = dict(c["clipping"], campaigns=[camp] + EXTRA, max_clips_per_day=6)
        return c

    for mod in (config, clipping, db):
        if hasattr(mod, "load_config"):
            monkeypatch.setattr(mod, "load_config", fake_load)
    import agent.captions as cap, agent.llm as l
    monkeypatch.setattr(cap, "load_config", fake_load)

    # synthetic 40s 16:9 "stream" with a tone track
    src = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=40",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=40", "-shortest",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
    words = estimate_timings(TEXT.split(), 40.0)
    transcript = {"segments": [[0.0, 40.0, TEXT]], "words": [[w.text, w.start, w.end] for w in words]}
    monkeypatch.setattr(clipping, "transcribe", lambda p: transcript)
    picks = ClipPlan(clips=[
        ClipPick(start=10.0, end=24.0, hook_title="He hit THAT shot?!", youtube_title="Impossible shot",
                 caption="No way he hit this", why="reaction", score=9),
        ClipPick(start=11.0, end=22.0, hook_title="dup", youtube_title="dup", caption="dup", why="overlap", score=8),
        ClipPick(start=30.0, end=33.0, hook_title="short", youtube_title="short", caption="s", why="too short", score=7),
        ClipPick(start=1.0, end=12.0, hook_title="low", youtube_title="low", caption="l", why="low", score=3),
    ])
    CALLS.clear()

    def fake_structured(**k):
        CALLS.append(k)
        return picks

    monkeypatch.setattr(llm, "structured", fake_structured)
    return tmp_path, src


def test_clip_source_end_to_end(env):
    tmp_path, src = env
    sid = clipping.ingest("test", str(src))
    made = clipping.process_source(sid)
    assert len(made) == 1, made        # overlap, too-short and low-score picks are skipped
    folder = tmp_path / "pending" / made[0]
    meta = json.loads((folder / "metadata.json").read_text())
    assert "#ad" in meta["instagram"]["caption"] and "#streamerclips" in meta["instagram"]["caption"]
    assert meta["youtube"]["paid_promotion"] is True
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height", "-of", "csv=p=0", str(folder / "video.mp4")],
                           capture_output=True, text=True).stdout.strip()
    assert probe == "1080,1920"
    s, e = meta["source_range"]
    assert 8 <= e - s <= 20
    # re-processing the same source does not reuse the same moment
    assert clipping.process_source(sid) == []


def test_blocked_platform_links(env):
    with pytest.raises(PermanentError):
        clipping.ingest("test", "https://www.twitch.tv/videos/123")
    with pytest.raises(PermanentError):
        clipping.ingest("test", "https://youtu.be/abc")


def test_drive_link_conversion():
    assert "id=ABC123" in clipping._drive_direct("https://drive.google.com/file/d/ABC123/view?usp=sharing")


def test_profanity_mask():
    from agent.tts import Word
    out = clipping._mask([Word("fucking", 0, 1), Word("nice", 1, 2)], allow=False)
    assert out[0].text.startswith("f") and "*" in out[0].text and out[1].text == "nice"


def _source(**kw):
    base = dict(name="x", active=True, platforms=["youtube"], min_seconds=8, max_seconds=20,
                layout="blur_fill", caption_y=1450, allow_profanity=False, notes="")
    base.update(kw)
    return base


def test_own_gameplay_without_speech(env, monkeypatch):
    tmp_path, src = env
    EXTRA.append(_source(id="gta", type="own_footage", content="gameplay", account="gta6",
                         tags=["GTA 6"], credit="Gameplay recorded by me."))
    monkeypatch.setattr(clipping, "transcribe", lambda p: {"segments": [], "words": []})
    monkeypatch.setattr(clipping, "loud_moments", lambda p: [12, 30])
    sid = clipping.ingest("gta", str(src))
    made = clipping.process_source(sid)
    assert len(made) == 2, made   # without speech, a too-short pick is stretched to min length (30-38s)
    imgs = CALLS[-1]["images"]
    assert imgs and all(label.startswith("Frame at") for label, _ in imgs)   # frames were sent to Claude
    assert "first 7 seconds" in CALLS[-1]["prompt"]
    meta = json.loads((tmp_path / "pending" / made[0] / "metadata.json").read_text())
    assert meta["source_type"] == "own_footage" and meta["youtube"]["paid_promotion"] is False
    assert "#ad" not in meta["youtube"]["description"] and "recorded by me" in meta["youtube"]["description"]
    s, e = meta["source_range"]
    assert 8 <= e - s <= 20


def test_licensed_needs_permission_note(env):
    tmp_path, src = env
    EXTRA.append(_source(id="bolly", type="licensed", content="speech", account="bollywood", permission_note=""))
    with pytest.raises(PermanentError):
        clipping.ingest("bolly", str(src))
    EXTRA[-1]["permission_note"] = "Email from the channel on 2026-12-08"
    assert clipping.ingest("bolly", str(src)) > 0


def test_priority_source_clipped_first(env, monkeypatch):
    tmp_path, src = env
    EXTRA.append(_source(id="gta6", type="campaign", content="speech", account="gta6", priority=10,
                         streamer="S", disclosure="#ad"))
    order = []
    monkeypatch.setattr(clipping, "process_source", lambda sid: order.append(db.get_clip_source(sid)["campaign"]) or [])
    import shutil as sh
    a = tmp_path / "a.mp4"; sh.copy(src, a)
    clipping.ingest("test", str(a))          # added first, low priority
    clipping.ingest("gta6", str(src))
    clipping.run_inbox()
    assert order == ["gta6", "test"]
