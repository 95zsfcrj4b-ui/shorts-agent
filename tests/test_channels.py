from agent import cards, config
from agent.config import load_config, original_channels, use_channel


def test_channel_overlay():
    assert load_config().channel.name == "Business Breakdowns"
    with use_channel("bollywood"):
        c = load_config()
        assert c.channel.name == "Bollywood Box Office"
        assert c.tts.google_voice.startswith("en-IN")
        assert "budget_vs_collection" in c.production.formats
        assert c.production.max_words == 115          # inherited from main
        assert c.visuals.font_bold == "Inter"         # inherited from main
    assert load_config().tts.google_voice.startswith("en-US")
    assert original_channels() == ["main", "gta6", "bollywood"]
    with use_channel("gta6"):
        g = load_config()
        assert g.channel.name == "Wanted Level" and "rumour_check" in g.production.formats
        assert g.channel.youtube_category == "20"


def test_rupee_units():
    assert cards._fmt(300, "₹ cr") == "₹300 cr"
    assert cards._fmt(1.5, "$") == "$1.50"
    assert cards._fmt(40, "%") == "40%"


def test_original_targets_channel_account(tmp_path, monkeypatch):
    from agent import db, publisher
    monkeypatch.setattr(config, "PATHS", config.Paths(data=tmp_path, db=tmp_path / "a.db"))
    monkeypatch.setattr(db, "PATHS", config.PATHS)
    with use_channel("bollywood"):
        iid = db.add_idea("T", "S", "A", "flop_autopsy", "question")
        db.create_video("20261208-09", {"id": iid, "subject": "S", "format": "flop_autopsy",
                                         "hook_style": "question", "title": "T"})
        assert len(db.fresh_ideas()) == 1
    assert db.fresh_ideas() == []                     # main's backlog is separate
    account, plats = publisher.targets(db.get_video("20261208-09"))
    assert account == "bollywood" and plats == ["youtube"]   # Instagram is off
