"""Repeat rules: a subset of iCalendar's RRULE (RFC 5545), the text Google, Outlook and Apple use.

    FREQ=WEEKLY;BYDAY=SU                 every Sunday
    FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR      every weekday
    FREQ=MONTHLY;BYDAY=1MO               the first Monday of every month
    FREQ=MONTHLY;BYMONTHDAY=-1           the last day of every month
    FREQ=MINUTELY;INTERVAL=10;COUNT=12   every 10 minutes, 12 times
    FREQ=HOURLY;BYHOUR=8,9,10,...,22     every hour from 8:00 to 22:00 (the hours written out)
    FREQ=DAILY;BYHOUR=9,17               every day at 9 and at 17, at the start's minute

The parts read: FREQ (MINUTELY, HOURLY, DAILY, WEEKLY, MONTHLY, YEARLY), INTERVAL, BYDAY (with an ordinal
in a month: 1MO, -1FR), BYMONTHDAY, BYHOUR, COUNT and UNTIL. BYHOUR keeps the dates of a minutely or hourly
rule that fall in its hours, and puts each date of a longer one at its hours. A rule with any other part is refused with its name, so
the subset only grows. As in the RFC, a date that does not exist (the 31st of a short month) is skipped,
weeks start on Monday, and COUNT counts from the start.

Times are the event's own, in local time without a zone ("2026-11-15T10:00", or "2026-11-15" for a whole day).
Standard library only.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone

FREQS = ("MINUTELY", "HOURLY", "DAILY", "WEEKLY", "MONTHLY", "YEARLY")
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
PARTS = {"FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYHOUR", "COUNT", "UNTIL"}
MIN_MINUTES = 5  # nothing repeats faster
GUARD = 200000  # periods looked at in one walk, so a rule that never matches cannot hang the clock
_BYDAY = re.compile(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)")


def parse(text: str) -> dict:
    """The rule as a dict, or ValueError saying what does not fit."""
    text = (text or "").strip()
    if text.upper().startswith("RRULE:"):
        text = text[6:]
    rule: dict = {}
    for part in filter(None, text.upper().split(";")):
        key, _, value = part.partition("=")
        if key not in PARTS:
            raise ValueError(f"{key} is not read yet; the parts read are {', '.join(sorted(PARTS))}")
        rule[key] = value
    if rule.get("FREQ") not in FREQS:
        raise ValueError(f"FREQ is one of {', '.join(FREQS)}")
    out = {"freq": rule["FREQ"], "interval": _int(rule.get("INTERVAL", "1"), "INTERVAL", 1), "byday": [], "bymonthday": [], "byhour": []}
    if out["freq"] == "MINUTELY" and out["interval"] < MIN_MINUTES:
        raise ValueError(f"INTERVAL: nothing repeats more often than every {MIN_MINUTES} minutes")
    for d in filter(None, rule.get("BYDAY", "").split(",")):
        m = _BYDAY.fullmatch(d)
        if not m:
            raise ValueError(f"BYDAY: {d} is not a day (MO, TU…, or 1MO, -1FR in a month)")
        n = int(m.group(1)) if m.group(1) else 0
        if n and (out["freq"] != "MONTHLY" or not 1 <= abs(n) <= 5):
            raise ValueError(f"BYDAY: {d}: a day with a number is for a month, from 1 to 5 or -1 to -5")
        out["byday"].append((n, DAYS.index(m.group(2))))
    for d in filter(None, rule.get("BYMONTHDAY", "").split(",")):
        n = _int(d, "BYMONTHDAY", -31)
        if not n or abs(n) > 31 or out["freq"] != "MONTHLY":
            raise ValueError("BYMONTHDAY: a day of the month (1 to 31, or -1 for the last), in a monthly rule")
        out["bymonthday"].append(n)
    for h in filter(None, rule.get("BYHOUR", "").split(",")):
        if not h.isdigit() or int(h) > 23:
            raise ValueError(f"BYHOUR: {h} is not an hour (0 to 23)")
        out["byhour"].append(int(h))
    out["byhour"] = sorted(set(out["byhour"]))
    if "COUNT" in rule and "UNTIL" in rule:
        raise ValueError("COUNT and UNTIL: one or the other")
    out["count"] = _int(rule["COUNT"], "COUNT", 1) if "COUNT" in rule else None
    out["until"] = _until(rule["UNTIL"]) if "UNTIL" in rule else None
    return out


def _int(v: str, name: str, low: int) -> int:
    try:
        n = int(v)
    except ValueError:
        raise ValueError(f"{name} is a number") from None
    if n < low:
        raise ValueError(f"{name} is at least {low}")
    return n


def _until(v: str) -> datetime:
    """UNTIL as a local time: a day counts to its end; a time in UTC (…Z) is brought to local time."""
    try:
        if len(v) == 8:
            return datetime.strptime(v, "%Y%m%d").replace(hour=23, minute=59, second=59)
        if v.endswith("Z"):
            return datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        return datetime.strptime(v, "%Y%m%dT%H%M%S")
    except ValueError:
        raise ValueError("UNTIL is written 20270301, or 20270301T090000") from None


def text(rule: dict) -> str:
    """The rule written back as an RRULE."""
    parts = [f"FREQ={rule['freq']}"] + ([f"INTERVAL={rule['interval']}"] if rule["interval"] != 1 else [])
    if rule["byday"]:
        parts.append("BYDAY=" + ",".join(f"{n or ''}{DAYS[d]}" for n, d in rule["byday"]))
    if rule["bymonthday"]:
        parts.append("BYMONTHDAY=" + ",".join(map(str, rule["bymonthday"])))
    if rule.get("byhour"):
        parts.append("BYHOUR=" + ",".join(map(str, rule["byhour"])))
    if rule["count"]:
        parts.append(f"COUNT={rule['count']}")
    if rule["until"]:
        parts.append("UNTIL=" + rule["until"].strftime("%Y%m%dT%H%M%S"))
    return ";".join(parts)


def bounded(rule: dict) -> bool:
    return bool(rule["count"] or rule["until"])


# ------------------------------------------------------------------ the dates

def _start(start: str) -> datetime:
    """An event's start as a naive local time (the offset, if any, is dropped: the rule repeats wall-clock time)."""
    d = datetime.fromisoformat(start)
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def write(d: datetime, like: str) -> str:
    """A date of the series, written as its start is: a day alone, or a time to the minute."""
    return d.date().isoformat() if len(like) == 10 else d.isoformat(timespec="minutes")


