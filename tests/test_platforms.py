"""YouTube/Instagram request shapes with the network faked."""
import json

import pytest

from agent import instagram, storage, youtube


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.ok, self.text = data, status, status < 400, json.dumps(data)
        self.headers = {}

    def json(self):
        return self._d


def test_instagram_publish_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(instagram, "SECRETS", tmp_path)
    (tmp_path / "instagram_main.json").write_text(json.dumps({"access_token": "T", "user_id": "42"}))
    v = tmp_path / "v.mp4"; v.write_bytes(b"x")
    c = tmp_path / "c.jpg"; c.write_bytes(b"x")
    monkeypatch.setattr(storage, "put_temporary", lambda p, ct: (p.name, f"https://r2/{p.name}"))
    deleted = []
    monkeypatch.setattr(storage, "delete", lambda k: deleted.append(k))
    posts, gets = [], []

    def fake_post(url, data=None, timeout=None):
        posts.append((url, data))
        return FakeResp({"id": "C1"} if url.endswith("/media") else {"id": "M1"})

    def fake_get(url, params=None, timeout=None):
        gets.append(url)
        return FakeResp({"status_code": "FINISHED"} if url.endswith("C1") else {"permalink": "https://ig/reel/M1"})

    monkeypatch.setattr(instagram.requests, "post", fake_post)
    monkeypatch.setattr(instagram.requests, "get", fake_get)
    res = instagram.publish_reel("main", v, c, "caption", ai_label=True)
    assert res == {"id": "M1", "url": "https://ig/reel/M1"}
    media = posts[0][1]
    assert posts[0][0].endswith("/42/media") and media["media_type"] == "REELS"
    assert media["video_url"] == "https://r2/v.mp4" and media["cover_url"] == "https://r2/c.jpg"
    assert posts[1][0].endswith("/42/media_publish") and posts[1][1]["creation_id"] == "C1"
    assert sorted(deleted) == ["c.jpg", "v.mp4"]      # temporary files cleaned up


def test_youtube_upload_body(tmp_path, monkeypatch):
    v = tmp_path / "v.mp4"; v.write_bytes(b"x" * 100)
    captured = {}

    class Req:
        def next_chunk(self):
            return None, {"id": "VID12345678", "status": {"privacyStatus": "public"}}

    class Videos:
        def insert(self, part, body, media_body):
            captured.update(part=part, body=body)
            return Req()

    class Client:
        def videos(self):
            return Videos()

    monkeypatch.setattr(youtube, "client", lambda account: Client())
    meta = {"youtube": {"title": "T", "description": "D", "tags": ["a"], "category_id": "27",
                        "made_for_kids": False, "contains_synthetic_media": True, "paid_promotion": True}}
    res = youtube.upload("main", v, meta)
    assert res["url"] == "https://youtube.com/shorts/VID12345678"
    assert captured["body"]["status"]["containsSyntheticMedia"] is True
    assert captured["body"]["status"]["selfDeclaredMadeForKids"] is False
    assert "paidProductPlacementDetails" in captured["part"]


def test_youtube_not_connected(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "SECRETS", tmp_path)
    from agent.retry import PermanentError
    with pytest.raises(PermanentError):
        youtube._credentials("main")
