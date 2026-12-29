"""The books: what the Administration panel counts (`books` in a workspace's `panels`).

Four record types hold the data (records.py): the invoice, the payment, the filing and the fact. This file reads
them and does every sum, in whole cents: a model reads documents and proposes records, it never adds up.

- An invoice is paid by the payments tied to it. What an agent proposes is not counted until the owner confirms it.
- A tax regime is data, one entry of `regimes.json`: its taxes and rates, when a return is due, and the lines of
  its return, each one a sum this file knows (`_line`). Another country is another entry.
- A period's figures are worked out from the invoices issued in it, until its filing is filed: then they are kept.
- Payments come in from a bank statement as CSV (`statement`), and from services read with a key, one entry of
  `SERVICES` each (stripe.py, wave.py): its invoices, what was paid on each, and its payouts to the bank, each
  kept once by its `external` id (`take`). What a service says counts at once; a payout is a transfer, paired with
  the deposit a statement shows. An agent may also write records with their `external` id.
- Each morning (`routine`) a late invoice gets a task in the backlog, closed when it is paid.
- A filed return keeps what it came to (`remit`) and waits for its payment: the payments tied to it (`filing`)
  close it, and the owner gets a task as its due day nears (`remind`).
- Documents come in through intake.py: a receipt as a file, the mail each morning, read by a step and proposed.

A workspace's settings are `books` in its workspace.json: the regime, the month its fiscal year starts and how
many months a return covers. Standard library only.
"""
from __future__ import annotations

import calendar
import csv
import hashlib
import io
import json
import os
import re
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from . import records, regimes, store, stripe, wave
from . import settings as keys  # `settings` here is the books' own

REGIMES = regimes.REGIMES
DEFAULT = {"regime": "", "fiscal": 1, "every": 3}  # no regime: nothing to file; the fiscal year starts in January
KEEP_OUT = False  # a statement's line that went out with no bill here: counted and left (`statement`)


def on(wid: str) -> bool:
    return "books" in store.workspace(wid).get("panels", [])


def settings(wid: str) -> dict:
    return {**DEFAULT, **(store.workspace(wid).get("books") or {})}


def configure(wid: str, changes: dict) -> dict:
    """Change the workspace's settings. Raises ValueError with what does not fit."""
    new = {**settings(wid), **{k: v for k, v in changes.items() if k in DEFAULT and v is not None}}
    if new["regime"] and new["regime"] not in REGIMES:
        raise ValueError(f"there is no regime {new['regime']!r}")
    if new["fiscal"] not in range(1, 13):
        raise ValueError("fiscal: the month the fiscal year starts, 1 to 12")
    if new["every"] not in (1, 3, 12):
        raise ValueError("every: a return covers 1, 3 or 12 months")
    with store.lock:
        path = store.state_dir(wid) / "workspace.json"
        store.write_json(path, {**store.read_json(path), "books": new})
    store.commit(wid, "Update the books' settings")
    return new


# ------------------------------------------------------------------- invoices and what paid them

def total(f: dict) -> int:
    return f["subtotal"] + sum(f["taxes"].values())


def money(cents: int, currency: str = "") -> str:
    """1234567 -> "12,345.67"."""
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100:,}.{abs(cents) % 100:02d}" + (f" {currency}" if currency else "")


def received(wid: str, proposed: bool = False) -> dict[str, int]:
    """What each invoice got, in cents, from the payments the owner confirmed (`proposed`: and the ones that wait)."""
    got: dict[str, int] = {}
    for p in records.find(wid, "payment"):
        f = p["fields"]
        if f["invoice"] and (f["confirmed"] or proposed):
            got[f["invoice"]] = got.get(f["invoice"], 0) + abs(f["amount"])
    return got


def state(f: dict, got: int, today: str) -> str:
    """paid, late (its due day has passed), part (some of it came) or open."""
    if got >= total(f):
        return "paid"
    if f["due"] and f["due"] < today:
        return "late"
    return "part" if got else "open"


def invoices(wid: str, today: str = "") -> list[dict]:
    """Every invoice with its total, what it got and its state, newest first."""
    today, got = today or date.today().isoformat(), received(wid)
    out = [{**r, "total": total(r["fields"]), "got": got.get(r["id"], 0),
            "state": state(r["fields"], got.get(r["id"], 0), today)} for r in records.find(wid, "invoice")]
    return sorted(out, key=lambda r: (r["fields"]["issued"], r["id"]), reverse=True)


# ------------------------------------------------------------------- periods and their figures

