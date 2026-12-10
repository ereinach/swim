"""Wave, read for the books (books.py, one entry of `SERVICES`): the invoices issued there and what was paid on each.

Read-only, through Wave's GraphQL API with a full access token the owner makes in Wave's developer portal, kept
as `WAVE_API_TOKEN`. Every business of the account that is not personal is read. Wave says how much of an
invoice was paid but not when: the payment is dated the day the invoice last changed. Standard library only.

`read` gives what books.take stores: `{"invoices": [...], "payouts": []}`, amounts in cents.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from . import regimes

NAME = "Wave"
KEY = "WAVE_API_TOKEN"
HINT = "A full access token from Wave's developer portal (developer.waveapps.com: your application, Create token)."
API = "https://gql.waveapps.com/graphql/public"
PAGE = 50
MOST = 40  # pages read in one pass, per business

BUSINESSES = "query { businesses(page: 1, pageSize: 50) { edges { node { id name isPersonal } } } }"
INVOICES = """query ($business: ID!, $page: Int!, $size: Int!, $since: Date) {
  business(id: $business) {
    invoices(page: $page, pageSize: $size, invoiceDateStart: $since) {
      pageInfo { currentPage totalPages }
      edges { node {
        id status title subhead invoiceNumber invoiceDate dueDate modifiedAt viewUrl memo
        amountPaid { value } total { value } currency { code }
        customer { name email }
        items { description product { name } taxes { amount { value } salesTax { name abbreviation rate } } }
      } }
    }
  }
}"""


def _post(key: str, query: str, variables: dict | None = None) -> dict:
    req = urllib.request.Request(API, json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            got = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError("Wave refused the token") from None
        raise ValueError(f"Wave answered {e.code}: {e.reason}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ConnectionError(f"Wave could not be reached: {getattr(e, 'reason', e)}") from None
    if got.get("errors"):
        said = "; ".join(str(x.get("message", x)) for x in got["errors"])[:300]
        raise ValueError(("Wave refused the token: " if "auth" in said.lower() else "Wave did not answer the question: ") + said)
    return got.get("data") or {}


def _cents(money: dict | None) -> int:
    """Wave writes an amount as text, "1149.75"."""
    try:
        return int((Decimal(str((money or {}).get("value") or "0").replace(",", "")) * 100).to_integral_value())
    except InvalidOperation:
        return 0


def invoice(raw: dict, taxes: list[dict]) -> dict:
    """One Wave invoice as the books keep it. `gone`: a draft, not an invoice yet."""
    out = {"external": f"wave:{raw['id']}", "gone": raw.get("status") in ("DRAFT", None) or not raw.get("invoiceDate"), "paid": None}
    if out["gone"]:
        return out
    by: dict[str, int] = {}
    items = raw.get("items") or []
    for it in items:
        for t in it.get("taxes") or []:
            tax = t.get("salesTax") or {}
            c = regimes.code([tax.get("abbreviation"), tax.get("name")], tax.get("rate"), taxes)
            if _cents(t.get("amount")):
                by[c] = by.get(c, 0) + _cents(t.get("amount"))
    total, number = _cents(raw.get("total")), raw.get("invoiceNumber") or ""
    first = next((it.get("description") or (it.get("product") or {}).get("name") for it in items if it.get("description") or it.get("product")), "")
    customer = raw.get("customer") or {}
    out.update({"title": " ".join(str(first or raw.get("subhead") or raw.get("memo") or f"Invoice {number}").split())[:200],
                "party": customer.get("name") or customer.get("email") or "", "email": customer.get("email") or "", "number": number,
                "issued": raw["invoiceDate"], "due": raw.get("dueDate") or None, "subtotal": total - sum(by.values()), "taxes": by,
                "currency": ((raw.get("currency") or {}).get("code") or "CAD").upper(), "source": raw.get("viewUrl") or "", "note": ""})
    if out["due"] and out["due"] < out["issued"]:
        out["due"] = None
    got = _cents(raw.get("amountPaid"))
    if got:
        out["paid"] = {"date": max(str(raw.get("modifiedAt") or raw["invoiceDate"])[:10], out["issued"]), "amount": got,
                       "label": f"Wave, invoice {number or raw['id']}"}
    return out


def read(key: str, since: str, taxes: list[dict], post=_post) -> dict:
    """Every invoice dated since that day. Raises ValueError (the token, Wave's answer) or ConnectionError."""
    out = []
    edges = ((post(key, BUSINESSES).get("businesses") or {}).get("edges")) or []
    for b in (e["node"] for e in edges if not e["node"].get("isPersonal")):
        for page in range(1, MOST + 1):
            got = ((post(key, INVOICES, {"business": b["id"], "page": page, "size": PAGE, "since": since}).get("business") or {}).get("invoices")) or {}
            out += [invoice(e["node"], taxes) for e in got.get("edges") or []]
            if page >= int((got.get("pageInfo") or {}).get("totalPages") or 1):
                break
    return {"invoices": out, "payouts": []}
