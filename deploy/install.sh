#!/usr/bin/env bash
# One-time server setup. Run from the project folder:  bash deploy/install.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(whoami)"
TZ_NAME="${1:-America/New_York}"

echo "==> Installing system packages (needs sudo)"
sudo apt-get update -q
sudo apt-get install -y -q ffmpeg fonts-inter fontconfig python3-venv python3-pip git util-linux
sudo timedatectl set-timezone "$TZ_NAME" || true

echo "==> Python environment"
python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
mkdir -p "$DIR/logs" "$DIR/data"
[ -f "$DIR/.env" ] || { cp "$DIR/.env.example" "$DIR/.env"; chmod 600 "$DIR/.env"; echo "Created .env - fill in your keys."; }

echo "==> Telegram review bot service"
sed -e "s#__DIR__#$DIR#g" -e "s#__USER__#$USER_NAME#g" "$DIR/deploy/shorts-bot.service" \
  | sudo tee /etc/systemd/system/shorts-bot.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now shorts-bot.service

echo "==> Daily schedule (cron)"
( crontab -l 2>/dev/null | grep -v "shorts-agent-managed" || true
  sed -e "s#__DIR__#$DIR#g" "$DIR/deploy/crontab.txt" | grep -v '^#' | grep -v '^$' | sed 's/$/ # shorts-agent-managed/'
) | crontab -
echo "Done. Check with:  .venv/bin/python main.py check"