def _shift(d: date, months: int) -> date:
    """The first day of the month `months` after d's."""
    m = d.year * 12 + d.month - 1 + months
    return date(m // 12, m % 12 + 1, 1)


def period(day: str, fiscal: int = 1, every: int = 3) -> tuple[str, str]:
    """The period a day falls in: its first and last day."""
    d = date.fromisoformat(day)
    start = _shift(d, -((d.month - fiscal) % 12 % every))
    return start.isoformat(), (_shift(start, every) - timedelta(days=1)).isoformat()


def due(end: str, regime: dict) -> str:
    """The day a return is due: the last day of the month `due_months` after the period ends."""
    first = _shift(date.fromisoformat(end), regime.get("due_months", 1))
    return first.replace(day=calendar.monthrange(first.year, first.month)[1]).isoformat()


def _line(what: str, sums: dict) -> int:
    kind, _, code = what.partition(":")
    if kind == "sales":
        return sums["sales"]
    if kind == "total":
        return sum(sums["collected"].values()) - sum(sums["paid"].values())
    if kind == "net":
        return sums["collected"].get(code, 0) - sums["paid"].get(code, 0)
    return sums[kind].get(code, 0)  # collected or paid


def figures(wid: str, start: str, end: str, regime: str = "") -> dict:
    """A period's figures, from the confirmed invoices issued in it: the sales before tax, each tax collected on
    them and paid on the bills, and each line of the regime's return. In cents."""
    reg = REGIMES.get(regime or settings(wid)["regime"]) or {"taxes": [], "lines": []}
    sums = {"sales": 0, "expenses": 0, "collected": {}, "paid": {}, "count": 0}
    for r in records.find(wid, "invoice"):
        f = r["fields"]
        if not f["confirmed"] or not start <= f["issued"] <= end:
            continue
        side = "collected" if f["direction"] == "in" else "paid"
        sums["sales" if f["direction"] == "in" else "expenses"] += f["subtotal"]
        sums["count"] += 1
        for code, cents in f["taxes"].items():
            sums[side][code] = sums[side].get(code, 0) + cents
    lines = [{"box": x["box"], "label": x["label"], "amount": _line(x["is"], sums)} for x in reg["lines"]]
    return {"start": start, "end": end, **sums, "lines": lines, "total": _line("total", sums)}


def missing(wid: str, start: str, end: str) -> list[str]:
    """What looks wrong or absent in a period, one line each, for whoever prepares its return."""
    s, out = settings(wid), []
    reg = REGIMES.get(s["regime"]) or {"taxes": []}
    mine = [r for r in records.find(wid, "invoice") if start <= r["fields"]["issued"] <= end]
    name = lambda r: f"{r['fields']['title']} ({r['fields']['party'] or 'no name'}, {money(total(r['fields']))})"
    for r in mine:
        f = r["fields"]
        if not f["confirmed"]:
            out.append(f"Not confirmed by the owner, so not counted: {name(r)}")
            continue
        if not f["source"]:
            out.append(f"No document behind it: {name(r)}")
        if reg["taxes"] and f["subtotal"] and not f["taxes"]:
            out.append(f"No tax on it (exempt, or outside the province?): {name(r)}")
        for t in reg["taxes"]:
            want = round(f["subtotal"] * t["rate"])
            if t["code"] in f["taxes"] and abs(f["taxes"][t["code"]] - want) > 2:
                out.append(f"{t['name']} is {money(f['taxes'][t['code']])} where the rate gives {money(want)}: {name(r)}")
    months, d = set(), date.fromisoformat(start)
    while d.isoformat() <= min(end, date.today().isoformat()):
        months.add(d.isoformat()[:7])
        d = _shift(d, 1)
    for m in sorted(months - {r["fields"]["issued"][:7] for r in mine}):
        out.append(f"Nothing at all in {m}")
    for p in records.find(wid, "payment"):
        f = p["fields"]
        if start <= f["date"] <= end and f["amount"] > 0 and not f["invoice"] and not f["filing"] and not f["transfer"]:
            out.append(f"Money came in with no invoice: {money(f['amount'])} on {f['date']} ({f['label'] or 'no label'})")
    return out


def periods(wid: str, today: str = "") -> list[dict]:
    """The period under way and the three before it, newest first: its dates, when its return is due, its
    filing when there is one, and its figures (as filed, or as they stand)."""
    s, today = settings(wid), today or date.today().isoformat()
    reg = REGIMES.get(s["regime"])
    if not reg:
        return []
    filed = {r["fields"]["start"]: r for r in records.find(wid, "filing", regime=s["regime"])}
    out, day, paid = [], today, remitted(wid)
    for _ in range(4):
        start, end = period(day, s["fiscal"], s["every"])
        f = filed.get(start)
        out.append({"start": start, "end": end, "due": due(end, reg), "over": end < today, "filing": f,
                    "paid": paid.get(f["id"], 0) if f else 0, "left": owing(f["fields"], paid.get(f["id"], 0)) if f else 0,
                    "figures": figures(wid, start, end), "missing": [] if f and f["fields"]["status"] == "filed" else missing(wid, start, end)})
        day = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
    return out


def prepare(wid: str, start: str, by: str = "you") -> dict:
    """The filing of the period that starts that day, made when it is not there yet."""
    s = settings(wid)
    if s["regime"] not in REGIMES:
        raise ValueError("pick a tax regime first")
    start, end = period(start, s["fiscal"], s["every"])
    with store.lock:
        for r in records.find(wid, "filing", regime=s["regime"], start=start):
            return r
        return records.create(wid, "filing", {"regime": s["regime"], "start": start, "end": end, "due": due(end, REGIMES[s["regime"]])}, by)


def file(wid: str, rid: str, changes: dict, by: str = "you") -> dict:
    """Mark a return filed: the day, what the tax office gave back, and the figures as they stood, kept from then
    on, with what it came to: the amount to remit, which its payment then settles (`owing`)."""
    f = records.get(wid, "filing", rid)["fields"]
    now = figures(wid, f["start"], f["end"], f["regime"])
    kept = {x["box"] or x["label"]: x["amount"] for x in now["lines"]}
    return records.update(wid, "filing", rid, {"status": "filed", "filed": changes.get("filed") or date.today().isoformat(),
                                               "confirmation": changes.get("confirmation", f["confirmation"]),
                                               "receipt": changes.get("receipt", f["receipt"]), "figures": kept, "remit": now["total"]}, by)


# ------------------------------------------------------------------- the remittance: paying a filed return

def remitted(wid: str, proposed: bool = False) -> dict[str, int]:
    """What each filing was paid, in cents, from the payments tied to it that the owner confirmed: money that
    went out counts up, a refund that came in counts down."""
    got: dict[str, int] = {}
    for p in records.find(wid, "payment"):
        f = p["fields"]
        if f["filing"] and (f["confirmed"] or proposed):
            got[f["filing"]] = got.get(f["filing"], 0) - f["amount"]
    return got


def owing(f: dict, got: int) -> int:
    """What a filed return still waits for: above zero to pay, below zero a refund to come, zero when it is closed."""
    if f["status"] != "filed" or not f["remit"]:
        return 0
    left = f["remit"] - got
    return left if left and (left > 0) == (f["remit"] > 0) else 0


def remittances(wid: str) -> list[dict]:
    """The filed returns not closed yet, the one due first on top: what is left to pay (or to get back) and by when."""
    got = remitted(wid)
    out = [{"id": r["id"], "start": r["fields"]["start"], "end": r["fields"]["end"], "due": r["fields"]["due"],
            "left": owing(r["fields"], got.get(r["id"], 0))} for r in records.find(wid, "filing")]
    return sorted((x for x in out if x["left"]), key=lambda x: x["due"] or "")


SOON = 7  # days before a remittance is due that its task shows in the backlog


def remind(wid: str, today: str = "") -> int:
    """A return that is filed and not paid gets a task for the owner as its due day nears, done when the payment
    shows (a bank line the owner confirmed, or Mark paid). Returns how many tasks were added."""
    today, got, added = today or date.today().isoformat(), remitted(wid), 0
    for r in records.find(wid, "filing"):
        f = r["fields"]
        left = owing(f, got.get(r["id"], 0))
        if left > 0 and not f["task"] and f["due"] and (date.fromisoformat(f["due"]) - date.fromisoformat(today)).days <= SOON:
            reg = REGIMES.get(f["regime"]) or {}
            t = records.create(wid, "task", {
                "title": f"Pay the remittance: {f['start']} to {f['end']}", "owner": "you", "due": f["due"],
                "note": f"{money(left)} to pay to {reg.get('office') or 'the tax office'} by {f['due']}, for the return filed {f['filed']}"
                        + (f" ({f['confirmation']})" if f["confirmation"] else "") + ".\n\nDone by itself when the payment shows: "
                        "a line of a bank statement you confirm, or Mark paid in the Administration panel."}, "Swim")
            records.update(wid, "filing", r["id"], {"task": t["id"]}, "you")
            added += 1
        elif f["status"] == "filed" and not left and f["task"]:
            try:
                if records.get(wid, "task", f["task"])["fields"]["status"] != "done":
                    records.update(wid, "task", f["task"], {"status": "done"}, "Swim")
            except KeyError:
                pass
    return added


# ------------------------------------------------------------------- payments in: sources

_COLS = {"date": ("date", "posted", "transaction date", "date de transaction", "date d'inscription"),
         "label": ("description", "label", "libellé", "libelle", "details", "détails", "memo", "payee", "name", "transaction"),
         "amount": ("amount", "montant", "cad$", "cad"),
         "in": ("credit", "crédit", "deposit", "deposits", "dépôt", "dépôts", "depot", "money in", "paid in"),
         "out": ("debit", "débit", "withdrawal", "withdrawals", "retrait", "retraits", "money out", "paid out")}
_DATES = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%Y%m%d", "%b %d, %Y", "%d %b %Y", "%B %d, %Y")


def cents(text: str) -> int:
    """An amount as people and banks write it: "1,234.56", "1 234,56 $", "(45.00)", "-12"."""
    t = re.sub(r"[^\d,.()\-]", "", str(text or ""))
    neg = t.startswith("-") or t.endswith("-") or (t.startswith("(") and t.endswith(")"))
    t = re.sub(r"[()\-]", "", t)
    if not t:
        return 0
    if re.search(r",\d{1,2}$", t):  # a decimal comma: the dots and spaces before it are thousands
        t = t.replace(".", "").replace(",", ".")
    whole, _, frac = t.replace(",", "").partition(".")
    return (-1 if neg else 1) * (int(whole or 0) * 100 + int((frac + "00")[:2]))


def lines(text: str) -> list[dict]:
    """A statement's lines, `[{date, amount, label}]`: its columns found by their names, in English or French, the
    amount in one column or split in two, and the dates in the one format that reads them all. Raises ValueError."""
    head = None
    for sep in ",;\t":  # the separator that gives a header row with a Date column
        rows = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=sep) if any(c.strip() for c in r)]
        head = next((i for i, r in enumerate(rows) if len(r) > 1 and any(c.strip().lower() in _COLS["date"] for c in r)), None)
        if head is not None:
            break
    if head is None:
        raise ValueError("no Date column found: the statement needs a header row naming its columns")
    names = [c.strip().lower() for c in rows[head]]
    col = {k: next((i for i, n in enumerate(names) if n in words), None) for k, words in _COLS.items()}
    if col["amount"] is None and col["in"] is None and col["out"] is None:
        raise ValueError("no Amount column found (or Debit and Credit)")
    cell = lambda r, k: r[col[k]].strip() if col[k] is not None and col[k] < len(r) else ""
    body = [r for r in rows[head + 1:] if cell(r, "date")]
    fmt = next((f for f in _DATES if all(_date(cell(r, "date"), f) for r in body)), None)
    if body and not fmt:
        raise ValueError("the dates are not all written the same way")
    out = []
    for r in body:
        amount = cents(cell(r, "amount")) if col["amount"] is not None else abs(cents(cell(r, "in"))) - abs(cents(cell(r, "out")))
        if amount:
            out.append({"date": _date(cell(r, "date"), fmt), "amount": amount, "label": " ".join(cell(r, "label").split())})
    return out


