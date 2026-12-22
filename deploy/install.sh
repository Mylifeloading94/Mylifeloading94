#!/usr/bin/env bash
# One-command install on a fresh Ubuntu/Debian VPS (run as root):  bash deploy/install.sh <git-repo-url> [branch]
set -euo pipefail
REPO="${1:?git repo url}"; BRANCH="${2:-claude/pensive-hawking-4t56hv}"
apt-get update -qq && apt-get install -y -qq python3 python3-venv git ca-certificates
id forexbot &>/dev/null || useradd --system --create-home --shell /usr/sbin/nologin forexbot
rm -rf /opt/forex-bot && git clone --depth 1 -b "$BRANCH" "$REPO" /opt/forex-bot
python3 -m venv /opt/forex-bot/venv && /opt/forex-bot/venv/bin/pip install -q -r /opt/forex-bot/requirements.txt
mkdir -p /opt/forex-bot/results_forward && chown -R forexbot:forexbot /opt/forex-bot
if [ ! -f /etc/forex-bot.env ]; then install -m 600 /opt/forex-bot/deploy/env.example /etc/forex-bot.env; echo ">>> EDIT /etc/forex-bot.env with your credentials, then: systemctl start forex-bot"; fi
cp /opt/forex-bot/deploy/forex-bot.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable forex-bot
echo "Installed. Check first in PAPER mode if you like:  sudo -u forexbot env \$(cat /etc/forex-bot.env | xargs) /opt/forex-bot/venv/bin/python -m forex_ai.forward_live --mode paper"
echo "Start live: systemctl start forex-bot   |  logs: tail -f /opt/forex-bot/results_forward/live_run.log   |  stop: systemctl stop forex-bot  (or touch /opt/forex-bot/results_forward/KILL)"
