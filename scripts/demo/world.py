"""The demo world: four made-up projects, the people around them, their threads, backlog, calendar, knowledge and mail.

Everything here is invented. It is written into an empty Swim home (`SWIM_HOME`) by `scripts/screenshots.py`, which
then starts a Swim on it and photographs it. Never run it against a real home: `build` refuses one that holds anything.

Keep it up to date as Swim grows: a new screen worth showing gets its data here. Times are relative to now, so the
screenshots always look current. The words are what a busy person running four small projects would really see.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOW = datetime.now().astimezone().replace(second=0, microsecond=0)  # with its offset, as Swim writes times


def ago(**kw) -> str:
    return (NOW - timedelta(**kw)).isoformat(timespec="seconds")


def day(offset: int, hm: str = "") -> str:
    d = (NOW + timedelta(days=offset)).date().isoformat()
    return f"{d}T{hm}" if hm else d


# ---------------------------------------------------------------- the projects

PROJECTS = [
    {"id": "crumb", "name": "Crumb & Co", "agent": "Crumby", "colour": "#F6AE2D", "git": True,
     "about": "A neighbourhood bakery's online shop: orders, pick-up slots, the wholesale cafés."},
    {"id": "atelier", "name": "Atelier Nord", "agent": "Nordy", "colour": "#2EC4B6",
     "about": "A two-person design studio: brand identities for outdoor and food brands."},
    {"id": "spoke", "name": "Spoke Notes", "agent": "Spoky", "colour": "#F72585",
     "about": "A weekly newsletter about cycling in the city: 4,200 readers, two sponsors."},
    {"id": "tally", "name": "Tally", "agent": "Tallie", "colour": "#7209B7",
     "about": "A small app that splits shared bills between flatmates, in private beta."},
]

PEOPLE = [
    # name, company, role, emails, workspaces, a line of notes (what we know about them is KNOWN below)
    ("Maya Lindqvist", "Fjell Outdoor", "Head of brand", ["maya@fjell-outdoor.example"], ["atelier"], "Leads the rebrand; prefers a call to long mails."),
    ("Tom Okafor", "Café Lumen", "Owner", ["tom@cafelumen.example"], ["crumb"], "Wholesale: 40 croissants a day since October."),
    ("Inès Moreau", "Crumb & Co", "Head baker", ["ines@crumbandco.example"], ["crumb"], "Plans the holiday menu; owns the oven schedule."),
    ("Priya Natarajan", "Brightwater Tea", "Marketing lead", ["priya@brightwater.example"], ["atelier"], "Packaging for the spring range."),
    ("Leo Brandt", "Velo Works", "Partnerships", ["leo@veloworks.example"], ["spoke"], "Sponsor since issue #20."),
    ("Sam Whitfield", "", "Beta tester", ["sam.whitfield@example.com"], ["tally"], "Found the sync crash; very responsive."),
    ("Ana Costa", "Atelier Nord", "Co-founder, illustrator", ["ana@ateliernord.example"], ["atelier"], "Splits the studio's work with the owner."),
    ("Jonas Weber", "Weber & Partner", "Accountant", ["jonas@weber-partner.example"], ["crumb", "atelier"], "Year-end closing in January."),
    ("Chloé Martin", "", "Freelance editor", ["chloe.martin@example.com"], ["spoke"], "Proofreads each issue on Thursday."),
    ("Ravi Shah", "Northwind Ventures", "Angel investor", ["ravi@northwind.example"], ["tally"], "Asked for a demo in January."),
]

KNOWN = {
    "Maya Lindqvist": ["Leads Fjell Outdoor's rebrand; wants it \"less technical, more weekend\".", "Reviews the moodboard on the 18th."],
    "Tom Okafor": ["Runs Café Lumen, our biggest wholesale client: 40 croissants a day.", "Asked for 20 more on Saturdays from January."],
    "Inès Moreau": ["Head baker. Owns the oven schedule and the holiday menu.", "60 cakes a day is her ceiling."],
    "Sam Whitfield": ["Most active Tally beta tester; reported the offline sync crash."],
    "Ravi Shah": ["Angel at Northwind Ventures. Wants a Tally demo in January."],
}
TIMELINE = [  # more of Maya's history, for her page: (who, day offset, channel, what it was about)
    ("Maya Lindqvist", -1, "call", "Rebrand kick-off: tone, the green, the timeline to March"),
    ("Maya Lindqvist", -3, "email", "Sent the brief and last season's photos"),
    ("Maya Lindqvist", -24, "meeting", "Coffee at the trade fair; first talk of a rebrand"),
    ("Maya Lindqvist", -60, "email", "Thanks for the catalogue layout"),
]
PHONES = {"Inès Moreau": "+1 555 0142", "Ana Costa": "+1 555 0177"}
LINKS = {"Ravi Shah": "https://www.linkedin.com/in/ravi-shah-demo", "Leo Brandt": "https://www.linkedin.com/in/leo-brandt-demo"}

ME = {"name": "Alex Rivera", "address": "alex@example.com"}  # the owner of the demo world
# The mailbox: (from name, address, subject, snippet, hours ago, unread, Gmail category or "")
MAIL = [
    ("Tom Okafor", "tom@cafelumen.example", "Saturday croissants from January?", "Hi! Our Saturdays are packed since the market moved. Could you do 20 more croissants…", 5, True, ""),
    ("Maya Lindqvist", "maya@fjell-outdoor.example", "Rebrand brief + last season's photos", "As promised, the brief and a folder of what we shot in Lofoten. Keep the green, lose the…", 7, True, ""),
    ("Ravi Shah", "ravi@northwind.example", "Tally: a demo in January?", "Loved the beta. Could you show me the group features in January, maybe the week of the 12th?", 9, True, ""),
    ("Priya Natarajan", "priya@brightwater.example", "Spring range: final dielines", "Attached are the final dielines for the four tins. Printing starts on the 15th, so…", 20, False, ""),
    ("Jonas Weber", "jonas@weber-partner.example", "Year-end closing: what I need", "To close the year for both companies I'll need the bank statements for December and…", 28, False, ""),
    ("Leo Brandt", "leo@veloworks.example", "Q1 renewal", "We're in for Q1, same slot. Could the January issue mention the new commuter range?", 30, False, ""),
    ("Chloé Martin", "chloe.martin@example.com", "Issue #41 corrections", "Three small fixes in the route section, and one link that 404s. All marked in the doc.", 52, False, ""),
    ("Sam Whitfield", "sam.whitfield@example.com", "Crash on sync (with a video)", "Here's a screen recording: two phones, both offline, same bill, and the second one crashes…", 26, False, ""),
    ("Stripe", "notifications@stripe.example", "Your payout of $2,384.10 is on its way", "Payout for Crumb & Co, expected to arrive on Friday.", 11, False, "CATEGORY_UPDATES"),
    ("TestFlight", "no-reply@testflight.example", "Tally 0.9.1 (48) is ready to test", "The build has completed processing and is available to your testers.", 33, False, "CATEGORY_UPDATES"),
    ("Paper & Ink Supply", "hello@paperink.example", "20% off recycled kraft boxes", "Stock up for the holidays: all kraft boxes and tissue paper, this week only.", 15, False, "CATEGORY_PROMOTIONS"),
]
WHATSAPP = [  # (who, phone, their last message, hours ago, unread)
    ("Inès Moreau", "+1 555 0142", "The chestnut bûche test came out perfect. 60 a day is fine if we start at 5:30", 1.5, 2),
    ("Ana Costa", "+1 555 0177", "Sketches for Fjell are in the shared folder, the third one is my favourite", 4, 1),
]
LINKEDIN = [  # (who, profile, headline, their last message, hours ago, unread)
    ("Ravi Shah", "https://www.linkedin.com/in/ravi-shah-demo", "Angel investor · Northwind Ventures", "Sent you a mail about a demo, looking forward!", 8, 1),
    ("Leo Brandt", "https://www.linkedin.com/in/leo-brandt-demo", "Partnerships at Velo Works", "Congrats on issue #40, the route map was great.", 60, 0),
]

# Each thread: where, the owner's message, the agent's reply (with its blocks, as an agent writes them), and how long ago.
THREADS = [
    {"ws": "crumb", "key": "preorder", "hours": 0.3, "title": "Holiday pre-order page",
     "ask": "We need a pre-order page for the holiday bûches before the weekend. Pick-up only, three cakes, "
            "people choose a slot. Inès says we can bake 60 a day at most.",
     "files": {"site/preorder.html": "site/preorder.html"},
     "reply": """The pre-order page is ready on this thread's branch: three cakes, five pick-up slots, and a slot closes by itself once 60 cakes are booked for that day.

