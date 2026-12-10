"""Reports: an agent tells Swim's makers about a bug in Swim, or a piece it lacks, as an issue on Swim's GitHub.

An agent of any workspace writes a `report` block in its reply:

    ```report
    kind: bug                      (or: idea)
    title: The desktop window crashes when the projector's pane is gone
    where: desktop/main.js:228     (optional: the file, the screen or the command)

    What happened, what was expected, the steps, the error as it was printed.
    ```

Swim's repository will be public, and an issue stays even when deleted. So nothing private goes: the agent is told to
describe Swim, never the owner's project, and Swim takes out itself what it can find (`scrub`): the keys' values and
what looks like a token, addresses, the home folder and the workspaces' folders, the workspaces' and People's names,
private hosts and phone numbers. What it took out is said on the card. What goes is the text after that, and what
Swim adds itself (`context`: its version, the system), shown on the card as it will go.

Nothing leaves without the owner: the card is edited in place and sent with their click (`go`, the route refuses an
agent), as a new issue or as a comment on one already there (`similar`). The token is the owner's, pasted once on the
card (a key of Settings, `KEY`), never given to an agent. Standard library only, but for People, read for its names.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import settings, store

REPO = os.environ.get("SWIM_REPORTS_REPO", "ereinach/swim")  # where the issues go: Swim's own repository
KEY = "GITHUB_REPORTS_TOKEN"  # the owner's token, a key of Settings; never an agent's (settings.PRIVATE)
TOKEN_URL = "https://github.com/settings/personal-access-tokens/new"
API = "https://api.github.com"
KINDS = {"bug": "bug", "idea": "enhancement"}  # a report's kind, and the label it asks for on GitHub
REPORT_RE = re.compile(r"```report[ \t]*\n(.*?)```", re.S)
HEADS = ("kind", "title", "where")
TITLE_MAX, BODY_MAX = 200, 20_000

# What Swim takes out of a report, in this order, one entry each: (what it says it took, pattern, put in its place).
_TOKENS = [
    r"sk-[A-Za-z0-9_-]{16,}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"github_pat_\w{20,}", r"xox[abprs]-[\w-]{10,}",
    r"AKIA[0-9A-Z]{16}", r"AIza[\w-]{30,}", r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}", r"ak_[A-Za-z0-9_-]{16,}",
    r"(?<![\w/.-])(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{32,}(?![\w/.-])",
]
SITES = {"github.com", "raw.githubusercontent.com", "localhost", "127.0.0.1", "a2ui.org", "anthropic.com",
         "docs.anthropic.com", "claude.com", "code.claude.com", "composio.dev", "nodejs.org", "electronjs.org"}
PRODUCT = {"swim", "zero", "main"}  # words that are Swim's, not the owner's, even when a workspace is named so


def _rules() -> list[tuple[str, re.Pattern, str]]:
    return [
        ("a token", re.compile(r"(?i)\b(token|api[_-]?key|secret|password|passwd)(\s*[=:]\s*)(?!<)[^\s,;'\"]{8,}"), r"\1\2<secret>"),
        ("a token", re.compile(r"(?i)\b(bearer\s+)(?!<)[^\s,;'\"]{8,}"), r"\1<secret>"),
        ("a token", re.compile("|".join(_TOKENS)), "<secret>"),
        ("an address", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "<email>"),
        ("a phone number", re.compile(r"(?<![\w:.])(?:\+\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w:])"), "<phone>"),
        ("a private host", re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.ts\.net\b"), "<host>"),
        ("an IP address", re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    ]


def _site(m: re.Match) -> str:
    url = m.group(0)
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host in SITES or any(host.endswith("." + s) for s in SITES):
        return url.split("?")[0] if host in ("localhost", "127.0.0.1") else url  # a local query may hold a token
    return "<a web address>"


def _names() -> list[tuple[str, str, str]]:
    """What is the owner's and has a name: (what it is, the text, put in its place), longest first."""
    out: list[tuple[str, str, str]] = []
    for ws in store.workspaces():
        if ws.get("path"):
            out.append(("a workspace's folder", str(ws["path"]), "<workspace folder>"))
        for n in {ws["id"], ws.get("name") or ""}:
            if n and n.lower() not in PRODUCT and len(n) >= 3:
                out.append(("a workspace's name", n, "<workspace>"))
    try:
        from . import people
        for p in people.everyone():
            n = " ".join(str(p.get("name") or "").split())
            if " " in n and len(n) >= 5:  # a full name: a first name alone is too often a word
                out.append(("someone's name", n, "<person>"))
    except Exception:
        pass
    return sorted(out, key=lambda x: -len(x[1]))


def _secrets() -> list[str]:
    values = list(settings.global_values().values())
    for ws in store.workspaces():
        try:
            values += list(settings._read_keys(settings._workspace_secrets(ws["id"])).values())
        except Exception:
            pass
    return sorted({v for v in values if len(v) >= 8}, key=len, reverse=True)


