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


# ------------------------------------------------------------------ the writer's HTML (web/mailwriter.js)
# The writer is rich text as it reads: the page keeps HTML, and what reaches a mailbox is only what `clean` lets
# through, whatever the page sent: a few tags, a link's address (https, http or mailto), an image by its upload's
# ref (`data-ref`, made a `cid:` part by mime.py). The text part beside it is `plain`.

from html.parser import HTMLParser  # noqa: E402

KEEP = {"b", "strong", "i", "em", "u", "s", "a", "ul", "ol", "li", "blockquote", "h1", "h2", "h3", "p", "div", "br", "img", "span"}
VOID = {"br", "img"}
DROP = {"script", "style", "head", "title", "template", "iframe", "object", "noscript", "svg", "math"}  # their content too
REF = re.compile(r"^(uploads|knowledge)/[^\s\"'<>]+$")


class _Clean(HTMLParser):
    def __init__(self, src: bool):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0
        self.src = src  # an image by its https address too (a signature, shown and never sent from here)

    def handle_starttag(self, tag, attrs):
        if tag in DROP:
            self.skip += 1
            return
        if self.skip or tag not in KEEP:
            return
        a = {k: v or "" for k, v in attrs}
        if tag == "a":
            href = a.get("href", "").strip()
            if not re.match(r"(?i)^(https?:|mailto:)", href):
                return
            self.out.append(f'<a href="{html.escape(href)}">')
        elif tag == "img":
            alt = html.escape(a.get("alt", ""))
            if REF.match(a.get("data-ref", "")):
                self.out.append(f'<img data-ref="{html.escape(a["data-ref"])}" alt="{alt}" style="max-width:100%">')
            elif self.src and a.get("src", "").startswith("https://"):
                self.out.append(f'<img src="{html.escape(a["src"])}" alt="{alt}" style="max-width:100%">')
            return
        else:
            self.out.append(f"<{tag}>")
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in self.open and tag not in VOID and self.open[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.open:
            return
        while self.open:  # close what was left open inside it
            t = self.open.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))


def clean(raw: str, src: bool = False) -> str:
    """The writer's HTML with only what an email may carry: never a script, a style, an event or an outside image."""
    p = _Clean(src)
    p.feed(str(raw or ""))
    p.close()
    return "".join(p.out) + "".join(f"</{t}>" for t in reversed(p.open))


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.lists: list[list] = []  # each open list: its kind and its count
        self.quote = 0
        self.href: list[str] = []

    def _nl(self):
        if self.out and not self.out[-1].endswith("\n"):
            self.out.append("\n")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "br":
            self.out.append("\n")
        elif tag in ("p", "div", "h1", "h2", "h3"):
            self._nl()
        elif tag in ("ul", "ol"):
            self._nl()
            self.lists.append([tag, 0])
        elif tag == "li":
            self._nl()
            if self.lists:
                self.lists[-1][1] += 1
                kind, n = self.lists[-1]
                self.out.append("  " * (len(self.lists) - 1) + ("- " if kind == "ul" else f"{n}. "))
        elif tag == "blockquote":
            self._nl()
            self.quote += 1
        elif tag == "a":
            self.href.append(a.get("href") or "")
        elif tag == "img":
            self.out.append(f"[Image: {a.get('alt') or 'image'}]")

    def handle_endtag(self, tag):
        if tag in ("p", "div", "h1", "h2", "h3", "li"):
            self._nl()
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            self._nl()
        elif tag == "blockquote":
            self.quote = max(0, self.quote - 1)
            self._nl()
        elif tag == "a" and self.href:
            href = self.href.pop()
            if href and not href.startswith("mailto:") and href not in "".join(self.out[-3:]):
                self.out.append(f" ({href})")

    def handle_data(self, data):
        if self.quote and (not self.out or self.out[-1].endswith("\n")):
            data = "> " * self.quote + data
        if self.quote:
            data = data.replace("\n", "\n" + "> " * self.quote)
        self.out.append(data)


def plain(raw: str) -> str:
    """The text part of the writer's HTML: lines, "- " and "1. " lists, "> " quotes, a link's address after its words."""
    p = _Plain()
    p.feed(str(raw or ""))
    p.close()
    text = "".join(p.out).replace("\xa0", " ")
    lines = [ln.rstrip() for ln in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
