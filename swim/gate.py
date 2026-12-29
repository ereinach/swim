"""The approval gate: how an agent asks the owner before using a tool.

Claude Code starts this file next to every agent run (`--mcp-config`) and calls its one
tool, `approve`, each time it would otherwise stop to ask for permission
(`--permission-prompt-tool`). The gate passes the question to Swim, which answers from
the tool preferences or shows approval buttons in the thread, and waits for the answer.

It is a minimal MCP server over stdin and stdout, and runs on its own: standard library
only, no import from Swim. It finds its thread in SWIM_URL, SWIM_WS and SWIM_THREAD.

In the "Balanced" mode (Claude Code's `auto`), Claude Code's own classifier lets routine
work through and stops what looks out of line. This file adds a floor under it: run as
`gate.py hook`, it is a PreToolUse hook that turns every call on the list in `risk()` into a
question, which Claude Code then passes to the gate. The gate marks those questions as risky
(SWIM_RISKY), and Swim always puts them to the owner. The list is what is critical (`critical()`:
money spent, production data deleted, what would let an agent lift this floor) and what loses the
owner's own work here: deleting files or git work outside the thread's folders, writing over a file
outside them, a file of this computer or a secret sent out (`_away`). Deploying, installing, pushing,
publishing, calling an API, a mail the owner asked for are not asked: the owner's message is their
go-ahead. A command is read as the shell runs it, so a heredoc's body, a commit message
or a link cited in a payload is text, a `curl -G` only asks, and deleting or discarding edits in a temp
folder, a cache or the thread's own worktree loses nothing of the owner's.

Under that floor, a shell command that stays in the thread's own worktree (`contained()`: every place it names is the
thread's, a temp folder or the system's programs, and it runs nothing that reaches another machine) is let through
without the classifier: what it does there stays on the thread's branch until the merge.

In the "Broad" mode (Claude Code's `bypassPermissions`), nothing is asked but what is critical
(`critical()`): a payment (`paying()`; ad money too, through an ad platform's tools or its own API reached from the
shell with a change, `_ad_api()`: a report read there is not asked), and deleting data that lives beyond this computer's working copies
(`production()`): a database's rows or tables, infrastructure, a remote's history or a repository, a DELETE
sent to another server, a connection's delete, a disk erased, something removed from Swim. And, as in every
mode, what would let an agent lift that floor itself (answering an approval, changing what is asked).
Files on this computer are not production data: deleting them is not asked. SWIM_RISKY is "1"
for Balanced, "prod" for Broad, and "go" for a turn the owner sent with `!!go` (commands.py): whatever the
mode, only what is critical is asked then, organizing an account included.

Run as `gate.py news`, it is a PostToolUse hook on every run: it hands the agent what the owner
sent "immediately" while it works, so it is taken in after the tool call that just ended.

The list also holds every change made through Swim's own server, except the ones an agent is
taught to make and the ones that change little (`_FREE`). The rest is the owner's own say:
removing a workspace, a key, a terminal, and above all answering an approval
or setting what is asked, so that an agent cannot lift the floor itself. A call added to the
server is asked about until it is put on that list.

Whatever the mode and the preferences but `!!go` and Free, a call that would organize one of the owner's accounts
(archive, label, move, mark, delete: `organizes()`) is put to the owner, one call at a time. Those
accounts serve all the owner's projects; a workspace reads from them and does not tidy them.

Apps (composio.py) reach an agent as one tool that runs the others. The gate asks about each
call inside it under that call's own name (`calls()`), so the owner accepts or refuses sending
a mail, not "running a tool".
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

TOOL = {
    "name": "approve",
    "description": "Ask the owner of the workspace whether a tool call may run.",
    "inputSchema": {"type": "object", "required": ["tool_name", "input"], "properties": {
        "tool_name": {"type": "string"}, "input": {"type": "object"}, "tool_use_id": {"type": "string"}}},
}
_out = threading.Lock()


def _http(method: str, path: str, body: dict | None = None, agent: bool = False) -> dict:
    head = {"Content-Type": "application/json", "X-Swim": "1"}
    if agent:  # who is asking, for the routes only the thread's own agent may call
        head["X-Swim-Agent"] = os.environ["SWIM_AGENT"]
    req = urllib.request.Request(os.environ["SWIM_URL"] + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(), headers=head)
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read())


# ------------------------------------------------------------------- risk
# A floor, not a fence: a shell command can hide a deletion in many ways. Claude Code's own
# classifier handles what these patterns miss.

_DELETE = re.compile(r"(^|[\s;&|(`'\"])(sudo\s+)?(rm|rmdir|unlink|shred|trash)(\s|$)|\bfind\b[^;&|]*\s-delete\b")
_GIT_LOSS = re.compile(r"\bgit\b[^;&|]*\s(reset\s+--hard|clean\s+-\w*f|checkout\s+--\s|restore\b|stash\s+(drop|clear)"
                       r"|branch\s+-D|tag\s+-d|filter-branch|filter-repo|update-ref\s+-d)")
_DATA = re.compile(r"\b(drop\s+(table|database|schema|index)|truncate\s+(table\s+)?\w|delete\s+from)\b", re.I)
_DB = re.compile(r"\b(psql|mysql|mariadb|sqlite3|duckdb|mongosh?|clickhouse(-client)?|bq|supabase|prisma|turso|cockroach)\b")
_DISK = re.compile(r"(^|[\s;&|(])(dd|mkfs\S*|diskutil\s+erase\w*)\s")
_SEND = re.compile(r"\b(curl|wget|http|https)\b[^;&|]*(\s-X\s*(POST|PUT|PATCH|DELETE)\b|\s--request\s+(POST|PUT|PATCH|DELETE)\b"
                   r"|\s-d\s|\s--data\S*|\s-F\s|\s--form\b|\s-T\s|\s--upload-file\b)")
_LOCAL = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)")
_URL = re.compile(r"https?://[^\s'\"]+")
_SELF = re.compile(r"\$\{SWIM_URL\}|\$SWIM_URL\b")  # how an agent is told to name Swim's own server
# Through Swim's own server an agent changes only what it is taught to (agent.py, CLAUDE.md) and
# what changes little. Each entry is a path and, where the path also takes weightier changes, the
# only fields the call may name. Any other change is the owner's, and is asked.
_FREE = [(re.compile(path + r"/?$"), only) for path, only in (
    (r"/api/ws/[^/]+/threads", None),           # taught: start a thread
    (r"/api/ws/[^/]+/setup", None),             # taught: have a project set up again
    (r"/api/people(/(?!import)[^/]+)?", None),  # taught: add or edit a person. Light: merge, unmerge, tell apart
    (r"/api/interactions", None),               # taught: log an interaction
    (r"/api/ws/[^/]+/records/(task|event)(/[^/]+)?", None),  # taught: add or change a task or an event
    (r"/api/restart", None),                    # taught: reload Swim's code
    (r"/api/calls/[^/]+/fix", None),            # taught: put back a call's word the owner answered (Zero's only)
    (r"/api/ws/[^/]+/agents", None),            # taught: make an agent the owner asked for
    (r"/api/ws/[^/]+/agents/[^/]+/skills", None),  # taught: give an agent a skill
    (r"/api/ws/[^/]+/threads/[^/]+", None),     # light: a thread's title, model, effort, archive
    (r"/api/ws/[^/]+/threads/[^/]+/merge", None),  # taught: merge a thread's work (its own, or a sub-thread's into it)
    (r"/api/ws/[^/]+/records/(invoice|payment|filing|fact)(/[^/]+)?", None),  # taught: the books; an agent's invoice or payment waits for the owner
    (r"/api/ws/[^/]+/books/(statement|receipt|intake|sync/[^/]+|filings(/[^/]+/filed)?)", None),  # taught: read a statement or a receipt, prepare a return, mark it filed
    (r"/api/ws/[^/]+/browser", None),           # taught: act in the browser; a final step asks the owner by itself (pilot.py)
    (r"/api/ws/[^/]+", {"name", "colour"}),     # light: a workspace's name and colour
)]
_FIELD = re.compile(r'"(\w+)"\s*:')
# The owner's calls worth a reason of their own.
_REMOVE = re.compile(r"\s(-X\s*|--request\s+)DELETE\b")
_ANSWER = re.compile(r"/api/ws/[^/]+/threads/[^/]+/approvals/[^/?#]")  # with an id: asking has none
_ASKED = re.compile(r"/api/(ws/[^/]+/)?tools\b")
# Words in a connection's tool name that mean it rearranges what the owner's account holds: always the owner's own say.
_ORGANIZES = {"archive", "unarchive", "move", "modify", "mark", "trash", "untrash", "delete", "remove", "spam", "star",
              "unstar", "flag", "rename", "categorize", "mute", "snooze"}
# What sorts an account. Listed, found or made anew it changes nothing the owner has (a new Drive folder for the project's
# files, a new label): asked only when put on what is there (add, apply, set, update…). A filter or a rule acts on every
# mail to come: making one is asked too.
_SORTS = {"label", "labels", "folder", "folders", "category", "categories", "tag", "tags"}
_RULES = {"filter", "filters", "rule", "rules"}
_PUTS = {"add", "apply", "set", "update", "patch", "edit", "change", "assign", "batch"}
_MAKES = {"create", "new", "insert", "add", "set", "update", "patch", "edit", "apply"}
# Composio gives an agent one tool that runs the others, several at a time. What counts is what it runs.
_RUNS = "COMPOSIO_MULTI_EXECUTE_TOOL"
# Its tools that reach every connected account at once: code run on Composio's side, raw requests, the accounts themselves.
_WIDE = {"COMPOSIO_REMOTE_WORKBENCH", "COMPOSIO_REMOTE_BASH_TOOL", "COMPOSIO_PROXY_EXECUTE", "COMPOSIO_MANAGE_CONNECTIONS"}


def calls(tool: str, tool_input: dict) -> list[tuple[str, dict]]:
    """The calls the owner is asked about: this one, or each call it runs, under that call's own name.

    `mcp__composio__COMPOSIO_MULTI_EXECUTE_TOOL` running GMAIL_SEND_EMAIL is asked as
    `mcp__composio__GMAIL_SEND_EMAIL`, so a preference is about sending mail, not about running things.
    """
    server, _, name = tool[5:].partition("__") if tool.startswith("mcp__") else ("", "", "")
    inner = tool_input.get("tools") if name == _RUNS else None
    if not isinstance(inner, list) or not inner or not all(isinstance(c, dict) and c.get("tool_slug") for c in inner):
        return [(tool, tool_input)]
    out = []
    for c in inner:
        args = c["arguments"] if isinstance(c.get("arguments"), dict) else {}
        slug = re.sub(r"[^\w.:-]", "_", str(c["tool_slug"]))[:80]
        out.append((f"mcp__{server}__{slug}", {**({"account": c["account"]} if c.get("account") else {}), **args}))
    return out


def _inside(path: str, dirs: list[str]) -> bool:
    real = os.path.realpath(os.path.expanduser(path))
    return any(real == d or real.startswith(d.rstrip(os.sep) + os.sep) for d in map(os.path.realpath, dirs))


def _urls(cmd: str) -> list[str]:
    """The addresses a command names.

    `$SWIM_URL` is read as the shell reads it, so a call to Swim itself is not one to another
    server. A command that touches the variable in any other way is taken as written.
    """
    here = os.environ.get("SWIM_URL", "")
    told = _SELF.sub(lambda _: here, cmd)
    return _URL.findall(cmd if "SWIM_URL" in told else told)


def _free(url: str, cmd: str) -> bool:
    """Whether a change at this address of Swim's is one an agent makes on its own (`_FREE`)."""
    path = re.split(r"[?#]", re.sub(r"^https?://[^/?#]*", "", url))[0]
    named = set(_FIELD.findall(cmd))
    return any(p.match(path) and (only is None or (named and named <= only)) for p, only in _FREE)


