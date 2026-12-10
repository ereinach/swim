"""The API's routes, one module per part of Swim, each with its `router`; server.py takes them all in."""
from . import access, buildhost, agents, connect, approvals, books, briefing, calendar, calls, cards, compose, day, files, guardian, health, knowledge, mail, mobile, people, pilot, pulse, quick, records, sessions, signin, signins, google, sources, terminals, threads, voice, workspaces, reports

ROUTERS = [m.router for m in (workspaces, threads, knowledge, approvals, terminals, people, mail, records, signin, agents, calls, sessions, health, guardian, pulse, access, sources, compose, cards, voice, mobile, books, pilot, briefing, files, quick, calendar, day, signins, google, connect, buildhost, reports)]
