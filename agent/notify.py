"""Telegram messages: review requests, alerts, summaries (official Telegram Bot API)."""
from __future__ import annotations

import json
from pathlib import Path

import requests

from .config import secret
from .log import get_logger
from .retry import check_response, retry

log = get_logger(__name__)


def _creds():
    return secret("TELEGRAM_BOT_TOKEN", required=False), secret("TELEGRAM_CHAT_ID", required=False)


def configured() -> bool:
    token, chat = _creds()
    return bool(token and chat)


@retry(attempts=3)
def _call(method: str, data: dict, files: dict | None = None) -> dict:
    token, _ = _creds()
    resp = requests.post(f"https://api.telegram.org/bot{token}/{method}", data=data, files=files, timeout=180)
    return check_response(resp, f"Telegram {method}").json()


def send_text(text: str) -> None:
    token, chat = _creds()
    if not (token and chat):
        log.info("[telegram not configured] %s", text)
        return
    try:
        _call("sendMessage", {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"})
    except Exception as e:  # noqa: BLE001 - notifications must never crash the pipeline
        log.error("Telegram send failed: %s", e)


def alert(text: str) -> None:
    log.error("ALERT: %s", text)
    send_text("⚠️ " + text)


def review_keyboard(video_id: str) -> str:
    return json.dumps({"inline_keyboard": [[
        {"text": "✅ Approve", "callback_data": f"ap:{video_id}"},
        {"text": "✏️ Edit", "callback_data": f"ed:{video_id}"},
        {"text": "❌ Reject", "callback_data": f"rj:{video_id}"},
    ]]})


def review_caption(video_id: str, meta: dict) -> str:
    yt, ig = meta["youtube"], meta["instagram"]
    if meta.get("kind") == "clip":
        s, e = meta["source_range"]
        label = {"campaign": "paid campaign", "own_footage": "your footage",
                 "licensed": "licensed"}.get(meta.get("source_type", "campaign"), "")
        check = ("\n⚠️ Check: no gore in the first 7s, not just a cutscene, no spoilers."
                 if meta.get("content") == "gameplay" else "")
        return (f"✂️ CLIP {video_id} for '{meta['campaign']}' [{label}] ({meta['duration']}s, "
                f"score {meta['score']}/10)\n"
                f"From {s:.0f}s-{e:.0f}s of the source.\n\nHook: {meta['hook']}\nTitle: {yt['title']}\n\n"
                f"Caption: {ig['caption'][:400]}\n\nWhy: {meta['why'][:200]}{check}")[:1024]
    return (f"🎬 {video_id} · {meta.get('channel_name', '')} ({meta['duration']}s)\n\n"
            f"YT title: {yt['title']}\n\n"
            f"IG caption: {ig['caption'][:350]}\n\n"
            f"Sources: {len(meta.get('sources', []))} | Hook: {meta['hook']}")[:1024]


def send_review(video_id: str, video: Path, meta: dict) -> None:
    token, chat = _creds()
    if not (token and chat):
        log.info("Telegram not configured - review %s in data/pending/%s", video_id, video_id)
        return
    try:
        with open(video, "rb") as f:
            _call("sendVideo", {"chat_id": chat, "caption": review_caption(video_id, meta),
                                "reply_markup": review_keyboard(video_id), "supports_streaming": "true",
                                "width": 1080, "height": 1920},
                  files={"video": (video.name, f, "video/mp4")})
    except Exception as e:  # noqa: BLE001
        log.error("Could not send review for %s: %s", video_id, e)


def send_manual_post(post_id: int, platform: str, account: str, video: Path, meta: dict) -> None:
    """Posting reminder with the video and ready-to-copy text, for platforms in manual mode."""
    yt, ig = meta["youtube"], meta["instagram"]
    where = "YouTube (Shorts)" if platform == "youtube" else "Instagram (Reels)"
    from .config import load_config
    acct = load_config().publishing.accounts.get(account) or {}
    label = " ".join(x for x in (acct.get("name"), acct.get("handle")) if x) or account
    head = f"⏰ Time to post {meta['video_id']} on {where} - {label}"
    if platform == "youtube":
        steps = (f"Save the video, open the YouTube app and switch to {label}, tap + then 'Upload a video'. "
                 "Paste the title and description below.")
        if yt.get("contains_synthetic_media"):
            steps += " Under 'Altered content' choose YES (AI voice)."
        if yt.get("paid_promotion"):
            steps += " Turn on 'Paid promotion'."
        texts = [f"TITLE:\n{yt['title']}", f"DESCRIPTION:\n{yt['description']}"]
    else:
        steps = "Save the video, post it as a Reel from the right Instagram account, and paste the caption below."
        texts = [f"CAPTION:\n{ig['caption']}"]
    token, chat = _creds()
    if not (token and chat):
        log.info("%s (post %s): %s", head, post_id, video)
        return
    keyboard = json.dumps({"inline_keyboard": [[{"text": "✅ I posted it", "callback_data": f"mp:{post_id}"},
                                                {"text": "⏭ Skip", "callback_data": f"ms:{post_id}"}]]})
    try:
        with open(video, "rb") as f:
            _call("sendVideo", {"chat_id": chat, "caption": f"{head}\n\n{steps}"[:1024],
                                "supports_streaming": "true", "width": 1080, "height": 1920},
                  files={"video": (video.name, f, "video/mp4")})
        for i, text in enumerate(texts):
            data = {"chat_id": chat, "text": text[:4000]}
            if i == len(texts) - 1:
                data["reply_markup"] = keyboard
            _call("sendMessage", data)
    except Exception as e:  # noqa: BLE001
        log.error("Could not send manual post reminder: %s", e)
