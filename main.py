#!/usr/bin/env python3
"""Shorts Agent command line.

  python main.py check               # check keys and tools are set up
  python main.py ideas               # top up the idea backlog
  python main.py produce             # make today's videos (videos_per_day from config.yaml)
  python main.py produce --count 1   # make one video
  python main.py produce --demo      # offline test video (no API keys needed)
  python main.py bot                 # run the Telegram review bot (keeps running)
  python main.py summary             # send the daily summary to Telegram

  Clipping (paid clipping campaigns):
  python main.py clip-add CAMPAIGN_ID FILE_OR_LINK   # add a source video (file, direct link, Drive link)
  python main.py clip                # clip everything new (also checks data/clip_inbox/<campaign>/)
  python main.py payout 12.50 CAMPAIGN_ID            # record money received, for reports
"""
from __future__ import annotations

import argparse
import shutil
import sys

from agent.config import PATHS, MissingSecret, load_config, secret
from agent.log import get_logger

log = get_logger("main")


def cmd_check(_args) -> int:
    cfg = load_config()
    ok = True
    for tool in ("ffmpeg", "ffprobe", "fc-match"):
        found = shutil.which(tool)
        print(f"{'OK ' if found else 'MISSING'} {tool}")
        ok &= bool(found)
    needed = {"ANTHROPIC_API_KEY": True, "TELEGRAM_BOT_TOKEN": True, "TELEGRAM_CHAT_ID": True}
    provider = cfg.tts.provider
    if provider == "google":
        needed["GOOGLE_TTS_API_KEY"] = True
    elif provider == "elevenlabs":
        needed["ELEVENLABS_API_KEY"] = True
    for k, req in needed.items():
        val = secret(k, required=False)
        print(f"{'OK ' if val else 'MISSING'} {k}")
        ok &= bool(val) or not req
    stock = [k for k in ("PEXELS_API_KEY", "PIXABAY_API_KEY") if secret(k, required=False)]
    print(f"{'OK ' if stock else 'MISSING'} stock footage key (Pexels or Pixabay): {', '.join(stock) or 'none'}")
    ok &= bool(stock)
    from agent.assemble import pick_music
    print(f"{'OK ' if pick_music() else 'NOTE'} music tracks in {cfg.music.folder}"
          f"{'' if pick_music() else ' (none yet - videos will have voice only)'}")
    PATHS.ensure()
    print("\nAll set!" if ok else "\nSome items are missing - see README 'Accounts and keys'.")
    return 0 if ok else 1


def cmd_ideas(_args) -> int:
    from agent.ideas import refill
    added = refill()
    print(f"Added {added} ideas.")
    return 0


def cmd_produce(args) -> int:
    from agent.pipeline import produce
    count = args.count or int(load_config().production.videos_per_day)
    made = produce(count, demo=args.demo)
    print(f"Made {len(made)}/{count} videos: {', '.join(made) or '-'}")
    return 0 if len(made) == count else 1


def cmd_bot(_args) -> int:
    from agent.review_bot import run_bot
    run_bot()
    return 0


def cmd_summary(_args) -> int:
    from agent.notify import send_text
    from agent.summary import summary_text
    text = summary_text()
    print(text)
    send_text(text)
    return 0


def cmd_clip_add(args) -> int:
    from agent.clipping import ingest, process_source
    sid = ingest(args.campaign, args.ref)
    print(f"Added source #{sid}. Clipping now...")
    made = process_source(sid)
    print(f"Made {len(made)} clips: {', '.join(made) or '-'}")
    return 0


def cmd_clip(_args) -> int:
    from agent.clipping import run_inbox
    made = run_inbox()
    print(f"Made {len(made)} clips: {', '.join(made) or '-'}")
    return 0


def cmd_payout(args) -> int:
    from agent import db
    db.add_payout(args.usd, args.campaign, args.note or "")
    print(f"Recorded ${args.usd:.2f}" + (f" for {args.campaign}" if args.campaign else ""))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Shorts Agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("ideas").set_defaults(fn=cmd_ideas)
    pr = sub.add_parser("produce")
    pr.add_argument("--count", type=int)
    pr.add_argument("--demo", action="store_true", help="offline test with a built-in script")
    pr.set_defaults(fn=cmd_produce)
    sub.add_parser("bot").set_defaults(fn=cmd_bot)
    sub.add_parser("summary").set_defaults(fn=cmd_summary)
    ca = sub.add_parser("clip-add")
    ca.add_argument("campaign")
    ca.add_argument("ref")
    ca.set_defaults(fn=cmd_clip_add)
    sub.add_parser("clip").set_defaults(fn=cmd_clip)
    po = sub.add_parser("payout")
    po.add_argument("usd", type=float)
    po.add_argument("campaign", nargs="?")
    po.add_argument("--note")
    po.set_defaults(fn=cmd_payout)
    args = p.parse_args()
    try:
        return args.fn(args)
    except MissingSecret as e:
        print(f"Setup needed: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