# The first part of the paths Swim's server changes things at: an address elsewhere with one of them is Swim under another
# name. Any other `/api/` is another service's (Slack's `/api/chat.postMessage`), unless the call carries Swim's header.
_SWIMS = re.compile(r"https?://[^/?#]+/api/(ws|day|people|accounts|calls|auth|sessions|mail|google|connections|browsers|keys"
                    r"|interactions|workspaces|tools|rings|reports|preferences|folders|catalog|calendar|browser|restart"
                    r"|settings|threads|agents|records|approvals)\b")


def _own(cmd: str, urls: list[str]) -> str:
    """Why a change made through Swim's own server is the owner's to make, or "".

    Removing cannot be taken back. Answering an approval or changing what is asked
    would let an agent lift this floor itself. Anything else not on `_FREE` is asked too.
    Swim may also be reached by another name (its address on the network): an address
    elsewhere whose path is one of Swim's routes is held to the same rules.
    """
    port = re.search(r":\d+$", os.environ.get("SWIM_URL", ""))
    mine = [u for u in urls if (port and (m := _LOCAL.match(u)) and m.group(2) == port.group())
            or (not _LOCAL.match(u) and (_SWIMS.match(u) or ("X-Swim" in cmd and re.match(r"https?://[^/?#]+/api/", u))))]
    if any(_ANSWER.search(u) for u in mine):
        return "It answers an approval, which only the owner does."
    if any(_ASKED.search(u) for u in mine) or (mine and "permission_mode" in cmd):
        return "It changes what Swim asks the owner about."
    if any("/skills" in u for u in mine) and '"url"' in cmd:
        return "It installs a skill from the web."
    if mine and _REMOVE.search(cmd):
        return "It removes something from Swim, which cannot be undone."
    if not all(_free(u, cmd) for u in mine):
        return "It changes Swim in a way agents are not told to."
    return ""


