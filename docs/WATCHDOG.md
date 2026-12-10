# A watchdog for a Swim server

Not part of Swim, and not set up by `scripts/install-server.sh`: what we run on our own server (Linux, systemd,
Tailscale Serve, as in [HOSTING.md](HOSTING.md)), written down for anyone who wants the same. Copy what follows by hand.

## Why

systemd starts Swim again when it stops, not when it hangs: still running, answering nothing. Neither does it see
Tailscale stuck after the router restarts, when the machine answers ping but every connection through the tailnet
hangs, and the desktop window shows a black screen. Two timers run one script every minute:

- `swim-watchdog.timer` (your user's): asks Swim on `127.0.0.1:4747`; three minutes without an answer, it restarts Swim.
- `swim-watchdog-tailscale.timer` (the system's, as only root restarts `tailscaled`): when Swim answers on the machine
  but not through its Tailscale Serve address, three minutes in a row, it restarts `tailscaled`. Serve's setting is
  kept through it.

Any HTTP answer counts, even a refusal; only silence does not. Each restarts the same thing at most once per 15
minutes: a fault a restart does not fix is left in the log for you. The agents keep going through a restart of Swim.

## 1. The script

Save it as `~/watchdog-server.sh` on the server (anywhere works; the units below name its place), `chmod +x` it.

```sh
#!/bin/sh
# The server's watchdog (docs/WATCHDOG.md): restarts what hangs without stopping. systemd restarts Swim when it exits;
# this catches what is still running but answers nothing. Run every minute by two timers (docs/WATCHDOG.md):
#   scripts/watchdog-server.sh swim        as Swim's account: Swim answers on 127.0.0.1, or its service is restarted
#   watchdog-server.sh tailscale   as root: Swim answers through Tailscale Serve, or tailscaled is restarted
# A restart takes three checks in a row without an answer (three minutes), and comes at most once per 15 minutes.
# What it does is in the log: journalctl --user -u swim-watchdog, journalctl -u swim-watchdog-tailscale.
set -u
PORT="${SWIM_PORT:-4747}"
FAILS=3        # checks in a row without an answer before a restart
QUIET=900      # seconds between two restarts of the same thing
WAIT=20        # seconds an answer may take

mode="${1:-}"
case "$mode" in
  swim) dir="${XDG_RUNTIME_DIR:-/tmp}/swim-watchdog" ;;
  tailscale) dir="/run/swim-watchdog" ;;
  *) echo "usage: $0 swim|tailscale" >&2; exit 2 ;;
esac
mkdir -p "$dir"
count="$dir/$mode.fails"
last="$dir/$mode.restarted"
now=$(date +%s)

# Any HTTP status is an answer: only a connection that hangs or is refused is not.
answers() { [ "$(curl -s -o /dev/null -m "$WAIT" -w '%{http_code}' "$@")" != "000" ]; }

ok() { rm -f "$count"; exit 0; }

failed() {  # $1: what did not answer; $2...: the restart
  what="$1"; shift
  n=$(( $(cat "$count" 2>/dev/null || echo 0) + 1 ))
  echo "$n" > "$count"
  echo "No answer from $what ($n of $FAILS)."
  [ "$n" -lt "$FAILS" ] && exit 0
  since=$(( now - $(cat "$last" 2>/dev/null || echo 0) ))
  if [ "$since" -lt "$QUIET" ]; then
    echo "Not restarting: restarted ${since}s ago. Look at the logs."
    exit 0
  fi
  echo "Restarting: $*"
  echo "$now" > "$last"
  rm -f "$count"
  "$@"
  exit 0
}

local_ok() { answers -H 'X-Swim: 1' "http://127.0.0.1:$PORT/api/state"; }

if [ "$mode" = swim ]; then
  # Starting, stopping or stopped: systemd's business, not a hang.
  [ "$(systemctl --user show swim -p ActiveState --value)" = active ] || ok
  local_ok && ok
  # Agents and terminals are detached (KillMode=process): they keep going through the restart.
  failed "Swim on 127.0.0.1:$PORT" systemctl --user restart swim
fi

# tailscale: only when Swim itself answers, else the other check has it.
local_ok || ok
status=$(timeout "$WAIT" tailscale status --json 2>/dev/null)
if [ -z "$status" ]; then
  failed "tailscaled (tailscale status hangs or fails)" systemctl restart tailscaled
fi
self=$(printf '%s' "$status" | python3 -c '
import json, sys
s = json.load(sys.stdin)
me = s.get("Self") or {}
ips = [ip for ip in me.get("TailscaleIPs") or [] if "." in ip]
print(s.get("BackendState", ""), (me.get("DNSName") or "").rstrip("."), ips[0] if ips else "")
' 2>/dev/null)
set -- $self
state="${1:-}"; host="${2:-}"; ip="${3:-}"
# Signed out or turned off: a restart would not change it.
[ "$state" = Running ] || { echo "Tailscale is $state: nothing to restart."; ok; }
[ -n "$host" ] && [ -n "$ip" ] || ok
# Serve not set up for Swim: nothing to check.
timeout "$WAIT" tailscale serve status 2>/dev/null | grep -q ":$PORT" || ok
answers --resolve "$host:443:$ip" "https://$host/" && ok
failed "Swim through Tailscale Serve (https://$host)" systemctl restart tailscaled
```

## 2. The timers

Run on the server, as the account that runs Swim, with `WATCHDOG` set to where you saved the script:

```sh
WATCHDOG="$HOME/watchdog-server.sh"

cat > "$HOME/.config/systemd/user/swim-watchdog.service" <<UNIT
[Unit]
Description=Restart Swim when it stops answering

[Service]
Type=oneshot
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/bin/sh $WATCHDOG swim
UNIT
cat > "$HOME/.config/systemd/user/swim-watchdog.timer" <<UNIT
[Unit]
Description=Check Swim answers, every minute

[Timer]
OnBootSec=3min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
UNIT

# tailscaled is the system's: restarting it takes root, so this half is a system timer.
sudo tee /etc/systemd/system/swim-watchdog-tailscale.service >/dev/null <<UNIT
[Unit]
Description=Restart tailscaled when Swim answers but not through Tailscale Serve
After=tailscaled.service

[Service]
Type=oneshot
ExecStart=/bin/sh $WATCHDOG tailscale
UNIT
sudo tee /etc/systemd/system/swim-watchdog-tailscale.timer >/dev/null <<UNIT
[Unit]
Description=Check Swim answers through Tailscale, every minute

[Timer]
OnBootSec=3min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now swim-watchdog.timer
sudo systemctl daemon-reload
sudo systemctl enable --now swim-watchdog-tailscale.timer
```

## 3. Watching it, turning it off

```sh
journalctl --user -u swim-watchdog           # what it saw and did
journalctl -u swim-watchdog-tailscale
systemctl --user disable --now swim-watchdog.timer               # turn either off
sudo systemctl disable --now swim-watchdog-tailscale.timer
```

## Two things it cannot do for you

Reserve the server's address on the router (DHCP reservation), so that the house's network still reaches it by the
same address after the router restarts. And add your Mac's key to `~/.ssh/authorized_keys` on the server: when the
tailnet is what hangs, `ssh` over the house's network is the way in.
