from agent import setup_wizard as w


def test_env_update_keeps_other_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "ENV", tmp_path / ".env")
    w.ENV.write_text("ANTHROPIC_API_KEY=\n# comment\nFOO=1\n")
    monkeypatch.setattr(w.os, "environ", {})
    w._write_env("ANTHROPIC_API_KEY", "sk-x")
    w._write_env("TELEGRAM_CHAT_ID", "42")
    assert w._read_env() == {"ANTHROPIC_API_KEY": "sk-x", "FOO": "1", "TELEGRAM_CHAT_ID": "42"}
    assert "# comment" in w.ENV.read_text()
    assert oct(w.ENV.stat().st_mode)[-3:] == "600"
