"""An email with files, as one MIME message (RFC 5322, RFC 2046, RFC 2387), built with Python's own `email` package.

An email card (compose.py) with no file goes through Composio's ready tools, as before. One with attachments or images
in its body goes as a whole message the mailbox's own API takes (mailboxes.py, `out`), built here:

    multipart/mixed                      only when there are attachments
      multipart/alternative
        text/plain                       the text, each image as [Image: its alt text]
        multipart/related                only when the body shows images
          text/html                      the text as richtext.py makes it, each image as <img src="cid:…">
          image/png  Content-ID: <…>     one part per image, shown in the body
      application/pdf  (attachment)      one part per attachment

(the shape of the `email` package's own example, which mail readers show as the HTML with its images, or the text)

Standard library only.
"""
from __future__ import annotations

import html
import mimetypes
import re
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from . import richtext

IMAGE = re.compile(r"^[ \t]*!\[([^\]\n]*)\]\(([^)\n]+)\)[ \t]*$", re.M)  # an image on its own line: ![alt](path)


def kind(name: str) -> tuple[str, str]:
    """The file's MIME type, as (maintype, subtype)."""
    t = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return tuple(t.split("/", 1))  # type: ignore[return-value]


def build(sender: str, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str,
          images: dict[str, Path], attachments: list[Path], signature: str = "", heads: dict | None = None,
          html_body: str = "", quote: str = "") -> bytes:
    """The message as bytes. `images` maps each image's path as the body writes it to its file; `attachments` are the
    files that go along. `signature` is the mailbox's own (HTML), added under the text as its tools add it; `heads`, more
    header lines (a reply's). `html_body`, the writer's HTML (web/mailwriter.js), cleaned here, its images by their ref
    (`<img data-ref>`), in place of the Markdown `body`; `quote`, the conversation quoted under a reply (HTML)."""
    msg = EmailMessage()
    for k, v in (("From", sender), ("To", ", ".join(to)), ("Cc", ", ".join(cc)), ("Bcc", ", ".join(bcc))):
        if v:
            msg[k] = v
    msg["Subject"] = subject
    for k, v in (heads or {}).items():  # a reply's In-Reply-To and References (RFC 5322 3.6.4): it goes into its conversation
        if v:
            msg[k] = v
    cids = {ref: make_msgid(domain="swim.local") for ref in images}
    plain = IMAGE.sub(lambda m: f"[Image: {m[1] or Path(m[2]).name}]", body)
    marks = {}

    def mark(m: re.Match) -> str:  # an image line, held as a word richtext.py leaves alone, then made an <img>
        word = f"SWIMIMAGE{len(marks)}X"
        ref = m[2].strip()
        marks[word] = (f'<img src="cid:{cids[ref][1:-1]}" alt="{html.escape(m[1])}" style="max-width:100%">'
                       if ref in cids else html.escape(m[0]))
        return word
    if html_body:  # the writer's: its own images by ref, the text part made from it
        def img(m: re.Match) -> str:
            ref = html.unescape(m[1])
            return f'<img src="cid:{cids[ref][1:-1]}"' if ref in cids else "<img"
        rich = '<div style="font-family:sans-serif;font-size:14px;line-height:1.5">' + \
            re.sub(r'<img data-ref="([^"]*)"', img, richtext.clean(html_body)) + "</div>"
        plain = richtext.plain(richtext.clean(html_body))
    else:
        rich = richtext.rich(IMAGE.sub(mark, body), always=True)[0]
        for word, tag in marks.items():
            rich = rich.replace(word, tag)
    if signature:
        plain += "\n\n-- \n" + re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</(div|p)>", "\n", html.unescape(signature))).strip()
        rich += f'<br><div class="gmail_signature">{signature}</div>'
    if quote:  # under the signature, as Gmail writes a reply; the text part quotes it too
        rich += f'<br><div class="gmail_quote">{quote}</div>'
        plain += "\n\n" + "\n".join("> " + ln for ln in richtext.plain(richtext.clean(quote)).split("\n"))
    msg.set_content(plain)
    msg.add_alternative(rich, subtype="html")
    if images:
        part = msg.get_payload()[1]
        for ref, path in images.items():
            main, sub = kind(path.name)
            part.add_related(path.read_bytes(), main, sub, cid=cids[ref], filename=path.name, disposition="inline")
    for path in attachments:
        main, sub = kind(path.name)
        msg.add_attachment(path.read_bytes(), main, sub, filename=path.name)
    return msg.as_bytes()