# What a change sent to another server must say to be asked about. Sending data out is not a risk in itself: creating
# a page, a record or a folder through a service's API, deploying, a mail the owner asked for, a one-click unsubscribe
# lose nothing. What is asked is what is critical: money spent, data deleted, and a file of this computer or a secret
# going out.
_MONEY = {"pay", "pays", "payment", "payments", "payout", "payouts", "charge", "charges", "transfer", "transfers", "refund",
          "refunds", "checkout", "purchase", "purchases", "buy", "order", "orders", "donate", "donation", "donations", "wire"}
# An ad platform's tools (Meta Ads, Google Ads): making or changing what runs and what it may spend is spending money.
_ADS = {"campaign", "campaigns", "adset", "adsets", "ad", "ads", "budget", "budgets", "bid", "bids", "boost"}
_LAUNCH = {"create", "update", "edit", "set", "enable", "activate", "publish", "duplicate", "copy", "resume", "unpause",
           "launch", "boost", "increase", "change", "modify"}
_OUTWARD = _MONEY | {"delete", "remove", "destroy", "revoke", "trash", "purge", "drop", "wipe", "erase", "truncate"}
_UPLOAD = re.compile(r"""(?:\s-d|\s--data[\w-]*|\s--json|\s-F|\s--form|\s--post-file|\s--body-file)[=\s]*['"]?(?:[\w.\-\[\]]+=)?@([^\s'";&|]+)"""
                     r"|\s(?:-T|--upload-file)\s+['\"]?([^\s'\";&|]+)")
_SECRET = re.compile(r"(^|/)(\.env[\w.]*|id_\w+|[^/]*\.(pem|key|p12)|credentials[^/]*|secrets?[^/]*|\.netrc|token[^/]*)$", re.I)
_READS_FILE = re.compile(r"\$\(\s*(<|cat\b|base64\b|head\b|tail\b|tar\b|zip\b)|`\s*(cat|base64)\b")
_MUTATION = re.compile(r"\bmutation\b[^{]*\{\s*(\w+)")


def _terms(text: str) -> set[str]:
    return {w.lower() for w in re.split(r"[^A-Za-z]+|(?<=[a-z])(?=[A-Z])", text) if w}


def _away(cmd: str, told: list[str] | None, urls: list[str], dirs: list[str], cwd: str | None) -> str:
    """Why a change sent to a server other than this computer touches what matters, or "".

    `told`: where curl and wget send, as they read their words; None when that cannot be read (an address in a
    variable), and then any word of the command counts."""
    far = [u for u in urls if not _LOCAL.match(u)]
    if told is not None and not far:
        return ""
    if _REMOVE.search(cmd):
        return "It deletes data on another server."
    if told is None and (_ANSWER.search(cmd) or _ASKED.search(cmd) or "permission_mode" in cmd):
        return "It may answer an approval or change what Swim asks, at an address it hides."
    for m in _UPLOAD.finditer(cmd):
        path = m.group(1) or m.group(2)
        if path == "-":
            continue
        place = _place(path, os.path.realpath(cwd) if cwd else None)
        if _SECRET.search(path) or not place or not (_inside(place, dirs) or _temp(place)):
            return "It sends a file of this computer to another server."
    if _READS_FILE.search(cmd):
        return "It sends a file of this computer to another server."
    if told is None:  # the method is not what it does: POST says nothing of sending
        text = re.sub(r"\s(-X\s*|--request[=\s]+|--method[=\s]+)[A-Za-z]+", " ", cmd)
    else:
        text = " ".join(re.split(r"[?#]", u)[0] for u in far) + " " + " ".join(_MUTATION.findall(cmd))
    if hit := _terms(text) & _MONEY:
        return f"It pays or moves money through another server ({sorted(hit)[0]})."
    if hit := _terms(text) & _OUTWARD:
        return f"It deletes data through another server ({sorted(hit)[0]})."
    return ""


# ------------------------------------------------------------------- reading a command
# The patterns above are run on what the shell runs, not on the text it is handed: a heredoc's body
# (a script written to a file, or fed to Python) and a commit message are words, not commands. Where a
# pattern matches, the command is read as the shell reads it (shlex) to see what it touches.