def scrub(text: str) -> tuple[str, dict]:
    """The text with what may be private taken out, and what was taken: {what: how many}."""
    taken: dict[str, int] = {}

    def sub(what: str, rx: re.Pattern, put, s: str) -> str:
        def one(m: re.Match) -> str:
            got = put(m) if callable(put) else m.expand(put)
            if what and got != m.group(0):  # counted only when it changed: a local address stays
                taken[what] = taken.get(what, 0) + 1
            return got
        return rx.sub(one, s)

    code = str(Path(__file__).resolve().parent.parent)  # Swim's own code: its paths are the repository's
    text = sub("", re.compile(re.escape(code) + r"[/\\]"), "", text)
    for v in _secrets():
        text = sub("a key", re.compile(re.escape(v)), "<secret>", text)
    for what, name, put in _names():
        flags = 0 if "folder" in what else re.I
        text = sub(what, re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", flags), put, text)
    home = str(Path.home())
    text = sub("your home folder", re.compile(re.escape(home) + r"(?=[/\\\s'\"):,]|$)", re.M), "~", text)
    text = sub("your home folder", re.compile(r"(?:/Users|/home|[A-Z]:\\\\?Users)[/\\]+[^/\\\s'\"):,]+"), "~", text)
    text = sub("a web address", re.compile(r"https?://[^\s)>\]'\"`]+"), _site, text)
    for what, rx, put in _rules():
        text = sub(what, rx, put, text)
    return text, taken


def _version() -> str:
    """Swim's version, and the commit its code is at."""
    root = Path(__file__).resolve().parent.parent
    v = ""
    try:
        v = re.search(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    except (OSError, AttributeError):
        pass
    try:
        sha = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        sha = ""
    return " ".join(x for x in (v, sha and f"({sha})") if x) or "unknown"


def context() -> list[str]:
    """What Swim adds to a report itself, one line each: nothing of the owner's."""
    system = {"Darwin": "macOS " + platform.mac_ver()[0]}.get(platform.system()) or f"{platform.system()} {platform.release()}"
    return [f"Swim {_version()}", f"{system.strip()} ({platform.machine()})", f"Python {sys.version.split()[0]}"]


def _heads(block: str) -> dict:
    lines, got = block.strip("\n").splitlines(), {}
    while lines:
        m = re.match(r"^\s*(\w+)\s*:\s*(.*)$", lines[0])
        if not m or m.group(1).lower() not in HEADS:
            break
        got[m.group(1).lower()] = m.group(2).strip()
        lines.pop(0)
    got["body"] = "\n".join(lines).strip()
    return got


def parse(text: str) -> tuple[str, list[dict] | None]:
    """(text without the blocks, the reports, each scrubbed already), None when there is none."""
    found = [r for r in (_heads(b) for b in REPORT_RE.findall(text)) if r.get("title")]
    if not found:
        return text, None
    out, ctx = [], context()
    for r in found[:3]:
        kind = r.get("kind", "").lower()
        kind = "idea" if kind in ("idea", "suggestion", "feature", "enhancement") else "bug"
        title, t1 = scrub(" ".join(r["title"].split())[:TITLE_MAX])
        where, t2 = scrub(r.get("where", "")[:300])
        body, t3 = scrub(r["body"][:BODY_MAX])
        taken = {k: t1.get(k, 0) + t2.get(k, 0) + t3.get(k, 0) for k in {**t1, **t2, **t3}}
        out.append({"kind": kind, "title": title, "where": where, "body": body, "taken": taken, "context": ctx})
    return REPORT_RE.sub("", text).strip(), out


def issue_body(r: dict) -> str:
    """The issue as it goes: the report, then what Swim adds."""
    parts = [f"**Where:** {r['where']}" if r.get("where") else "", r.get("body", "").strip(),
             "---\n" + "\n".join(f"- {x}" for x in r.get("context") or []) + "\n- Written by an agent in Swim, read and sent by its owner."]
    return "\n\n".join(p for p in parts if p)


# ------------------------------------------------------------------ GitHub

class Refused(Exception):
    """GitHub said no, or could not be reached: the words to show on the card."""


def token() -> str:
    return settings.global_values().get(KEY, "")


def _call(method: str, path: str, body: dict | None = None) -> dict | list:
    tok = token()
    if not tok:
        raise Refused(f"Paste a GitHub token first: one that may write issues on {REPO}.")
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "swim",
                                          **({"Content-Type": "application/json"} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        said = ""
        try:
            said = json.loads(exc.read()).get("message", "")
        except Exception:
            pass
        if exc.code in (401, 403):
            raise Refused(f"GitHub refused the token ({said or exc.code}): it must be able to write issues on {REPO}.") from None
        if exc.code == 404:
            raise Refused(f"GitHub does not show {REPO} to this token: give it this repository.") from None
        raise Refused(f"GitHub said {exc.code}: {said}".strip()) from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Refused(f"GitHub could not be reached: {exc}") from None


def status() -> dict:
    """For the card: whether a token is there, and where the issues go."""
    return {"ready": bool(token()), "repo": REPO, "token_url": TOKEN_URL}


def set_token(value: str) -> dict:
    value = (value or "").strip()
    if not value:
        raise ValueError("Paste the token.")
    settings.set_key(KEY, value)
    return status()


def similar(title: str) -> list[dict]:
    """Open issues of the repository whose titles are near this one: perhaps it was reported already."""
    words = [w for w in re.findall(r"[\w'-]{4,}", title.lower()) if w not in {"when", "with", "from", "that", "this", "does", "the"}][:6]
    if not words or not token():
        return []
    q = f"repo:{REPO} is:issue is:open in:title " + " ".join(words[:4])
    got = _call("GET", "/search/issues?" + urllib.parse.urlencode({"q": q, "per_page": 5}))
    return [{"number": i["number"], "title": i["title"], "url": i["html_url"]} for i in (got.get("items") or [])[:5]]


def _find(t: dict, message: int, item: int) -> dict:
    m = next((x for x in t["messages"] if x["id"] == message and x.get("reports")), None)
    if m is None or not 0 <= item < len(m["reports"]):
        raise KeyError(message)
    return m


def go(wid: str, tid: str, message: int, item: int, do: str, fields: dict, number: int = 0) -> dict:
    """The owner's click on a report: `send` it as a new issue, `add` it as a comment on issue `number`, or `dismiss`
    it. What the owner edited is scrubbed again before it goes. Returns the thread."""
    if do not in ("send", "add", "dismiss"):
        raise ValueError("Say send, add or dismiss.")
    r = {**_find(store.get_thread(wid, tid), message, item)["reports"][item]}
    if r.get("issue") or r.get("dismissed"):
        raise ValueError("This report is done already.")
    if do != "dismiss":
        r["kind"] = "idea" if fields.get("kind") == "idea" else "bug" if fields.get("kind") == "bug" else r["kind"]
        for f, top in (("title", TITLE_MAX), ("where", 300), ("body", BODY_MAX)):
            if f in fields:
                r[f], _ = scrub(str(fields[f])[:top])
        if not r["title"].strip():
            raise ValueError("A report needs a title.")
    if do == "send":
        got = _call("POST", f"/repos/{REPO}/issues", {"title": r["title"], "body": issue_body(r), "labels": [KINDS[r["kind"]]]})
        r["issue"] = {"number": got.get("number"), "url": got.get("html_url", "")}
    elif do == "add":
        if not number:
            raise ValueError("Say which issue.")
        got = _call("POST", f"/repos/{REPO}/issues/{int(number)}/comments", {"body": f"**{r['title']}**\n\n" + issue_body(r)})
        r["issue"] = {"number": int(number), "url": got.get("html_url", ""), "comment": True}
    else:
        r["dismissed"] = True
    with store.lock:
        t = store.get_thread(wid, tid)
        m = _find(t, message, item)
        m["reports"][item] = {**r, "at": store.now()}
        if all(x.get("issue") or x.get("dismissed") for x in m["reports"]) and not any(
                m.get(k) for k in ("questions", "tradeoff", "confirm", "approve", "emails", "events", "contacts", "compare", "revise", "connect")):
            t["needs_you"] = False
        store.save_thread(t)
    return t


PROMPT = """- When you meet a bug in Swim itself (the app you run in: its pages, its cards, its routes, the desktop window), or see something it lacks that would have helped you or the owner, tell Swim's makers with a report block. Not for the project you work on: only Swim. Swim shows it as a card the owner reads, edits and sends as an issue on Swim's GitHub; nothing goes without their click. That repository is public: describe Swim, never the owner's project. No client, person, workspace or company name, no mail, call or document content, no business detail, no key, no path of the owner's. Write instead what anyone could reproduce on their own Swim: what you did, what Swim did, what you expected, the steps, the error and the stack as Swim printed them, the file and line in Swim's code, what you think the cause is and how you would fix it. Swim takes out what it can find and adds its version and the system, but you are the first filter. `kind:` is `bug` or `idea`, `title:` one line, `where:` the file or the screen, then a blank line and the text in markdown.
```report
kind: bug
title: The desktop window crashes when a pane's page is gone
where: desktop/main.js:228

**What happened:** an uncaught TypeError in the main process, "Cannot read properties of undefined (reading 'getURL')", from an IPC handler (main.js:216).
**Steps:** …
```"""


def prompt() -> str:
    return PROMPT
