"""Shopping: `product` blocks, things to buy that an agent found, drawn as cards (web/shop.js).

The agent writes the facts, one block per product, its group after the block's name (```product Taro powder):
name, price, size, link, image, rating, delivery, store, seen (when and where the price was read), why, pick.
Swim works out the rest here, never the model: the price as a number and its currency, the size as an amount of
grams, millilitres or units, the price per 100 g, per 100 ml or per unit, the delivery as a day, and for a store
link on Amazon its ASIN and domain, from which the page makes the add-to-cart address. Products of one group are
compared (sorted, the agent's pick marked, the best value found, one chosen); a group of one is a card.

Kept on the message as `products`, a flat list, each with its `group`. Standard library only.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urlparse

PRODUCT_RE = re.compile(r"```product([^\n]*)\n(.*?)```", re.S)
HEADS = ("name", "price", "size", "link", "image", "rating", "delivery", "store", "seen", "why", "pick", "asin")

# A size's unit: what it is in grams, millilitres or units (each, a capsule…)
MASS = {"mg": .001, "g": 1, "gr": 1, "gram": 1, "grams": 1, "kg": 1000, "kilo": 1000, "kilos": 1000, "kilogram": 1000,
        "kilograms": 1000, "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495, "lb": 453.592, "lbs": 453.592,
        "pound": 453.592, "pounds": 453.592}
VOLUME = {"ml": 1, "millilitre": 1, "milliliter": 1, "millilitres": 1, "milliliters": 1, "cl": 10, "dl": 100,
          "l": 1000, "litre": 1000, "liter": 1000, "litres": 1000, "liters": 1000, "floz": 29.5735, "gal": 3785.41,
          "gallon": 3785.41, "gallons": 3785.41}
PER = {"mass": (100, "100 g"), "volume": (100, "100 ml")}
SYMBOLS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "CA$": "CAD", "C$": "CAD", "US$": "USD", "A$": "AUD", "AU$": "AUD"}
DOLLAR = {"ca": "CAD", "com": "USD", "com.au": "AUD", "com.mx": "MXN", "sg": "SGD"}   # a bare $ on a store of this domain
CODES = r"CAD|USD|EUR|GBP|AUD|JPY|CHF|INR|MXN|SGD|NZD|SEK|NOK|DKK"
AMAZON = re.compile(r"^(?:www\.|smile\.)?amazon\.((?:com?\.)?[a-z]{2,3})$")
ASIN = re.compile(r"/(?:dp|gp/product|gp/aws/cart/add\.html\?.*?ASIN\.\d+=|o/ASIN|exec/obidos/ASIN)/?([A-Z0-9]{10})(?=[/?&#]|$)")
MONTHS = {m: n for n, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _num(s: str) -> float | None:
    """A number as a person writes it: 1,203 or 1 203 or 12,99 (a decimal comma when two digits follow it)."""
    s = s.strip().replace(" ", "").replace("\xa0", "").replace(" ", "")
    if re.fullmatch(r"\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def price(text: str, domain: str = "") -> dict:
    """`52.53 CAD`, `$52.53`, `CA$ 52,53`, `from $19.97`: the amount, its currency and whether it is a lowest one."""
    t = text.strip()
    m = re.search(r"(\d[\d\s,]*(?:\.\d+)?)", t)
    if not m:
        return {}
    amount = _num(m.group(1))
    if amount is None:
        return {}
    cur = (re.search(rf"\b({CODES})\b", t, re.I) or [None, ""])[1].upper()
    if not cur:
        cur = next((c for s, c in SYMBOLS.items() if s in t), "")
    if not cur and "$" in t:
        cur = DOLLAR.get(domain, "")
    return {"amount": round(amount, 2), "currency": cur, **({"from": True} if re.search(r"\b(from|starting|as low as)\b", t, re.I) else {})}


def size(text: str) -> dict:
    """`1 kg`, `406 g`, `2 × 500 ml`, `2x500ml`, `12 fl oz`, `60 capsules`: the whole amount, in grams, millilitres
    or units, and what one unit is called (a capsule, a serving), for a count."""
    t = text.lower().replace("fl. oz", "floz").replace("fl oz", "floz").replace("×", "x")
    m = re.search(r"(?:(\d+)\s*(?:x|\*|pack of|packs? of)\s*)?(\d[\d.,]*)\s*([a-z]+)?", t)
    if not m:
        return {}
    times, n, unit = int(m.group(1) or 1), _num(m.group(2)), (m.group(3) or "").rstrip(".")
    if n is None:
        return {}
    if not m.group(1):   # "500 ml x 2", "500 ml, pack of 2"
        after = re.search(r"(?:x|\*|pack of|packs? of)\s*(\d+)\b", t[m.end():])
        times = int(after.group(1)) if after else 1
    if unit in MASS:
        return {"amount": round(times * n * MASS[unit], 3), "dim": "mass"}
    if unit in VOLUME:
        return {"amount": round(times * n * VOLUME[unit], 3), "dim": "volume"}
    word = unit or "unit"
    word = {"caps": "capsule", "ct": "unit", "count": "unit", "pcs": "unit", "pc": "unit", "pieces": "piece"}.get(word, word)
    if word.endswith("ies"):
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return {"amount": times * n, "dim": f"count:{word}"}


def unit_price(p: dict, s: dict) -> dict:
    """The price per 100 g, per 100 ml or per unit; nothing when either is missing."""
    if not p.get("amount") or not s.get("amount"):
        return {}
    dim = s["dim"]
    by, per = PER.get(dim, (1, dim.split(":", 1)[-1]))
    return {"value": round(p["amount"] / s["amount"] * by, 4), "per": per, "dim": dim}


def rating(text: str) -> dict:
    """`4.5 (1,203)`, `4.5/5, 1203 reviews`, `4.5 stars from 1.2k ratings`."""
    m = re.search(r"(\d(?:[.,]\d)?)\s*(?:/\s*5|stars?|★)?", text)
    if not m:
        return {}
    stars = _num(m.group(1).replace(",", "."))
    if stars is None or stars > 5:
        return {}
    rest = text[m.end():]
    k = re.search(r"(\d[\d,.\s]*)\s*(k)?\b", rest, re.I)
    count = _num(k.group(1)) if k else None
    if count is not None and k.group(2):
        count *= 1000
    return {"stars": stars, **({"reviews": int(count)} if count is not None else {})}


def delivery(text: str, today: date) -> str:
    """The day a delivery says it arrives by, as YYYY-MM-DD: today, tomorrow, in 2-4 days (the last), Fri Dec 12,
    12 Dec, 2026-12-12. "" when it does not say."""
    t = text.lower()
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        try:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            return ""
    if "tomorrow" in t:
        return (today + timedelta(days=1)).isoformat()
    if re.search(r"\btoday\b|same.day", t):
        return today.isoformat()
    if m := re.search(r"(\d+)\s*(?:-|–|to)?\s*(\d+)?\s*(business\s+)?days?", t):
        return (today + timedelta(days=int(m[2] or m[1]))).isoformat()
    for m in [*re.finditer(r"\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b", t), *re.finditer(r"\b(\d{1,2})\s+([a-z]{3})", t)]:
        mon, day = (m[1], m[2]) if m[1].isalpha() else (m[2], m[1])
        if mon in MONTHS:
            try:
                d = date(today.year, MONTHS[mon], int(day))
            except ValueError:
                return ""
            return (d if d >= today - timedelta(days=31) else date(today.year + 1, d.month, d.day)).isoformat()
    return ""


def store_of(link: str) -> dict:
    """An Amazon link's domain (`ca`, `com`, `co.uk`) and ASIN, from which the page makes the add-to-cart address."""
    try:
        u = urlparse(link)
    except ValueError:
        return {}
    m = AMAZON.match((u.hostname or "").lower())
    if not m:
        return {}
    a = ASIN.search(u.path + ("?" + u.query if u.query else ""))
    return {"amazon": m.group(1), **({"asin": a.group(1)} if a else {})}


