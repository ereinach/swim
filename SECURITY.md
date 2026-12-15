# Security

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub:
**Security → Report a vulnerability** on this repository. Say what you found, how to reproduce it, and what it lets
someone do. You will get an answer within a week.

## What to know before you run Swim

Swim runs AI agents with a shell on your computer. Read this once.

- **It listens on `127.0.0.1:4747` only**: other machines on your network cannot reach it. Do not put it on a
  public address.
- **Agents are Claude Code with your permissions.** Tool calls go through Swim's approvals (allow, ask, deny, per
  workspace), and a permission mode per workspace says how much is asked: every tool use, or only what is critical and what
  loses your work (a payment, deleting production data, deleting files outside the thread's copy, a local file sent
  out), or, in the loosest mode, only a payment or deleting production data. `!!go` in a message asks only those two
  for the turn it starts. This lowers the risk; it is not a sandbox.
- **Agents on Codex run in Codex's own sandbox instead.** Codex has no tool to hand a question to, as Claude Code
  does, so Swim's approvals and tool preferences do not apply there, and nothing is put to you during a turn. The
  permission mode becomes Codex's sandbox: Plan only is read-only; Ask everything, Careful and Balanced
  write in the thread's copy, the knowledge base, the history and the uploads only, with the network open (the agent
  reaches Swim with it); Broad is `danger-full-access`; Free, no sandbox at all. The floor Swim keeps
  in every mode on Claude Code (asking before organizing your accounts, or deleting production data) is not there.
- **Workspaces are compartments, not walls.** An agent's calls to Swim are limited to its own workspace, and it is
  given only the accounts, tools and keys ticked for it. But an agent with a shell can still read other files your
  user can read, unless its tool permissions stop it. Run Swim on a machine where that is acceptable, or under a
  user account of its own.
- **Keys stay on your machine**, in `~/.swim/`, readable by your user only. The Composio key and the GitHub token used to file
  issues and open pull requests on Swim's repository are never given to an agent; git gets that token only in the one
  push you click, never on disk.
- **What you browse in the desktop window's browser** is the workspace's profile: sign in there only to what its agents
  may use.
