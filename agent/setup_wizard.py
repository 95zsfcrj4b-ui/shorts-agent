"""Guided first-time setup: asks for each key, checks it works, finds your Telegram chat id."""
from __future__ import annotations

import getpass
import os
import subprocess
import time

import requests

from .config import ROOT

ENV = ROOT / ".env"

KEYS = [
    ("ANTHROPIC_API_KEY", True, "Claude API key (platform.claude.com -> API Keys). Starts with sk-ant-"),
    ("TELEGRAM_BOT_TOKEN", True, "Telegram bot token from @BotFather (looks like 123456:ABC...)"),
    ("GOOGLE_TTS_API_KEY", False, "Google Text-to-Speech key - only for the original-video channels"),
    ("PEXELS_API_KEY", False, "Pexels key - stock footage for the original-video channels"),
    ("PIXABAY_API_KEY", False, "Pixabay key - backup stock footage"),
]


def _read_env() -> dict[str, str]:
    out = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def _write_env(key: str, value: str) -> None:
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    for i, line in enumerate(lines):
        if line.split("=", 1)[0].strip() == key:
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    ENV.write_text("\n".join(lines) + "\n")
    os.chmod(ENV, 0o600)
    os.environ[key] = value


def _check(key: str, value: str) -> str | None:
    """Return an error message, or None if the key works."""
    try:
        if key == "ANTHROPIC_API_KEY":
            r = requests.get("https://api.anthropic.com/v1/models", timeout=20,
                             headers={"x-api-key": value, "anthropic-version": "2023-06-01"})
            return None if r.ok else f"Claude rejected the key (HTTP {r.status_code})."
        if key == "TELEGRAM_BOT_TOKEN":
            r = requests.get(f"https://api.telegram.org/bot{value}/getMe", timeout=20)
            return None if r.ok and r.json().get("ok") else "Telegram rejected the token."
        if key == "PEXELS_API_KEY":
            r = requests.get("https://api.pexels.com/videos/search", params={"query": "city", "per_page": 1},
                             headers={"Authorization": value}, timeout=20)
            return None if r.ok else f"Pexels rejected the key (HTTP {r.status_code})."
    except requests.RequestException as e:
        return f"Couldn't check it right now ({e.__class__.__name__}); saved anyway."
    return None


def _ask_keys() -> None:
    have = _read_env()
    for key, required, help_text in KEYS:
        if have.get(key):
            print(f"✓ {key} already set (press Enter to keep it)")
        print(f"\n{help_text}")
        while True:
            value = getpass.getpass(f"Paste {key}{'' if required else ' (or Enter to skip)'} - it stays hidden: ").strip()
            if not value:
                if have.get(key) or not required:
                    break
                print("  This one is needed - please paste it.")
                continue
            err = _check(key, value)
            if err and "saved anyway" not in err:
                print(f"  ✗ {err} Try again.")
                continue
            _write_env(key, value)
            print(f"  ✓ saved{'' if not err else ' - ' + err}")
            break


def _bot_service(action: str) -> None:
    subprocess.run(["sudo", "systemctl", action, "shorts-bot"], capture_output=True)


def _find_chat_id() -> None:
    have = _read_env()
    token = have.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return
    if have.get("TELEGRAM_CHAT_ID"):
        print(f"\n✓ TELEGRAM_CHAT_ID already set ({have['TELEGRAM_CHAT_ID']})")
        return
    name = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=20).json()["result"]["username"]
    _bot_service("stop")   # the bot service would otherwise grab the message first
    print(f"\nNow open Telegram, search for @{name}, press START (or send it any message).")
    print("Waiting up to 3 minutes...")
    deadline = time.time() + 180
    offset = None
    try:
        while time.time() < deadline:
            r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates",
                             params={"timeout": 20, **({"offset": offset} if offset else {})}, timeout=30).json()
            for u in r.get("result", []):
                offset = u["update_id"] + 1
                chat = (u.get("message") or {}).get("chat") or {}
                if chat.get("type") == "private":
                    _write_env("TELEGRAM_CHAT_ID", str(chat["id"]))
                    requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20,
                                  data={"chat_id": chat["id"],
                                        "text": "✅ Connected! Your clips and videos will arrive here for approval."})
                    print(f"  ✓ Found you (chat id {chat['id']}). Check Telegram for a test message.")
                    return
        print("  ✗ No message received. Run `.venv/bin/python main.py setup` again to retry.")
    finally:
        _bot_service("restart")


def run() -> None:
    print("=== Shorts Agent setup ===\nPaste each key when asked. Nothing you paste is shown on screen.")
    _ask_keys()
    _find_chat_id()
    _bot_service("restart")
    print("\n=== Checking everything ===")
    subprocess.run([str(ROOT / ".venv" / "bin" / "python"), str(ROOT / "main.py"), "check"])
    print("\nDone. Send Claude a screenshot of the lines above (no keys are shown).")
