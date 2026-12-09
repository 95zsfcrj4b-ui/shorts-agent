#!/usr/bin/env python3
"""Shorts Agent command line.

  python main.py setup               # guided setup: paste keys, connect Telegram automatically
  python main.py check               # check keys and tools are set up
  python main.py ideas               # top up the idea backlog
  python main.py produce             # make today's videos (videos_per_day from config.yaml)
  python main.py produce --count 1   # make one video
  python main.py produce --demo      # offline test video (no API keys needed)
  python main.py produce --channel bollywood --count 1   # one video for one channel
  python main.py bot                 # run the Telegram review bot (keeps running)
  python main.py summary             # send the daily summary to Telegram

  Clipping (paid clipping campaigns):
  python main.py clip-add CAMPAIGN_ID FILE_OR_LINK   # add a source video (file, direct link, Drive link)
  python main.py clip                # clip everything new (also checks data/clip_inbox/<campaign>/)
  python main.py payout 12.50 CAMPAIGN_ID            # record money received, for reports

  Publishing:
  python main.py connect-youtube main        # one-time login (also: gta6, streams, bollywood)
  python main.py connect-instagram main      # one-time token setup (Instagram is off for now)
  python main.py publish                     # post whatever is due now (cron runs this every 10 min)
  python main.py publish-now VIDEO_ID youtube|instagram   # post one approved video immediately
  python main.py refresh-tokens              # keep Instagram tokens alive (cron, weekly)
"""
from __future__ import annotations

import argparse
import shutil
import sys

from agent.config import PATHS, MissingSecret, load_config, secret
from agent.log import get_logger
from agent.retry import PermanentError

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
    print("\nPublishing (Phase 3):")
    from agent import instagram, youtube
    from agent.config import ROOT
    yt_api = any((a.get("youtube") or {}).get("mode") == "api" for a in cfg.publishing.accounts.values())
    if yt_api or youtube.CLIENT_SECRET.exists():
        print(f"{'OK ' if youtube.CLIENT_SECRET.exists() else 'MISSING'} secrets/google_client_secret.json")
    for account, acfg in cfg.publishing.accounts.items():
        for platform, mod in (("youtube", youtube), ("instagram", instagram)):
            pc = acfg.get(platform) or {}
            if not pc.get("enabled"):
                continue
            if pc.get("mode") == "manual":
                print(f"OK  {platform} '{account}': manual mode (Telegram reminders)")
            else:
                found = mod.token_path(account).exists()
                print(f"{'OK ' if found else 'MISSING'} {platform} '{account}' connected"
                      + ("" if found else f"  -> main.py connect-{platform} {account}"))
    if any((a.get("instagram") or {}).get("mode", "api") == "api" and (a.get("instagram") or {}).get("enabled")
           for a in cfg.publishing.accounts.values()):
        r2 = all(secret(k, required=False) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"))
        print(f"{'OK ' if r2 else 'MISSING'} Cloudflare R2 keys (needed for Instagram api mode)")
    PATHS.ensure()
    print("\nAll set!" if ok else "\nSome items are missing - see README 'Accounts and keys'.")
    return 0 if ok else 1


def _channels(args) -> list[str]:
    from agent.config import original_channels
    return [args.channel] if getattr(args, "channel", None) else original_channels()


def cmd_setup(_args) -> int:
    from agent.setup_wizard import run
    run()
    return 0


def cmd_ideas(args) -> int:
    from agent.config import use_channel
    from agent.ideas import refill
    for ch in _channels(args):
        with use_channel(ch):
            added = refill()
        print(f"{ch}: added {added} ideas.")
    return 0


def cmd_produce(args) -> int:
    from agent.config import use_channel
    from agent.pipeline import produce
    chans = ["main"] if args.demo and not args.channel else _channels(args)
    ok = True
    for ch in chans:
        with use_channel(ch):
            count = args.count or int(load_config().production.videos_per_day)
        made = produce(count, demo=args.demo, channel=ch)
        print(f"{ch}: made {len(made)}/{count} videos: {', '.join(made) or '-'}")
        ok &= len(made) == count
    return 0 if ok else 1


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


def cmd_connect_youtube(args) -> int:
    from agent.youtube import connect
    connect(args.account)
    return 0


def cmd_connect_instagram(args) -> int:
    from agent.instagram import connect
    connect(args.account)
    return 0


def cmd_publish(_args) -> int:
    from agent.publisher import run
    n = run()
    print(f"Posts made/started: {n}")
    return 0


def cmd_publish_now(args) -> int:
    from agent.publisher import publish_now
    publish_now(args.video_id, args.platform)
    return 0


def cmd_refresh_tokens(_args) -> int:
    from agent import instagram, notify
    for account in load_config().publishing.accounts:
        if instagram.token_path(account).exists():
            try:
                instagram.refresh(account)
            except Exception as e:  # noqa: BLE001
                notify.alert(f"Instagram token refresh failed for '{account}': {e}. "
                             f"Reconnect with: main.py connect-instagram {account}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Shorts Agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("setup", help="guided setup: paste keys, connect Telegram").set_defaults(fn=cmd_setup)
    ip = sub.add_parser("ideas")
    ip.add_argument("--channel", help="only this channel (default: all)")
    ip.set_defaults(fn=cmd_ideas)
    pr = sub.add_parser("produce")
    pr.add_argument("--channel", help="only this channel, e.g. main or bollywood (default: all)")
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
    for name, fn in (("connect-youtube", cmd_connect_youtube), ("connect-instagram", cmd_connect_instagram)):
        sp = sub.add_parser(name)
        sp.add_argument("account", help="account name from publishing.accounts, e.g. main, gta6, streams, bollywood")
        sp.set_defaults(fn=fn)
    sub.add_parser("publish").set_defaults(fn=cmd_publish)
    pn = sub.add_parser("publish-now")
    pn.add_argument("video_id")
    pn.add_argument("platform", choices=["youtube", "instagram"])
    pn.set_defaults(fn=cmd_publish_now)
    sub.add_parser("refresh-tokens").set_defaults(fn=cmd_refresh_tokens)
    args = p.parse_args()
    try:
        return args.fn(args)
    except MissingSecret as e:
        print(f"Setup needed: {e}")
        return 2
    except PermanentError as e:
        print(f"Problem: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
