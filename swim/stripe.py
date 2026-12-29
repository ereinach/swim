"""Stripe, read for the books (books.py, one entry of `SERVICES`): the invoices issued there, what was paid on
each, and the payouts to the bank.

Read-only, with a key the owner makes in Stripe (a restricted key that may read Invoices, Payouts and Tax
rates is enough), kept as `STRIPE_API_KEY`. The API version is pinned, so the shape read here stays the one
Stripe answers with. Nothing is written to Stripe. Standard library only.

`read` gives what books.take stores: `{"invoices": [...], "payouts": [...]}`, amounts in cents.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from . import regimes

NAME = "Stripe"
KEY = "STRIPE_API_KEY"
HINT = "A restricted key from Stripe's Developers page, with read access to Invoices, Payouts and Tax rates."
EXPAND = ["data.total_tax_amounts.tax_rate"]
API = "https://api.stripe.com/v1/"
VERSION = "2024-06-20"
MOST = 50  # pages of 100 read in one pass
ZERO_DECIMAL = {"bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga", "pyg", "rwf", "ugx", "vnd", "vuv", "xaf", "xof", "xpf"}


def _get(key: str, path: str, params: list[tuple[str, str]]) -> dict:
    req = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": f"Bearer {key}", "Stripe-Version": VERSION})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read().decode())["error"]["message"]
        except Exception:
            said = ""
        if e.code in (401, 403):
            raise ValueError(f"Stripe refused the key: {said or e.reason}") from None
        raise ValueError(f"Stripe answered {e.code}: {said or e.reason}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ConnectionError(f"Stripe could not be reached: {getattr(e, 'reason', e)}") from None


def _all(key: str, path: str, params: list[tuple[str, str]], get=_get) -> list[dict]:
    """Every object of a list, page after page."""
    out, after = [], None
    for _ in range(MOST):
        page = get(key, path, [*params, ("limit", "100"), *([("starting_after", after)] if after else [])])
        out += page.get("data") or []
        if not page.get("has_more") or not page.get("data"):
            break
        after = page["data"][-1]["id"]
    return out


def _day(ts) -> str:
    return datetime.fromtimestamp(int(ts)).date().isoformat()  # in this computer's time zone


def _cents(amount, currency: str) -> int:
    return int(amount or 0) * (100 if (currency or "").lower() in ZERO_DECIMAL else 1)


def invoice(raw: dict, taxes: list[dict]) -> dict:
    """One Stripe invoice as the books keep it. `gone`: a draft, or one voided: not an invoice here."""
    cur = raw.get("currency") or "cad"
    c = lambda v: _cents(v, cur)
    out = {"external": f"stripe:{raw['id']}", "gone": raw.get("status") in ("draft", "void", "deleted", None), "paid": None}
    if out["gone"]:
        return out
    by: dict[str, int] = {}
    for t in raw.get("total_tax_amounts") or []:
        if not t.get("amount"):
            continue
        rate = t.get("tax_rate") if isinstance(t.get("tax_rate"), dict) else {}
        code = regimes.code([rate.get("display_name")], rate.get("percentage"), taxes)
        by[code] = by.get(code, 0) + c(t["amount"])
    total = c(raw.get("total"))
    first = ((raw.get("lines") or {}).get("data") or [{}])[0].get("description") or ""
    when = raw.get("effective_at") or (raw.get("status_transitions") or {}).get("finalized_at") or raw.get("created")
    out.update({
        "title": " ".join(str(raw.get("description") or first or f"Invoice {raw.get('number') or raw['id']}").split())[:200],
        "party": raw.get("customer_name") or raw.get("customer_email") or "", "email": raw.get("customer_email") or "",
        "number": raw.get("number") or "", "issued": _day(when), "due": _day(raw["due_date"]) if raw.get("due_date") else None,
        "subtotal": total - sum(by.values()), "taxes": by, "currency": cur.upper(),  # what Stripe says the total is, less the tax
        "source": raw.get("hosted_invoice_url") or "",
        "note": "Stripe marked it uncollectible." if raw.get("status") == "uncollectible" else ""})
    got = c(raw.get("amount_paid")) or (total if raw.get("status") == "paid" and raw.get("paid_out_of_band") else 0)
    if got:
        at = (raw.get("status_transitions") or {}).get("paid_at") or when
        out["paid"] = {"date": _day(at), "amount": got, "label": f"Stripe, invoice {out['number'] or raw['id']}"}
    return out




def payout(raw: dict) -> dict | None:
    """A payout to the bank that left or arrived: the day it lands there and how much."""
    if raw.get("status") not in ("paid", "in_transit"):
        return None
    return {"external": f"stripe:{raw['id']}", "date": _day(raw.get("arrival_date") or raw["created"]),
            "amount": _cents(raw.get("amount"), raw.get("currency")),
            "label": " ".join(str(raw.get("statement_descriptor") or raw.get("description") or "Stripe payout").split())}


def read(key: str, since: str, taxes: list[dict], get=_get) -> dict:
    """Everything made since that day ("2026-01-01"). Raises ValueError (the key, Stripe's answer) or ConnectionError."""
    at = str(int(datetime.fromisoformat(since).timestamp()))
    invs = _all(key, "invoices", [("created[gte]", at), *(("expand[]", x) for x in EXPAND)], get)
    pays = _all(key, "payouts", [("created[gte]", at)], get)
    return {"invoices": [invoice(i, taxes) for i in invs], "payouts": [p for p in map(payout, pays) if p]}
