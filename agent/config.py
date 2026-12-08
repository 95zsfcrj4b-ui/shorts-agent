"""Loads config.yaml and secrets from .env."""
from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Paths:
    root: Path = ROOT
    data: Path = ROOT / "data"
    pending: Path = ROOT / "data" / "pending"
    approved: Path = ROOT / "data" / "approved"
    published: Path = ROOT / "data" / "published"
    rejected: Path = ROOT / "data" / "rejected"
    work: Path = ROOT / "data" / "work"
    cache: Path = ROOT / "data" / "cache"
    logs: Path = ROOT / "logs"
    db: Path = ROOT / "data" / "agent.db"

    def ensure(self) -> None:
        for p in (self.data, self.pending, self.approved, self.published,
                  self.rejected, self.work, self.cache, self.logs):
            p.mkdir(parents=True, exist_ok=True)


class Config(dict):
    """Dict with attribute-style access for nested sections."""

    def __getattr__(self, item):
        try:
            value = self[item]
        except KeyError as e:
            raise AttributeError(item) from e
        return Config(value) if isinstance(value, dict) else value


_CHANNEL: ContextVar[str] = ContextVar("channel", default="main")


def current_channel() -> str:
    return _CHANNEL.get()


@contextmanager
def use_channel(name: str):
    """Inside this block, load_config() returns settings with channels.<name> merged on top."""
    token = _CHANNEL.set(name)
    try:
        yield
    finally:
        _CHANNEL.reset(token)


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: Path | None = None) -> Config:
    load_dotenv(ROOT / ".env")
    with open(path or ROOT / "config.yaml", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    name = _CHANNEL.get()
    channels = raw.get("channels") or {}
    if name != "main" and name not in channels:
        raise ValueError(f"No channel '{name}' under channels: in config.yaml")
    over = {k: v for k, v in (channels.get(name) or {}).items() if k != "enabled"}
    return Config(_merge(raw, over))


def original_channels() -> list[str]:
    """Channels that make original videos (main + enabled entries under channels:)."""
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    chans = raw.get("channels") or {"main": {}}
    return [n for n, c in chans.items() if (c or {}).get("enabled", True)]


def secret(name: str, required: bool = True) -> str | None:
    value = os.environ.get(name, "").strip()
    if not value and required:
        raise MissingSecret(name)
    return value or None


class MissingSecret(RuntimeError):
    def __init__(self, name: str):
        super().__init__(f"Missing {name} in .env - see README 'Accounts and keys'.")
        self.name = name


PATHS = Paths()
