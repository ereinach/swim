"""Surfaces: an interface an agent draws in its reply for the owner to fill in and answer, as A2UI (a2ui.org).

The agent writes `<a2ui>…</a2ui>` in its reply, in A2UI's Express notation. A2UI's own agent SDK (`a2ui-agent-sdk`)
compiles each block into the protocol's messages (v1.0, the basic catalog) and checks them as a renderer would; they are
taken out of the text and kept on the message (`surfaces`). `web/a2ui.js` hands them to A2UI's own renderer
(`web/vendor/a2ui.js`), and the action of a button comes back to the agent as an ordinary message. A block the SDK
refuses is kept too, with why, and shown as such.

What the agent has to know to write one is long (the notation, every component): it is the SDK's own text, kept as a
skill, `a2ui`, that every run gets (`skill`, through `agents.plugin`) and reads only when it draws.

The SDK takes two seconds to import: it is imported only when a reply holds a surface, or the skill has to be written.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import re
import threading
from pathlib import Path

from . import store

VERSION = "1.0"  # the protocol's version the renderer in web/vendor/a2ui.js draws
SDK = "a2ui-agent-sdk"
# a block is its tags alone on their lines, so that a reply may name the tags in a sentence; a fence around it is taken with it
BLOCK_RE = re.compile(r"^(?:[ \t]*```[\w-]*[ \t]*\n)?[ \t]*<a2ui>(.*?)</a2ui>[ \t]*(?:\n[ \t]*```[ \t]*)?$", re.S | re.M)
MOST, LONGEST = 6, 40_000  # surfaces in a reply, and characters in one

_lock = threading.Lock()
_made: dict = {}


def available() -> bool:
    """Whether A2UI's SDK is installed: without it agents are told nothing about surfaces."""
    try:
        return importlib.util.find_spec("a2ui") is not None
    except (ImportError, ValueError):
        return False


def _processor():
    """The SDK's processor for the one renderer Swim has: the basic catalog, Express. Made once."""
    with _lock:
        if "p" not in _made:
            from a2ui.core.basic_catalog import BasicCatalog
            from a2ui.processor import A2uiGenerator, CatalogConfig
            catalog = BasicCatalog(VERSION)
            _made["p"] = A2uiGenerator([CatalogConfig(catalog)]).create_processor({VERSION: {"supportedCatalogIds": [catalog.catalog_id]}})
        return _made["p"]


def _asks(messages: list[dict]) -> bool:
    """Whether a surface can answer: one of its components fires an event."""
    def event(x) -> bool:
        if isinstance(x, dict):
            return isinstance(x.get("action"), dict) and "event" in x["action"] or any(event(v) for v in x.values())
        return isinstance(x, list) and any(event(v) for v in x)
    return event(messages)


def compile(source: str) -> dict:
    """One block as the message keeps it: `{"messages", "asks"}`, or `{"error", "source"}` when the SDK refuses it."""
    source = source.strip()
    if len(source) > LONGEST:
        return {"error": "This surface is too long to draw.", "source": source[:2000]}
    try:
        from a2ui.parser.messages import to_message_dicts
        parts = _processor().parse_response(source, wrapped=False)
        messages = [m for p in parts for m in to_message_dicts(getattr(p, "a2ui", None) or [])]
    except Exception as exc:  # the notation is wrong, or the catalog refuses what it names
        return {"error": str(exc).strip()[:1500] or type(exc).__name__, "source": source}
    if not any("createSurface" in m for m in messages):
        return {"error": "This block draws nothing: it has no `root`.", "source": source}
    return {"messages": messages, "asks": _asks(messages)}


def parse(text: str) -> tuple[str, list[dict] | None]:
    """The surfaces of a reply: (text without them, what to keep on the message)."""
    found = BLOCK_RE.findall(text or "")
    if not found:
        return text, None
    if not available():
        return text, None  # left as written: nothing here can read it
    return re.sub(r"\n{3,}", "\n\n", BLOCK_RE.sub("", text)).strip(), [compile(s) for s in found[:MOST]]


def waits(surfaces: list[dict] | None) -> bool:
    """Whether a reply's surfaces wait for the owner: one that can answer, or one that could not be drawn."""
    return any(s.get("asks") or s.get("error") for s in surfaces or [])


# ------------------------------------------------------------------- the skill

ABOUT = """---
name: a2ui
description: Draw a surface in your reply, an interface the owner fills in and answers with a click (a form with several fields, a date or a number to pick, choices with details, tabs, a list with a button per row). Read before writing an <a2ui> block.
---

# Surfaces in a Swim reply

A surface is a small interface drawn in your reply, written in A2UI Express between `<a2ui>` and `</a2ui>`, each tag
alone on its line. Swim compiles it, checks it and draws it in the conversation, under your text.

- Use one when the owner has several things to give you at once, or a value better picked than typed: a form, a date,
  a slider, choices that need more than a line each. For one question with options, a decision between options, a
  go-ahead or a plan, keep the blocks you were given (`questions`, `tradeoff`, `confirm`, `approve`): they are shorter
  and the owner knows them.
- A Button's `Event` is how the owner answers: its `userMessage`, or else its name, comes back to you as their message,
  with the event's context under it, one `- key: value` line each. Put in the context every value you need back, bound
  to the data model (`{rep: $/form/rep}`). Name events plainly (`send_quote`, not `click`).
- One surface per block; a reply may hold a few. Each is on its own: you cannot change one later, so draw a new one.
  Leave out `surface(...)` and `deleteSurface(...)`.
- Once the owner has answered, or written anything else, the surface is shown but no longer answers.
- Say in your text what the surface is for. Never repeat in text what it shows.
- A block Swim cannot compile is shown to the owner as an error with the reason: follow the notation below exactly.
- No images or media from addresses you have not been given.

What follows is A2UI's own contract for the notation and the components Swim can draw.

"""


def skill() -> Path | None:
    """The folder of the `a2ui` skill, its SKILL.md written from the SDK's own instructions and written again when the
    SDK changes; None without the SDK. Kept in Zero's runs."""
    if not available():
        return None
    try:
        sdk = importlib.metadata.version(SDK)
    except importlib.metadata.PackageNotFoundError:
        sdk = "?"
    home = store.state_dir("zero") / "runs" / "a2ui" / "a2ui"
    stamp = f"{sdk} {VERSION} {len(ABOUT)}"
    try:
        if (home / "SKILL.md").is_file() and (home / "made").is_file() and (home / "made").read_text(encoding="utf-8") == stamp:
            return home
        home.mkdir(parents=True, exist_ok=True)
        (home / "SKILL.md").write_text(ABOUT + _processor().prompt_snippet.strip() + "\n", encoding="utf-8")
        (home / "made").write_text(stamp, encoding="utf-8")
    except Exception:
        return None  # a run goes without the skill rather than not at all
    return home