One thing is yours to decide before it goes live: how people pay.

```plan
- [x] The page: cakes, slots, the order form
- [x] A slot closes at 60 cakes a day
- [x] Order confirmation mail, in the shop's voice
- [!] How people pay (below)
- [ ] Publish on the shop and announce it in Sunday's newsletter
```

```tradeoff
How do customers pay for a pre-order?
## A 30% deposit online (recommended)
+ people who pay a deposit come to pick up: last year 1 in 8 pre-orders was never collected
+ Stripe is already set up for the shop
- a few older customers will call instead of ordering online
! a refund policy to write and keep for every cancelled order
## Pay in full at pick-up
+ nothing new to set up, the till works as today
- no-shows cost you the cakes, and the slot someone else wanted
! Inès bakes for orders that may never be collected
```

```project
- site/preorder.html | Pre-order page | artefact
```

```checks
+ npm test | 48 passed
+ the page on a phone | slots wrap, the button stays in reach
```"""},
    {"ws": "crumb", "key": "hours", "hours": 26, "title": "Sunday opening hours",
     "ask": "The contact page still says we open at 7 on Sundays. It's 8 now.",
     "reply": """Fixed and merged: the contact page, the footer and the Google listing's text now say 8:00 on Sundays.

```checks
+ npm test | 48 passed
```

