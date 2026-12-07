"""Loads config.yaml and secrets from .env."""
from __future__ import annotations

import os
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


def load_config(path: Path | None = None) -> Config:
    load_dotenv(ROOT / ".env")
    with open(path or ROOT / "config.yaml", encoding="utf-8") as f:
        return Config(yaml.safe_load(f))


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
