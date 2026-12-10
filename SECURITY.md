# Security

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub:
**Security → Report a vulnerability** on this repository. Say what you found, how to reproduce it, and what it lets
someone do. You will get an answer within a week.

## What to know before you run Swim

Swim runs AI agents with a shell on your computer. Read this once.

- **It listens on `127.0.0.1:4747` only**, by default. Reaching it from another device goes through
  [Tailscale Serve](docs/HOSTING.md) and an owner token, or a Tailscale login you list in `SWIM_OWNERS`. Do not put it
  on a public address.
- **Agents are Claude Code with your permissions.** Tool calls go through Swim's approvals (allow, ask, deny, per
  workspace), and a permission mode per workspace says how much is asked: every tool use, or only what cannot be
  taken back (deleting files outside the thread's copy, `git push`, sending data out), or, in the loosest mode, only
  deleting production data. This lowers the risk; it is not a sandbox.
- **Workspaces are compartments, not walls.** An agent's calls to Swim are limited to its own workspace, and it is
  given only the accounts, tools and keys ticked for it. But an agent with a shell can still read other files your
  user can read, unless its tool permissions stop it. Run Swim on a machine where that is acceptable, or under a
  user of its own (as [docs/HOSTING.md](docs/HOSTING.md) does).
- **Keys stay on your machine**, in `~/.swim/`, readable by your user only. The Composio key and the token used to file
  issues are never given to an agent.
- **What you browse in the desktop window's browser** is the workspace's profile: sign in there only to what its agents
  may use.