def _safe(url: str) -> str:
    """Only a web address goes on a card's link or image."""
    url = url.strip().strip("<>")
    return url if re.match(r"^https?://[^\s\"'<>]+$", url) else ""


def product(group: str, body: str, today: date) -> dict | None:
    got: dict = {}
    lines = body.strip("\n").splitlines()
    for line in lines:
        m = re.match(r"^\s*(\w+)\s*:\s*(.*)$", line)
        if m and m.group(1).lower() in HEADS:
            got[m.group(1).lower()] = m.group(2).strip()[:600 if m.group(1).lower() == "why" else 300]
    if not got.get("name"):
        return None
    link, where = _safe(got.get("link", "")), {}
    if link:
        where = store_of(link)
    if got.get("asin") and re.fullmatch(r"[A-Z0-9]{10}", got["asin"].strip().upper()) and where.get("amazon"):
        where["asin"] = got["asin"].strip().upper()
    p = price(got.get("price", ""), where.get("amazon", ""))
    s = size(got.get("size", ""))
    seen = got.get("seen", "")
    out = {"group": " ".join(group.split())[:120], "name": got["name"], "link": link, "image": _safe(got.get("image", "")),
           "price_text": got.get("price", ""), "size_text": got.get("size", ""), "store": got.get("store", ""),
           "delivery_text": got.get("delivery", ""), "why": got.get("why", ""),
           "pick": bool(re.match(r"^(yes|true|y|1|pick|recommended)\b", got.get("pick", ""), re.I)),
           "price": p, "size": s, "unit": unit_price(p, s), "rating": rating(got.get("rating", "")),
           "by": delivery(got.get("delivery", ""), today), **where}
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", seen):
        out["seen"], out["seen_how"] = m.group(1), re.sub(r"\s+", " ", seen.replace(m.group(1), "")).strip(" ,·-") or ""
    elif seen:
        out["seen_how"] = seen
    if not out["store"] and where.get("amazon"):
        out["store"] = f"Amazon.{where['amazon']}"
    return out


def best(products: list[dict]) -> None:
    """In each group, the lowest unit price among those measured alike (most of the group's): `best` on it."""
    groups: dict[str, list[dict]] = {}
    for x in products:
        groups.setdefault(x["group"], []).append(x)
    for items in groups.values():
        dims: dict[str, list[dict]] = {}
        for x in items:
            if x["unit"] and x["price"].get("currency", "") == items[0]["price"].get("currency", ""):
                dims.setdefault(x["unit"]["dim"], []).append(x)
        alike = max(dims.values(), key=len, default=[])
        if len(alike) > 1:
            min(alike, key=lambda x: x["unit"]["value"])["best"] = True


def parse(text: str, today: date | None = None) -> tuple[str, list[dict]]:
    """Every product block of a reply: (the text without them, the products)."""
    today = today or date.today()
    found = [p for p in (product(g, b, today) for g, b in PRODUCT_RE.findall(text)) if p][:40]
    if not found:
        return text, []
    best(found)
    return PRODUCT_RE.sub("", text).strip(), found
