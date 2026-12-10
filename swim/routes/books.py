"""The Administration panel: what the books hold and count (books.py). Its records are written through records.py's routes."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .. import books, intake
from .common import PORT
from .records import _caller

router = APIRouter()


class Settings(BaseModel):
    regime: str | None = None
    fiscal: int | None = None
    every: int | None = None


class Line(BaseModel):
    date: str  # YYYY-MM-DD
    amount: int  # in cents: above zero it came in
    label: str = ""


class Statement(BaseModel):
    text: str = ""
    lines: list[Line] | None = None  # read on the bank's page, where it exports nothing
    account: str = ""
    source: str = ""
    by: str = "you"


class Period(BaseModel):
    start: str  # any day of the period
    by: str = "you"


class Filed(BaseModel):
    filed: str | None = None
    confirmation: str = ""
    receipt: str = ""
    by: str = "you"


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner changes this")


@router.get("/api/ws/{wid}/books")
def books_overview(wid: str):
    return books.overview(wid)


@router.get("/api/ws/{wid}/books/figures")
def books_figures(wid: str, start: str, end: str):
    return {**books.figures(wid, start, end), "missing": books.missing(wid, start, end)}


@router.put("/api/ws/{wid}/books/settings")
def books_settings(wid: str, body: Settings, request: Request):
    _owner(request)
    return books.configure(wid, body.model_dump())


@router.post("/api/ws/{wid}/books/statement")
def books_statement(wid: str, body: Statement, request: Request):
    """A bank statement, as CSV or as lines: each one matched to the invoice it settles, for the owner to confirm."""
    rows = None if body.lines is None else [x.model_dump() for x in body.lines]
    for x in rows or []:
        try:
            date.fromisoformat(x["date"])
        except ValueError:
            raise ValueError(f"date: {x['date']!r} is not a day, YYYY-MM-DD") from None
    return books.statement(wid, body.text, body.account.strip(), body.source.strip(), _caller(request, wid, True, body.by), rows)


@router.post("/api/ws/{wid}/books/filings")
def books_prepare(wid: str, body: Period, request: Request):
    return books.prepare(wid, body.start, _caller(request, wid, True, body.by))


@router.post("/api/ws/{wid}/books/filings/{rid}/filed")
def books_filed(wid: str, rid: str, body: Filed, request: Request):
    return books.file(wid, rid, body.model_dump(exclude={"by"}), _caller(request, wid, True, body.by))


@router.post("/api/ws/{wid}/books/sync/{sid}")
def books_sync(wid: str, sid: str):
    """Read a service (Stripe) into the books now. 400 with the reason when it has no key or refuses it."""
    return books.sync(wid, sid)


class Receipt(BaseModel):
    upload: str  # the id of a file brought into the workspace (`.swim/uploads/<id>/`)


class Dismissed(BaseModel):
    key: str


@router.post("/api/ws/{wid}/books/receipt")
def books_receipt(wid: str, body: Receipt):
    """Read a receipt, a bill or an invoice as a file and propose it: `invoice`, or `known` (already there), or
    `none` with why. Proposed by Intake, whoever asks: the owner confirms it."""
    return intake.receipt(wid, body.upload.strip())


class Intake(BaseModel):
    mail: str = ""  # one message, by its key: read now, and the answer says what was made of it


@router.post("/api/ws/{wid}/books/intake")
def books_intake(wid: str, body: Intake | None = None):
    """Read the mail for invoices and bills now, in the background; or one mail, and say what it gave."""
    if body and body.mail.strip():
        return intake.one(wid, body.mail.strip())
    return {"started": intake.start(wid)}


@router.post("/api/ws/{wid}/books/intake/dismiss")
def books_intake_dismiss(wid: str, body: Dismissed, request: Request):
    _owner(request)
    intake.dismiss(wid, body.key)
    return {"ok": True}


@router.post("/api/ws/{wid}/books/chase")
def books_chase(wid: str, request: Request):
    _owner(request)
    return {"added": books.chase(wid)}


@router.post("/api/ws/{wid}/books/hire")
def books_hire(wid: str, request: Request):
    """Hire the bookkeeper, the specialist that keeps the books week after week."""
    _owner(request)
    return books.hire(wid, PORT)


@router.get("/api/ws/{wid}/books/export.csv", response_class=PlainTextResponse)
def books_export(wid: str):
    return PlainTextResponse(books.export(wid), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{wid}-invoices.csv"'})