_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([\w.-]+)\1")
_RUNS_TEXT = re.compile(r"\b(psql|mysql|mariadb|sqlite3|mongo\w*|redis-cli|sh|bash|zsh|ssh)\b")  # a heredoc they run
_MESSAGE = re.compile(r"(\s(?:-[a-zA-Z]*m|--message)(?:=|\s+))(\"(?:[^\"\\]|\\.)*\"|'[^']*')")
_CACHES = {"node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vite", ".next", ".turbo",
           ".parcel-cache", ".cache"}  # made again by the tool that made them
_SEPS = {";", "&&", "||", "|", "&", "(", ")", "\n", "|&", ";;"}


def _plain(cmd: str) -> str:
    """The command without what it only carries as text: heredoc bodies (but the ones a shell or a database
    runs) and commit messages."""
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in _HEREDOC.finditer(line):
            body = []
            while i < len(lines) and lines[i].strip() != m.group(2):
                body.append(lines[i])
                i += 1
            if i < len(lines):
                body.append(lines[i])
                i += 1
            if _RUNS_TEXT.search(line[:m.start()]):
                out += body
            else:
                out.append(m.group(2))
    return _MESSAGE.sub(lambda m: m.group(1) + "MSG", "\n".join(out))


def _segments(cmd: str) -> list[list[str]] | None:
    """The simple commands of a command line, each as the shell splits it into words; None when it cannot be read."""
    try:
        lex = shlex.shlex(cmd.replace("\n", " ; "), posix=True, punctuation_chars=";&|()")
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        return None
    segs, cur = [], []
    for w in words:
        if w in _SEPS or set(w) <= set(";&|()"):
            segs.append(cur)
            cur = []
        else:
            cur.append(w)
    segs.append(cur)
    out = []
    for seg in segs:
        while seg and (re.match(r"^\w+=", seg[0]) or seg[0] in ("sudo", "command", "exec", "nohup", "time")):
            seg = seg[1:]
        if seg:
            out.append(seg)
    return out


def _temp(path: str) -> bool:
    roots = {"/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/var/folders", "/private/var/folders",
             tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir())}
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


def _own_tree(path: str, dirs: list[str]) -> bool:
    """Inside this thread's own worktree: its branch keeps what was committed, and the folder is not touched."""
    return any(("/.swim/worktrees/" in d or "/.swarmy/worktrees/" in d) and _inside(path, [d]) for d in dirs)  # legacy-name


def _scratch(path: str, dirs: list[str]) -> bool:
    """A place where losing a file loses nothing of the owner's: a temp folder, a cache, this thread's worktree."""
    return _temp(path) or bool(_CACHES & set(path.split("/"))) or _own_tree(path, dirs)


def _place(word: str, cwd: str | None) -> str | None:
    """Where a path the command names is, or None when it cannot be told (a variable, a relative path, no cwd)."""
    if not word or "$" in word or "`" in word:
        return None
    word = os.path.expanduser(word)
    if not os.path.isabs(word):
        if not cwd:
            return None
        word = os.path.join(cwd, word)
    return os.path.realpath(word)


def _harmless(cmd: str, cwd: str | None, dirs: list[str], what: str) -> bool:
    """Whether every deletion (`what` = "rm") or discarded edit ("git") the command makes is in scratch places."""
    segs = _segments(cmd)
    if segs is None:
        return False
    here = os.path.realpath(cwd) if cwd else None
    for seg in segs:
        prog = os.path.basename(seg[0])
        if prog in ("cd", "pushd"):
            here = _place(seg[1] if len(seg) > 1 else "~", here)
        elif what == "rm" and prog in ("rm", "rmdir", "unlink", "trash"):
            targets = [w for w in seg[1:] if not w.startswith("-")]
            if not targets or not all((p := _place(t, here)) and _scratch(p, dirs) for t in targets):
                return False
        elif what == "rm" and prog == "git":
            pass  # `git rm`: git still holds the file, and refuses to drop changes it does not hold
        elif what == "rm" and prog == "find" and "-delete" in seg:
            return False
        elif what == "git" and prog == "git":
            where, rest = here, seg[1:]
            while len(rest) > 1 and rest[0] == "-C":
                where, rest = _place(rest[1], where), rest[2:]
            sub = rest[0] if rest else ""
            if sub in ("checkout", "restore") and _GIT_LOSS.search(" ".join(seg)):
                if not where or not _own_tree(where, dirs):
                    return False
            elif _GIT_LOSS.search(" ".join(["git", *rest])):
                return False
        elif (_DELETE if what == "rm" else _GIT_LOSS).search(" ".join(seg)):
            return False  # run through another program (xargs, bash -c…): not read further
    return True


# curl's options that take a value: the word after them is not an address.
_CURL_VALUE = set("dHXFoOuAebcTwmKxrCEDzYy") | {
    "--data", "--data-raw", "--data-binary", "--data-ascii", "--data-urlencode", "--json", "--header", "--request",
    "--form", "--form-string", "--output", "--user", "--user-agent", "--referer", "--cookie", "--cookie-jar",
    "--upload-file", "--write-out", "--max-time", "--connect-timeout", "--config", "--proxy", "--retry", "--range",
    "--cert", "--key", "--cacert", "--resolve", "--dump-header", "--variable", "--post-data", "--post-file",
    "--header", "--output-document", "--connect-to", "--expect100-timeout", "--retry-delay", "--retry-max-time"}
_WGET_VALUE = set("OoUPa") | {"--header", "--post-data", "--post-file", "--output-document", "--user-agent", "--method",
                              "--body-data", "--body-file"}


