"""The mobile web app (`swim/web/m/`): its page, and the one read it starts from, every workspace's threads at once."""
from __future__ import annotations

import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import focus, mail, mailprio, pulse, records, settings, store, usage
from .common import WEB, fast
from .threads import summary

router = APIRouter()


@router.get("/m")
@router.get("/m/")
def page():
    """The phone's page. Its routes are in the hash, so this is the only address it needs."""
    return FileResponse(WEB / "m" / "index.html")


@router.get("/api/mobile")
def overview(request: Request):
    """What the phone's lists are made of, in one call rather than one per workspace: the workspaces, and their
    threads not archived, newest first, each saying which workspace it is in. Lighter than /api/state: no git, no mail.
    For the owner's page only: it reads every workspace, which an agent may not."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the phone's lists are for the owner")
    spaces, rows, now = [], [], time.monotonic()
    for ws in store.workspaces():
        wid = ws["id"]
        spaces.append({"id": wid, "num": ws["num"], "name": ws["name"], "colour": ws.get("colour"), "agent_name": store.agent_name(wid)})
        mark, kept = pulse.own(wid), _kept.get(wid)
        if not (kept and kept[0] == mark and now - kept[1] < KEPT):
            kept = _kept[wid] = (mark, now, _rows(wid))
        rows += kept[2]
    rows = [{**r, "activity": live.get((r["workspace"], r["id"]), r["activity"])} for r in rows] if (live := _said()) else rows
    rows.sort(key=lambda t: t["updated"], reverse=True)
    return fast({"workspaces": spaces, "threads": rows, "models": settings.model_sources(), "usage": usage.usage()})


@router.get("/api/mobile/mail")
def mail_overview(request: Request, ws: str = "", q: str = "", limit: int = 80):
    """The phone's Messages tab: the mail that matters in every workspace that reads a mailbox (or `ws` alone), in one
    list, newest first. Without words, only the panels above Information (mailprio.TOP: urgent, important, to delegate),
    what is in focus or waits on the owner, and the last `FRESH` seconds of mail not sorted yet; with words (`q`), every panel, as the Inbox's search. A conversation
    several workspaces read is listed once, under the first. For the owner's page only."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the phone's lists are for the owner")
    from .mail import _placed  # the Inbox's rows and their panels, kept while nothing changed

    words, seen, out = q.lower().split(), set(), []
    fresh = time.time() - FRESH  # mail not sorted yet (Other) from these last days is shown too: new mail never hides
    for w in store.workspaces():
        wid = w["id"]
        if (ws and wid != ws) or not mail.boxes(w):
            continue
        focused = focus.picked(wid)
        made, marks, _ = _placed(wid, False, focused)
        for r, (panel, _why, attn) in zip(made, marks):
            if r["key"] in seen:
                continue
            if words:
                if not all(x in f"{r['from']} {r['subject']} {r['snippet']}".lower() for x in words):
                    continue
            elif panel not in mailprio.TOP and not attn and r["key"] not in focused and not (panel == mailprio.OTHER and _when(r) > fresh):
                continue
            seen.add(r["key"])
            out.append({"key": r["key"], "app": r.get("app", ""), "from": r["from"], "subject": r["subject"], "snippet": r["snippet"],
                        "date": r["date"], "count": r.get("count", 1), "unread": r["unread"], "panel": panel, "attn": attn,
                        "focus": focused.get(r["key"], ""), "workspace": wid})
    out.sort(key=_when, reverse=True)
    return fast({"conversations": out[:limit], "more": max(0, len(out) - limit)})


FRESH = 3 * 24 * 3600


def _when(c: dict) -> float:
    """A conversation's date as a number: mailboxes write theirs in different time zones."""
    try:
        return datetime.fromisoformat(str(c["date"]).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


KEPT = 600.0  # seconds a workspace's rows are given again while nothing was announced there: a safety net only. The
# phone asks once a minute: a shorter one made every list again at every ask (a second each, in the server's log)
_kept: dict[str, tuple[tuple, float, list]] = {}  # workspace -> (pulse.own, when they were made, its rows)


def _rows(wid: str) -> list[dict]:
    """One workspace's threads as the phone lists them. Made again only when the pulse names the workspace (pulse.own:
    its threads, tasks and focus are its own files): an agent at work in one project, or Zero's mail being fetched, no
    longer makes every workspace's list again."""
    try:
        plans, focused = records.plans(wid), focus.picked(wid)
    except Exception:  # a workspace that cannot be read whole still lists its threads
        plans, focused = {}, {}
    return [{**summary(t, plans, None, focused), "workspace": wid}
            for t in store.thread_heads(wid, shared=True)
            if not t["archived"] and not t.get("quick") and not t.get("hidden")]  # only read


def _said() -> dict:
    """What each running turn says it is doing now (store.live): the rows kept show it."""
    return {k: v["activity"] for k, v in store.said().items() if "activity" in v}