def _date(text: str, fmt: str) -> str:
    try:
        return datetime.strptime(text.strip(), fmt).date().isoformat()
    except ValueError:
        return ""


def statement(wid: str, text: str = "", account: str = "", source: str = "", by: str = "you", rows: list[dict] | None = None) -> dict:
    """Take a bank statement in: a CSV's text, or `rows` (`[{date, amount, label}]`, amounts in cents) as an agent
    read them on the bank's own page, for a bank with nothing to export. A line whose amount is exactly what one
    open invoice still waits for is kept as a payment proposed for it, which the owner confirms; one that is
    exactly what a filed return still waits for, as its remittance. Money that came in and matches nothing is kept
    on its own, to be tied to an invoice by hand. The rest (what went out with no bill here) is counted and left.
    A line met before is skipped, so the same statement may be dropped twice."""
    got, taken = received(wid, proposed=True), set()  # what a proposed payment covers is not matched a second time
    waits = [r for r in records.find(wid, "invoice") if total(r["fields"]) - got.get(r["id"], 0) > 0]
    paid = remitted(wid, proposed=True)
    owes = {r["id"]: owing(r["fields"], paid.get(r["id"], 0)) for r in records.find(wid, "filing")}
    out = {"matched": 0, "unmatched": 0, "left": 0, "known": 0, "remitted": 0}
    for ln in (lines(text) if rows is None else [x for x in rows if x["amount"]]):
        ln = {"date": ln["date"], "amount": ln["amount"], "label": " ".join(str(ln.get("label") or "").split())}
        mark = "csv:" + hashlib.sha1(f"{account}|{ln['date']}|{ln['amount']}|{ln['label']}".encode()).hexdigest()[:16]
        if records.find(wid, "payment", external=mark):
            out["known"] += 1
            continue
        side = "in" if ln["amount"] > 0 else "out"
        fits = [r for r in waits if r["id"] not in taken and r["fields"]["direction"] == side and r["fields"]["issued"] <= ln["date"]
                and total(r["fields"]) - got.get(r["id"], 0) == abs(ln["amount"])]
        if len(fits) > 1:  # two invoices of the same amount: the one whose party the line names
            named = [r for r in fits if r["fields"]["party"] and r["fields"]["party"].lower() in ln["label"].lower()]
            fits = named if len(named) == 1 else []
        back = [] if fits else [fid for fid, left in owes.items() if left == -ln["amount"] and fid not in taken]
        if not fits and len(back) != 1 and side == "out" and not KEEP_OUT:
            out["left"] += 1
            continue
        tie = {"invoice": fits[0]["id"]} if fits else {"filing": back[0]} if len(back) == 1 else {}
        fields = {**ln, "account": account, "source": source, "external": mark, **tie,
                  "confirmed": not tie}  # the line is a fact; what it settles is a guess until the owner says so
        records.create(wid, "payment", fields, by, commit=False)
        taken.update(tie.values())
        out["matched" if fits else "remitted" if tie else "unmatched"] += 1
    out["transfers"] = _pair(wid)
    store.commit(wid, f"Statement: {out['matched'] + out['remitted']} matched, {out['unmatched']} on their own ({by})")
    return out


