"""Runs the real (non-demo) pipeline with Claude, TTS and stock calls faked. No keys needed."""
import json

from agent import config, db, llm, pipeline, tts
from agent.schemas import IdeaList, IdeaOut, Script

DEMO = json.load(open("fixtures/demo_script.json"))


def test_full_pipeline_with_fakes(tmp_path, monkeypatch):
    # isolate data folders
    paths = config.Paths(data=tmp_path, pending=tmp_path / "pending", approved=tmp_path / "approved",
                         published=tmp_path / "published", rejected=tmp_path / "rejected",
                         work=tmp_path / "work", cache=tmp_path / "cache", logs=tmp_path / "logs",
                         db=tmp_path / "agent.db")
    for mod in (config, db, pipeline):
        monkeypatch.setattr(mod, "PATHS", paths)
    import agent.stock as stock
    monkeypatch.setattr(stock, "PATHS", paths)
    monkeypatch.setattr(stock, "find_clip", lambda *a, **k: None)

    calls = []
    monkeypatch.setattr(llm, "research", lambda **k: calls.append(k["purpose"]) or "notes https://example.com")

    def fake_structured(prompt, system, schema, purpose, video_id=None, effort=None):
        calls.append(purpose)
        if schema is IdeaList:
            words = ["airline miles", "ikea maze", "netflix pricing", "starbucks app", "aldi aisles",
                     "uber surge", "apple cables", "lego patents", "mcdonalds land", "spotify royalties",
                     "dollar store", "gym contracts"]
            return IdeaList(ideas=[IdeaOut(title=f"The secret of {w}", subject=w.split()[0],
                                           angle="a", format="the_math", hook_style="question",
                                           why_now="evergreen") for w in words])
        return Script.model_validate(DEMO)

    monkeypatch.setattr(llm, "structured", fake_structured)
    real = tts.synthesize
    monkeypatch.setattr(tts, "synthesize", lambda text, out, vid=None, provider=None: real(text, out, vid, "espeak"))

    vid = pipeline.produce_one()
    assert vid, "pipeline failed"
    folder = paths.pending / vid
    assert (folder / "video.mp4").exists() and (folder / "cover.jpg").exists()
    meta = json.loads((folder / "metadata.json").read_text())
    assert meta["youtube"]["contains_synthetic_media"] is True
    assert meta["youtube"]["description"].endswith("#Shorts")
    assert "idea_trends" in calls and "script_research" in calls and "script_writing" in calls
    assert db.get_video(vid)["status"] == "pending_review"
    # A second, identical script must be refused as a near-duplicate (and marked failed, not crash)
    assert pipeline.produce_one() is None
    with db.connect() as c:
        row = c.execute("SELECT status, error FROM videos ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
    assert row["status"] == "failed" and "too similar" in row["error"]
