"""Series: events that repeat, as Google Calendar keeps them.

A series is one event record holding the rule (`rrule`, rrule.py); its dates are worked out, not stored.
One date becomes a record of its own (an exception: `series`, `occurrence`) when it fires, or when it is
edited or cancelled on its own. Changing a series says which dates, as a calendar asks a person:
- `this`: only that date (its exception is made, or changed);
- `following`: that date and the ones after. The series is split: the old one ends the day before
  (UNTIL, or COUNT cut to the dates before), a new one starts there with the change;
- `all`: the series itself. Its dates to come that were edited keep their edit, unless the start or the rule
  changed: then they are gone, as the dates they stood for are.
The owner and the agents use the same three, through the API (routes/records.py). Standard library only.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import records, rrule

SCOPES = ("this", "following", "all")
TIMING = ("start", "end", "rrule")  # what moves dates: edited dates to come do not survive a change of it
OWN = ("series", "occurrence", "rrule", "cancelled")  # what belongs to the record, not to the series' dates


def _now() -> datetime:
    return datetime.now().astimezone()


def exceptions(wid: str, sid: str) -> dict[str, dict]:
    """The series' dates that are records of their own, by the date they stand for."""
    return {r["fields"]["occurrence"]: r for r in records.find(wid, "event", series=sid)}


def _shift(f: dict, occ: str) -> str | None:
    """The end of the date `occ` of a series, as long after it as the series' end is after its start."""
    if not f["end"]:
        return None
    end = datetime.fromisoformat(occ) + (datetime.fromisoformat(f["end"]) - datetime.fromisoformat(f["start"]))
    return rrule.write(end, f["end"])


def is_date(f: dict, occ: str) -> bool:
    """Whether `occ` is one of the series' dates."""
    try:
        d = rrule._start(occ)
    except ValueError:
        return False
    if len(occ) != len(f["start"]):
        return False
    return occ == f["start"] or bool(rrule.dates(rrule.parse(f["rrule"]), f["start"], after=d - timedelta(seconds=1), before=d, limit=1))


def occur(wid: str, sid: str, occ: str, by: str) -> dict:
    """The record of one date of the series: the one there is, or a new one copied from the series."""
    have = exceptions(wid, sid).get(occ)
    if have:
        return have
    f = records.get(wid, "event", sid)["fields"]
    if not is_date(f, occ):
        raise records.Refused(f"occurrence: {occ} is not a date of this series")
    fields = {k: v for k, v in f.items() if k not in OWN}
    return records.create(wid, "event", {**fields, "start": occ, "end": _shift(f, occ), "done": False,
                                         "series": sid, "occurrence": occ}, by=by)


def _target(wid: str, rid: str, scope: str | None, occurrence: str | None) -> tuple[dict, str | None]:
    """The series and the date a change is about, or the event alone (None) when it does not repeat."""
    r = records.get(wid, "event", rid)
    f = r["fields"]
    if f["series"]:
        r, occurrence = records.get(wid, "event", f["series"]), f["occurrence"]
    elif not f["rrule"]:
        return r, None
    if scope not in SCOPES:
        raise records.Refused("scope: this event repeats. Say which dates: this (only this one), following "
                              "(this one and the ones after) or all")
    if scope != "all" and not occurrence:
        raise records.Refused("occurrence: which date of the series (its start, as the series writes it)")
    return r, occurrence


def edit(wid: str, rid: str, changes: dict, scope: str | None = None, occurrence: str | None = None, by: str = "you") -> dict:
    """Change an event; for a series, the dates `scope` says. Returns the record changed or made."""
    s, occ = _target(wid, rid, scope, occurrence)
    if not s["fields"]["rrule"]:
        return records.update(wid, "event", rid, changes, by=by)
    changes = {k: v for k, v in changes.items() if k not in ("series", "occurrence")}
    if "rrule" in changes and not changes["rrule"]:
        raise records.Refused("rrule: to stop a series, remove its following dates")
    sid, f = s["id"], s["fields"]
    if scope == "this":
        if "rrule" in changes:
            raise records.Refused("rrule: one date does not repeat; change the following ones, or all")
        return records.update(wid, "event", occur(wid, sid, occ, by)["id"], changes, by=by)
    if scope == "following" and occ != f["start"]:
        return _split(wid, s, occ, changes, by)
    return _all(wid, s, changes, by)


def _ahead(wid: str, sid: str, since: str | None = None) -> list[dict]:
    """The series' dates of its own that are still to come, where they are now: a date moved later is to come even once
    the one it stood for has passed. Or those standing for `since` and after."""
    now = _now()
    return [r for occ, r in exceptions(wid, sid).items()
            if (occ >= since if since else records.when(r["fields"].get("start") or occ) >= now)]


