#!/bin/sh
# Bring Swim up to date from its remote, then restart it, only when something new came (docs/HOSTING.md).
# Run every hour by the swim-update timer that scripts/install-server.sh sets; safe to run by hand.
#   scripts/update-server.sh
# It only fast-forwards: if this copy has commits of its own, or changes that the update would overwrite,
# it leaves everything as it is and says why in the log (journalctl --user -u swim-update).
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"

branch=$(git rev-parse --abbrev-ref HEAD)
git fetch --quiet origin "$branch"
before=$(git rev-parse HEAD)
if [ "$before" = "$(git rev-parse "origin/$branch")" ]; then
  exit 0  # nothing new
fi
if ! git merge --ff-only --quiet "origin/$branch"; then
  echo "Not updated: $branch has commits or changes of its own here. Left as it is."
  exit 0
fi
echo "Updated $branch: $(git log --oneline "$before..HEAD" | wc -l | tr -d ' ') new commits, up to $(git rev-parse --short HEAD)."
# The server's own browser is optional (docs/HOSTING.md): where it was installed, it is kept.
extra=""; [ -e .venv/bin/playwright ] && extra="--extra browser"
uv sync --quiet $extra
# Agents and terminals are detached (KillMode=process): they keep going through the restart.
systemctl --user restart swim
