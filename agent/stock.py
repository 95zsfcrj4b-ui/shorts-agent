"""Royalty-free stock footage from Pexels and Pixabay (both allow free commercial use)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import requests

from . import db
from .config import PATHS, load_config, secret
from .log import get_logger
from .retry import check_response, retry

log = get_logger(__name__)


@dataclass
class Clip:
    provider: str
    asset_id: str
    url: str
    width: int
    height: int
    duration: float
    page_url: str = ""


@retry()
def _get(url: str, **kw) -> dict:
    resp = requests.get(url, timeout=60, **kw)
    return check_response(resp, url.split("/")[2]).json()


def _pexels(query: str) -> list[Clip]:
    key = secret("PEXELS_API_KEY", required=False)
    if not key:
        return []
    data = _get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                params={"query": query, "orientation": "portrait", "per_page": 20, "size": "medium"})
    clips = []
    for v in data.get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width")]
        if not files:
            continue
        # choose the smallest file that is still at least 1080px on its short side, else the biggest
        files.sort(key=lambda f: f["width"] * f["height"])
        good = [f for f in files if min(f["width"], f["height"]) >= 1080] or files[-1:]
        f = good[0]
        clips.append(Clip("pexels", str(v["id"]), f["link"], f["width"], f["height"],
                          float(v.get("duration", 0)), v.get("url", "")))
    return clips


def _pixabay(query: str) -> list[Clip]:
    key = secret("PIXABAY_API_KEY", required=False)
    if not key:
        return []
    data = _get("https://pixabay.com/api/videos/", params={"key": key, "q": query[:100], "per_page": 30,
                                                            "safesearch": "true"})
    clips = []
    for h in data.get("hits", []):
        vids = h.get("videos", {})
        f = next((vids[k] for k in ("large", "medium") if vids.get(k, {}).get("url")), None)
        if not f:
            continue
        clips.append(Clip("pixabay", str(h["id"]), f["url"], f.get("width", 0), f.get("height", 0),
                          float(h.get("duration", 0)), h.get("pageURL", "")))
    return clips


PROVIDERS = {"pexels": _pexels, "pixabay": _pixabay}


@retry()
def _download(url: str, dest: Path) -> None:
    with requests.get(url, stream=True, timeout=120) as r:
        check_response(r, "stock download")
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
        tmp.rename(dest)


def find_clip(query: str, min_duration: float, video_id: str, used_in_this_video: set[str]) -> Path | None:
    """Search providers in order; skip clips used recently so videos don't look the same."""
    order = load_config().visuals.stock_providers
    for name in order:
        try:
            clips = PROVIDERS[name](query)
        except Exception as e:  # noqa: BLE001 - fall through to next provider
            log.warning("%s search failed for '%s': %s", name, query, e)
            continue
        recent = db.stock_used_recently(name)
        fresh = [c for c in clips if c.asset_id not in recent and f"{name}:{c.asset_id}" not in used_in_this_video]
        if not fresh:
            continue
        # prefer portrait, long enough
        fresh.sort(key=lambda c: (c.height < c.width, c.duration < min_duration))
        clip = fresh[0]
        dest = PATHS.cache / "stock" / f"{name}_{clip.asset_id}.mp4"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            _download(clip.url, dest)
        db.mark_stock_used(name, clip.asset_id, video_id)
        used_in_this_video.add(f"{name}:{clip.asset_id}")
        log.info("Stock '%s' -> %s %s", query, name, clip.asset_id)
        return dest
    log.warning("No stock clip found for '%s'", query)
    return None
