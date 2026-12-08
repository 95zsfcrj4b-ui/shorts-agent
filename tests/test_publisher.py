"""Publishing schedule with YouTube/Instagram calls faked."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from agent import config, db, notify, pipeline, publisher
from agent.retry import PermanentError


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = config.Paths(data=tmp_path, pending=tmp_path / "pending", approved=tmp_path / "approved",
                         published=tmp_path / "published", rejected=tmp_path / "rejected",
                         work=tmp_path / "work", cache=tmp_path / "cache", logs=tmp_path / "logs",
                         db=tmp_path / "agent.db")
    for mod in (config, db, pipeline, publisher):
        monkeypatch.setattr(mod, "PATHS", paths)
    real = config.load_config

    def fake_load(path=None):
        c = real(path)
        c["publishing"]["timezone"] = "America/New_York"
        c["publishing"]["auto_publish"] = False
        c["publishing"]["accounts"] = {"main": {
            "youtube": {"enabled": True, "mode": "api", "privacy": "public", "posts_per_day": 1, "post_times": ["12:30"]},
            "instagram": {"enabled": True, "mode": "manual", "posts_per_day": 1, "post_times": ["11:30"]}}}
        return c

    monkeypatch.setattr(publisher, "load_config", fake_load)
    sent = []
    monkeypatch.setattr(notify, "send_text", lambda t: sent.append(t))
    monkeypatch.setattr(notify, "alert", lambda t: sent.append("ALERT " + t))
    monkeypatch.setattr(notify, "send_manual_post", lambda *a: sent.append("MANUAL"))
    # an approved video on disk
    folder = paths.approved / "20261208-01"
    folder.mkdir(parents=True)
    (folder / "video.mp4").write_bytes(b"x")
    (folder / "cover.jpg").write_bytes(b"x")
    meta = {"video_id": "20261208-01", "youtube": {"title": "T", "description": "D", "tags": ["a"],
            "contains_synthetic_media": True}, "instagram": {"caption": "C"}}
    (folder / "metadata.json").write_text(json.dumps(meta))
    idea_id = db.add_idea("T", "S", "A", "the_math", "question")
    db.create_video("20261208-01", {"id": idea_id, "title": "T", "subject": "S", "format": "the_math",
                                    "hook_style": "question"})
    db.update_video("20261208-01", status="approved", folder=str(folder), reviewed_at=db.now_iso())
    return paths, sent


def at(h, m):
    return datetime(2026, 12, 8, h, m, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def test_nothing_due_before_slot(env, monkeypatch):
    assert publisher.run(at(9, 0)) == 0


def test_youtube_api_post_then_manual_instagram_then_published(env, monkeypatch):
    paths, sent = env
    import agent.youtube as yt
    calls = []
    monkeypatch.setattr(yt, "upload", lambda acct, v, meta, privacy: calls.append(acct) or
                        {"id": "abc", "url": "https://youtube.com/shorts/abc", "privacy": "public", "note": ""})
    # 12:40: YouTube 12:30 slot is due, and the 11:30 Instagram slot is still inside its 3h window
    assert publisher.run(at(12, 40)) == 2
    assert calls == ["main"]
    assert publisher.run(at(12, 50)) == 0            # same slots never used twice
    assert db.get_video("20261208-01")["status"] == "approved"   # instagram is waiting for you
    post = [p for p in db.posts_for_video("20261208-01") if p["platform"] == "instagram"][0]
    assert post["status"] == "waiting_manual" and "MANUAL" in sent
    publisher.mark_posted(post["id"], "xyz", "https://instagram.com/reel/xyz")
    row = db.get_video("20261208-01")
    assert row["status"] == "published" and (paths.published / "20261208-01" / "video.mp4").exists()


def test_failure_retries_then_gives_up(env, monkeypatch):
    paths, sent = env
    import agent.youtube as yt
    monkeypatch.setattr(yt, "upload", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("network down")))
    for minute in (31, 41, 51, 59):
        publisher.run(at(12, minute))
    yt_posts = [p for p in db.posts_for_video("20261208-01") if p["platform"] == "youtube"]
    assert len(yt_posts) == 1 and yt_posts[0]["attempts"] == 3 and yt_posts[0]["status"] == "skipped"
    assert any(s.startswith("ALERT Gave up") for s in sent)


def test_permanent_error_alerts_once(env, monkeypatch):
    paths, sent = env
    import agent.youtube as yt
    monkeypatch.setattr(yt, "upload", lambda *a, **k: (_ for _ in ()).throw(PermanentError("not connected")))
    publisher.run(at(12, 31))
    publisher.run(at(12, 41))
    assert sum(1 for s in sent if s.startswith("ALERT")) == 1


def test_private_upload_warns_about_audit(env, monkeypatch):
    paths, sent = env
    import agent.youtube as yt
    monkeypatch.setattr(yt, "upload", lambda *a, **k: {"id": "a", "url": "u", "privacy": "private", "note": ""})
    publisher.run(at(12, 31))
    assert any("audit" in s for s in sent)