```archive
Sunday opening hours corrected everywhere on the site.
```""", "merged": True},
    {"ws": "crumb", "key": "lumen", "hours": 5, "title": "Café Lumen: Saturday croissants",
     "ask": "Tom from Café Lumen wants 20 more croissants on Saturdays from January. Can we? Draft me an answer.",
     "reply": """Yes, if the Saturday bake starts 30 minutes earlier: Inès's oven schedule has room from 5:30, not after. Here is a reply that says so and fixes the price.

```email
to: Tom Okafor <tom@cafelumen.example>
subject: Saturday croissants from January

Hi Tom,

Good news: we can bake 60 croissants for you on Saturdays from January 6, at the same price per piece as the weekdays.

Delivery stays at 7:15. If you'd like to try it before, we can do it on December 30.

Talk soon,
Crumb & Co
```"""},
    {"ws": "atelier", "key": "fjell", "hours": 2, "title": "Fjell Outdoor rebrand: where to start",
     "ask": "Maya sent the brief for the Fjell Outdoor rebrand. Where do we start?",
     "reply": """I read the brief and Maya's notes from last Tuesday's call. They want the brand to feel "less technical, more weekend", and keep the green.

I'd start with a moodboard and three directions, to show Maya on the 18th. Two choices first:

```questions
? Which directions should we show?
- Three directions, one bold (recommended) | the safe one, the one they asked for, and one that pushes further
- Two directions | quicker, but leaves Maya less to react to
?? What goes in the moodboard?
- Photography
- Type
- Colour
- Packaging from other outdoor brands
```"""},
    {"ws": "atelier", "key": "invoice", "hours": 30, "title": "Invoice Brightwater for November",
     "ask": "Invoice Brightwater for November: the packaging round and the two extra illustrations.",
     "reply": """The invoice is ready: 18 days of packaging work and two illustrations, $14,600 before tax, due January 9.

