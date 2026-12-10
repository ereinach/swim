#!/bin/sh
# Run the test suite on Linux, in a throwaway Docker container: the check that Swim still runs headless
# on a server (private/docs/HOSTING.md). Needs Docker; nothing is installed on this computer.
#   scripts/test-linux.sh            the whole suite
#   scripts/test-linux.sh -k remote  pytest's own arguments
set -eu
cd "$(dirname "$0")/.."
command -v docker >/dev/null || { echo "Docker is not installed: the Linux check is skipped." >&2; exit 0; }
exec docker run --rm -v "$PWD:/src:ro" -w /work ghcr.io/astral-sh/uv:python3.12-bookworm sh -c '
  set -e
  apt-get update -qq >/dev/null && apt-get install -y -qq git nodejs >/dev/null
  git config --global user.email test@example.com && git config --global user.name test
  git config --global init.defaultBranch main
  tar -C /src --exclude=.venv --exclude=node_modules --exclude=.swim -cf - . | tar -xf -
  uv run --quiet pytest -q "$@"
' sh "$@"