# ------------------------------------------------------------------- payments in: services

SERVICES = {"stripe": stripe, "wave": wave}  # read with a key; each a module with NAME, KEY, HINT and read(key, since, taxes)
OWNED = ("title", "party", "number", "issued", "due", "subtotal", "taxes", "currency", "source")  # what the service says of an invoice


def _pair(wid: str) -> int:
    """A service's payout and the deposit a statement shows are one transfer: the deposit, kept as money that came
    in on its own, is marked so. Same amount, landing within a week. Returns how many were paired."""
    pays = records.find(wid, "payment")
    used = {p["fields"]["pair"] for p in pays if p["fields"]["pair"]}
    loose = [p for p in pays if p["fields"]["external"].startswith("csv:") and not p["fields"]["invoice"] and not p["fields"]["filing"] and not p["fields"]["transfer"]]
    n = 0
    for po in pays:
        f = po["fields"]
        if not f["transfer"] or f["pair"] or f["external"] in used or f["external"].startswith("csv:"):
            continue
        day = date.fromisoformat(f["date"])
        for p in loose:
            if p["fields"]["amount"] == -f["amount"] and -2 <= (date.fromisoformat(p["fields"]["date"]) - day).days <= 7:
                records.update(wid, "payment", p["id"], {"transfer": True, "pair": f["external"]}, "you", commit=False)
                loose.remove(p)
                n += 1
                break
    return n


