"""Small FFmpeg/ffprobe helpers."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .log import get_logger

log = get_logger(__name__)


def run(cmd: list[str], what: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{what} failed: {proc.stderr[-1500:]}")


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def find_font(family: str, style: str = "Bold") -> str:
    """Path to a font file for Pillow, via fontconfig."""
    for query in (f"{family}:style={style}", f"{family}:bold", "DejaVu Sans:bold"):
        out = subprocess.run(["fc-match", "-f", "%{file}", query], capture_output=True, text=True).stdout.strip()
        if out and Path(out).exists():
            return out
    raise RuntimeError("No usable font found. Install fonts-inter (see README).")
