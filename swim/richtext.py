"""The email card's style bar writes a little Markdown into the text (**bold**, *italic*, [link](address), "- " and "1. " lists).
At send time `rich` turns it into HTML; a text with none of it goes as plain text, as before. Standard library only."""
from __future__ import annotations

import html
import re

_MARKS = re.compile(r"\*\*[^*\n]+\*\*|(?<![\w*])\*[^*\s][^*\n]*\*(?![\w*])|\[[^\]\n]+\]\(https?://[^)\s]+\)|^(?:[-*] |\d+\. )", re.M)


def _inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", lambda m: f'<a href="{m[2]}">{m[1]}</a>', s)
    s = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", s)
    return re.sub(r"(?<![\w*])\*([^*\s][^*\n]*)\*(?![\w*])", r"<i>\1</i>", s)


def rich(body: str, always: bool = False) -> tuple[str, bool]:
    """The body to send and whether it is HTML; `always`, HTML even with no mark (a mail with images, mime.py)."""
    if not always and not _MARKS.search(body):
        return body, False
    out, items, kind = [], [], ""

    def flush() -> None:
        nonlocal items, kind
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{kind}>")
        items, kind = [], ""

    for line in body.split("\n"):
        m = re.match(r"([-*]|\d+\.) (.*)", line)
        if m:
            k = "ul" if m[1] in "-*" else "ol"
            if kind != k:
                flush()
                kind = k
            items.append(_inline(m[2]))
            continue
        flush()
        out.append(_inline(line) + "<br>" if line.strip() else "<br>")
    flush()
    return '<div style="font-family:sans-serif;font-size:14px;line-height:1.5">' + "\n".join(out) + "</div>", True
