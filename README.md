# Shorts Agent: Business Breakdowns

An automated "content team" that researches, writes and edits original faceless short videos
(YouTube Shorts and Instagram Reels) about **how businesses really make money**. Nothing is posted until
you approve it.

**Status:** Phase 2 (content pipeline), clipping and Phase 3 (publishing) are built. Analytics and learning (Phase 4) come next.

**Channels:** Business Breakdowns and Bollywood Box Office (original videos, 1 a day each), plus streamer clips. See
**[docs/CHANNELS.md](docs/CHANNELS.md)**. Instagram is switched off for now and can be turned back on in `config.yaml`.

**New here? Start with [docs/QUICKSTART.md](docs/QUICKSTART.md)** (one command after you have your keys).

Publishing setup: see **[docs/PHASE3_SETUP.md](docs/PHASE3_SETUP.md)**.

## What happens every day

1. **6:00:** the agent picks a fresh idea. Ideas come from current business news and trends, and later
   from what performed well.
2. It **researches the facts on the web** (with sources) and writes a 20–45 second script.
   The script has a hook in the first 2 seconds, a clear payoff and a call to action.
3. It makes the **voiceover**, finds **royalty-free stock footage**, draws **original charts and number
   graphics**, adds **animated captions** and **background music**, and renders a 1080×1920 video.
4. It writes separate **titles, descriptions, hashtags and a cover image** for YouTube and Instagram.
5. You get the video **on Telegram** with three buttons: ✅ Approve, ✏️ Edit, ❌ Reject.
6. **9:00:** a short daily summary arrives: what's waiting, what's queued, and costs.

### Built-in safety rules
- **Original only.** It writes original scripts and uses its own graphics plus free stock footage from
  Pexels and Pixabay, which allow commercial use. No clips from other creators, TV, movies or music.
- **No repetition.** Formats and hook styles rotate. Ideas too close to a past video are dropped,
  the same company isn't covered twice within 30 days, and near-duplicate scripts are refused.
- **Facts come with sources.** Every number needs a source URL. The sources go into the YouTube
  description and `research.md`.
- **AI disclosure.** The YouTube "altered or synthetic content" flag is set because the voice is AI.
- **Secrets stay private.** Keys live only in `.env`, which is never uploaded. No passwords are stored.

## Accounts and keys you need for Phase 2

Do these once, then paste each key into the `.env` file. About 30–40 minutes in total.

| # | What | Cost | Steps |
|---|---|---|---|
| 1 | **Claude API key** (writing and research) | Pay as you go, about $10–20/month | Go to **platform.claude.com** and sign up. Open **Billing** and add $10 credit. Open **API Keys**, click **Create Key**, and copy it into `ANTHROPIC_API_KEY`. |
| 2 | **Google Cloud project + Text-to-Speech key** (voice) | Free for about 1M characters a month, which is roughly 1,500 videos | Go to **console.cloud.google.com** and create a project named "shorts-agent". Turn on billing (needed even for the free tier). Search for **"Cloud Text-to-Speech API"** and click **Enable**. Go to **APIs & Services → Credentials → Create credentials → API key**, then **Edit key → API restrictions → Restrict key → Cloud Text-to-Speech API**. Copy the key into `GOOGLE_TTS_API_KEY`. You'll reuse this project for YouTube in Phase 3. |
| 3 | **Pexels API key** (stock video) | Free | Go to **pexels.com/api**, sign up, and request a key. Paste it into `PEXELS_API_KEY`. |
| 4 | **Pixabay API key** (backup stock video) | Free | Sign up at **pixabay.com**, open **pixabay.com/api/docs**, and copy your key into `PIXABAY_API_KEY`. |
| 5 | **Telegram bot** (approvals and alerts) | Free | In Telegram, message **@BotFather** and send `/newbot`. Pick a name, then copy the token into `TELEGRAM_BOT_TOKEN`. Once the server is running, open your new bot and press **Start**. It replies with your chat id; put it into `TELEGRAM_CHAT_ID` and restart the bot (`sudo systemctl restart shorts-bot`). |
| 6 | **Music** | Free | Download 10–20 tracks into `assets/music/` (see `assets/music/README.md`). |
| 7 | **A small cloud server** | About $5–7/month | For example **Hetzner CX22** (2 CPU, 4 GB) or **DigitalOcean** Basic 2 GB, running **Ubuntu 24.04**. |

