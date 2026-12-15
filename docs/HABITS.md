# Swim — habits

Status: built (`swim/habits.py`). What is not built is listed at the end.

A habit is "when this Swim action happens, do that". The calendar is for what happens at a time
(`CALENDAR.md`), routines are what Swim runs on its own clock (`ROUTINES.md`), habits are for what
happens because something else did.

## The actions

Each is announced from the one place it is made, with `habits.happened(wid, action, text, thread, by)`:

| action | when | its text |
|---|---|---|
| `thread.started` | a thread is started, with its first message | the message |
| `thread.replied` | the owner replies in a thread | the reply |
| `turn.ended` | an agent's turn ends | the reply |
| `thread.merged` | a thread's work is merged | the title |
| `thread.archived` | a thread is archived | the title |
| `branch.pushed` | the owner pushes the folder's branch (Push, in the branch menu) | the branch |
| `task.created` | a task is added to the backlog | the title |
| `task.done`, `task.blocked` | a task of the backlog changes to that status | the title |
| `event.due` | an event of the calendar comes due | the title |
| `command.run` | an agent ran a shell command | the command |
| `mail.waiting` | someone linked to the workspace in People waits for a reply to their email, where the workspace's H2H slider is on Drafts (h2h.py) | who wrote and the subject |

A plan's steps are not the backlog and announce nothing. `command.run` reaches Swim through a Claude Code
`PostToolUse` hook (`gate.py did`), added to a run only when some habit listens to it.

## A habit

A record of the type `habit` (`records.py`): title, `when`, `match` (a pattern searched in the action's text, empty
for every time), `do`, `what`, `on`, `everywhere`, `agent`, note.

- **`do: run`**: `what` is a shell command, run with no model in the thread's copy of the folder (the folder when
  there is no thread). Its output goes to `.swim/runs/habits.jsonl`.
- **`do: remind`**: `what` is a line the thread's agent reads at the start of its next turn, once.
- **`do: ask`**: `what` is a message to the thread's agent, which takes a turn on it. With no thread, a new one.
- **`do: tell`**: an alert to the owner, as an event of the calendar due now.
- **Scope**: the workspace's own; `everywhere` (kept in Zero) for every workspace; `agent` for one agent's threads.

## Safety

- Only the owner turns a habit on. A habit an agent writes or changes is off, and the agent is told to say so.
- What a habit does sets off no habit: its messages are signed `Habit: …`, and nothing runs while one acts.
- A habit never stops what set it off: an error is printed and the action goes on.
- `run` runs on this computer with the owner's rights, like a shortcut button: only the owner can write one that is on.

## For agents

Their prompt lists the habits that are on, and says how to propose one ("whenever … always …", or the same
correction twice after the same action). They never write the record: they put a ```habit block in the reply
(a title, then `when:`, `match:`, `do:`, `what:`, `everywhere:`, `agent:`, `note:`; `id:` to change one). Writing
a `records/habit` call is not free in auto mode, and an agent cannot answer the card.

## The card

Swim turns the block into a card with **Add to habits** and **Dismiss** (`habits.review`, `habits.decide`).
For a change it shows what changes (was / now). It warns of conflicts, found two ways:
- at once, without a model: a habit that already does the same, another that also runs a command on the same
  action, a command that is risky (`gate.risk`), an `ask` on a broad action (a model turn each time), an agent
  that does not exist;
- in the background, one Claude Code call (`habits.conflicts_with_principles`, a step): the proposal against the
  Principles of the workspace and the habits that are on. The card says "checking" until it is back.
A proposal that does not fit the type cannot be added. Adding turns the habit on: the click is the owner's.


## The owner

Preferences of a workspace, section Habits: the list with on/off and remove, Zero's `everywhere` ones, and
a few suggested ones added with a click (`habits.SUGGESTED`: rehash pyenv after an install, link a new thread
to the backlog, run the tests after a merge).

## Not built

- The principles check reads this workspace's Principles only, even for an `everywhere` habit.
- A page for a habit's history (what it did and when); today the file `runs/habits.jsonl`.
- Routines' "Swim event" triggers moving onto this (ROUTINES, Triggers).
- Actions on people, knowledge and the projector.