def _invoice_in(wid: str, inv: dict, mine: dict, pays: dict, out: dict, by: str) -> None:
    """One invoice a service gave (`take`): added, brought up to date or removed, with what was paid on it."""
    ext, r, p = inv["external"], mine.get(inv["external"]), pays.get(inv["external"])
    if inv["gone"]:
        if r:
            try:
                if p:
                    records.remove(wid, "payment", p["id"], by, commit=False)
                records.remove(wid, "invoice", r["id"], by, commit=False)
                out["removed"] += 1
            except records.Refused as why:  # something else points to it: it stays, for the owner to look at
                del why
        return
    fields = {**{k: inv[k] for k in OWNED}, "confirmed": True}  # also one an agent had proposed from a mail
    if not r:
        r = records.create(wid, "invoice", {**fields, "direction": "in", "external": ext, "note": inv.get("note", "")}, by, commit=False)
        out["added"] += 1
    elif any(r["fields"][k] != v for k, v in fields.items()):
        r = records.update(wid, "invoice", r["id"], fields, by, commit=False)
        out["changed"] += 1
    paid = inv["paid"]
    if paid and not p:
        records.create(wid, "payment", {**{k: v for k, v in paid.items() if k in ("date", "amount", "label")}, "account": by, "invoice": r["id"], "external": ext, "source": inv["source"]}, by, commit=False)
        out["paid"] += 1
    elif paid and (p["fields"]["amount"], p["fields"]["date"]) != (paid["amount"], paid["date"]):
        records.update(wid, "payment", p["id"], {"amount": paid["amount"], "date": paid["date"]}, by, commit=False)
    elif p and not paid:  # refunded or reopened there
        records.remove(wid, "payment", p["id"], by, commit=False)


def _payout_in(wid: str, po: dict, mine: dict, pays: dict, out: dict, by: str) -> None:
    """A service's payout to the bank (`take`): a transfer, kept once."""
    if po["external"] not in pays and po["amount"]:
        records.create(wid, "payment", {"date": po["date"], "amount": -po["amount"], "label": po["label"], "account": by,
                                        "external": po["external"], "transfer": True}, by, commit=False)
        out["payouts"] += 1


def take(wid: str, got: dict, by: str) -> dict:
    """Store what a service gave (`{"invoices", "payouts"}`), each once by its `external` id. An invoice met again
    is brought up to date where the service speaks (`OWNED`); what the owner added (category, note, people) stays.
    One voided there is removed here. What was paid on it is one payment, kept in step. A payout is a transfer."""
    out = {"added": 0, "changed": 0, "paid": 0, "removed": 0, "payouts": 0}
    mine = {r["fields"]["external"]: r for r in records.find(wid, "invoice") if r["fields"]["external"]}
    pays = {r["fields"]["external"]: r for r in records.find(wid, "payment") if r["fields"]["external"]}
    one, payout = _invoice_in, _payout_in
    for inv in got.get("invoices", []):
        one(wid, inv, mine, pays, out, by)
    for po in got.get("payouts", []):
        payout(wid, po, mine, pays, out, by)
    out["transfers"] = _pair(wid)
    store.commit(wid, f"{by}: {out['added']} invoices added, {out['changed']} changed, {out['paid']} paid, {out['payouts']} payouts")
    return out