Optional: for a more natural voice, set `tts.provider: elevenlabs` in `config.yaml`. It needs an
ElevenLabs subscription (about $22/month for 2 videos a day) and `ELEVENLABS_API_KEY`.

## Server setup (copy and paste)

Log in to your server (the provider shows you how). Then run:

The code is in a **private** GitHub repository, so the server needs a read-only key to download it:
1. On GitHub, go to **Settings → Developer settings → Personal access tokens → Fine-grained tokens →
   Generate new token**. Under *Repository access*, choose **Only select repositories → shorts-agent**.
   Under *Permissions*, set **Contents → Read-only**. Copy the token.
2. On the server:

```bash
git config --global credential.helper store      # remembers the token for future updates
git clone https://github.com/95zsfcrj4b-ui/shorts-agent.git
# Username: your GitHub username.  Password: paste the token (nothing shows while you paste - that's normal)
cd shorts-agent
bash deploy/install.sh America/New_York      # use your own time zone
nano .env                                    # paste your keys, then Ctrl+O, Enter, Ctrl+X
.venv/bin/python main.py check               # everything should say OK
.venv/bin/python main.py produce --demo      # offline test video; uses no API credit
.venv/bin/python main.py produce --count 1   # first real video; arrives in Telegram
```

**Getting updates later:** run `git pull`, then `.venv/bin/pip install -r requirements.txt`, then
`sudo systemctl restart shorts-bot`.

The installer sets up:
- the Telegram bot, which runs all the time and restarts itself;
- the daily schedule (cron): videos at 6:00, summary at 9:00, an idea top-up every Monday, clipping
  every hour, posting checks every 10 minutes, and an Instagram login refresh every Sunday.

## Everyday use (a few minutes a day)

- Watch the video in Telegram, then tap **✅ Approve** or **❌ Reject**. If you reject, you can add a
  one-line reason, which helps it learn.
- **✏️ Edit:** send a new YouTube title. To change other text, start your message with `ig:` for the
  Instagram caption or `desc:` for the YouTube description.
- `/pending` lists videos waiting for review, `/queue` lists approved videos waiting to post, and
  `/summary` shows today's status.
- **At posting time (manual mode):** Telegram sends the video and the text to copy. Post it from your
  phone, tap **✅ I posted it**, and paste the link.
- Files are in `data/pending/<id>/`: `video.mp4`, `cover.jpg`, `metadata.json`, `script.json`,
  and `research.md` (with sources).

## Settings (`config.yaml`)

| Setting | What it does |
|---|---|
| `production.videos_per_day` | How many videos to make each morning for main |
| `channels.<name>` | Other original channels (e.g. `bollywood`): only the settings that differ from main |
| `channel.name` | Your channel name |
| `publishing.auto_publish` | Leave `false`. If `true`, videos are approved automatically and posted on schedule. |
| `publishing.accounts.*` | Per account and platform: on/off, `mode` (api/manual), posts per day, post times |
| `tts.provider` | `google` (default), `elevenlabs`, or `espeak` (robotic, testing only) |
| `visuals.accent` | Highlight colour for captions and numbers |
| `music.volume` | Background music level under the voice |

## Clipping for paid campaigns (Content Rewards)

This is a second income stream that runs alongside the main channel. Streamers and brands pay per
1,000 views for clips of their content. The agent finds the best moments in a stream and cuts them into
vertical clips with captions and a hook title. You approve them in Telegram, just like the main videos.

**Important rules**
- **Use separate channels** for clips (`gta6`, `streams`, `bollywood`). See docs/CHANNELS.md. YouTube
  won't monetize reposted clips even with permission, and mixing them in would put the main channel at risk.
- **Only use footage the campaign allows.** Use the source files or Drive links the campaign provides, or
  a VOD you saved with the platform's own download button. The agent refuses YouTube, Twitch, Kick and
  TikTok links, because downloading from those sites breaks their terms.
- **Disclose it's paid.** Each clip's caption includes the campaign's disclosure (default `#ad`), and the
  YouTube upload is marked as paid promotion.