def _targets(cmd: str) -> list[str] | None:
    """The addresses curl and wget send to, as they read their words: an address inside the data
    (a link cited in a payload) is not where it goes. A `curl -G` only asks. None when it cannot be told."""
    segs = _segments(cmd)
    if segs is None:
        return None
    out = []
    for seg in segs:
        prog = os.path.basename(seg[0])
        if prog not in ("curl", "wget"):
            continue
        takes = _CURL_VALUE if prog == "curl" else _WGET_VALUE
        found, read, i, method = [], False, 1, ""
        while i < len(seg):
            w = seg[i]
            if w == "--url" and i + 1 < len(seg):
                found.append(seg[i + 1]); i += 2; continue
            if w.startswith("--"):
                name = w.split("=", 1)[0]
                read |= name == "--get"
                if name in ("--request", "--method"):
                    method = (w.split("=", 1)[1] if "=" in w else seg[i + 1] if i + 1 < len(seg) else "").upper()
                i += 1 + (name in takes and "=" not in w)
                continue
            if w.startswith("-") and len(w) > 1:
                for j, ch in enumerate(w[1:], 1):
                    read |= ch == "G" and prog == "curl"
                    if ch in takes:
                        val = w[j + 1:] or (seg[i + 1] if i + 1 < len(seg) else "")
                        if ch == "X":
                            method = val.upper()
                        i += 0 if w[j + 1:] else 1
                        break
                i += 1
                continue
            if re.fullmatch(r"\$\{?\w+\[[@*]\]\}?", w):  # "${H[@]}": the headers, kept in an array
                i += 1
                continue
            if not re.match(r"https?://", w):
                return None  # an address it cannot read
            found.append(w)
            i += 1
        if not (read and method in ("", "GET", "HEAD")):
            out += found
    return out


def _words(name: str) -> set[str]:
    return {w.lower() for w in re.split(r"[_\-\s.]+|(?<=[a-z])(?=[A-Z])", name) if w}


def organizes(tool: str, tool_input: dict) -> str:
    """Why this call rearranges one of the owner's outside accounts, or "". Asked in every mode."""
    if not tool.startswith("mcp__") or tool.startswith("mcp__swim__"):
        return ""
    for inner, _ in calls(tool, tool_input):
        server, _, name = inner[5:].partition("__")
        words = _words(name)
        if words & _ORGANIZES or (words & _SORTS and words & _PUTS) or (words & _RULES and words & _MAKES):
            return (f"It changes how the owner's account is organized on {server}. That account serves all their "
                    "projects: only the owner decides.")
    return ""


# A specialist (a hired agent, agents.py) never writes to a person by itself through an app, a connection or the shell.
# It writes back only in conversations its workspace's Inbox already let in (mail.py's filters), and only through Swim:
# an email or message block with `reply:`, which the owner sends from its card. Refused in every mode, Free and `!!go`
# too (`writes`, the hook's first check); a run with no hook gets no app at all (agent.py, `_specialist_apps`).
_SPEAKS = {"send", "sends", "reply", "replies", "forward", "forwards", "dm", "dms", "invite", "invites", "respond"}
_POSTS = {"post", "create", "write"}
_TALK = {"message", "messages", "chat", "comment", "comments", "email", "emails", "mail", "sms", "whatsapp", "inmail"}
_SHELL_SENDS = re.compile(
    r"\b(sendmail|msmtp|swaks|ssmtp|mutt|smtplib|nodemailer|aiosmtplib)\b|\bmailx?\s+-s\b"
    r"|gmail\.googleapis\.com|graph\.microsoft\.com\S*(sendMail|/reply|/forward|/messages)"
    r"|api\.(resend\.com|sendgrid\.com|mailgun\.net|postmarkapp\.com|brevo\.com|sendinblue\.com|sparkpost\.com|mailjet\.com"
    r"|twilio\.com|telegram\.org|lemlist\.com|instantly\.ai|smartlead\.ai|apollo\.io|hubapi\.com/\S*(email|message))"
    r"|slack\.com/api/chat\.|discord(app)?\.com/api/\S*messages|graph\.facebook\.com/\S*/messages"
    r"|api\.linkedin\.com/\S*message|smtp\.[\w.-]+", re.I)
WRITES_WHY = ("A specialist writes to people only in conversations its workspace's Inbox already let in, and only "
              "through Swim: write an email block (or a message block) with `reply:` set to the conversation's key, and "
              "the owner sends it from its card. A new conversation (a cold email, a first message) is an email block "
              "too, for the owner to send.")

_GUESTS = ("attendees", "guests", "invitees", "attendee_emails", "emails", "participants")
GUESTS_WHY = ("A specialist books events on the owner's calendar with no guest: Google would email each guest an "
              "invitation. Book it for the owner alone, or propose the meeting with an event card the owner sends.")


def writes(tool: str, tool_input: dict) -> str:
    """Why this call would write to a person outside Swim's Inbox rule (a mail, a message, a reply), or "".
    Refused for a specialist's run whatever the mode (`hook`)."""
    if tool == "Bash":
        cmd = _plain(str(tool_input.get("command") or ""))
        return WRITES_WHY if _SHELL_SENDS.search(cmd) else ""
    if not tool.startswith("mcp__") or tool.startswith("mcp__swim__"):
        return ""
    for inner, args in calls(tool, tool_input):
        server, _, name = inner[5:].partition("__")
        words = _words(name)
        if name in _WIDE or words & _SPEAKS or (words & _POSTS and words & _TALK):
            return WRITES_WHY
        if words & {"event", "events", "meeting", "invite"} and any(args.get(k) for k in _GUESTS):
            return GUESTS_WHY  # an event with guests is an email to each of them
    return ""


def _renamed(cmd: str) -> str:
    """A command written with Swim's old name (an agent taught before the rename) read as if written with the new."""
    return re.sub(r"(\$\{?)SWARMY_", r"\1SWIM_", cmd).replace("X-Swarmy", "X-Swim")  # legacy-name


