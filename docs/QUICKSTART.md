# Quick start (GTA 6 clips first)

Only you can do steps 1–4, because they need your identity or payment. Everything after that is one
command.

1. **YouTube:** go to Settings → Add or manage your channel(s) → Create a channel, and name it "GTA 6 Clips".
2. **Campaign:** on contentrewards.com, join a GTA 6 campaign that allows YouTube Shorts. Send Claude its
   requirements.
3. **Two keys** (save them in your phone notes; never paste them into a chat):
   - **Claude:** go to platform.claude.com, open Billing and add $10, then open API Keys and click Create Key.
   - **Telegram:** message @BotFather, send `/newbot`, and copy the token.
4. **Server:** at hetzner.com/cloud, create a server with Ubuntu 24.04, 4 CPU and 8 GB RAM.
   Also create a GitHub read-only token: GitHub → Settings → Developer settings → Fine-grained tokens,
   choose only shorts-agent, and set Contents to Read-only.

5. **On the server.** On Windows open PowerShell; on Mac open Terminal. Then type:

```bash
ssh root@YOUR_SERVER_IP
```
```bash
git config --global credential.helper store && git clone https://github.com/95zsfcrj4b-ui/shorts-agent.git && cd shorts-agent && bash deploy/setup.sh
```

The second command asks for your GitHub username and token, installs everything (about 10 minutes), then
asks you to paste each key. It checks each key works and connects Telegram for you: you just press
**START** on your bot when it says so. Optional keys can be skipped with Enter.

Send Claude a screenshot of the final check. It shows no keys.
