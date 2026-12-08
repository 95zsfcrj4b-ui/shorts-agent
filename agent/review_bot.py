"""Telegram review bot: Approve / Edit / Reject buttons under each new video.

Runs as a long-lived service (see deploy/). Only answers your own chat (TELEGRAM_CHAT_ID).
"""
from __future__ import annotations

import json
from pathlib import Path

from telegram import Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

from . import db
from .config import load_config, secret
from .log import get_logger
from .pipeline import move_video

log = get_logger(__name__)

HELP = ("Commands:\n/pending - videos waiting for review\n/queue - approved videos waiting to post\n"
        "/summary - today's status\n"
        "When editing: send the new YouTube title, or start with 'ig:' for the Instagram caption, "
        "or 'desc:' for the YouTube description. Send /cancel to stop editing.")


def _owner(update: Update) -> bool:
    chat = secret("TELEGRAM_CHAT_ID", required=False)
    return bool(chat) and str(update.effective_chat.id) == str(chat)


def _meta_path(video_id: str) -> Path | None:
    row = db.get_video(video_id)
    if row and row["folder"]:
        p = Path(row["folder"]) / "metadata.json"
        if p.exists():
            return p
    return None


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    q = update.callback_query
    await q.answer()
    action, video_id = q.data.split(":", 1)
    if action in ("mp", "ms"):
        await _manual_post_button(q, action, int(video_id))
        return
    row = db.get_video(video_id)
    if not row:
        await q.message.reply_text(f"Unknown video {video_id}")
        return
    if row["status"] not in ("pending_review",):
        await q.message.reply_text(f"{video_id} is already '{row['status']}'.")
        return
    if action == "ap":
        dest = move_video(video_id, "approved")
        db.update_video(video_id, status="approved", folder=str(dest), reviewed_at=db.now_iso())
        await q.edit_message_reply_markup(None)
        await q.message.reply_text(f"✅ {video_id} approved - it will be scheduled for posting.")
    elif action == "rj":
        dest = move_video(video_id, "rejected")
        db.update_video(video_id, status="rejected", folder=str(dest), reviewed_at=db.now_iso())
        db.kv_set("await_reason", video_id)
        await q.edit_message_reply_markup(None)
        await q.message.reply_text(f"❌ {video_id} rejected. Optional: reply with a short reason "
                                   f"(it helps the system learn), or /cancel.")
    elif action == "ed":
        db.kv_set("await_edit", video_id)
        await q.message.reply_text(f"✏️ Editing {video_id}. {HELP}")


async def _manual_post_button(q, action: str, post_id: int) -> None:
    from .publisher import finalize
    p = db.get_post(post_id)
    if not p or p["status"] != "waiting_manual":
        await q.message.reply_text("That post was already handled.")
        return
    await q.edit_message_reply_markup(None)
    if action == "ms":
        db.update_post(post_id, status="skipped", error="skipped by you")
        finalize(p["video_id"])
        await q.message.reply_text(f"Skipped {p['video_id']} on {p['platform']}.")
        return
    db.kv_set("await_link", str(post_id))
    await q.message.reply_text("Great! Paste the link to the post (it's used for stats and the clip "
                               "submission reminder), or send 'none'.")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    text = (update.message.text or "").strip()
    link_for = db.kv_get("await_link")
    if link_for:
        from .publisher import mark_posted
        db.kv_set("await_link", None)
        url = "" if text.lower() in ("none", "no", "skip") else text.split()[0]
        vid = _platform_id(url)
        mark_posted(int(link_for), vid, url)
        await update.message.reply_text("Recorded ✅")
        return
    reason_for = db.kv_get("await_reason")
    edit_for = db.kv_get("await_edit")
    if reason_for:
        db.update_video(reason_for, reject_reason=text[:500])
        db.kv_set("await_reason", None)
        await update.message.reply_text(f"Noted reason for {reason_for}. Thanks!")
        return
    if edit_for:
        path = _meta_path(edit_for)
        if not path:
            await update.message.reply_text("Couldn't find that video's files.")
            db.kv_set("await_edit", None)
            return
        meta = json.loads(path.read_text())
        low = text.lower()
        if low.startswith("ig:"):
            meta["instagram"]["caption"] = text[3:].strip()[:2200]
            what = "Instagram caption"
        elif low.startswith("desc:"):
            meta["youtube"]["description"] = text[5:].strip()[:4900]
            what = "YouTube description"
        else:
            meta["youtube"]["title"] = text[:100]
            db.update_video(edit_for, title=text[:100])
            what = "YouTube title"
        path.write_text(json.dumps(meta, indent=2))
        db.update_video(edit_for, metadata_json=meta)
        await update.message.reply_text(f"Updated {what} for {edit_for}. Send another edit, "
                                         f"or tap ✅ Approve on the video. /cancel to stop editing.")
        return
    await update.message.reply_text(HELP)


def _platform_id(url: str) -> str | None:
    import re
    m = re.search(r"(?:shorts/|v=|youtu\.be/)([A-Za-z0-9_-]{11})", url) or re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    rows = db.approved_videos()
    if not rows:
        await update.message.reply_text("Nothing approved and waiting to post.")
        return
    await update.message.reply_text("Approved, waiting to post:\n" +
                                    "\n".join(f"- {r['id']}: {r['title']}" for r in rows[:30]))


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    for k in ("await_edit", "await_reason", "await_link"):
        db.kv_set(k, None)
    await update.message.reply_text("OK, nothing pending.")


async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    rows = db.videos_with_status("pending_review")
    if not rows:
        await update.message.reply_text("Nothing waiting for review.")
        return
    await update.message.reply_text("Waiting for review:\n" + "\n".join(f"- {r['id']}: {r['title']}" for r in rows))


async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _owner(update):
        return
    from .summary import summary_text
    await update.message.reply_text(summary_text())


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"Your chat id is {update.effective_chat.id}.\n{HELP}")


def run_bot() -> None:
    load_config()
    app = Application.builder().token(secret("TELEGRAM_BOT_TOKEN")).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("queue", cmd_queue))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Review bot running")
    app.run_polling()
