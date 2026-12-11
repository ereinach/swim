"""Intake: documents read into the books (books.py) as proposals, by one step (steps.py).

- A receipt, a bill or an invoice as a file (`receipt`): a PDF or a photo the owner drops in the panel, or brings
  into a thread where the agent hands it over. The model reads the file itself.
- The mail that holds one (`mail_pass`), each morning with the books' routine: Python picks the mail of the
  workspace's mailboxes that talks of an invoice (`WORDS`), since where the last pass stopped, and the step reads
  each. A PDF attached is fetched from the mailbox (Gmail; `attached`) and read by the step with the mail, in a
  folder gone afterwards. A mail whose amounts are in an attachment Swim could not fetch (Outlook, a file too
  large) is listed for the owner (`unread`), who drops the file; each is tried once more at the next pass.

The step copies what is written; Python parses the amounts, names each tax by the regime, checks that they add up
and looks for the same invoice already there. What it writes is by "Intake": it counts for nothing until the
owner confirms it. Nothing is changed in the mailbox. State in the workspace's `runs/intake.json`.
"""
from __future__ import annotations

import re
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from . import books, chats, mail, records, regimes, steps, store

WHO = "Intake"
MODEL = "haiku"  # a mail is a small job, and there are many: the quick model. A file is read on the workspace's own.
MOST = 40  # mails read in one pass
BACK = 30  # days the first pass goes back
BODY = 6000  # characters of a mail the step reads
FILES = 3  # attachments of one mail the step reads
LARGE = 10 * 1024 * 1024  # bytes of an attachment, at most
KINDS = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".txt", ".html", ".htm", ".md", ".eml")
WORDS = re.compile(r"\b(invoices?|factures?|receipts?|reçus?|recus?|bills?|billing|facturation|amount due|payment due|montant dû|"
                   r"solde dû|your order|order confirmation|commande|subscription|abonnement|renewal|renouvellement)\b", re.I)

_running: set[str] = set()


def _step():
    import dspy  # takes seconds to import: only when a document is read

    class DocumentToInvoice(dspy.Signature):
        """Read one document of a business and say what it charges, for its books. The document is a receipt, a bill
        or an invoice, as a file or as a mail. Copy what is written: every amount exactly as the document writes it,
        never one worked out from another, and empty when it is not written. When the document charges nothing
        (a newsletter, a quote, a shipping notice, a payment notice, a statement of account, a reminder of an
        invoice sent before, anything that is not this business's), its kind is "none" and the rest stays empty."""
        business: str = dspy.InputField(desc="whose books these are, and what the business is about")
        document: str = dspy.InputField(desc="the mail as it came, or where the file to read is")
        kind: Literal["bill", "invoice", "none"] = dspy.OutputField(desc="bill: the business is charged or has paid (a receipt); invoice: the business charges its client")
        party: str = dspy.OutputField(desc="the other side, by its name: who sells on a bill, the client on an invoice")
        title: str = dspy.OutputField(desc="what it is for, in a few words")
        number: str = dspy.OutputField(desc="the invoice or receipt number, as written")
        issued: str = dspy.OutputField(desc="the day it is dated, YYYY-MM-DD")
        due: str = dspy.OutputField(desc="the day it is due, YYYY-MM-DD, when written")
        subtotal: str = dspy.OutputField(desc="the amount before tax, as written")
        taxes: dict[str, str] = dspy.OutputField(desc='each tax by the name the document gives it, with its amount as written: {"TPS": "5.00", "TVQ 9.975%": "9.98"}')
        total: str = dspy.OutputField(desc="the total with tax, as written")
        currency: str = dspy.OutputField(desc="its three letters, when the document says")
        paid: bool = dspy.OutputField(desc="the document shows it was paid already: a receipt, a card charged, a balance of zero")
        attached: bool = dspy.OutputField(desc="it is a bill or an invoice whose amounts are not in the text: they are in a file attached")
        why: str = dspy.OutputField(desc="one short line: why this kind, and where the amounts were read (the mail's text, or which file)")

    return DocumentToInvoice


def _day(text: str) -> str | None:
    try:
        return date.fromisoformat(str(text or "").strip()[:10]).isoformat()
    except ValueError:
        return None


def _same(a: str, b: str) -> bool:
    clean = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())
    return bool(clean(a)) and (clean(a) in clean(b) or clean(b) in clean(a))


