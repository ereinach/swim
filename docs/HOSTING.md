# Hosting Swim on an always-on machine

Swim can run on a machine that never sleeps (an old MacBook at home running Ubuntu, or a small VPS), so agents
keep working when the owner's Mac is closed. The owner reaches it from the Mac and the phone over
[Tailscale](https://tailscale.com), a private network between their own devices. Nothing is exposed to the internet.

```
 Mac (desktop window or browser) ─┐                       ┌─ Swim on 127.0.0.1:4747
                                   ├─ tailnet, HTTPS ─ Tailscale Serve ─┤   agents, terminals, git
 Phone (browser) ─────────────────┘                       └─ ~/.swim, the workspace folders
```

## What runs where

Swim itself needs no screen: `swim serve` runs the server, the agents (Claude Code) and the routines. The rest
works the same from any browser. A few things need the Mac itself, and say so when Swim is elsewhere:

| On the Mac only | On a remote Swim |
|---|---|
| **Open in** (Finder, VS Code…) | hidden; the route refuses: it would open on the server |
| **Import from Contacts** | export a vCard from Contacts on the Mac and drop it on Import people |
| **The system's folder picker** | Swim's own picker lists the server's folders |
| **A project's dev server** | it runs on the server; Swim carries it to you at `https://<machine>/dev/<port>/`, hot reload included (`/dev/off` stops it) |
| **Building a macOS app** | the server is Linux: set the Mac as the workspace's build machine (Preferences, Access, Build machine). Agents build and open the app there |
| **The projector's browser** | it is in the desktop window. With the window closed, agents act in the server's own browser instead, signed in to the sites you shared (section 6) |
| **LinkedIn's reader** | in the desktop window only: it works while the window on the Mac is open, and sends what it reads to the server |
| **Keeping the computer awake** for a session limit | not needed: the server does not sleep |

Signing Claude Code in from the page gives a link to the sign-in page and a code to paste back, instead of opening a
browser on the server. The simplest is `claude setup-token`, below.

## 1. The machine: a MacBook Pro 2012 running Ubuntu Server

The main path: an old MacBook Pro (2012) at home, wiped to **Ubuntu Server 26.04 LTS** (24.04 works the same), plugged in, lid closed. 8 GB of
memory is comfortable (each agent is a Claude Code process, a few hundred MB), and an SSD helps a lot: git and the
mail store read many small files. A VPS works too (section 9).

### Install Ubuntu

1. On the Mac you use, download the Ubuntu Server LTS image (ubuntu.com/download/server) and write it to a USB key of
   4 GB or more with balenaEtcher (it erases the key).
2. Plug the key into the MacBook, power it on holding **Option** (⌥), pick **EFI Boot**. The pointer freezes: that is
   the Mac handing over. Give it up to two minutes before the boot menu shows. If nothing ever comes, reset the Mac's
   settings memory (hold Cmd+Option+P+R at power on until the second chime) and try the other USB port; a black screen
   after the menu is the graphics: press `e` on "Try or Install Ubuntu Server" (the arrows first, to stop its countdown),
   add `nomodeset` at the end of the `linux` line, F10.
3. In the installer:
   - **Search for third-party drivers**: tick it. With a network it finds the Wi-Fi driver; without, nothing breaks.
   - **Network**: `enp2s0f0` is the Ethernet port, `enx…` a phone shared over USB. With neither, **Continue without
     network**: everything the installer needs is on the key.
   - **Storage**: use the entire disk (this wipes macOS). **Untick LVM**: one plain partition, the whole disk usable.
     **Never encrypt it**: a password at each boot would keep the machine stuck after a power cut, lid closed.
   - **Profile**: name the server (`swim`); keep the username and password in your password manager, `sudo` and
     `ssh` ask for them. Skip Ubuntu Pro. Tick **Install OpenSSH server**. No snaps.
4. At the first boot the login line hides under cloud-init's messages: press Enter.

Forgot the username? At boot, press Esc 2 or 3 times for the GRUB menu (more, and you land at `grub>`: type
`normal`), **Advanced options**, the **(recovery mode)** line, **root**. There `getent passwd 1000` gives the username
(its first word); `mount -o remount,rw /` then `passwd <username>` sets a new password. The keyboard there may be
American: `/` is the key right of the full stop.

**The network.** The 2012 MacBook's Wi-Fi is a Broadcom chip (BCM4331) whose driver is not on the installer. The
simplest is Ethernet for good: the unibody models have a port, the Retina ones take Apple's Thunderbolt-to-Ethernet
adapter. A machine that never moves is better on a cable anyway. For Wi-Fi, install with a cable (or a phone shared
over USB, which Ubuntu takes as a network), then:

```sh
sudo add-apt-repository -y restricted         # the driver is in "restricted", off after an install without network
sudo apt-get update
sudo apt-get install -y linux-headers-$(uname -r) broadcom-sta-dkms wpasupplicant    # Broadcom's driver, "wl" (bcmwl-kernel-source before 24.04)
sudo modprobe wl
```

and name the network in `/etc/netplan/50-wifi.yaml` (`sudo chmod 600` it):

```yaml
network:
  version: 2
  wifis:
    wlp3s0:                 # `ip link` gives the name
      dhcp4: true
      access-points:
        "Home network":
          password: "its password"
```

`sudo netplan apply`. A kernel update rebuilds the driver by itself (DKMS).

### Lid closed, never asleep

In `/etc/systemd/logind.conf`, under `[Login]`:

```ini
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
```

then `sudo systemctl restart systemd-logind`. Make sure nothing else puts it to sleep:

```sh
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```

The screen turns itself off after ten minutes on Ubuntu Server's console; add `consoleblank=60` to
`GRUB_CMDLINE_LINUX_DEFAULT` in `/etc/default/grub` and `sudo update-grub` for one minute. Leave the lid slightly
open if the machine runs hot: on these models part of the air goes out by the hinge. `sudo apt-get install mbpfan`
drives the fans better than the default.

### Boot again after a power cut

A Mac's firmware has no setting for it, and no BIOS menu. On Intel Macs of that age the chipset holds the switch
itself, a register (`AFTERG3_EN`) that `setpci` clears so the machine starts when power comes back:

```sh
sudo setpci -s 00:1f.0 0xa4.b=0
```

It does not survive every power loss, so set it at each boot, with `/etc/systemd/system/autopoweron.service`:

```ini
[Unit]
Description=Start again when power comes back

[Service]
Type=oneshot
ExecStart=/usr/bin/setpci -s 00:1f.0 0xa4.b=0

[Install]
WantedBy=multi-user.target
```

`sudo systemctl enable --now autopoweron`. Then try it: shut down, take out the power cord, wait, plug it in. If it does
not start, the machine needs a press on the power button after a cut; with a healthy battery inside (below) a short cut
never turns it off at all. Swim then starts by itself (the systemd service, section 2), and so do the threads that
were working (`agent.resume_all`).

### The old battery

A 2012 battery has a decade of charge in it, and sitting plugged in at full charge all year is what wears it most.

- **Keep it while it is healthy**: it is then a free UPS, the machine rides through a power cut. Watch it:

  ```sh
  upower -i $(upower -e | grep BAT)    # capacity, state, energy-full against energy-full-design
  ```

  A capacity under about 50 %, or the battery reported as not present, is the time to take it out.
- **Look at it every few months**: a swollen battery lifts the trackpad, bends the bottom case, or stops the lid from
  closing flat. Then unplug the machine and take it out at once; never charge a swollen battery.
- **Taking it out**: on the 13" and 15" unibody models it is held by a few screws (one tri-wing on some) under the
  bottom case; on the Retina models it is glued, and best left to a repair shop. Without it the machine runs on the
  power adapter alone, and a power cut turns it off: the `setpci` service above brings it back.

Make an account for Swim, or use your own. Everything below runs as that account, not root.

## 2. Install

Copy Swim's repository to the machine (git clone, or rsync of the folder), then from it:

```sh
scripts/install-server.sh
```

It installs git, Node (for the MCP servers agents start), [uv](https://docs.astral.sh/uv/), Claude Code and Tailscale,
then a systemd user service that starts Swim at boot and again if it stops. By hand, it is:

```sh
sudo apt-get install -y git curl nodejs npm
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash
curl -fsSL https://tailscale.com/install.sh | sh
uv sync
```

and the unit, `~/.config/systemd/user/swim.service`:

```ini
[Unit]
Description=Swim
After=network-online.target

[Service]
WorkingDirectory=/home/you/swim
EnvironmentFile=-%h/.swim/server.env
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=%h/.local/bin/uv run swim serve
Restart=always
RestartSec=3
# Agents and terminals are detached from the server: a restart of Swim must not stop them.
KillMode=process

[Install]
WantedBy=default.target
```

```sh
sudo loginctl enable-linger $USER     # the service keeps running after you log out
systemctl --user enable --now swim
journalctl --user -u swim -f        # its log
```

"Restart Swim" in Settings works as on the Mac: the server starts itself again, the agents keep going.

### Staying up to date

The script also sets a timer, `swim-update.timer`: every hour it runs `scripts/update-server.sh`, which fetches the
branch the server's copy is on from `origin`, fast-forwards it, runs `uv sync` and restarts Swim, only when
something new came. The agents keep going through the restart.

It never merges: if the server's copy has commits or changes of its own, it leaves it as it is and says so in its log.
So the code you change on the Mac reaches the server once it is pushed to `origin` (`git push` from the Mac).

```sh
systemctl --user list-timers swim-update     # when it runs next
systemctl --user start swim-update           # update now
journalctl --user -u swim-update             # what each run did
systemctl --user disable --now swim-update.timer   # stop updating by itself
```

A private repository needs the server to be able to fetch it: a deploy key (read only) on GitHub, or `gh auth login`.
Changes to the desktop window (`desktop/`) are on the Mac, not here: they come with a `git pull` there.

### When Swim is worked on from the server itself

Once the threads that change Swim run on the server, the server's copy is where the work lands, and the direction turns
around: the server sends to `origin`, nothing comes back from it. Then:

```sh
systemctl --user disable --now swim-update.timer      # nothing to fetch: the server's copy is ahead
git config --global user.name Swim                    # the commits made on the server, under a name of their own
git config --global user.email swim@noreply.invalid
git remote set-url origin git@github.com:<you>/<repo>.git   # over SSH, with the deploy key
```

On GitHub, give the deploy key write access (the repository's Settings → Deploy keys → Allow write access). Then push
when you like, or let Swim do it: "Push to the remote after a merge" is one of the habits Swim suggests, in the
workspace's Preferences → Habits, off until you add it there.

## 3. Claude Code on your subscription

Agents run as the `claude` command on the server, signed in to your Claude account. There is no browser there, so:

```sh
claude setup-token
```

It prints a link: open it on the Mac or the phone, sign in, paste the code back. It then prints a long-lived token. Put
it in `~/.swim/server.env` as `CLAUDE_CODE_OAUTH_TOKEN=…` and restart Swim (`systemctl --user restart swim`).
Every agent inherits it, and uses your subscription as on the Mac.

Or sign in the ordinary way: run `claude` once, type `/login`, open the link it prints on another device and paste the
code back. Both keep working until you sign out or the token expires (a year for `setup-token`).

## 4. Reaching it: Tailscale

```sh
sudo tailscale up                    # sign the machine in to your tailnet
sudo tailscale serve --bg 4747       # https://<machine>.<tailnet>.ts.net -> 127.0.0.1:4747
```

Serve needs HTTPS turned on for the tailnet once: in Tailscale's admin console, DNS, enable MagicDNS and HTTPS
Certificates. `tailscale serve status` shows the address. `sudo tailscale set --ssh` also lets you reach the machine
by `ssh` over the tailnet, with no key to copy and port 22 closed to the house's network if you like.

Swim keeps listening on 127.0.0.1 only. Tailscale Serve gives it a real HTTPS address on the tailnet, with a
certificate: the browser's microphone (voice) needs one. Install Tailscale on the Mac and the phone and sign them in to
the same tailnet.

Then tell Swim, in `~/.swim/server.env`:

```sh
SWIM_HOSTS=machine.tailnet.ts.net    # the address it answers to; any other Host is refused
SWIM_OWNERS=you@example.com          # your Tailscale login, comma separated if several
```

### Who is the owner

On the Mac, a request from the computer itself is the owner's. On a server, a request from the network is the
owner's only when it shows one of (`swim/remote.py`):

- **Your Tailscale login**: Tailscale Serve adds `Tailscale-User-Login` to each request it passes on, and Swim takes it
  from Serve only (the request must come from the machine itself). Listed in `SWIM_OWNERS`, it is yours. Nothing to
  type on the phone.
- **The owner token**, in `~/.swim/token` (made the first time it is asked for, readable by its account only).
  `swim token https://machine.tailnet.ts.net` prints a sign-in link: opened once in a browser, it leaves the token as a
  cookie there. For a device not on the tailnet's login, or without Serve.

Anything else gets "This Swim is not yours yet". An agent's badge is never taken from the network: agents call the
server from the machine itself. The other rules stay: the Host check, and the `X-Swim` header on every write.

Without Tailscale Serve, `swim serve --bind 0.0.0.0` (or `SWIM_BIND=0.0.0.0`) listens on every interface, and
the token is then the only way in. Prefer Serve: it adds HTTPS, and keeps the port closed outside the tailnet.

## 5. The desktop window on the Mac

```sh
swim app --server https://machine.tailnet.ts.net --token <the token>
```

The token is the one `swim token` prints on the server. The window remembers both (`~/.swim/desktop.json`, readable
by you only) and starts no server on the Mac. `swim app --server local` goes back to the Mac's own Swim.

From the menu bar icon you can switch without the command line: "Connect to another Swim…" asks for the address and
token, "Show this computer's Swim" goes back. The window then restarts itself on the new choice.

To have the icon at every login, run `swim app --autostart on` once (a LaunchAgent on a Mac, an autostart entry
elsewhere; `off` removes it). It runs `swim app --update`, which first runs `git pull --ff-only` in the checkout (offline or diverged, it just opens as it is), then shows the remembered server.

## 6. A browser on the server, for when the Mac is off

Some services have no API: a bank, a tax office's portal. An agent acts on them in the workspace's browser, in the
desktop window, signed in as you left it. With the window closed that browser is gone. So the server can have one of
its own, with no screen, and you choose which sign-ins it may use.

Install it once on the server (it is optional: Swim runs without it):

```sh
cd ~/swim
uv sync --extra browser        # Playwright, which drives the browser
uv run swim browser install    # fetches its Chromium (about 130 MB, in ~/.cache/ms-playwright)
sudo .venv/bin/python -m playwright install-deps chromium    # the system libraries Chromium needs, once
uv run swim browser check      # opens a page with it, and says so
systemctl --user restart swim
```

Then, on the Mac, share a sign-in:

1. In a workspace, open the site in the projector's browser and sign in, as always.
2. Click the **lock** in the browser's bar, then **Share with the server**. The lock closes and takes the accent colour.
3. That is all. The desktop app sends that site's sign-in (its cookies, and what its pages keep in their storage) to
   the server, and sends it again whenever it changes.

From then on, when the window is closed, an agent of that workspace that uses the browser gets the server's, signed
in as you were. When the window is open, it gets the Mac's pane, as before. The rules do not change: a click that
sends, pays or deletes waits for your answer in the thread, and a password is never typed.

What to know:

- **Only what you share leaves the Mac**: one site, for one workspace. Preferences → Access lists a workspace's
  shared sites, each with Stop sharing, which removes the sign-in from the server.
- **Where it is kept**: `<workspace>/.swim/runs/browser/<site>.json` on the server, readable by Swim's user only,
  never in git. It is not encrypted: whoever takes the server's disk has those sessions. Share accordingly.
- **Both ways**: a site may replace its cookie at each visit. What the server's browser changed comes back to the Mac's
  profile when the window opens, so neither signs the other out. When both changed, the Mac wins.
- **When a site asks the server to sign in** (a code, a session that ended), the agent stops and the lock shows a dot;
  a line above the workspace says so. Sign in again on the Mac: the fresh sign-in is sent by itself.
- **LinkedIn is never shared**: it looks for browsers with no screen. It stays on the Mac's reader.
- A site that ties a session to the device may refuse the server's browser whatever is shared. The server's browser
  presents itself as the Mac's does, and a server at home shares your home address; on a VPS expect more refusals.

## 7. Moving your workspaces over

Stop Swim on the Mac first (quit it from the menu bar): two Swarmies on the same mailboxes and threads would each
do the work. Then copy, from the Mac:

```sh
rsync -a ~/.swim/ server:.swim/                         # Zero, settings, People, keys
rsync -a ~/.claude/projects/ server:.claude/projects/       # the agents' conversations, so threads carry on
rsync -a "/Users/you/Local Sites/project/" server:code/project/   # each workspace folder, .git and .swim with it
```

Copy each workspace's whole folder rather than cloning it: each thread's branch (`swim/<thread id>`) and its
worktree live only there. Leave out `node_modules` and `.venv` if you like (`--exclude`), and install them again there.

The paths are not the same on Linux. On the server, once, with Swim stopped:

```sh
systemctl --user stop swim
uv run swim relocate /Users/you /home/you      # the old prefix, then the new one
systemctl --user start swim
```

It rewrites the workspaces' folders in `~/.swim/config.json`, repairs each folder's worktrees (`git worktree
repair`) and renames Claude Code's conversations, kept under the folder's path. Run it again for each other prefix
(`"/Users/you/Local Sites" /home/you/code`). Then check the apps in Settings: Composio's accounts come with
`~/.swim`; a web session signed in to in the Mac's window stays in that window.

## 8. Backups

What is only on the server: `~/.swim` (Zero, People, settings, the mail kept) and each workspace folder's `.swim/`
and unmerged branches. A nightly copy is enough:

```sh
# crontab -e
0 3 * * * tar -czf ~/backups/swim-$(date +\%a).tgz --exclude=node_modules --exclude=.venv -C ~ .swim code
```

seven files, one per weekday, rewritten each week. Copy them off the machine from time to time (rsync to the Mac, or
any tool you trust). Pushing each project's main branch to its remote, as usual, keeps the code safe on its own.

## 9. Or: a VPS

When the MacBook is not there (a move, a dead disk), a VPS takes its place; the fallback picked is **OVHcloud VPS-2**
(Ubuntu 26.04). Section 1 is then only: make the VPS with Ubuntu 26.04 and your SSH key, log in,
make an account for Swim. Open no port: install Tailscale first (section 4) and close SSH to the internet in the
provider's firewall once `tailscale ssh` works. Sections 2 to 8 are the same. Move the workspaces over as in section 7,
from the MacBook rather than the Mac; `swim relocate` is then not needed when the paths are the same.

## Checking it on Linux

`scripts/test-linux.sh` runs the test suite in a throwaway Linux container (Docker), so a change that assumes macOS
shows before it reaches the server.