```confirm
Send invoice #2026-041 to Brightwater Tea
To Priya Natarajan, as a PDF, from the studio's address, with November's timesheet attached.
```"""},
    {"ws": "spoke", "key": "issue42", "hours": 3, "title": "Issue #42 intro: winter riding",
     "ask": "Draft the intro of issue #42, about riding through the winter.",
     "reply": """Here is the intro, short and in the newsletter's voice. Chloé proofreads on Thursday.

```post LinkedIn
Winter is when most people put the bike away. It's also when the city is quietest, the light is softest, and the bike lanes are yours.

In this week's Spoke Notes: how to keep riding through January without freezing, the three cheapest upgrades that matter, and the route the readers voted the most beautiful in the snow.
```"""},
    {"ws": "spoke", "key": "sponsors", "hours": 50, "title": "Q1 sponsor",
     "ask": "Which sponsor should we ask for Q1?",
     "reply": """Three fit the readers. Velo Works renews by itself; the open slot is the second one.

```compare Sponsors for Q1
| Sponsor | Fit with readers | Budget | Contact |
|---|---|---|---|
| Lumo Lights (recommended) | winter lights, exactly the season | $1,200 an issue | warm intro through Leo |
| Cargo Coop | families with cargo bikes, 30% of readers | $800 an issue | cold |
| Thermo Layers | clothing, a bit off-topic | $1,500 an issue | cold |
```"""},
    {"ws": "tally", "key": "crash", "hours": 1, "title": "Crash when two people edit offline",
     "ask": "Sam says the app crashes when two people edit the same bill offline. Can you look?",
     "reply": """Found it and fixed it on this branch: when two phones change the same bill offline, the second sync tried to delete a line the first had already removed.

```plan
- [x] Reproduce with two simulators offline
- [x] Fix the merge of deleted lines
- [x] A test for it
- [ ] Ship in build 0.9.2 to the beta testers
```

```checks
+ swift test | 212 passed
+ two phones offline, same bill | no crash, both edits kept
```"""},
    {"ws": "tally", "key": "build", "hours": 75, "title": "TestFlight notes for 0.9",
     "ask": "Prepare the TestFlight notes for 0.9.",
     "reply": """Done: the notes are short, list the three changes testers asked for, and thank them.

```archive
TestFlight notes for 0.9 written.
```""", "merged": True},
    {"ws": "zero", "key": "today", "hours": 0.1, "title": "What happened today?",
     "ask": "What happened today?",
     "reply": """A calm day across the four projects. Two things wait for you.

- **Crumb & Co:** the pre-order page is ready. It waits for you to choose how people pay.
- **Tally:** Sam's crash is fixed and tested; build 0.9.2 can go to the testers.
- **Atelier Nord:** Maya's brief is read and a plan for the moodboard is waiting for two answers.
- **Spoke Notes:** the intro of issue #42 is drafted; Chloé proofreads Thursday.

Mail: 3 new conversations in focus, one from Ravi about a demo in January.