def risk(tool: str, tool_input: dict, dirs: list[str], cwd: str | None = None) -> str:
    """Why this call cannot be taken back, or "" when it can. `dirs` are the thread's folders, `cwd` where it runs."""
    if tool == "Bash":
        raw = _renamed(str(tool_input.get("command") or ""))
        cmd = _plain(raw)
        if "buildhost_ed25519" in raw or "swim-builds" in raw and re.search(r"\b(ssh|scp|rsync|sftp)\b", raw):
            return "It reaches the owner's build machine outside Swim."
        if _DELETE.search(cmd) and not _harmless(cmd, cwd, dirs, "rm"):
            return "It deletes files, which cannot be undone."
        if _GIT_LOSS.search(cmd) and not _harmless(cmd, cwd, dirs, "git"):
            return "It throws away git work, which cannot be undone."
        if why := critical(tool, tool_input):  # money spent, production data deleted, the floor under every mode
            return why
        if _SEND.search(cmd):
            told = _targets(_SELF.sub(lambda _: os.environ.get("SWIM_URL", ""), cmd)) if "SWIM_URL" not in \
                _SELF.sub("", cmd) else None
            urls = _urls(cmd) if told is None else told
            if told == []:  # only reads
                return ""
            return _away(cmd, told, urls, dirs, cwd) or _own(cmd, urls)
        return ""
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if path and dirs and not _inside(path, dirs):
            real = os.path.realpath(os.path.expanduser(path))
            if _temp(real) or re.search(r"/\.claude/projects/[^/]+/memory/", real):
                return ""
            if tool == "Write" and not os.path.exists(real):
                return ""  # a new file loses nothing
            return "It changes a file outside this thread's folder."
        return ""
    if tool.startswith("mcp__") and not tool.startswith("mcp__swim__"):
        if why := organizes(tool, tool_input) or critical(tool, tool_input):
            return why
        for inner, _ in calls(tool, tool_input):
            server, _, name = inner[5:].partition("__")
            if name in _WIDE:
                return f"It can act on any account connected to {server}, in ways Swim cannot check call by call."
    return ""


_INFRA_LOSS = re.compile(r"\bterraform\s+destroy\b|\bkubectl\s+delete\b|\bhelm\s+(uninstall|delete)\b"
                         r"|\bdocker\s+(system\s+prune\b[^;&|]*--volumes|volume\s+(rm|prune))\b"
                         r"|\baws\s+\S+\s+(delete|rm|terminate)\S*|\bgcloud\b[^;&|]*\sdelete\b"
                         r"|\bgh\s+repo\s+delete\b|\brailway\s+(down|delete)\b|\bheroku\b[^;&|]*\bdestroy\b"
                         r"|\b(supabase|fly(ctl)?|vercel|netlify|neonctl|turso|wrangler)\b[^;&|]*\s(delete|destroy|remove|rm)\b"
                         r"|\bsupabase\s+db\s+reset\b")
_FORCE = re.compile(r"\bgit\b(?:(?!\sstash\b)[^;&|])*\spush\b[^;&|]*(\s(-f|--force(-with-lease)?|-d|--delete|--mirror|--prune)\b|\s\+\S|\s:\S)")
_LOSES = {"delete", "deletes", "remove", "trash", "drop", "purge", "destroy", "truncate", "wipe", "erase"}


def production(tool: str, tool_input: dict) -> str:
    """Why this call deletes production data, or "": with `paying()`, all the "Broad" mode asks about.

    Production data is what lives beyond this computer's working copies: a database, a service, a remote,
    an account, Swim's own records. Removing a file here is not: git, a branch and the owner's backups keep it."""
    if tool == "Bash":
        cmd = _plain(_renamed(str(tool_input.get("command") or "")))
        if _DATA.search(cmd) and _DB.search(cmd):
            return "It deletes data from a database."
        if _INFRA_LOSS.search(cmd):
            return "It removes infrastructure or what it holds."
        if _FORCE.search(cmd):
            return "It rewrites or deletes history on a remote."
        if _DISK.search(cmd):
            return "It writes to a disk directly."
        if _SEND.search(cmd) and _REMOVE.search(cmd):
            urls = _targets(_SELF.sub(lambda _: os.environ.get("SWIM_URL", ""), cmd)) or _urls(cmd) or ["?"]
            if not all(_LOCAL.match(u) for u in urls):
                return "It deletes data on another server."
        if _SEND.search(cmd):  # Swim's own records, and the floor under this mode
            mine = _targets(_SELF.sub(lambda _: os.environ.get("SWIM_URL", ""), cmd)) or _urls(cmd)
            port = re.search(r":\d+$", os.environ.get("SWIM_URL", ""))
            mine = [u for u in mine if port and (m := _LOCAL.match(u)) and m.group(2) == port.group()]
            if any(_ANSWER.search(u) for u in mine):
                return "It answers an approval, which only the owner does."
            if any(_ASKED.search(u) for u in mine) or (mine and "permission_mode" in cmd):
                return "It changes what Swim asks the owner about."
            if mine and _REMOVE.search(cmd):
                return "It removes something from Swim, which cannot be undone."
        return ""
    if tool.startswith("mcp__") and not tool.startswith("mcp__swim__"):
        for inner, _ in calls(tool, tool_input):
            server, _, name = inner[5:].partition("__")
            if _words(name) & _LOSES:
                return f"It deletes data on {server}, which cannot be taken back."
    return ""


_STRIPE = re.compile(r"\bstripe\s+(charges|payment_intents|payouts|transfers|refunds|invoices)\s+(create|capture|pay|confirm)\b"
                     r"|\bstripe\s+post\b")


# An ad platform's own API, reached from the shell with the key the workspace holds: the same money as through its tools.
_AD_HOST = re.compile(r"\b(graph\.facebook\.com|googleads\.googleapis\.com|api\.linkedin\.com|ads-api\.(x|twitter|reddit)\.com"
                      r"|business-api\.tiktok\.com|bingads\.microsoft\.com|ads\.microsoft\.com)\b", re.I)
_SCRIPTED = re.compile(r"^(python[\d.]*|node|deno|bun|ruby|php|perl|bash|sh|zsh|uv|uvx|npx|http|https|xh|xargs|env)$")
_AD_WHY = "It may spend ad money: it reaches an ad platform's own API ({host}) from the shell with a change."