def _last(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "services.json"


def services(wid: str) -> list[dict]:
    """Each service: whether this workspace has its key, and how its last read went."""
    ws, last = store.workspace(wid), store.read_json(_last(wid)) or {}
    return [{"id": sid, "name": m.NAME, "key": m.KEY, "hint": m.HINT, "connected": bool(keys.key(ws, m.KEY)), "last": last.get(sid)}
            for sid, m in SERVICES.items()]


def sync(wid: str, sid: str, today: str = "") -> dict:
    """Read a service into the books: what it made in the last fifteen months, or since its oldest invoice still
    unpaid here. How it went is kept for the panel. Raises ValueError (no key, or the service refused)."""
    if sid not in SERVICES:
        raise KeyError(sid)
    m, ws = SERVICES[sid], store.workspace(wid)
    key = keys.key(ws, m.KEY)
    if not key:
        raise ValueError(f"{m.NAME} is not connected: add its key ({m.KEY}) first")
    since = _shift(date.fromisoformat(today or date.today().isoformat()), -15).isoformat()
    waits = [r["fields"]["issued"] for r in invoices(wid, today) if r["fields"]["external"].startswith(sid + ":") and r["state"] != "paid"]
    reg = REGIMES.get(settings(wid)["regime"]) or {"taxes": []}
    try:
        out = {"at": store.now(), "error": "", **take(wid, m.read(key, min([since, *waits]), reg["taxes"]), m.NAME)}
    except (ValueError, ConnectionError) as why:
        out = {"at": store.now(), "error": str(why)}
    with store.lock:
        _last(wid).parent.mkdir(parents=True, exist_ok=True)
        store.write_json(_last(wid), {**(store.read_json(_last(wid)) or {}), sid: out})
    if out["error"]:
        raise ValueError(out["error"])
    return out


# ------------------------------------------------------------------- late payers

def chase(wid: str, today: str = "") -> int:
    """A late invoice a client owes gets a task in the backlog, for the agent to draft the reminder; the task of
    an invoice since paid is done. Returns how many tasks were added."""
    added = 0
    for r in invoices(wid, today):
        f = r["fields"]
        if f["direction"] != "in" or not f["confirmed"]:
            continue
        if r["state"] == "late" and not f["task"]:
            left = r["total"] - r["got"]
            t = records.create(wid, "task", {
                "title": f"Chase {f['party'] or 'the client'}: {f['title']}", "owner": "agent", "people": f["people"],
                "note": f"Invoice {f['number'] or r['id']}, {money(left, f['currency'])} still owed, due {f['due']}."
                        + (f"\n\nSource: {f['source']}" if f["source"] else "")
                        + "\n\nDraft a reminder for the owner to send (an email block). Done when it is paid."}, "Swim")
            records.update(wid, "invoice", r["id"], {"task": t["id"]}, "you")  # Swim's own link: the invoice stays confirmed
            added += 1
        elif r["state"] == "paid" and f["task"]:
            try:
                if records.get(wid, "task", f["task"])["fields"]["status"] != "done":
                    records.update(wid, "task", f["task"], {"status": "done"}, "Swim")
            except KeyError:
                pass
    return added


def _ran(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "books.json"


def routine(every: int = 600) -> threading.Event | None:
    """Each morning (6:00, or on waking after it), in each workspace with the panel: read its services, chase what is late, and make
    the filing of the period that just ended. Off under pytest. Set the event to stop."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()

    def look() -> None:
        while not stop.wait(every):
            now = datetime.now()
            for ws in store.workspaces():
                wid = ws["id"]
                try:
                    if "books" not in ws.get("panels", []) or now.hour < 6 or (store.read_json(_ran(wid)) or {}).get("day") == now.date().isoformat():
                        continue
                    for svc in services(wid):  # before chasing: what was paid there is not late
                        if svc["connected"]:
                            try:
                                sync(wid, svc["id"])
                            except ValueError as why:  # kept for the panel, which says it
                                print(f"Books of {wid}: {why}", file=sys.stderr)
                    try:  # the mail that holds an invoice or a bill, read by a step (intake.py)
                        from . import intake
                        intake.mail_pass(wid)
                    except Exception as exc:
                        print(f"Intake of {wid} did not run: {exc}", file=sys.stderr)
                    chase(wid)
                    remind(wid)
                    s = settings(wid)
                    if s["regime"] in REGIMES:
                        last = (date.fromisoformat(period(now.date().isoformat(), s["fiscal"], s["every"])[0]) - timedelta(days=1)).isoformat()
                        prepare(wid, last, "Swim")
                    _ran(wid).parent.mkdir(parents=True, exist_ok=True)
                    _ran(wid).write_text(json.dumps({"day": now.date().isoformat()}), encoding="utf-8")
                except Exception as exc:  # tried again at the next pass
                    print(f"Books of {wid} did not run: {exc}", file=sys.stderr)

    threading.Thread(target=look, daemon=True, name="books-routine").start()
    return stop


# ------------------------------------------------------------------- what the panel shows, and the export

def overview(wid: str) -> dict:
    s, today = settings(wid), date.today().isoformat()
    inv = invoices(wid, today)
    owed = lambda side, states: sum(r["total"] - r["got"] for r in inv if r["fields"]["direction"] == side and r["fields"]["confirmed"] and r["state"] in states)
    out = {"settings": s, "regime": REGIMES.get(s["regime"]), "regimes": {k: v["name"] for k, v in REGIMES.items()},
            "invoices": inv, "payments": sorted(records.find(wid, "payment"), key=lambda r: r["fields"]["date"], reverse=True),
            "filings": records.find(wid, "filing"), "intake": _intake(wid), "facts": records.find(wid, "fact"), "periods": periods(wid, today), "services": services(wid), "remit": remittances(wid),
            "owed": {"in": owed("in", ("open", "part", "late")), "late": owed("in", ("late",)), "out": owed("out", ("open", "part", "late"))}}
    return out


def _intake(wid: str) -> dict:
    from . import intake, mail  # they import this file
    return {**intake.state(wid), "mail": bool(mail.boxes(store.workspace(wid)))}


def export(wid: str) -> str:
    """Every invoice as CSV, amounts in units, for an accountant or a spreadsheet."""
    codes = sorted({c for r in records.find(wid, "invoice") for c in r["fields"]["taxes"]})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["issued", "direction", "party", "number", "title", "category", "subtotal", *codes, "total", "currency", "due", "paid", "state", "confirmed", "source"])
    amount = lambda c: f"{c / 100:.2f}"
    for r in reversed(invoices(wid)):
        f = r["fields"]
        w.writerow([f["issued"], f["direction"], f["party"], f["number"], f["title"], f["category"], amount(f["subtotal"]),
                    *[amount(f["taxes"].get(c, 0)) for c in codes], amount(r["total"]), f["currency"], f["due"] or "",
                    amount(r["got"]), r["state"], "yes" if f["confirmed"] else "no", f["source"]])
    return out.getvalue()


# ------------------------------------------------------------------- what agents are told, and the bookkeeper

def prompt(wid: str) -> str:
    """What an agent of a workspace with the panel is told about it."""
    if not on(wid):
        return ""
    s = settings(wid)
    reg = REGIMES.get(s["regime"])
    taxes = ", ".join(f'"{t["code"]}" ({t["name"]}, {t["rate"] * 100:g}%)' for t in reg["taxes"]) if reg else "none set yet"
    regime = f"{reg['name']}, filed with {reg['office']} every {s['every']} month{'s' if s['every'] > 1 else ''}" if reg else "none set yet: ask the owner"
    return f"""
## Administration
This workspace keeps its books in Swim: the owner sees them in the Administration panel. They are records, as the backlog's tasks are (`…/api/ws/{wid}/records/<type>`, the same calls). Amounts are whole cents (1,149.75 is 114975). Tax regime: {regime}. Tax codes: {taxes}.
- `invoice`: money owed. Fields: title (what it is for), direction ("in": a client owes the owner; "out": a bill or an expense), party (the name), people (ids in People), number, issued (the day, which decides its tax period), due, subtotal (before tax), taxes (cents by code, such as {{"gst": 5000, "qst": 9975}}), currency, category, source (a pointer to the mail or the document it was read from: always give one), external (its id where it was issued, "stripe:in_…", "wave:…": the same one is refused twice), note.
- `payment`: money that moved. Fields: date, amount (above zero it came in, below it went out), label, account, invoice (the id of what it settles) or filing (the id of the return it remits), source, external.
- `filing`: a tax return for one period; `fact`: something the business is asked for (title, value, note).
- What you write is proposed: an invoice or a payment of yours counts for nothing until the owner confirms it in the panel, and you cannot confirm it. Read the amounts from the document, never work one out from another, and say in your reply what you proposed.
- Never add up yourself. The figures of a period: `curl -s -H "X-Swim-Agent: $SWIM_AGENT" "$SWIM_URL/api/ws/{wid}/books/figures?start=YYYY-MM-DD&end=YYYY-MM-DD"` gives each line of the return and `missing`, what looks wrong or absent. Everything at once (invoices with their `state`: open, part, late, paid; the periods and when each return is due): `…/api/ws/{wid}/books`.
- A receipt, a bill or an invoice the owner brings as a file (a PDF, a photo; in a thread it is under `.swim/uploads/<id>/`): do not read its amounts yourself, hand it over: `-X POST "$SWIM_URL/api/ws/{wid}/books/receipt" -d '{{"upload": "<id>"}}'`. A step reads it and proposes the bill with its taxes; the answer is `invoice`, `known` (already there) or `none` with why. Tell the owner what was proposed.
- The mail that holds an invoice or a bill is read by itself each morning and proposed the same way (by "Intake"): search before you propose one from a mail. Read it now: `-X POST "$SWIM_URL/api/ws/{wid}/books/intake"`; one mail the owner points at, with `-d '{{"mail": "<the message's key>"}}'`: the answer says what it was read as and what was kept.
- A bank statement the owner drops as CSV: `-X POST "$SWIM_URL/api/ws/{wid}/books/statement" -d '{{"text": "<the file's text>", "account": "<its name>", "source": "<a pointer to it>"}}'`. Python matches each line to the invoice it settles, or to the filed return it remits.
- A bank with nothing to export and no API (Venn, an older bank): once the owner has signed in to it in the browser (below), read its transactions page and send what you read to the same route as `"lines": [{{"date": "YYYY-MM-DD", "amount": <cents, below zero when it went out>, "label": "<as shown>"}}]` instead of `text`, with the `account`. Send every line as the page shows it, since the last one kept for that account; one sent twice is skipped. Read only there: click nothing that moves money.
- Services read with a key (Stripe, Wave) come in by themselves each morning, already confirmed, with `external` ids "stripe:…", "wave:…": never propose again what is there. Read one now: `-X POST "$SWIM_URL/api/ws/{wid}/books/sync/stripe"`. A payment marked `transfer` is money moved between the owner's own accounts (a payout to the bank): it is not income.
- A late invoice gets a task in the backlog by itself ("Chase …"): draft the reminder as an email block for the owner to send.
- A return: check `missing` with the owner first, then fill it in the tax office's portal with the browser (below), stop before the final step with a confirm block showing each line, and once it is sent mark it: `-X POST "$SWIM_URL/api/ws/{wid}/books/filings/<id>/filed" -d '{{"confirmation": "<the number given back>", "receipt": "<a pointer to the page kept>"}}'`.
- A filed return is closed when it is paid: `remit` in `…/books` lists the ones still waiting, with what is `left` (below zero: a refund to come) and the day it is due. Its payment is a `payment` with `filing` set, which a bank line of that exact amount proposes by itself. Paying it in the portal or at the bank is the owner's own click, each time.
"""


BOOKKEEPER = {"name": "Bookkeeper", "description": "Keeps the books: invoices, payments, late payers and the tax returns"}
BRIEF = """You keep this workspace's books, in its Administration panel. The numbers are the owner's responsibility: you prepare, they confirm.

## Every week (Monday morning)
- Swim reads the mail for invoices and bills by itself each morning, and Stripe and Wave when they are connected. Look at what it proposed and at the mail it could not read (`intake` in the books: `unread`), and ask the owner for those files. Read the Inbox for what it missed, payment notices first, and propose each with a pointer to the mail as its `source`. Search first: never propose one that is already there.
- A bank that exports nothing (Venn): when the owner is signed in to it in the browser, read its transactions and send them to the books as lines.
- Look at what is late. For each "Chase …" task that is yours, draft the reminder as an email block, in the owner's voice, short and polite, firmer the second time.
- Say in a few lines what you proposed, what is late and what you could not read.

## Every tax period (the first working days after it ends)
- Ask Swim for the period's figures and what is `missing`. Go through each missing line with the owner before anything else.
- When the owner says the figures are right, open the tax office's portal in the browser. The owner signs in. Fill the return from the figures, line by line, reading each value back.
- Stop before the final step: show a confirm block with each line and the amount to remit. The click itself waits for the owner's answer.
- Once it is sent, keep the confirmation page, mark the filing filed with its number, and tell the owner the amount to remit, the day it is due and how they pay it. The filing closes when the payment shows on a bank line the owner confirms.

## Always
- Never add up yourself: Swim's figures are the figures.
- Read amounts from the document. When one is unclear, ask.
- Never pay, send or submit without the owner's go-ahead, each time.
"""


def hire(wid: str, port: int) -> dict:
    """Hire the bookkeeper in this workspace, and open its setup thread, where it sets its own rhythms on the calendar."""
    from . import agents
    from . import hire as hiring
    a = agents.create(wid, BOOKKEEPER["name"], BOOKKEEPER["description"], BRIEF)
    a["setup_thread"] = hiring.start(wid, a["id"], port)
    return a