- **Submitting the link is manual.** As far as I could find, Content Rewards has no public API. After a
  clip posts (Phase 3), Telegram sends you the link to submit, usually within the campaign's
  30-minute window. It takes about 1 minute per clip.

**Setting up a campaign (about 5 minutes per campaign)**
1. At **contentrewards.com**, join a streamer campaign. Read its requirements box.
2. Copy those requirements into `config.yaml` under `clipping.campaigns`: hashtags, mentions,
   caption text, minimum and maximum length, pay rate. Set `active: true`.
3. Choose a layout:
   - `blur_fill`: the whole stream with a blurred background (safe default);
   - `split`: the streamer's camera on top and the gameplay below. Set `facecam_box` to where the
     camera sits in the stream, e.g. `[0.0, 0.0, 0.25, 0.25]` means the top-left quarter;
   - `center_crop`: for "just chatting" streams where the person fills the frame.
4. Add source videos either way:
   - `.venv/bin/python main.py clip-add <campaign-id> "<Google Drive or direct file link>"`, or
   - upload video files into `data/clip_inbox/<campaign-id>/`. They're picked up every hour.
5. Each new clip arrives in Telegram with a virality score and the reason it was picked.
6. When the campaign pays you, record it with `.venv/bin/python main.py payout 25.00 <campaign-id>`.
   Earnings appear in the summaries.

**Your own gameplay (GTA 6):** use a source with `type: own_footage` and `content: gameplay`. These clips
get no #ad and no submission reminder. Moments are picked from loud peaks plus frames from the video.
**Bollywood interviews:** `type: licensed` only works once `permission_note` is filled in.

How it picks moments: the agent transcribes the stream on your server (free) and finds unusually loud
moments such as shouting or laughing. Claude then picks self-contained moments that start with a
strong first 2 seconds and include a payoff. It skips anything offensive and never reuses the same
moment twice. Bad words in captions are masked unless `allow_profanity: true`.

Cost: about $0.05–0.20 of Claude usage per stream, depending on length. A 2-hour stream takes about
20–40 minutes to transcribe on a small server.

## Running costs (estimate at 2 videos/day)

| Item | Per video | Per month |
|---|---|---|
| Claude (research, script, ideas) | about $0.20–0.35 | about $12–20 |
| Google voice | $0 (free tier) | $0 |
| Stock footage | $0 | $0 |
| Server | n/a | about $5–7 |
| **Total** | | **about $17–27** |

Actual costs are tracked in the database and shown in the daily summary and the weekly report.

## When something goes wrong

- Each video is made independently. If one fails, the others still get made, and you get a ⚠️ Telegram
  alert with the reason.
- Network and API errors are retried automatically, with increasing waits between tries.
- Logs: `logs/agent.log` (app) and `logs/cron.log` (scheduled runs).
- `python main.py check` shows any missing keys.

## For developers

```
main.py               command line (check, ideas, produce, bot, summary)
config.yaml           settings          .env  secrets (git-ignored)
agent/ideas.py        trend research + idea generation + variety rotation
agent/scriptwriter.py fact research (web search) + script writing + validation
agent/llm.py          Claude API wrapper (web search, structured JSON, cost tracking)
agent/tts.py          Google / ElevenLabs / espeak voice with word timings
agent/stock.py        Pexels + Pixabay footage (avoids reusing clips)
agent/cards.py        original stat / list / bar-chart / title graphics
agent/captions.py     animated word-by-word captions (ASS)
agent/assemble.py     FFmpeg assembly, music ducking, cover image
agent/pipeline.py     end-to-end production -> data/pending
agent/review_bot.py   Telegram approve / edit / reject
agent/dedupe.py       near-duplicate checks       agent/db.py  SQLite storage
agent/clipping.py     campaign clips: transcript -> best moments -> 9:16 clips
agent/transcribe.py   local speech-to-text (faster-whisper) + loudness peaks
agent/publisher.py    posting schedule, retries, manual-mode reminders, clip submission pings
agent/youtube.py      YouTube OAuth + resumable upload  agent/instagram.py  Reels publishing
agent/storage.py      temporary R2 links for Instagram
tests/                offline tests:  .venv/bin/python -m pytest -q
```

Claude calls turn on the API's server-side refusal fallback (beta). To turn it off, remove `betas` and
`fallbacks` in `agent/llm.py`.
