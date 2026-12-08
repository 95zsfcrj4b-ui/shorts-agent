# Phase 3 setup: publishing to YouTube and Instagram

**Instagram is switched off for now.** Skip sections B and C until you turn it back on in `config.yaml`.

YouTube channels: **main** (Business Breakdowns), **gta6**, **streams** and **bollywood**. See
[CHANNELS.md](CHANNELS.md).

It takes about 60–90 minutes in total, done once. Commands are run on your server inside the
`shorts-agent` folder.

> **How posting works on day 1.** YouTube only lets an app post **public** videos after Google has audited
> it, which takes weeks. Until then, YouTube runs in **manual mode**: at each posting time, Telegram sends you
> the video plus ready-to-copy title and description. You upload it from the YouTube app (about 2 minutes),
> then tap **✅ I posted it** and paste the link. Instagram can post automatically from day 1.

---

## A. YouTube (Google Cloud), about 30 minutes

**A1. Turn on the YouTube APIs.** Go to **console.cloud.google.com** and select your `shorts-agent` project (the
one from Phase 2). Open **APIs & Services → Library** and enable:
- **YouTube Data API v3**
- **YouTube Analytics API** (used for stats in Phase 4)

**A2. Set up the consent screen.** Open **Google Auth Platform** (or "OAuth consent screen" in older menus).
- *Branding:* app name `Shorts Agent`, with your email as the support and developer contact.
- *Audience:* **External**. Under *Test users*, add your own Google account.
- *Data access → Add or remove scopes:* add `.../auth/youtube.upload`, `.../auth/youtube.readonly` and
  `.../auth/yt-analytics.readonly`. Save.

**A3. Publish the app (important).** Under *Audience*, click **Publish app** so it moves to **In production**.
If you skip this, Google logs you out every 7 days.
When you log in later, Google will say *"Google hasn't verified this app"*. That's expected because it's your
own private app. Click **Advanced**, then **Go to Shorts Agent**.

**A4. Create the login file.** Open **Clients → Create client**, choose application type **Desktop app**, name
it `shorts-agent-server`, and click **Create**. Then **download the JSON file**. Put it on the server as
`secrets/google_client_secret.json`. One way: run `mkdir -p secrets && nano secrets/google_client_secret.json`,
open the downloaded file in Notepad, copy everything, paste it into nano, then save with Ctrl+O, Enter, Ctrl+X.

**A5. Create the two channels.** Both can sit under the same Google account. In YouTube, go to
**Settings → Add or manage your channel(s) → Create a channel** and create:
- `Business Breakdowns` (or your chosen name)
- your GTA 6 channel, your streamer clips channel and (later) your Bollywood channel

**A6. Connect each channel.**

```bash
.venv/bin/python main.py connect-youtube main
.venv/bin/python main.py connect-youtube gta6
.venv/bin/python main.py connect-youtube streams
```

Each command prints a link. Open it, pick the **right channel** when Google asks which channel to use,
and click Allow. The browser then lands on a page that won't load (its address starts with
`http://localhost:8080`). Copy that whole address and paste it into the server.

**A7. Request the audit.** This is what allows automatic public uploads.
1. Open Google's **"YouTube API Services – Audit and Quota Extension Form"**. Search for that title or go to
   support.google.com/youtube/contact/yt_api_form.
2. Choose the audit for an **existing API client**. Describe the app: *"Private, internal tool that uploads
   Shorts to my own channels after I approve each video. No other users. Uses
   videos.insert and Analytics reports for my own channels."* Give your Google Cloud **project number**,
   which is on the Cloud console home page.
3. Google may ask for screenshots or a short screen recording of the flow. Ask me and I'll help you
   prepare them.
4. When it's approved, change `mode: manual` to `mode: api` under `youtube:` in `config.yaml`. That makes
   YouTube posting fully automatic.

Until then, if you set `mode: api`, videos still upload but stay **locked private**. The system detects this
and warns you.

---

## B. Instagram, about 20 minutes per account

**B1. Switch to a professional account.** In the Instagram app, go to **Settings → Account type and tools →
Switch to professional account → Creator**. Do this for both accounts (main and clips).

**B2. (Optional but recommended) Facebook Page.** Creating a Facebook Page for each brand and linking it in
**Accounts Center** helps with brand deals and Meta Business Suite. Our posting doesn't need it.

**B3. Create a Meta app** (one app covers both accounts).
1. Go to **developers.facebook.com → My Apps → Create app**.
2. Use case: **"Manage messaging & content on Instagram"**. Name it `Shorts Agent`.
3. In the app, open **Instagram → API setup with Instagram login**.

**B4. Generate a token for each account.** In *Generate access tokens*, click **Add account** and log in with
the Instagram account. If Instagram shows a tester invite, accept it under Instagram **Settings → Website
permissions → Apps and websites → Tester invites**. Click **Generate token** and copy it. Make sure the
token's permissions include `instagram_business_basic`, `instagram_business_content_publish` and
`instagram_business_manage_insights`.
Your app can stay in **Development mode**. That's fine for posting to your own accounts.

**B5. Connect each account on the server.**

```bash
.venv/bin/python main.py connect-instagram main     # paste the main account's token
.venv/bin/python main.py connect-instagram clips    # paste the clips account's token
```

Tokens last 60 days. The server refreshes them every Sunday automatically, and you get a Telegram alert
if one ever needs reconnecting.

---

## C. Cloudflare R2: temporary video links for Instagram (about 10 minutes, free)

Instagram's API downloads each video from a web link. The system uploads the video to your private R2
storage, gives Instagram a link that expires in 2 hours, and deletes the file after posting.

1. Sign up at **dash.cloudflare.com** and open **R2 Object Storage**. It asks for a card, but the free tier
   (10 GB) is more than enough.
2. Click **Create bucket** and name it `shorts-agent-uploads`.
3. In the bucket's **Settings → Object lifecycle rules**, add a rule that deletes objects after **1 day**, as
   a safety net.
4. Go to **R2 → Manage API tokens → Create API token**. Permission: **Object Read & Write**, limited to
   that bucket. Copy the **Access Key ID** and **Secret Access Key**.
5. Your **Account ID** is shown on the R2 overview page. Put all three in `.env`:
   `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`.

---

## D. Check and test

```bash
.venv/bin/python main.py check                          # everything should say OK
.venv/bin/python main.py publish-now <VIDEO_ID> instagram   # post one approved video right now
```

After that the schedule takes over. The server checks every 10 minutes and posts at the times in
`config.yaml` under `publishing.accounts`. Default times are New York time:

| Channel | YouTube post times |
|---|---|
| main | 12:30 (1/day) |
| gta6 | 11:00, 18:00 |
| streams | 10:00, 15:00, 20:00 |
| bollywood | 09:30, 21:00 |

A post time that was missed, for example because the server was off, is still used up to 3 hours later.
Failed posts are retried 3 times, then you get an alert.

**Clips:** right after a clip goes up, Telegram sends **"🔗 SUBMIT NOW to Content Rewards"** with the link.
Paste it into the campaign within its time limit (often 30 minutes). If you'll be busy at some of the
clips' posting times, change those times in `config.yaml` to times you're usually free.

**TikTok** isn't connected yet. Its posting API also needs an app review. Tell me if you want it added.