```actions
- event: Tally demo with Ravi
  start: """ + day(28, "15:00") + """
  alert: 30
  do: Add to calendar
```"""},
]

TASKS = {
    "crumb": [
        ("Holiday season", "goal", None, "", 0),
        ("Pre-order page live", "task", "Holiday season", "", 2),
        ("Announce pre-orders in the newsletter", "task", "Holiday season", "", 4),
        ("Extra Saturday staff for December", "task", "Holiday season", "", 6),
        ("Wholesale price list for 2027", "task", None, "", 20),
        ("Gift cards on the shop", "task", None, "", None),
    ],
    "atelier": [
        ("Fjell Outdoor rebrand", "goal", None, "", None),
        ("Moodboard and three directions", "task", "Fjell Outdoor rebrand", "", 8),
        ("Brightwater spring packaging", "task", None, "", 15),
        ("Update the portfolio site", "task", None, "", None),
    ],
    "spoke": [
        ("Issue #42: winter commuting", "task", None, "", 2),
        ("Q1 sponsor", "task", None, "", 12),
        ("Reader survey", "task", None, "", None),
    ],
    "tally": [
        ("Public launch", "goal", None, "", 45),
        ("Build 0.9.2 to testers", "task", "Public launch", "", 1),
        ("Landing page", "task", "Public launch", "", 20),
        ("Demo for Ravi", "task", None, "", 28),
    ],
}

# The week on the calendar: (workspace, title, day offset, start, end, owner, repeats)
EVENTS = [
    ("zero", "Weekly review", -3, "09:00", "09:30", "you", "FREQ=WEEKLY;BYDAY=MO;COUNT=20"),
    ("zero", "Gym", -2, "07:00", "08:00", "you", "FREQ=WEEKLY;BYDAY=TU,TH;COUNT=30"),
    ("zero", "Call with Maya: rebrand kick-off", -1, "14:00", "15:00", "you", None),
    ("zero", "Proofread with Chloé", 1, "11:00", "11:45", "you", None),
    ("zero", "Bakery: oven repair", 0, "16:00", "17:00", "you", None),
    ("zero", "Check Sam answered about the fix", 1, "10:00", "10:15", "agent", None),
    ("zero", "Lunch with Jonas", 2, "12:30", "13:30", "you", None),
    ("zero", "Send issue #42", 3, "08:00", "08:15", "agent", None),
    ("zero", "Fjell moodboard review", 4, "10:00", "11:30", "you", None),
]

KNOWLEDGE = {
    "crumb": {
        "project.md": "# Crumb & Co\n\nA neighbourhood bakery with an online shop for pick-up orders, and wholesale to four cafés.\n\n"
                      "## How it runs\n\n- Orders close at 18:00 for the next morning.\n- The oven bakes 60 cakes a day at most.\n"
                      "- Inès owns the baking schedule; the shop and the mail are the owner's.\n",
        "index/holiday-season.md": "# Holiday season\n\nPre-orders, the menu and staffing for December.\n\n"
                                   "- " + day(-1) + " · call with Inès Moreau · how many bûches a day; pick-up slots → [turns 4-12](swim:doc/crumb/research/oven-capacity.md)\n"
                                   "- " + day(-6) + " · thread · last year's no-shows; deposits → [messages 2-4](swim:doc/crumb/research/deposits.md)\n",
        "index/wholesale.md": "# Wholesale\n\nThe cafés we bake for: volumes, prices, delivery.\n\n"
                              "- " + day(0) + " · mail from Tom Okafor · Saturday volumes from January → [mail](swim:doc/crumb/project.md)\n",
        "research/deposits.md": "# Deposits on pre-orders (checked " + day(-6) + ")\n\nWhat other bakeries do, and what it changes.\n\n"
                                "- A 20 to 30% deposit is common for holiday cakes.\n- No-shows drop from about 12% to under 2%.\n"
                                "- Stripe takes a deposit as a payment link; the rest is paid at the till.\n",
        "research/oven-capacity.md": "# Oven capacity (checked " + day(-1) + ")\n\n60 cakes a day, or 400 croissants and 30 cakes.\n",
    },
    "atelier": {
        "project.md": "# Atelier Nord\n\nA two-person design studio. Brand identities for outdoor and food brands.\n",
        "index/fjell-outdoor.md": "# Fjell Outdoor\n\nThe rebrand: brief, calls, directions.\n\n"
                                  "- " + day(-1) + " · call with Maya Lindqvist · less technical, more weekend; keep the green → [turns 3-15](swim:doc/atelier/project.md)\n",
    },
}


# ---------------------------------------------------------------- building it

def build(root: Path) -> dict:
    """Write the demo world into `root` (its Swim home is `root/home/.swim`). Returns what the screenshots need."""
    from swim import agent, people, records, store

    if any(store.home().glob("*")):
        raise SystemExit(f"{store.home()} is not empty: the demo world is only ever written into a new home.")
    store.init()
    store.update_workspace("zero", {"panels": ["tasks", "calendar"], "accounts": [ACCOUNT]})
    folders = root / "projects"
    ids: dict = {"threads": {}}
    for p in PROJECTS:
        folder = folders / p["id"]
        folder.mkdir(parents=True)
        if p.get("git"):
            (folder / "site").mkdir()
            (folder / "site" / "index.html").write_text("<h1>Crumb &amp; Co</h1>\n")
            (folder / "README.md").write_text("# Crumb & Co's shop\n")
            for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "The shop"]):
                subprocess.run(["git", *args], cwd=folder, check=True)
        ws = store.add_workspace(folder, p["name"], wid=p["id"], agent_name=p["agent"])
        store.update_workspace(ws["id"], {"colour": p["colour"], "panels": ["tasks", "calendar"], "people": True,
                                          "accounts": [ACCOUNT, "web:whatsapp:zero", "web:linkedin:zero"]})
        for name, text in KNOWLEDGE.get(p["id"], {}).items():
            path = store.state_dir(p["id"]) / "knowledge" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        store.commit(p["id"], "Knowledge")

    pids = {}
    for name, company, role, emails, wss, note in PEOPLE:
        f = {"name": name, "company": company, "role": role, "emails": emails, "notes": note, "every": 30}
        if name in PHONES:
            f["phones"] = [PHONES[name]]
        if name in LINKS:
            f["links"] = [LINKS[name]]
        made = people.create(f, force=True)
        if name in KNOWN:
            people.know(made["id"], KNOWN[name], "demo")
        pids[name] = made["id"]
        for w in wss:
            people.log([made["id"]], f"Talked about {PROJECTS[[x['id'] for x in PROJECTS].index(w)]['name']}",
                       when=day(-7), channel="mail", workspace=w)
    ids["people"] = pids
    for name, when, channel, summary in TIMELINE:
        people.log([pids[name]], summary, when=day(when), channel=channel, workspace="atelier")

    mailbox(root)
    screen_time()

    for th in THREADS:
        t = store.create_thread(th["ws"], th["ask"])
        tid = t["id"]
        for dest, src in (th.get("files") or {}).items():
            where = store.thread_dir(th["ws"], store.get_thread(th["ws"], tid)) / dest
            where.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / src, where)
        t = store.get_thread(th["ws"], tid)
        t["messages"][-1].pop("pending", None)
        store.save_thread(t)
        agent._finish(th["ws"], tid, th["reply"])
        t = store.get_thread(th["ws"], tid)
        asked, answered = NOW - timedelta(hours=th["hours"]), NOW - timedelta(hours=th["hours"]) + timedelta(minutes=4)
        t["created"] = asked.isoformat(timespec="seconds")
        t["messages"][0]["time"] = asked.isoformat(timespec="seconds")
        t["messages"][1]["time"] = answered.isoformat(timespec="seconds")
        t["messages"][1]["started"] = (asked + timedelta(seconds=20)).isoformat(timespec="seconds")
        t["updated"] = answered.isoformat(timespec="seconds")
        t["title"], t["named"] = th["title"], True
        if th.get("merged"):
            t["merged"] = answered.isoformat(timespec="seconds")
        store.save_thread(t)
        ids["threads"][th["key"]] = (th["ws"], tid)

    for wid, tasks in TASKS.items():
        made = {}
        for title, kind, parent, note, due in tasks:
            f = {"title": title, "kind": kind, "note": note, "parent": made.get(parent)}
            if due is not None:
                f["due"] = day(due)
            made[title] = records.create(wid, "task", f, by="you")["id"]

    for wid, title, off, start, end, owner, rule in EVENTS:
        f = {"title": title, "start": day(off, start), "end": day(off, end), "owner": owner, "alert": None}
        if rule:
            f["rrule"] = rule
        records.create(wid, "event", f, by="you")
    return ids


ACCOUNT = "ca_demo_gmail"


def mailbox(root: Path) -> None:
    """The owner's Gmail as Zero keeps it (mail.py), and their WhatsApp and LinkedIn as web sessions (sessions.py)."""
    from swim import mail, mailboxes, sessions, store
    messages = {}
    for i, (name, addr, subject, snippet, hours, unread, cat) in enumerate(MAIL):
        mid = f"m-{i:03d}"
        k = mailboxes.key(ACCOUNT, mid)
        messages[k] = {"id": mid, "key": k, "account": ACCOUNT, "app": "gmail", "thread": f"t-{i:03d}",
                       "from": {"name": name, "address": addr}, "to": [ME], "cc": [], "subject": subject,
                       "date": (NOW - timedelta(hours=hours)).astimezone().isoformat(timespec="seconds"),
                       "snippet": snippet, "labels": ["INBOX", *(["UNREAD"] if unread else []), *([cat] if cat else [])],
                       "list": "", "reply_to": [], "attachments": [], "url": "", "read": not unread, "archived": False}
    path = store.state_dir("zero") / "runs" / "mail" / "accounts" / f"{ACCOUNT}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    store.write_json(path, {"seen": NOW.astimezone().isoformat(timespec="seconds"), "sent": [], "labels": {}, "messages": messages})

    for service, rows in (("whatsapp", WHATSAPP), ("linkedin", LINKEDIN)):
        sessions.switch("zero", service, True)
        convs, msgs = [], []
        for i, row in enumerate(rows):
            if service == "whatsapp":
                name, phone, text, hours, unread = row
                person = {"urn": phone, "name": name, "url": "", "headline": ""}
            else:
                name, url, headline, text, hours, unread = row
                person = {"urn": url, "name": name, "url": url, "headline": headline}
            at = (NOW - timedelta(hours=hours)).astimezone().isoformat(timespec="seconds")
            convs.append({"id": f"{service}-{i}", "url": "", "title": "", "last": at, "unread": unread, "people": [person]})
            msgs.append({"id": f"{service}-{i}-m", "conversation": f"{service}-{i}", "date": at, "from": person, "text": text, "me": False})
        sessions.push("zero", service, {"urn": "me", "name": ME["name"], "url": ""}, convs, msgs)
        mail.fetch(f"web:{service}:zero", service)


def screen_time() -> None:
    """A week of the owner's screen time across the workspaces, for Zero's board (dashboard.py)."""
    import random
    from swim import store
    rnd = random.Random(7)  # the same board every time
    weight = {"zero": 1, "crumb": 3, "atelier": 2, "spoke": 1, "tally": 2}
    folder = store.state_dir("zero") / "screen"
    folder.mkdir(parents=True, exist_ok=True)
    store.ignore("zero", "screen/")
    for back in range(8):
        d = (NOW - timedelta(days=back)).date()
        weekend = d.weekday() >= 5
        days = {}
        for wid, w in weight.items():
            minutes = set()
            for slot in range(4):
                if slot == 0 and rnd.random() < .7:
                    continue  # nights are mostly quiet
                n = int(rnd.randint(3, 40) * w * (0.4 if weekend else 1))
                start = slot * 360 + rnd.randint(0, 300)
                minutes |= {m for m in range(start, min(start + n, slot * 360 + 359)) if back or m <= NOW.hour * 60 + NOW.minute}
            days[wid] = sorted(minutes)
        store.write_json(folder / f"{d.isoformat()}.json", days)


if __name__ == "__main__":
    import sys
    print(json.dumps(build(Path(sys.argv[1]))))
