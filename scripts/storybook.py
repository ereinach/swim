#!/usr/bin/env python3
"""The storybook's replies: sample replies run through Swim's own parsers, so each card it shows is the card a real reply
makes. Writes `swim/web/storybook/samples.json`, which `swim/web/storybook.html` draws with the page's own renderers.

    uv run python scripts/storybook.py

Run it again when a block's syntax or the fields its parser keeps change. It reads nothing of yours: it runs in a
throwaway Swim home, and what needs a workspace (a habit's clashes, the backlog a "later" item repeats, People) is filled
in by hand below, as the card would show it.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "swim" / "web" / "storybook" / "samples.json"
F = "```"  # a fence, so the samples read as the agent writes them

# Each story: its group, its title, the file that draws it, one line on what it is for, and the reply as an agent writes it.
STORIES = [
    ("conversation", "Markdown", "web/core.js · md()", "What every reply is drawn with: headings, lists, tables, code, paths and pointers.", f"""\
## A heading of the reply

A paragraph with **bold**, *italic*, `inline code`, a path `swim/web/core.js:151` and a [pointer to a source](swim:thread/demo/20261201-100000-abcd#4-6).

- a list item
- another, with a [web link](https://example.com)

1. a numbered step
2. and the next

| Option | Cost | Speed |
|---|---|---|
| Files | none | slow past 5,000 |
| SQLite | a binary | fast |

{F}python
def hello():
    return "a code block, with Copy"
{F}"""),
    ("cards", "Questions", "web/blocks.js · questionsCard (drawn as A2UI, web/a2ui.js)", "Questions asked one at a time, each with options.", f"""\
Two things to settle before I start.

{F}questions
? Where should the tasks be kept?
- One JSON file per task (recommended) | readable, merges well in git
- SQLite | fast queries, one binary file
?? Which systems must it run on?
- macOS
- Linux
- Windows
{F}"""),
    ("cards", "Tradeoff", "web/blocks.js · tradeoffCard", "Options side by side, the problems each one marries us to first.", f"""\
{F}tradeoff
Where should the tasks be kept?
## One JSON file per task (recommended)
+ no new dependency
- slow past a few thousand tasks
! we write our own filters and never get queries
## SQLite
+ fast queries
- a binary file
! a database that git cannot merge between branches
{F}"""),
    ("cards", "Confirm", "web/blocks.js · confirmCard", "An action that leaves the computer or cannot be undone.", f"""\
{F}confirm
Publish swim 0.4.0 to PyPI
Built from the branch at 3f2a1c, with the changelog below.
{F}"""),
    ("cards", "Approve a plan", "web/blocks.js · approveCard", "The plan, before costly work starts.", f"""\
{F}plan
- [ ] The parser
- [ ] The cards
- [ ] The tests
{F}

{F}approve
Three steps: the parser, then the cards, then the tests. Nothing outside swim/web changes.
{F}"""),
    ("cards", "Checks, passed", "web/blocks.js · checksCard", "What the agent ran to check its work.", f"""\
{F}checks
+ uv run pytest | 142 passed
+ node --check swim/web/app.js | no error
{F}"""),
    ("cards", "Checks, failed", "web/blocks.js · checksCard", "A failed check, with Fix it.", f"""\
{F}checks
+ uv run pytest | 142 passed
- node --check swim/web/app.js | SyntaxError at line 40
{F}"""),
    ("cards", "For later", "web/blocks.js · laterCard", "What is worth doing, but not now: added to the backlog with a click.", f"""\
{F}later
- A Calendar panel | the owner's and the agents' events by week
- Dark mode for the explorer | its thumbnails are too bright at night
{F}"""),
    ("cards", "Habit", "web/blocks.js · habitCard", "A habit proposed, with Add to habits and Dismiss.", f"""\
{F}habit
Rehash pyenv after an install
when: command.run
match: \\b(pip3?|pipx)\\s+install\\b
do: run
what: pyenv rehash
note: A new command is found by the terminals right away.
{F}"""),
    ("cards", "Actions", "web/actions.js · actionsCard", "Changes to apply, one click each, with Discuss and Skip.", f"""\
{F}actions
- task: File the 2026 taxes
  due: 2027-05-01
- change: Re-run setup from an agent's page
  id: t-6602b09ed95ef76
  status: done
  do: Mark done
- event: Gather the tax papers
  start: 2027-04-20T10:00
  alert: 60
{F}"""),
    ("cards", "Email", "web/compose.js · emailCard", "A mail written for the owner, edited in place, then drafted or sent.", f"""\
{F}email
to: Jean Martin <jean@example.com>
subject: The pricing grid

Hi Jean,

Here is the grid we talked about. The free tier stops at ten a month.

Best,
{F}"""),
    ("cards", "Post", "web/post.js · postCard", "A text for the owner to publish, with its length against the site's limit.", f"""\
{F}post LinkedIn
Can I guess where you are from the sound of your video?

We tried it on a hundred clips. Here is what we learned.
{F}"""),
    ("cards", "Event", "web/cards.js · eventCard", "A meeting to put on the calendar.", f"""\
{F}event
title: Pricing review with Jean
start: 2027-01-07T14:00
end: 2027-01-07T14:30
where: Video call
alert: 10

Go over the free cap and the paid tier.
{F}"""),
    ("cards", "Person", "web/cards.js · contactCard", "Someone to add to People.", f"""\
{F}person
name: Jane Park
company: Example Co
role: Head of product
emails: jane@example.com

Met on the pricing call; follows up on the paid tier.
{F}"""),
    ("cards", "Compare", "web/cards.js · compareCard (drawn as A2UI)", "Options in a table, sorted and picked from.", f"""\
{F}compare Where to host
| Option | Price a month | Setup |
|---|---|---|
| Hetzner (recommended) | 5 € | an hour |
| Fly.io | 10 $ | ten minutes |
| A Mac mini at home | 0 | a day |
{F}"""),
    ("cards", "Revise", "web/cards.js · reviseCard", "A text before and after, each change accepted or turned down.", f"""\
{F}revise The welcome line
Swim runs your projects with agents.
<<<
It is local and free.
===
It runs on your own computer, and it is free.
>>>
{F}"""),
    ("cards", "Products", "web/shop.js · shopCard", "Things to buy, compared within a group.", f"""\
{F}product Taro powder
name: Taro powder, pure
price: 18.99 CAD
size: 500 g
link: https://www.amazon.ca/dp/B000000001
rating: 4.5 (1,203)
store: Amazon
seen: 2026-12-28 web search
why: The most per gram, no sugar added.
pick: yes
{F}

{F}product Taro powder
name: Taro latte mix
price: 12.49 CAD
size: 250 g
link: https://www.amazon.ca/dp/B000000002
rating: 4.1 (310)
store: Amazon
seen: 2026-12-28 web search
why: Sweetened, ready to drink.
{F}"""),
    ("cards", "Connect", "web/connect.js · connectCard", "An outside service the work needs, connected in the thread.", f"""\
{F}connect
- railway | to deploy the API and read its logs
{F}"""),
    ("cards", "Report to Swim's makers", "web/reports.js · reportCard", "A bug in Swim, sent as an issue on the owner's click.", f"""\
{F}report
kind: bug
title: The desktop window crashes when a pane's page is gone
where: desktop/main.js:228

**What happened:** an uncaught TypeError in the main process.
**Steps:** close a pane while it loads.
{F}"""),
    ("figures", "SVG drawing", "web/figures.js · figure('svg')", "A drawing in the page's colours.", f"""\
{F}svg Two agents and what they share
<svg viewBox="0 0 360 120" xmlns="http://www.w3.org/2000/svg" font-size="13" text-anchor="middle">
  <rect x="10" y="10" width="140" height="44" rx="10" fill="var(--tint)" stroke="var(--ac)"/><text x="80" y="37" fill="currentColor">Front-end</text>
  <rect x="210" y="10" width="140" height="44" rx="10" fill="var(--tint)" stroke="var(--ac)"/><text x="280" y="37" fill="currentColor">Back-end</text>
  <path d="M150 32h60" stroke="var(--mu)"/><rect x="90" y="80" width="180" height="32" rx="8" fill="none" stroke="var(--line)" stroke-dasharray="4 3"/><text x="180" y="101" fill="var(--mu)">Shared memory</text>
</svg>
{F}"""),
    ("figures", "Mind map", "web/figures.js · figure('mindmap')", "An indented list, laid out.", f"""\
{F}mindmap What a thread holds
A thread
- Messages
  - the owner's
  - the agent's
- Its branch
- Projections
{F}"""),
    ("figures", "Chart", "web/figures.js · figure('chart')", "Data drawn in the page's colours.", f"""\
{F}chart Sales by month
type: bar
Month,2025,2026
Jan,12,18
Feb,9,21
Mar,14,17
{F}"""),
]


def parse(text: str) -> dict:
    """A reply's message as `agent._finish` keeps it, less what needs a workspace (filled in by `fill`)."""
    from swim import agent, blocks, cards, compose, connect, contribute, projector, reports, shop
    body, tasks = agent.parse_plan(text)
    body, _ = projector.parse_project(body)
    body, asks = blocks.parse(body)
    body, emails = compose.parse_email(body)
    if emails:
        asks["emails"] = emails
    for key, fn in (("connect", connect.parse), ("reports", reports.parse), ("contribute", contribute.parse)):
        body, found = fn(body)
        if found:
            asks[key] = found
    body, more = cards.parse(body)
    asks |= more
    body, goods = shop.parse(body)
    if goods:
        asks["products"] = goods
    return {"text": body, **asks, **({"plan": tasks} if tasks else {})}


def fill(m: dict) -> dict:
    """What a card reads from the workspace, as a fresh reply would show it: no clash, nothing like it in the backlog."""
    for h in m.get("habits") or []:
        h.update({"warnings": [], "problems": [], "diff": [], "check": "ok", "state": "", "when_text": "a command runs", "home": "demo"})
    for x in m.get("later") or []:
        x.update({"warnings": [], "similar": [], "check": "ok"})
    for c in m.get("contacts") or []:
        c["known"] = []
    for r in m.get("reports") or []:
        r["context"] = ["Swim 0.1.0", "macOS 15", "Python 3.13"]  # what Swim adds, never this machine's
    for e in m.get("events") or []:
        e["google"] = False
    plan = m.pop("plan", None)
    if plan and m.get("approve"):  # as agent._finish does: the plan to approve is the reply's plan
        m["approve"]["steps"] = [k["title"] for k in plan]
    return m


def main() -> int:
    sys.path.insert(0, str(ROOT))
    was = os.environ.get("SWIM_HOME")
    with tempfile.TemporaryDirectory() as home:
        os.environ["SWIM_HOME"] = home  # a throwaway Swim: nothing of the owner's is read
        try:
            stories = [{"id": f"s{n}", "group": group, "title": title, "source": source, "note": note, "message": fill(parse(text))}
                       for n, (group, title, source, note, text) in enumerate(STORIES)]
        finally:
            if was is None:
                os.environ.pop("SWIM_HOME", None)
            else:
                os.environ["SWIM_HOME"] = was
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"stories": stories}, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(stories)} stories written to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
