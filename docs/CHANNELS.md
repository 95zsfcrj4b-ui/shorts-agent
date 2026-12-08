# Your YouTube channels (Instagram is switched off for now)

All channels can sit under **one Google account** as "brand channels": in YouTube go to
**Settings → Add or manage your channel(s) → Create a channel**. Each one is a separate channel with its own
name, subscribers and monetization.

| Account name in `config.yaml` | Channel | What it posts | Footage allowed |
|---|---|---|---|
| `main` | Business Breakdowns | Original faceless explainers (made by the agent) | Agent-made only |
| `gta6` | e.g. "GTA 6 Moments" | Short GTA 6 clips | **Your own recorded gameplay**, or a GTA streamer's paid campaign |
| `streams` | e.g. "<Streamer> Clips" | Streamer highlights | Paid clipping campaigns (Content Rewards) |
| `bollywood` | e.g. "Bollywood Talks" | Interview moments | **Only** a clipping campaign or written permission |

## The one rule that protects every channel

Only clip footage you **recorded yourself**, got from a **paid clipping campaign**, or have **written permission**
to use. Re-uploading clips downloaded from YouTube, TV, Netflix or Instagram gets copyright strikes
(3 strikes = the channel is deleted) and YouTube won't monetize it. The agent enforces this:
- it refuses links from YouTube, Twitch, Kick, TikTok and Instagram;
- a `licensed` source won't run until `permission_note` says who gave permission.

## GTA 6 channel

GTA 6 is due **19 November 2026** on PS5 and Xbox. Two ways to fill this channel:

1. **Your own gameplay (best long-term).** Record with the console's built-in capture (PS5: Create button →
   start recording; Xbox: Capture button), or with a capture card. Copy the files to the server into
   `data/clip_inbox/gta6-mine/` (or use `main.py clip-add gta6-mine <Drive link>`). Then set
   `active: true` for `gta6-mine` in `config.yaml`.
   Rockstar lets fans post their own gameplay. Their rules: no videos that are just story cutscenes, no
   spoilers of unreleased content, no cheats or mod menus.
2. **GTA streamer campaigns.** If a GTA streamer runs a Content Rewards campaign, fill in `gta6-streamer`
   from the campaign's requirements box.

The agent works without anyone talking: it finds loud moments (crashes, explosions, chases), looks at
frames from the video, and picks clips. It avoids **gore in the first 7 seconds**, because YouTube won't put
ads on that. It also reminds you to check this in Telegram.

**Money, honestly:** gameplay Shorts pay little from ads, roughly $0.05–0.40 per 1,000 views. Growth is the
real prize. A channel with 1,000 subscribers and 10 million Shorts views in 90 days can join the YouTube
Partner Program. Rockstar's policy is written for non-commercial fan videos, so ad income from GTA clips is a
grey area. Many channels do it, but it's Rockstar's call.

## Streamer clips channel

This is the paid route that already works: Content Rewards pays about $1 per 1,000 views. Set up each
campaign as described in the README ("Clipping").

## Bollywood interview clips

This is the risky one, so it's **off until you have permission**. Interviews belong to the TV channel,
YouTube show or podcast that filmed them. Clipping them without permission breaks your rule #1 and copyright
law. Even with permission, YouTube treats it as "reused content" and usually won't pay ad money.

Ways to do it properly:
- **A clipping campaign** for a Bollywood podcast or show. Few exist today; I found no Hindi or Bollywood
  campaigns on Content Rewards as of late November 2026. Check again regularly. Use `type: campaign`.
- **Ask a podcast or interview channel directly.** Smaller Bollywood podcasts often welcome clip pages,
  which act as free promotion for them. Get a "yes" by email, then fill `permission_note` and `credit`
  in `bollywood-licensed` and set `active: true`.
- **An original alternative** the agent can make today: Bollywood *business* breakdowns, such as box-office
  maths, star fees and why films flop. They use the same pipeline as `main` and carry no copyright risk.
  Ask me if you want this.

## Connecting the channels

While YouTube is in manual mode (the default until Google approves your API audit), nothing needs
connecting: Telegram sends you each video with its title and description at posting time. Once you switch a
channel to `mode: api`, connect it once:

```bash
.venv/bin/python main.py connect-youtube main
```
```bash
.venv/bin/python main.py connect-youtube gta6
```
```bash
.venv/bin/python main.py connect-youtube streams
```
```bash
.venv/bin/python main.py connect-youtube bollywood
```

When Google asks which channel to use, pick the matching one.
