# Your YouTube channels (Instagram is switched off for now)

All channels can sit under **one Google account** as "brand channels": in YouTube go to
**Settings → Add or manage your channel(s) → Create a channel**. Each one is a separate channel with its own
name, subscribers and monetization.

| Account name in `config.yaml` | Channel | What it posts | Footage allowed |
|---|---|---|---|
| `gta6` ⭐ | **Wanted Level** (@WantedLevel-w1v), main priority | GTA 6 streamer clips **plus 1 original GTA 6 news/facts video a day**; 3 posts a day in total | Campaigns, streamers who said yes, and the agent's own graphics |
| `main` | Business Breakdowns | Original faceless explainers, 1 a day | Agent-made only |
| `bollywood` | **Bollywood Box Office** | Original box-office and money breakdowns, 1 a day | Agent-made only. Interview clips later, only with permission |
| `streams` | e.g. "<Streamer> Clips" | Streamer highlights | Paid clipping campaigns (Content Rewards) |

## Bollywood Box Office (original videos)

Made by the same pipeline as Business Breakdowns, but with an Indian English voice, an orange accent
colour and rupee (₹ crore) charts. Formats rotate between: budget vs collection, where a ticket's money
goes, flop autopsy, surprise hit, star-fee maths and OTT/rights deals.

Built-in safety rules:
- **No film footage, trailers, posters or actor photos.** Only stock video and the agent's own charts.
- **Box-office numbers are labelled as estimates.** Each video says "reportedly" or names the tracker, and
  says whether a figure is India net, India gross or worldwide.
- **No gossip.** Star fees are presented as reports. Nothing about private lives or anyone's talent.

Make one right now: `.venv/bin/python main.py produce --channel bollywood --count 1`

## The one rule that protects every channel

Only clip footage you **recorded yourself**, got from a **paid clipping campaign**, or have **written permission**
to use. Re-uploading clips downloaded from YouTube, TV, Netflix or Instagram gets copyright strikes
(3 strikes = the channel is deleted) and YouTube won't monetize it. The agent enforces this:
- it refuses links from YouTube, Twitch, Kick, TikTok and Instagram;
- a `licensed` source won't run until `permission_note` says who gave permission.

## GTA 6 channel (main priority)

You don't need to own GTA 6. GTA 6 streamers pay clippers per view, and their campaigns give you
permission to use their stream footage. In early December 2026, directories listed dozens of live GTA 6
campaigns. Steps, about 5 minutes per campaign:
1. On **contentrewards.com** (or another clipping platform), search "GTA 6" and join a live campaign.
2. Copy its requirements into the `gta6-streamer` block in `config.yaml` and set `active: true`.
   Copy the block (with a new `id`) for each extra campaign.
3. Add the campaign's footage: `.venv/bin/python main.py clip-add gta6-streamer "<Drive or file link>"`,
   or drop files into `data/clip_inbox/gta6-streamer/`.
4. GTA 6 sources have `priority: 10`, so they use the daily clip budget before anything else.

Check each campaign's rules, because some don't allow posting on YouTube or limit clip length.

Your own gameplay, for later if you buy the game:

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

## Wanted Level original videos (GTA 6 news and facts)

Every morning the agent makes one original GTA 6 video: sales and records by the numbers, news
explained, rumour vs confirmed, how Rockstar makes money, world facts and price checks. It uses web
research with sources, an AI voice, generic stock video (neon cities, police lights, sports cars) and its
own pink-accent charts. **No game footage, trailers, screenshots or logos**, so there's no copyright risk and
the videos can earn ads. Rumours are always labelled as unconfirmed.

Make one now: `.venv/bin/python main.py produce --channel gta6 --count 1`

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
