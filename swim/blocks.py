"""Blocks an agent writes in a reply for the owner to answer with a click, not by typing.

Each block is a fenced block in the reply, taken out of its text and kept on the message as data;
`web/blocks.js` draws it. The owner's answer goes back to the agent as an ordinary message.

- `questions`: questions with options, drawn as an A2UI surface (`SURFACE_OF.questions` in web/a2ui.js): one tab each.
- `tradeoff`: a decision between options, each with its pros, its cons and the problems it comes with.
- `confirm`: an action that goes out of this computer or cannot be undone, waiting for a go-ahead.
- `approve`: the plan, put to the owner before the work starts.
- `checks`: what the agent ran to check its work (tests, a build), passed or failed.
- `later`: things that came up but are not for now, which the owner adds to the backlog with a click, or which
  amend a task already there (backlog.py sets each against the backlog).
  The task keeps a link to the thread it came from (`origin`). Does not wait for the owner.
- `habit`: a new habit, or a change to one, put to the owner with Add to habits and Dismiss (habits.py).
  Nothing is stored until they add it. Swim checks it against the other habits and the principles,
  and the card warns of what it finds. One block for each habit; does not wait for the owner.
- `actions`: changes put to the owner one by one, each applied with a click (actions.py): a task, a change to a
  task already there, an event, an edit to a knowledge file, a person linked to the workspace, a principle. Each has its default
  (`do:`, the verb of its button), Discuss and Skip. Waits for the owner.

One decision, one card (`one_card`): two cards of a reply that offer the same choice are drawn once, the more specific.

Standard library only.
"""
from __future__ import annotations

import re
import textwrap

QUESTIONS_RE = re.compile(r"```questions[ \t]*\n(.*?)```", re.S)
TRADEOFF_RE = re.compile(r"```tradeoff[ \t]*\n(.*?)```", re.S)
CONFIRM_RE = re.compile(r"```confirm[ \t]*\n(.*?)```", re.S)
APPROVE_RE = re.compile(r"```approve[ \t]*\n(.*?)```", re.S)
CHECKS_RE = re.compile(r"```checks[ \t]*\n(.*?)```", re.S)
LATER_RE = re.compile(r"```later[ \t]*\n(.*?)```", re.S)
HABIT_RE = re.compile(r"```habit[ \t]*\n(.*?)```", re.S)
ACTIONS_RE = re.compile(r"```actions[ \t]*\n(.*?)```", re.S)
ACTION_KINDS = ("task", "change", "event", "knowledge", "person", "principle", "lesson")
HABIT_KEYS = ("id", "when", "match", "do", "what", "everywhere", "agent", "note")
RECOMMENDED_RE = re.compile(r"\s*\((recommended)\)\s*$", re.I)


def _option(text: str) -> dict:
    label, _, note = text.partition(" | ")
    rec = bool(RECOMMENDED_RE.search(label))
    out = {"label": " ".join(RECOMMENDED_RE.sub("", label).split())[:120], "note": " ".join(note.split())[:300]}
    return {**out, "recommended": True} if rec else out


