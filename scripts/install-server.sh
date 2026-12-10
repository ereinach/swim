#!/bin/sh
# Install Swim as an always-on server on Ubuntu 26.04 or 24.04 (docs/HOSTING.md). Run it as the account Swim will run
# as (not root), from the folder this repository was cloned or copied to. Safe to run twice: what is there is kept.
#   scripts/install-server.sh
set -eu
cd "$(dirname "$0")/.."
REPO="$PWD"
BIN="$HOME/.local/bin"
export PATH="$BIN:$PATH"

echo "== packages (git, node for MCP servers, curl)"
sudo apt-get update -qq
sudo apt-get install -y -qq git curl nodejs npm ca-certificates >/dev/null

echo "== uv"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

echo "== Claude Code"
command -v claude >/dev/null || curl -fsSL https://claude.ai/install.sh | bash

echo "== Tailscale"
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh

echo "== Swim's Python"
# The server's own browser is optional (docs/HOSTING.md): where it was installed, it is kept.
extra=""; [ -e .venv/bin/playwright ] && extra="--extra browser"
uv sync --quiet $extra

echo "== settings ($HOME/.swim/server.env)"
mkdir -p "$HOME/.swim"
if [ ! -e "$HOME/.swim/server.env" ]; then
  umask 077
  cat > "$HOME/.swim/server.env" <<'ENV'
# Read by the systemd unit. See docs/HOSTING.md.
# This machine's tailnet name, as Tailscale Serve shows it:
SWIM_HOSTS=
# Your Tailscale login: requests through Tailscale Serve that carry it are yours.
SWIM_OWNERS=
# From `claude setup-token`: Claude Code on your subscription, without a browser here.
CLAUDE_CODE_OAUTH_TOKEN=
ENV
  umask 022
fi

echo "== systemd unit (a user service, kept running after you log out)"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/swim.service" <<UNIT
[Unit]
Description=Swim
After=network-online.target

[Service]
WorkingDirectory=$REPO
EnvironmentFile=-%h/.swim/server.env
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=%h/.local/bin/uv run swim serve
Restart=always
RestartSec=3
# Agents and terminals are detached from the server: a restart of Swim must not stop them.
KillMode=process

[Install]
WantedBy=default.target
UNIT

echo "== updates (every hour: pull from origin, restart only when something new came)"
cat > "$HOME/.config/systemd/user/swim-update.service" <<UNIT
[Unit]
Description=Update Swim from its remote
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=$REPO
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/bin/sh $REPO/scripts/update-server.sh
UNIT
cat > "$HOME/.config/systemd/user/swim-update.timer" <<UNIT
[Unit]
Description=Update Swim every hour

[Timer]
OnCalendar=hourly
RandomizedDelaySec=5min
# A check missed while the machine was off runs when it is back.
Persistent=true

[Install]
WantedBy=timers.target
UNIT

sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now swim
systemctl --user enable --now swim-update.timer

cat <<NEXT

Swim runs on 127.0.0.1:4747. What is left (docs/HOSTING.md):
  sudo tailscale up                 join your tailnet
  sudo tailscale serve --bg 4747    HTTPS on https://<this machine>.<tailnet>.ts.net
  claude setup-token                then put the token in ~/.swim/server.env
  edit ~/.swim/server.env         SWIM_HOSTS and SWIM_OWNERS
  systemctl --user restart swim
NEXT