def _ad_api(raw: str, cmd: str) -> str:
    """Why a shell command may change an ad account through the platform's API, or "". A curl or wget that only reads
    there (a report) is not asked; one that sends, a program that names the API, or a script fed to one is."""
    hit = _AD_HOST.search(raw)
    if not hit:
        return ""
    why = _AD_WHY.format(host=hit.group(1).lower())
    segs = _segments(cmd)
    if segs is None:
        return why  # not read: asked
    runs = any(_SCRIPTED.match(os.path.basename(seg[0])) for seg in segs)
    if runs and len(_AD_HOST.findall(raw)) > len(_AD_HOST.findall(cmd)):
        return why  # named in a script handed to a program (a heredoc)
    for seg in segs:
        if not any(_AD_HOST.search(w) for w in seg):
            continue
        prog = os.path.basename(seg[0])
        if prog in ("curl", "wget"):
            if _SEND.search(" ".join(seg)) and _targets(shlex.join(seg)) != []:  # a `curl -G` only asks
                return why
        elif _SCRIPTED.match(prog):
            return why
    return ""


def paying(tool: str, tool_input: dict) -> str:
    """Why this call spends or moves money, or "". Asked in every mode but Free, `!!go` included."""
    if tool == "Bash":
        raw = _renamed(str(tool_input.get("command") or ""))
        cmd = _plain(raw)
        if _STRIPE.search(cmd):
            return "It pays or moves money (Stripe)."
        if why := _ad_api(raw, cmd):
            return why
        if not _SEND.search(cmd):
            return ""
        told = _targets(_SELF.sub(lambda _: os.environ.get("SWIM_URL", ""), cmd)) if "SWIM_URL" not in \
            _SELF.sub("", cmd) else None
        far = [u for u in (_urls(cmd) if told is None else told) if not _LOCAL.match(u)]
        if told is not None and not far:
            return ""
        if told is None:  # an address it cannot read: any word of the command counts
            text = re.sub(r"\s(-X\s*|--request[=\s]+|--method[=\s]+)[A-Za-z]+", " ", cmd)
        else:
            text = " ".join(re.split(r"[?#]", u)[0] for u in far) + " " + " ".join(_MUTATION.findall(cmd))
        if hit := _terms(text) & _MONEY:
            return f"It pays or moves money through another server ({sorted(hit)[0]})."
        return ""
    if tool.startswith("mcp__") and not tool.startswith("mcp__swim__"):
        for inner, _ in calls(tool, tool_input):
            server, _, name = inner[5:].partition("__")
            if _words(name) & _MONEY:
                return f"It pays or moves money through {server}."
            if _words(name) & _ADS and _words(name) & _LAUNCH:
                return f"It may spend ad money through {server}: a campaign, an ad set, an ad, a budget or a bid made or changed."
    return ""


def critical(tool: str, tool_input: dict) -> str:
    """Why this call is critical, or "": it spends money, deletes production data, or would let an agent lift what is
    asked. All the "Broad" mode asks (with organizing an account), and all a turn sent with `!!go` asks."""
    return production(tool, tool_input) or paying(tool, tool_input)


def _dirs() -> list[str]:
    return [d for d in os.environ.get("SWIM_DIRS", "").split(os.pathsep) if d]


def _why(tool: str, tool_input: dict, dirs: list[str], cwd: str | None = None) -> str:
    """Why the owner must be asked: every risk in the "Balanced" mode, what is critical in "Broad",
    organizing an account in both; with `!!go`, what is critical alone."""
    mode = os.environ.get("SWIM_RISKY")
    if mode == "go":  # the owner's `!!go`: this turn, only what is critical
        return critical(tool, tool_input)
    if mode == "prod":
        return critical(tool, tool_input) or organizes(tool, tool_input)
    return risk(tool, tool_input, dirs, cwd) if mode else organizes(tool, tool_input)


# ------------------------------------------------------------------- the thread's own copy
# A thread's worktree is its own copy of the folder: what a command does there stays on its branch, and the folder
# changes only at the merge. So in Balanced a shell command that stays there (and in temp folders) is let through
# without Claude Code's classifier, which takes a server started there or a commit for something out of line. What
# names a place elsewhere, or a program that reaches another machine or the system, is left to the classifier.

_SYSTEM = ("/usr", "/bin", "/sbin", "/opt/homebrew", "/Applications", "/System", "/dev/null", "/dev/stdin", "/dev/stdout",
           "/dev/stderr", "/dev/fd", "/proc/self")
_OUTWARD_PROGS = {"ssh", "scp", "sftp", "rsync", "nc", "ncat", "netcat", "socat", "telnet", "ftp", "security", "osascript",
                  "open", "xdg-open", "sudo", "su", "doas", "brew", "apt", "apt-get", "dnf", "yum", "launchctl", "systemctl",
                  "crontab", "defaults", "chmod", "chown", "kill", "pkill", "killall", "eval", "xargs"}
_HOME_TEXT = re.compile(r"(~|\$HOME\b|\$\{HOME\}|expanduser|Path\.home|homedir\(|/Users/|/home/)")
_PATHLIKE = re.compile(r"(?:^|[\s'\"=(:,>])((?:~|/(?:Users|home)/)[^\s'\";|&)]*)")


def _system(path: str) -> bool:
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in _SYSTEM)