def parse_questions(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without questions blocks, the questions of the last one).

    `? question` asks for one answer, `?? question` for several; `- option | what it means` lines follow.
    A question without options is answered in words."""
    blocks = QUESTIONS_RE.findall(text)
    if not blocks:
        return text, None
    questions: list[dict] = []
    for line in blocks[-1].splitlines():
        s = line.strip()
        if s.startswith("?"):
            many = s.startswith("??")
            q = " ".join(s.lstrip("?").split())
            if q:
                questions.append({"q": q[:300], "many": many, "options": []})
        elif re.match(r"[-*]\s+", s) and questions:
            opt = _option(re.sub(r"^[-*]\s+", "", s))
            if opt["label"]:
                questions[-1]["options"].append(opt)
    return QUESTIONS_RE.sub("", text).strip(), questions or None


def parse_tradeoff(text: str) -> tuple[str, dict | None]:
    """Split a reply into (text without tradeoff blocks, the decision in the last one).

    The first lines say what is decided. Each option starts with `## name`, then `+ pro`, `- con`
    and `! a problem that comes with it, that we would live with`."""
    blocks = TRADEOFF_RE.findall(text)
    if not blocks:
        return text, None
    question, options = [], []
    for line in blocks[-1].splitlines():
        s = line.strip()
        if s.startswith("#"):
            name = s.lstrip("#").strip()
            if name:
                rec = bool(RECOMMENDED_RE.search(name))
                options.append({"name": RECOMMENDED_RE.sub("", name).strip()[:120], "recommended": rec,
                                "pros": [], "cons": [], "problems": []})
        elif s[:1] in "+-!" and s[1:2] in (" ", "\t") and options:
            key = {"+": "pros", "-": "cons", "!": "problems"}[s[0]]
            options[-1][key].append(" ".join(s[1:].split())[:300])
        elif s and not options:
            question.append(s)
    if not options:
        return text, None
    return TRADEOFF_RE.sub("", text).strip(), {"question": " ".join(question)[:300], "options": options}


def parse_confirm(text: str) -> tuple[str, dict | None]:
    """Split a reply into (text without confirm blocks, the action of the last one): its first line, then details."""
    blocks = CONFIRM_RE.findall(text)
    lines = [x.rstrip() for x in (blocks[-1].strip().splitlines() if blocks else [])]
    if not lines:
        return text, None
    return CONFIRM_RE.sub("", text).strip(), {"action": " ".join(lines[0].split())[:300], "details": "\n".join(lines[1:]).strip()[:3000]}


def parse_approve(text: str) -> tuple[str, dict | None]:
    """Split a reply into (text without approve blocks, what the plan comes to, in the last one's words)."""
    blocks = APPROVE_RE.findall(text)
    if not blocks:
        return text, None
    return APPROVE_RE.sub("", text).strip(), {"summary": " ".join(blocks[-1].split())[:600]}


def parse_checks(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without checks blocks, the checks of the last one).

    One per line: `+ what was run | the outcome` passed, `- ` failed."""
    blocks = CHECKS_RE.findall(text)
    if not blocks:
        return text, None
    out = []
    for line in blocks[-1].splitlines():
        s = line.strip()
        if s[:1] in "+-" and s[1:2] in (" ", "\t"):
            name, _, detail = s[1:].strip().partition(" | ")
            if name.strip():
                out.append({"name": name.strip().strip("`")[:200], "ok": s[0] == "+", "detail": " ".join(detail.split())[:300]})
    return CHECKS_RE.sub("", text).strip(), out or None


def parse_later(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without later blocks, the items of the last one): `- title | why, what it means`,
    or `- amend <task id> | what changes` (a title may follow the id: `amend t-1a2b: new title | …`)."""
    blocks = LATER_RE.findall(text)
    if not blocks:
        return text, None
    out = []
    for line in blocks[-1].splitlines():
        s = re.sub(r"^[-*]\s+", "", line.strip())
        title, _, note = s.partition(" | ")
        amend = re.match(r"amend\s+`?([0-9a-z-]+)`?\s*:?\s*(.*)$", title.strip(), re.I)
        if amend:
            out.append({"title": " ".join(amend.group(2).split())[:200], "note": note.strip()[:1000], "amend": amend.group(1)})
        elif title.strip():
            out.append({"title": " ".join(title.split())[:200], "note": note.strip()[:1000]})
    return LATER_RE.sub("", text).strip(), out or None


def parse_habits(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without habit blocks, the habits they propose, in order).

    A block is the habit's title, then `key: value` lines: id (of a habit it changes), when, match, do, what,
    everywhere, agent, note. A line that is no key goes on with the one before (a long `what`). Whether the
    habit fits its type is for Swim to say (`habits.review`), not for this parser."""
    blocks = HABIT_RE.findall(text)
    out = []
    for block in blocks:
        lines = [x.rstrip() for x in block.strip().splitlines()]
        if not lines:
            continue
        p: dict = {"title": " ".join(lines[0].split())[:120]}
        key = None
        for line in lines[1:]:
            k, sep, v = line.partition(":")
            if sep and k.strip().lower() in HABIT_KEYS:
                key = k.strip().lower()
                p[key] = v.strip()
            elif key and line.strip():
                p[key] = (p[key] + "\n" + line.strip()).strip()
        if p["title"]:
            if "everywhere" in p:
                p["everywhere"] = p["everywhere"].lower() in ("true", "yes", "1")
            out.append({k: (v[:2000] if isinstance(v, str) else v) for k, v in p.items()})
    return HABIT_RE.sub("", text).strip(), out or None


def _value(lines: list[str]) -> str:
    """A value written over several lines: its first line, then the others without their common indent."""
    rest = textwrap.dedent("\n".join(lines[1:]))
    return re.sub(r"\n{3,}", "\n\n", (lines[0] + "\n" + rest).strip())


def parse_actions(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without actions blocks, the actions of the last one).

    Each action starts with `- kind: title` (task, change, event, knowledge, person, principle, lesson), then indented `key: value`
    lines. A line that is no `key:` at the keys' indent goes on with the value before, as written: blank lines
    and deeper indents are kept, so a knowledge edit can be markdown with headings and lists. Whether an action fits is said when it is
    applied (actions.py), not here."""
    blocks = ACTIONS_RE.findall(text)
    if not blocks:
        return text, None
    out: list[dict] = []
    key, indent, lines = None, None, {}  # lines: each key's value, line by line, as written
    for line in blocks[-1].splitlines():
        s = line.strip()
        head = re.match(r"[-*]\s+(\w+)\s*:\s*(.*)$", s)
        if head and head.group(1).lower() in ACTION_KINDS and not line[:1].isspace():
            out.append({"kind": head.group(1).lower(), "title": " ".join(head.group(2).split())[:300]})
            key, indent, lines = None, None, {}
            continue
        if not out:
            continue
        lead = len(line) - len(line.lstrip())
        k, sep, v = s.partition(":")
        if s and sep and re.fullmatch(r"[a-z_]{1,20}", k.strip()) and k.strip() != "title" and (indent is None or lead <= indent):
            key, indent = k.strip(), lead if indent is None else indent
            lines[key] = [v.strip()]
        elif key:  # the value goes on, blank lines and indents kept: a knowledge edit is markdown
            lines[key].append(line.rstrip())
        out[-1].update({k: _value(v) for k, v in lines.items()})
    return ACTIONS_RE.sub("", text).strip(), out[:30] or None


def waits(extra: dict) -> bool:
    """Whether the blocks of a reply wait for the owner: everything but checks that all passed, later, habits and a
    surface that only shows (surfaces.py)."""
    return (any(k not in ("checks", "later", "habits", "surfaces") for k in extra) or any(not c["ok"] for c in extra.get("checks", []))
            or any(s.get("asks") or s.get("error") for s in extra.get("surfaces", [])))  # a surface with a button, or one not drawn


WHY = ("reply", "blocked", "lock", "waiting", "error", "stalled")  # what the owner is needed for: a thread's `why`, one icon each
GO_AHEAD = ("confirm", "approve", "experiment")  # a decision made ready: it waits for the owner's go-ahead, not for words


def why(extra: dict) -> str:
    """What a reply's blocks need of the owner, when `waits` says they do: "error" (a check failed), "waiting" (a
    go-ahead only: confirm, approve) or "reply" (a question to answer, a choice, anything else)."""
    if any(not c["ok"] for c in extra.get("checks", [])):
        return "error"
    asking = [k for k in extra if k not in ("checks", "later", "habits", "surfaces")]
    if asking and all(k in GO_AHEAD for k in asking) and not any(s.get("asks") or s.get("error") for s in extra.get("surfaces", [])):
        return "waiting"
    return "reply"


# One decision, one card. The cards that offer a choice, from the most basic to the most specific: when two of a
# reply offer the same choice, the more specific one is drawn and the other is not. A new kind is one entry: its key
# on the message, then how to read its options' labels (the more specific later in the list).
CHOICES: tuple = (
    ("questions", None),  # each question is a choice of its own: see `_choices`
    ("tradeoff", lambda c: [o["name"] for o in c.get("options") or []]),
    ("compare", lambda c: [r["cells"][0] for r in c.get("rows") or [] if r.get("cells")]),
)


def _norm(label: str) -> str:
    """A label as compared: lower case, without "(recommended)", punctuation or extra spaces."""
    return " ".join(re.sub(r"[^\w\s]", " ", RECOMMENDED_RE.sub("", label).lower()).split())


def _same(a: list[str], b: list[str]) -> bool:
    """Whether two lists of options offer the same choice: at least half of the smaller one's options are in the
    other (equal once normalized, or one the other's first words: "Tide" and "Tide (short)"), and two of them at
    least: one shared word ("Yes" and "Yes, both") is no proof, a yes/no question would match any choice that starts
    with Yes."""
    a, b = [x for x in map(_norm, a) if x], [x for x in map(_norm, b) if x]
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    if len(small) < 2:
        return False
    hit = sum(any(s == o or o.startswith(s + " ") or s.startswith(o + " ") for o in big) for s in small)
    return hit >= 2 and hit * 2 >= len(small)


def _choices(extra: dict) -> list[tuple[int, str, int, list[str]]]:
    """Every choice a reply's cards offer: (level, kind, index of the question or 0, option labels)."""
    out = []
    for level, (kind, labels) in enumerate(CHOICES):
        card = extra.get(kind)
        if not card:
            continue
        if kind == "questions":
            out += [(level, kind, i, [o["label"] for o in q.get("options") or []]) for i, q in enumerate(card)]
        else:
            out.append((level, kind, 0, labels(card)))
    return out


def one_card(extra: dict) -> list[dict]:
    """Take out of a reply's blocks (`extra`, changed in place) every card that offers a choice another one already
    offers: the more specific card stays (CHOICES), and of two at one level the first. For a questions block, only the
    question that repeats goes. The questions of one block are never set against each other: the agent wrote them as
    separate decisions (two yes/no questions are two choices), and a reply keeps one questions block. No model: labels compared. Gives what was taken out and which card absorbed it, kept
    on the message as `merged` so a reader knows the card was there."""
    found, gone = _choices(extra), {}  # (kind, index) of a card taken out: the kind that absorbed it
    for x in sorted(found, key=lambda f: -f[0]):  # the most specific settled first: nothing is absorbed by a card that goes
        for y in found:
            if x is y or x[1] == y[1] == "questions" or x[1:3] in gone or y[1:3] in gone or not _same(x[3], y[3]):
                continue
            if y[0] > x[0] or (y[0] == x[0] and (y[1], y[2]) < (x[1], x[2])):  # y more specific, or as specific and first
                gone[x[1:3]] = y[1]
    merged = [{"kind": kind, **({"q": extra[kind][i]["q"]} if kind == "questions" else {}), "into": gone[kind, i],
               "options": labels[:12]} for _, kind, i, labels in found if (kind, i) in gone]
    for kind, _ in CHOICES:
        if kind == "questions" and extra.get(kind):
            extra[kind] = [q for i, q in enumerate(extra[kind]) if (kind, i) not in gone]
        elif (kind, 0) in gone:
            extra[kind] = None
        if kind in extra and not extra[kind]:
            extra.pop(kind)
    return merged


def parse(text: str) -> tuple[str, dict]:
    """Every block of this module in a reply: (text without them, what to keep on the message)."""
    extra: dict = {}
    text, questions = parse_questions(text)
    if questions:
        extra["questions"] = questions
    text, tradeoff = parse_tradeoff(text)
    if tradeoff:
        extra["tradeoff"] = tradeoff
    for key, fn in (("confirm", parse_confirm), ("approve", parse_approve), ("checks", parse_checks), ("later", parse_later), ("habits", parse_habits),
                     ("actions", parse_actions)):
        text, found = fn(text)
        if found:
            extra[key] = found
    return text, extra
