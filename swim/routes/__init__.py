"""The API's routes, one module per part of Swim, each with its `router`; server.py takes them all in."""
from . import access, bookmarks, buildhost, cookiesync, agents, connect, approvals, books, briefing, calendar, calls, cards, compose, day, files, guardian, h2h, health, knowledge, mail, mailbatch, mailrules, mobile, people, pilot, pulse, quick, records, sessions, signin, signins, google, links, sources, terminals, threads, voice, workspaces, reports, contribute, solicit, explorer, codes, leftover

ROUTERS = [m.router for m in (workspaces, threads, knowledge, bookmarks, approvals, terminals, people, mail, mailbatch, mailrules, records, signin, agents, calls, sessions, health, guardian, pulse, access, cookiesync, sources, compose, cards, voice, mobile, books, pilot, briefing, files, quick, calendar, day, signins, google, connect, buildhost, reports, contribute, links, solicit, h2h, explorer, codes, leftover)]
from . import mailwrite  # the writer: its own routes, under /writer/
ROUTERS.append(mailwrite.router)
from . import kbhistory  # the history of the knowledge base and the principles
ROUTERS.append(kbhistory.router)
from . import mailfolders  # Sent and Drafts beside the Inbox's panels
ROUTERS.append(mailfolders.router)
from . import experiment  # !!experiment and !!race: the owner's clicks on their cards
ROUTERS.append(experiment.router)