def contained(cmd: str, cwd: str | None, dirs: list[str]) -> bool:
    """Whether a shell command, run in this thread's worktree, stays there: every place it names is one of the thread's
    folders, a temp folder or the system's programs, and it runs nothing that reaches another machine or the system."""
    if not cwd or not _own_tree(os.path.realpath(cwd), dirs):
        return False
    raw = _renamed(cmd)
    for m in _PATHLIKE.finditer(raw):  # heredoc bodies too: a script is read for where it goes
        place = _place(m.group(1), cwd)
        if not place or not (_inside(place, dirs) or _temp(place)):
            return False
    if re.search(r"\$HOME\b|\$\{HOME\}|expanduser|Path\.home|homedir\(", raw):
        return False
    segs = _segments(_plain(raw))
    if segs is None:
        return False
    if re.search(r"(^|[\s;&|(])(sudo|doas)\s", raw):
        return False
    here = os.path.realpath(cwd)
    for seg in segs:
        prog = os.path.basename(seg[0])
        if prog in _OUTWARD_PROGS or "-g" in seg or "--global" in seg or "--system" in seg:
            return False
        if prog == "git" and "push" in seg[1:] and "stash" not in seg[1:]:
            return False  # it reaches the remote: left to the classifier (and the floor, for a force push)
        if prog in ("cd", "pushd"):
            here = _place(seg[1] if len(seg) > 1 else "~", here)
            if not here or not (_inside(here, dirs) or _temp(here)):
                return False
            continue
        for w in seg:
            w = w.split("=", 1)[1] if w.startswith("-") and "=" in w else w.lstrip("<>&0123456789") if w[:1] in "<>" else w
            if "://" in w or w.startswith(("$SWIM_URL", "${SWIM_URL")):
                continue
            if "$" in w or "`" in w:
                if re.search(r"(\$\w+|\$\{[^}]*\}|\)|`)/", w):
                    return False  # a place in a variable: no telling where
                continue
            if not (w.startswith(("/", "~", "..")) or "/" in w):
                continue
            place = _place(w, here)
            if not place or not (_inside(place, dirs) or _temp(place) or _system(place)):
                return False
    return True


def hook() -> None:
    """PreToolUse: a risky call becomes a question for the owner. In Balanced, a shell command that stays in the
    thread's own copy of the folder is let through. Anything else is left to Claude Code."""
    try:
        call = json.load(sys.stdin)
        tool, given = str(call.get("tool_name") or ""), call.get("tool_input") or {}
        cwd = call.get("cwd") or os.getcwd()
        if os.environ.get("SWIM_SPECIALIST") and (no := writes(tool, given)):
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": no}}))
            return
        dirs = _dirs() or [cwd]
        why = _why(tool, given, dirs, cwd)
        free = (not why and os.environ.get("SWIM_RISKY") == "1" and tool == "Bash"
                and contained(str(given.get("command") or ""), cwd, dirs))
    except Exception:  # a broken hook must not stop the agent; the classifier still runs
        return
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": why}}))
    elif free:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                                 "permissionDecisionReason": "It stays in this thread's own copy of the folder."}}))


def did() -> None:
    """PostToolUse: tell Swim which shell command the agent just ran, for the owner's habits (habits.py)."""
    try:
        call = json.load(sys.stdin)
        cmd = str((call.get("tool_input") or {}).get("command") or "")
        if cmd:
            _http("POST", f"/api/ws/{os.environ['SWIM_WS']}/threads/{os.environ['SWIM_THREAD']}/did",
                  {"tool": str(call.get("tool_name") or ""), "command": cmd}, agent=True)
    except Exception:  # never stops the agent
        return


def news() -> None:
    """PostToolUse: what the owner sent "immediately" during the turn, handed to the agent as it goes on."""
    try:
        json.load(sys.stdin)
        said = _http("POST", f"/api/ws/{os.environ['SWIM_WS']}/threads/{os.environ['SWIM_THREAD']}/news").get("text")
    except Exception:  # Swim unreachable: the message waits for the next turn
        return
    if said:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": said}}))


# ----------------------------------------------------------------- answer

def decide(tool: str, tool_input: dict, wait: float = 1.0) -> dict:
    """Ask Swim about the call. One that runs several others is accepted only if each of them is."""
    if os.environ.get("SWIM_SPECIALIST") and (no := writes(tool, tool_input)):
        return {"behavior": "deny", "message": no}
    for name, what in calls(tool, tool_input):
        verdict = _ask(name, what, wait)
        if verdict["behavior"] != "allow":
            return verdict
    return {"behavior": "allow", "updatedInput": tool_input}


def _ask(tool: str, tool_input: dict, wait: float) -> dict:
    """Ask Swim, and wait for the owner when it says so. Survives a Swim restart."""
    base = f"/api/ws/{os.environ['SWIM_WS']}/threads/{os.environ['SWIM_THREAD']}/approvals"
    answer, failures = None, 0
    while answer is None or answer.get("decision") == "wait":
        try:
            if answer is None:
                why = _why(tool, tool_input, _dirs())
                answer = _http("POST", base, {"tool": tool, "input": tool_input, "risk": why})
            else:
                time.sleep(wait)
                answer = _http("GET", f"{base}/{answer['id']}")
            failures = 0
        except urllib.error.HTTPError as exc:
            return {"behavior": "deny", "message": f"Swim refused the approval request ({exc.code})."}
        except (OSError, ValueError):
            failures += 1
            if failures > 120:
                return {"behavior": "deny", "message": "Swim could not be reached to ask the owner."}
            time.sleep(wait)
    if answer.get("decision") == "allow":
        return {"behavior": "allow"}
    return {"behavior": "deny", "message": answer.get("message") or "The owner did not accept this."}


def _send(msg: dict) -> None:
    with _out:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def _call(msg: dict) -> None:
    args = msg.get("params", {}).get("arguments") or {}
    try:
        verdict = decide(str(args.get("tool_name", "")), args.get("input") or {})
    except Exception as exc:  # never leave the agent waiting on a crash
        verdict = {"behavior": "deny", "message": f"The approval gate failed: {exc}"}
    _send({"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": json.dumps(verdict)}]}})


def main() -> None:
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:
            continue  # a notification
        if method == "initialize":
            version = msg.get("params", {}).get("protocolVersion", "2024-11-05")
            _send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": version, "capabilities": {"tools": {}},
                "serverInfo": {"name": "swim", "version": "1"}}})
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [TOOL]}})
        elif method == "tools/call":  # several calls can wait for the owner at once
            threading.Thread(target=_call, args=(msg,), daemon=True).start()
        elif method == "ping":
            _send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
    # stdin closed: the agent has ended. Daemon threads still waiting for the owner end with us.


if __name__ == "__main__":
    {"hook": hook, "news": news, "did": did}.get(sys.argv[1] if sys.argv[1:] else "", main)()