def _period(rule: dict, s: datetime, k: int) -> list[datetime]:
    """The dates of the k-th period of the rule, before COUNT and UNTIL."""
    found, hours = _dates(rule, s, k), rule.get("byhour")
    if not hours:
        return found
    if rule["freq"] in ("MINUTELY", "HOURLY"):
        return [d for d in found if d.hour in hours]
    return [d.replace(hour=h) for d in found for h in hours]


def _dates(rule: dict, s: datetime, k: int) -> list[datetime]:
    f, i = rule["freq"], rule["interval"] * k
    days = {d for _, d in rule["byday"]}
    if f in ("MINUTELY", "HOURLY", "DAILY"):
        d = s + {"MINUTELY": timedelta(minutes=i), "HOURLY": timedelta(hours=i), "DAILY": timedelta(days=i)}[f]
        return [d] if not days or d.weekday() in days else []
    if f == "WEEKLY":
        monday = s - timedelta(days=s.weekday()) + timedelta(weeks=i)
        return [monday + timedelta(days=d) for d in sorted(days or {s.weekday()})]
    if f == "YEARLY":
        try:
            return [s.replace(year=s.year + i)]
        except ValueError:  # the 29th of February
            return []
    y, m = divmod(s.month - 1 + i, 12)
    y, m = s.year + y, m + 1
    last = calendar.monthrange(y, m)[1]
    out = set()
    for n in rule["bymonthday"]:
        day = n if n > 0 else last + 1 + n
        if 1 <= day <= last:
            out.add(day)
    for n, wd in rule["byday"]:
        hits = [day for day in range(1, last + 1) if date(y, m, day).weekday() == wd]
        if not n:
            out.update(hits)
        elif abs(n) <= len(hits):
            out.add(hits[n - 1] if n > 0 else hits[n])
    if not rule["byday"] and not rule["bymonthday"] and s.day <= last:
        out.add(s.day)
    return [s.replace(year=y, month=m, day=day) for day in sorted(out)]


def _skip(rule: dict, s: datetime, after: datetime) -> int:
    """The first period worth looking at for dates after `after`, so a long-running series is not walked
    from its start every time. Only without COUNT, which counts from the start."""
    if rule["count"] or after <= s:
        return 0
    span = {"MINUTELY": timedelta(minutes=1), "HOURLY": timedelta(hours=1), "DAILY": timedelta(days=1),
            "WEEKLY": timedelta(weeks=1), "MONTHLY": timedelta(days=28), "YEARLY": timedelta(days=365)}[rule["freq"]]
    return max(0, int((after - s) / (span * rule["interval"])) - 2)


def dates(rule: dict, start: str, after: datetime | None = None, before: datetime | None = None, limit: int = 1000):
    """The series' dates, in order, from its start: those after `after` (excluded) and up to `before`
    (included), at most `limit`."""
    s = _start(start)
    out, n, k = [], 0, _skip(rule, s, after) if after else 0
    for _ in range(GUARD):
        hits = [d for d in _period(rule, s, k) if d >= s]
        k += 1
        for d in hits:
            n += 1
            if (rule["count"] and n > rule["count"]) or (rule["until"] and d > rule["until"]) or (before and d > before):
                return out
            if after is None or d > after:
                out.append(d)
                if len(out) >= limit:
                    return out
    return out


def says(rule: dict, start: str) -> str:
    """The rule in a few words: "every Sunday at 10:00", "every 2 weeks on Monday, 4 times"."""
    s = _start(start)
    unit = {"MINUTELY": "minute", "HOURLY": "hour", "DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}[rule["freq"]]
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    nth = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", -1: "last", -2: "second to last"}
    days = [d for _, d in rule["byday"]]
    if rule["interval"] == 1 and rule["freq"] in ("WEEKLY", "DAILY") and sorted(days) == [0, 1, 2, 3, 4]:
        out = "every weekday"
    elif rule["interval"] == 1 and rule["freq"] == "WEEKLY":
        out = "every " + " and ".join(names[d] for d in sorted(days or [s.weekday()]))
    else:
        out = f"every {rule['interval']} {unit}s" if rule["interval"] > 1 else f"every {unit}"
        if rule["byday"]:
            out += " on " + ", ".join(f"the {nth.get(n, n)} {names[d]}" if n else names[d] for n, d in rule["byday"])
        if rule["bymonthday"]:
            out += " on day " + ", ".join("the last" if n == -1 else str(n) for n in rule["bymonthday"])
    if rule.get("byhour"):
        if rule["freq"] in ("MINUTELY", "HOURLY"):
            out += " in the hours " + ", ".join(map(str, rule["byhour"]))
        else:
            out += " at " + ", ".join(f"{h:02}:{s:%M}" for h in rule["byhour"])
    elif len(start) > 10 and rule["freq"] not in ("MINUTELY", "HOURLY"):
        out += f" at {s:%H:%M}"
    if rule["count"]:
        out += f", {rule['count']} times"
    if rule["until"]:
        out += f", until {rule['until']:%Y-%m-%d}"
    return out