def propose(wid: str, got, source: str, external: str, day: str) -> dict:
    """Keep what the step read as an invoice proposed to the owner. Returns `{"invoice": the record}`, `{"known":
    the one already there}`, or `{"none": why}` when there is nothing to keep. `day`: when the document came."""
    if got.kind not in ("bill", "invoice"):
        return {"none": "not a bill or an invoice"}
    reg = books.REGIMES.get(books.settings(wid)["regime"]) or {"taxes": []}
    taxes: dict[str, int] = {}
    for name, amount in (got.taxes or {}).items():
        if books.cents(amount):
            code = regimes.code([name], None, reg["taxes"])
            taxes[code] = taxes.get(code, 0) + abs(books.cents(amount))
    whole, before, notes = abs(books.cents(got.total)), abs(books.cents(got.subtotal)), []
    if not whole and not before:
        return {"none": "no amount to read" + (": it is in an attachment" if got.attached else "")}
    if not before:
        before = whole - sum(taxes.values())  # the document gives the total and its taxes only
    elif whole and before + sum(taxes.values()) != whole:
        notes.append(f"Read as written, but the amounts do not add up: {books.money(before)} before tax and {books.money(sum(taxes.values()))} "
                     f"of tax, where the document's total is {books.money(whole)}. Check it against the document.")
    issued = _day(got.issued)
    if not issued:
        issued = day
        notes.append("No date read on it: dated the day it came.")
    side, party, number = "out" if got.kind == "bill" else "in", " ".join(str(got.party or "").split())[:120], str(got.number or "").strip()[:60]
    sums = before + sum(taxes.values())
    for r in records.find(wid, "invoice"):
        f = r["fields"]
        if f["external"] == external or (f["direction"] == side and _same(f["party"], party) and (
                (number and f["number"] == number) or (books.total(f) == sums and f["issued"] == issued))):
            return {"known": r}
    due = _day(got.due)
    fields = {"title": " ".join(str(got.title or "").split())[:200] or ("Receipt" if got.paid else "Invoice"), "direction": side, "party": party,
              "number": number, "issued": issued, "due": due if due and due >= issued else None, "subtotal": before, "taxes": taxes,
              "currency": (re.sub(r"[^A-Za-z]", "", str(got.currency or ""))[:3] or reg.get("currency") or "CAD").upper(),
              "source": source, "external": external, "note": "\n".join(notes)}
    r = records.create(wid, "invoice", fields, WHO, commit=False)
    if got.paid and side == "out":  # a receipt: what it says was paid, proposed with it
        records.create(wid, "payment", {"date": issued, "amount": -sums, "label": f"Paid, as the receipt of {party or 'the seller'} says",
                                        "invoice": r["id"], "source": source, "external": external}, WHO, commit=False)
    store.commit(wid, f"Intake: {fields['title']} proposed")
    return {"invoice": r}


def receipt(wid: str, uid: str) -> dict:
    """Read a file the owner brought (an upload, by its id) and propose what it charges. Raises ValueError when it
    is not a kind the model reads, KeyError when there is no such upload."""
    path = store.upload_path(wid, uid)
    if path.suffix.lower() not in KINDS:
        raise ValueError(f"{path.name}: a receipt is a PDF, a picture or a text file")
    ws = store.workspace(wid)
    got = steps.run(_step(), ws, "", files=[path], business=mail.about(ws),
                    document=f"The file to read, a document the business kept. It was named {path.name!r}.")
    return propose(wid, got, f"swim:doc/{wid}/uploads/{uid}", f"doc:{uid}", date.today().isoformat())


# ------------------------------------------------------------------- the mail

def _path(wid: str):
    return store.state_dir(wid) / "runs" / "intake.json"


def state(wid: str) -> dict:
    return {"playhead": "", "at": "", "read": 0, "proposed": 0, "files": 0, "missed": "", "error": "", "unread": [], "running": wid in _running,
            **(store.read_json(_path(wid)) or {})}


def _keep(wid: str, **changes) -> None:
    with store.lock:
        now = {k: v for k, v in state(wid).items() if k != "running"}
        _path(wid).parent.mkdir(parents=True, exist_ok=True)
        store.write_json(_path(wid), {**now, **changes})


def candidates(wid: str, since: str) -> list[dict]:
    """The mail of the workspace's mailboxes that talks of an invoice, after that moment, the oldest first."""
    out = []
    for m in mail._box(wid)["messages"].values():
        if m["date"] <= since or m.get("app") not in mail.EMAIL or not mail._shown(m):
            continue
        names = " ".join(a.get("name", "") for a in m.get("attachments") or [])
        if WORDS.search(f"{m['subject']} {m['snippet']} {names}"):
            out.append(m)
    return sorted(out, key=lambda m: m["date"])


def attached(wid: str, m: dict, folder: Path, said: list | None = None) -> list[Path]:
    """The mail's attachments worth reading, fetched from its mailbox into `folder`: its PDFs, and a picture or a
    text file whose name talks of an invoice (a logo in a signature is not one), FILES at most. None when the
    mailbox cannot give them (Outlook, a mailbox no longer ticked) or refuses: the mail is then read alone, and
    `said` gets why."""
    want = lambda name: Path(name).suffix.lower() == ".pdf" or (Path(name).suffix.lower() in KINDS and WORDS.search(name))
    if not any(want(a.get("name", "")) for a in m.get("attachments") or []):
        return []
    svc, out = mail._service(wid, m), []
    if not svc or not hasattr(svc, "file"):
        return []
    try:
        files = [f for f in svc.message(m["account"], m["id"]).get("files") or [] if want(f["name"]) and f.get("size", 0) <= LARGE]
        files.sort(key=lambda f: (Path(f["name"]).suffix.lower() != ".pdf", not WORDS.search(f["name"])))
        for n, f in enumerate(files[:FILES]):
            data = svc.file(m["account"], m["id"], f)
            if data and len(data) <= LARGE:
                out.append(folder / f"attached{n + 1}{Path(f['name']).suffix.lower()}")
                out[-1].write_bytes(data)
    except Exception as why:  # the service said no, or the network: read without them
        print(f"Intake of {wid}: could not fetch the attachments of {m['subject']!r}: {why}", file=sys.stderr)
        if said is not None:
            said.append(f"{type(why).__name__}: {str(why)[:200]}")
    return out


