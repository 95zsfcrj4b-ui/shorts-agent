#!/usr/bin/env bash
# Everything in one go: installs the software, then asks for your keys.
#   bash deploy/setup.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"
[ -x .venv/bin/python ] || bash deploy/install.sh "${1:-America/New_York}"
.venv/bin/python main.py setup