def _carry(wid: str, rows: list[dict], changes: dict, by: str, into: str | None = None) -> None:
    """Edited dates to come follow a change of their series, or go with the dates they stood for."""
    for r in rows:
        if any(k in changes for k in TIMING):
            records.remove(wid, "event", r["id"], by=by, commit=False)
        else:
            rest = {k: v for k, v in changes.items() if k not in OWN}
            records.update(wid, "event", r["id"], {**rest, **({"series": into} if into else {})}, by=by, commit=False)


def _all(wid: str, s: dict, changes: dict, by: str) -> dict:
    _carry(wid, _ahead(wid, s["id"]), changes, by)
    return records.update(wid, "event", s["id"], changes, by=by)


def _cut(rule: dict, start: str, occ: str) -> tuple[dict, dict]:
    """The rule of the series up to `occ` (excluded), and of the one from `occ`."""
    d = rrule._start(occ)
    old, new = dict(rule), dict(rule)
    if rule["count"]:
        before = len(rrule.dates(rule, start, before=d - timedelta(seconds=1), limit=rule["count"]))
        old["count"], new["count"] = before, rule["count"] - before
    else:
        old["until"] = d - timedelta(seconds=1)
    return old, new


def _split(wid: str, s: dict, occ: str, changes: dict, by: str) -> dict:
    """This date and the ones after become a series of their own, with the change."""
    f = s["fields"]
    if not is_date(f, occ):
        raise records.Refused(f"occurrence: {occ} is not a date of this series")
    old, new = _cut(rrule.parse(f["rrule"]), f["start"], occ)
    after = _ahead(wid, s["id"], since=occ)
    fields = {k: v for k, v in f.items() if k not in ("series", "occurrence")}
    made = records.create(wid, "event", {**fields, "start": occ, "end": _shift(f, occ), "rrule": rrule.text(new),
                                         "done": False, **changes}, by=by, commit=False)
    _carry(wid, after, changes, by, into=made["id"])
    records.update(wid, "event", s["id"], {"rrule": rrule.text(old)}, by=by)
    return made


def remove(wid: str, rid: str, scope: str | None = None, occurrence: str | None = None, by: str = "you") -> None:
    """Remove an event; for a series, the dates `scope` says."""
    s, occ = _target(wid, rid, scope, occurrence)
    if not s["fields"]["rrule"]:
        return records.remove(wid, "event", rid, by=by)
    sid, f = s["id"], s["fields"]
    if scope == "this":
        records.update(wid, "event", occur(wid, sid, occ, by)["id"], {"cancelled": True}, by=by)
    elif scope == "following" and occ != f["start"]:
        if not is_date(f, occ):
            raise records.Refused(f"occurrence: {occ} is not a date of this series")
        for r in _ahead(wid, sid, since=occ):
            records.remove(wid, "event", r["id"], by=by, commit=False)
        records.update(wid, "event", sid, {"rrule": rrule.text(_cut(rrule.parse(f["rrule"]), f["start"], occ)[0])}, by=by)
    else:
        for r in exceptions(wid, sid).values():
            records.remove(wid, "event", r["id"], by=by, commit=False)
        records.remove(wid, "event", sid, by=by)


# ------------------------------------------------------------------ reading

def next_dates(wid: str, s: dict, after: datetime, limit: int = 1) -> list[str]:
    """The series' next dates whose start is after `after`, skipping those cancelled or moved."""
    f, own = s["fields"], exceptions(wid, s["id"])
    out = []
    for d in rrule.dates(rrule.parse(f["rrule"]), f["start"], after=after.astimezone().replace(tzinfo=None), limit=limit + len(own)):
        occ = rrule.write(d, f["start"])
        if occ not in own:
            out.append(occ)
        if len(out) >= limit:
            break
    return out


def upcoming(wid: str, now: datetime | None = None, **where) -> list[dict]:
    """The events still to come, one line each: an event alone, an edited date, and each series with its next date."""
    now, out = now or _now(), []
    for r in records.find(wid, "event", **where):
        f = r["fields"]
        if f["done"] or f["cancelled"]:
            continue
        if f["rrule"]:
            nxt = next_dates(wid, r, now)
            if nxt:
                out.append({"id": r["id"], **f, "next": nxt[0], "says": rrule.says(rrule.parse(f["rrule"]), f["start"])})
        elif records.when(f["start"]) >= now:
            out.append({"id": r["id"], **f, "next": f["start"], "says": ""})
    return sorted(out, key=lambda e: records.when(e["next"]))