def _document(m: dict, got: int = 0) -> str:
    mine = m["from"]["address"].lower() == mail._me(m["account"])
    files = ", ".join(a.get("name", "") for a in m.get("attachments") or []) or "none"
    how = f"the {got} to read are among them: go by them for the amounts" if got else "not readable here"
    return (f"A mail {'the business sent itself' if mine else 'the business received'}.\nFrom: {m['from']['name']} <{m['from']['address']}>\n"
            f"Date: {m['date'][:10]}\nSubject: {m['subject']}\nFiles attached ({how}): {files}\n\n{mail.body(m)[:BODY]}")


def _read(wid: str, ws: dict, about: str, m: dict, said: list | None = None) -> tuple:
    """One mail read by the step, with its attachments when they can be fetched; what was kept of it; and how
    many attachments were read."""
    with tempfile.TemporaryDirectory(prefix="swim-intake-") as folder:
        files = attached(wid, m, Path(folder), said)
        got = steps.run(_step(), ws, MODEL, files=files or None, business=about, document=_document(m, len(files)))
    return got, propose(wid, got, f"swim:mail/{wid}/{mail._conv(m)}", f"mail:{m['key']}", m["date"][:10]), len(files)


def mail_pass(wid: str, now: datetime | None = None) -> dict:
    """Read the mail that came since the last pass and propose its invoices and bills. Stops at the first mail the
    model could not be asked about (the subscription's limit, most often) and carries on from there the next time.
    A mail listed as not read (`unread`) is tried once more first, now that its attachment may be fetched."""
    ws = store.workspace(wid)
    if not books.on(wid) or not mail.boxes(ws) or wid in _running:
        return state(wid)
    _running.add(wid)
    try:
        now, st = now or datetime.now().astimezone(), state(wid)
        head = st["playhead"] or (now - timedelta(days=BACK)).isoformat()
        about, unread, n, proposed, error, files, said = mail.about(ws), list(st["unread"]), 0, 0, "", 0, []
        todo = candidates(wid, head)[:MOST]
        again = {u["key"] for u in unread if not u.get("tried")}
        retry = [m for m in mail._box(wid)["messages"].values() if mail._conv(m) in again and m.get("attachments") and m["date"] <= head]
        for m in sorted(retry, key=lambda m: m["date"]) + todo:
            ck, old = mail._conv(m), m["date"] <= head
            try:
                got, out, read = _read(wid, ws, about, m, said)
            except Exception as why:  # tried again from this mail at the next pass
                error = f"{type(why).__name__}: {str(why)[:200]}"
                break
            proposed += "invoice" in out
            files += read
            missed = "none" in out and got.kind != "none"
            unread = [u for u in unread if u["key"] != ck]
            if missed:
                unread.append({"key": ck, "subject": m["subject"], "from": m["from"]["name"] or m["from"]["address"], "date": m["date"][:10], "tried": True})
            if not old:
                head = m["date"]
            n += 1
        _keep(wid, playhead=head, at=store.now(), read=n, proposed=proposed, error=error, unread=unread[-30:],
              files=files, missed=said[-1] if said else "")
    finally:
        _running.discard(wid)
    return state(wid)


def one(wid: str, mk: str) -> dict:
    """Read one mail now, by its message key, whatever the playhead: what the step made of it (`kind`), how many
    attachments it read (`files`), and what was kept (`invoice`, `known` or `none`). KeyError when there is no such mail."""
    m = mail._box(wid)["messages"].get(mk) or next((x for x in mail._box(wid)["messages"].values() if x["key"] == mk), None)
    if not m or not chats.allowed(wid, m):  # a chat message outside the workspace's span (chats.py)
        raise KeyError(mk)
    ws, said = store.workspace(wid), []
    got, out, files = _read(wid, ws, mail.about(ws), m, said)
    return {"kind": got.kind, "why": " ".join(str(getattr(got, "why", "") or "").split())[:300], "files": files, "missed": said[-1] if said else "", **out}


def start(wid: str) -> bool:
    """A pass now, in the background. False when one is under way."""
    if wid in _running:
        return False
    threading.Thread(target=mail_pass, args=(wid,), daemon=True, name=f"intake-{wid}").start()
    return True


def dismiss(wid: str, ck: str) -> None:
    """The owner dealt with a mail Swim could not read: off the list."""
    _keep(wid, unread=[u for u in state(wid)["unread"] if u["key"] != ck])
