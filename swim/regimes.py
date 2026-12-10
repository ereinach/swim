"""Tax regimes, as data: one entry of `regimes.json` each (its taxes and rates, when a return is due, the lines of
its return). The books (books.py) and what reads into them go by it. Standard library only."""
from __future__ import annotations

import json
import re
from pathlib import Path

REGIMES: dict[str, dict] = json.loads((Path(__file__).parent / "regimes.json").read_text(encoding="utf-8"))
_ALSO = {"tps": "gst", "tvq": "qst", "tvh": "hst", "tva": "vat"}  # the same taxes, as French says them


def code(names: list, rate, taxes: list[dict]) -> str:
    """Which tax of a regime a document or a service means: by one of the names it gives (GST, "QST 9.975%", TVQ),
    then by its rate (5, or 0.05). One the regime does not know keeps its own name, so its amount is not lost."""
    said = [re.sub(r"[^a-z]", "", str(n or "").lower()) for n in names]
    said += [w for n in names for w in re.findall(r"[a-z]+", str(n or "").lower())]  # "TPS/TVH", "TVP/TVQ": each word too
    said = [_ALSO.get(n, n) for n in said if n]
    for t in taxes:
        mine = (t["code"], re.sub(r"[^a-z]", "", t["name"].lower()))
        if any(n in mine or n.startswith(mine) for n in said):
            return t["code"]
    try:
        r = float(rate)
    except (TypeError, ValueError):
        r = None
    for t in taxes:
        if r is not None and (abs(r - t["rate"] * 100) < 0.0005 or abs(r - t["rate"]) < 0.000005):
            return t["code"]
    return (said[0][:12] if said else "") or "tax"
