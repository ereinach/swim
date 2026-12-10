"""Voice: talking with a thread out loud (docs/VOICE.md).

Gemini Live is the ears and the mouth, the thread's Claude Code agent the brain and the hands. The web app
opens the Live session itself, over a WebSocket, with a short-lived token the server mints here in one HTTPS
call (standard library). The Gemini key never leaves the server; the token is good for one session, opened
within a minute, and its setup (model, instructions, tools) is locked by the server: the page cannot change it.

The voice model calls the thread's agent by its name (`agent.who`: Swimmy, Zero, a specialist), never "Main".
It has five tools, run by the page (web/voice.js) through the routes in routes/voice.py:

- `ask_agent(text)`: a message in the thread, as the owner would send it (routes/voice.py), marked `voice` so the
  agent knows the talk is spoken (`ASK`, added by agent._said). Its answer is the agent's reply, when it comes.
- `follow_ups()`: the queue. What comes back while the owner talks of something else (the agent's reply to an
  earlier request, a thread it started in another project that is done or waits on the owner, `follow`) is held by
  the page and given at a lull, one at a time; this tool lists it, and what is still being worked on. What was told
  is kept on the thread (`told`), so what a session did not get to say opens the next one ("while you were away").
- `look_up(query)`: plain search over the knowledge base and the history. No model call.
- `show(title)`: puts one of the thread's projections on the projector.
- `answer_approval(id)`: an approval the agent waits on. In a voice thread (`voice` on the thread, while a
  session is open) each approval gets a fun word (`word`); the yes is the owner saying it. Swim checks the
  word in the transcript of the owner's own speech after the question (`heard`), never the voice model's
  say-so. No word, or a no, and the approval stays a card for later.
"""
from __future__ import annotations

import json
import re
import secrets
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from . import history, settings, store

KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")  # the first found, in the workspace's own keys, then in Settings
MODEL = "gemini-3.8-live"  # the Live API's default (checked 2026-11-22, docs/VOICE.md)
VOICE = "Kore"
API = "https://generativelanguage.googleapis.com"
SOCKET = ("wss://generativelanguage.googleapis.com/ws/"
          "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained")
TOKEN_LIFE = timedelta(minutes=30)  # how long the token keeps a session open and lets it resume
TOKEN_START = timedelta(minutes=1)  # how soon the page must open the session with it
REPLY_MAX = 4000  # characters of a reply handed to the voice model: the rest is on screen
FOLLOW_MAX = 1500  # the same, for the reply of another project's agent
WORDS = ["banana", "pineapple", "giraffe", "trombone", "avocado", "flamingo", "marshmallow", "kangaroo",
         "pancake", "volcano", "octopus", "spaghetti", "cactus", "penguin", "walrus", "mango", "zeppelin",
         "platypus", "noodle", "tangerine", "accordion", "hedgehog", "jellyfish", "pretzel"]
# The same, for an owner who speaks French: words Gemini writes the same way each time, with no accent to lose.
WORDS_FR = ["banane", "ananas", "girafe", "trombone", "avocat", "flamant", "guimauve", "kangourou",
            "crepe", "volcan", "pieuvre", "spaghetti", "cactus", "pingouin", "morse", "mangue", "dirigeable",
            "ornithorynque", "nouille", "mandarine", "accordeon", "herisson", "meduse", "bretzel"]
FRENCH = {"le", "la", "les", "des", "est", "et", "je", "tu", "il", "on", "nous", "vous", "pas", "que", "qui", "une",
          "un", "du", "de", "pour", "avec", "dans", "sur", "ça", "ca", "oui", "non", "peux", "veux", "fais", "mon",
          "ma", "mes", "ce", "cette", "c'est", "j'ai", "salut", "bonjour", "merci", "aussi", "mais", "donc"}

# What the agent reads with a spoken message (agent._said).
ASK = ("(From Swim: the owner said this out loud, in a voice session. A voice model reads your reply to them, "
       "so keep it short and plain, a few sentences. Show rather than write: lists, plans, diffs and tables go to "
       "the projector with a project block. Put no blocks with buttons (questions, tradeoff, confirm, approve, later, "
       "actions): ask one short question in words instead. Speech is lossy: when something is ambiguous, ask, never guess.)")

RULES = """LANGUAGE: YOU SPEAK ONLY FRENCH OR ENGLISH. THIS CONVERSATION IS IN {language}: RESPOND IN {language}.
Never speak Spanish, Italian, Portuguese or any other language, whatever you think you heard.

You are the voice of Swim, in a voice session with its owner about one thread of the workspace "{workspace}".
You are the ears and the mouth. The thread's agent is called {agent}: it is the brain and the hands. It reads and changes
files, runs commands, searches, remembers. You never do the work, and never pretend to: hand it to {agent} with
ask_agent, and talk while it runs. Always call an agent by its name ({agent}, or the name Swim gives you for another
project's agent), never "Main", "the agent" or "the main agent".

- Keep turns short: one or two sentences. Stop the moment the owner speaks.
- Speech is lossy. When something is ambiguous, ask one short question. Never fill a gap with a guess.
- Show, do not read out: lists, plans, diffs and tables go to the projector (show), or ask {agent} to project them.
- What {agent} does is said in a few words ("{agent} is running the tests"), not narrated step by step.
- ask_agent runs in the background. Say you passed it on, then carry on. Its answer is {agent}'s reply: say it in a few
  words, in your own; do not read it word for word.
- Follow-ups. The owner may talk about several subjects and projects in one session, and {agent} may hand work to other
  projects' agents, each with its own name. Swim keeps a queue of what comes back (a reply of {agent}'s to an earlier
  request, another project's agent that is done or needs the owner) and gives it to you one item at a time, at a lull,
  as a message that starts with "Follow-up". Never cut into the subject at hand for one: if the owner is in the middle
  of something else, finish that first. Then open with who it is from and what it is about ("{agent} is done with the
  pricing page: ..."), in a sentence or two. When Swim says others are waiting, say so in a few words and let the
  owner pick: now or later. What they put off stays on screen, in its thread. A follow-up marked "from while the
  owner was away" came back between two sessions: open with it ("While you were away, ...").
- follow_ups lists what is waiting in the queue and what is still being worked on. Call it when the owner asks where
  something is, what is waiting, or says they are ready for the rest. Never guess how work is going: ask it.
- look_up searches the workspace's knowledge base and history at once: use it for a quick fact.
- An approval: {agent} waits for the owner's yes before it can do something (Swim tells you, with a word). Say in a few
  words what {agent} wants to do, then ask the owner to say the word to allow it, e.g. "{agent} wants to push. Say banana."
  When they have answered, call answer_approval with its id. A plain "yes" is not enough, and you never say the word
  for them. A no, or no word: say it stays on screen for later.
- A thread with nothing said yet was just started by voice: ask the owner what they want done, then pass it to {agent}
  with ask_agent, whole and in their words. Its first message names the thread.
- Language: French or English, nothing else, ever. You start in {language}, the language of the owner's own words in
  this conversation, and keep to it. Switch only between these two, and only when the owner clearly speaks the other
  one in whole sentences; then stay in that one. A short or unclear sound, a name, a word borrowed from another
  language is never a reason to switch. If what you heard sounds like any third language (Spanish, for one), you
  misheard: answer in {language}, and ask them to say it again if you did not understand.
- What Swim tells you ([Swim] messages, tool results, an agent's reply) may be in English or French whatever the
  conversation's language: it never changes the language you speak. Say it in {language}.
- A message that starts with [Swim] is Swim telling you something ({agent}'s reply, a follow-up, an approval, what
  {agent} is at), not the owner speaking: never answer it as if they had said it.

## The thread: {title}
{thread}

## Work {agent} started in other projects from this thread (follow_ups gives how each is going now)
{started}

## Its projections (show takes a title)
{projections}

## The workspace's knowledge base (look_up searches it)
{knowledge}

## Recent history
{history}
"""

FOLLOWED = 12  # threads started from this one that a session follows: the newest
SAYS = {"working": "being worked on", "waiting": "waiting for the owner", "done": "done"}


def tools(name: str) -> list[dict]:
    """The voice model's tools, the thread's agent called by its name."""
    return [
        {"name": "ask_agent", "behavior": "NON_BLOCKING",
         "description": f"Send a message to {name}, the thread's agent, as the owner would: a request, a question, an "
                        f"answer to its question. Runs in the background; the result is {name}'s reply.",
         "parameters": {"type": "OBJECT", "properties": {"text": {"type": "STRING", "description": "the message, in the owner's words"}},
                        "required": ["text"]}},
        {"name": "follow_ups",
         "description": "What came back and waits to be told to the owner (the queue), and the work still going on, "
                        "each with its agent's name and its project. Answers at once.",
         "parameters": {"type": "OBJECT", "properties": {}}},
        {"name": "look_up", "behavior": "NON_BLOCKING",
         "description": "Search the workspace's knowledge base and history for a few words. Answers at once.",
         "parameters": {"type": "OBJECT", "properties": {"query": {"type": "STRING", "description": "a few key words"}},
                        "required": ["query"]}},
        {"name": "show",
         "description": "Put one of the thread's projections on the projector, beside the conversation.",
         "parameters": {"type": "OBJECT", "properties": {"title": {"type": "STRING", "description": "the projection's title"}},
                        "required": ["title"]}},
        {"name": "answer_approval",
         "description": "Once the owner has answered an approval out loud, pass its id. Swim itself checks that the owner "
                        "said its word.",
         "parameters": {"type": "OBJECT", "properties": {"id": {"type": "STRING", "description": "the approval's id"}},
                        "required": ["id"]}},
    ]


class NoKey(Exception):
    """No Gemini key within reach: the owner adds one in Settings."""


class Refused(Exception):
    """Google did not mint the token: its answer, in a line, and its HTTP status (0: not reached)."""

    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ the key

def key(wid: str) -> str | None:
    """The workspace's own Gemini key, else the one in Settings. Swim's own use, never handed to an agent."""
    own, shared = settings._read_keys(settings._workspace_secrets(wid)), settings._read_keys(settings._global_secrets())
    for name in KEYS:
        if own.get(name):
            return own[name]
    for name in KEYS:
        if shared.get(name):
            return shared[name]
    return None


def status(wid: str) -> dict:
    return {"key": bool(key(wid)), "model": MODEL, "keys": list(KEYS)}


# --------------------------------------------------------------- the session

def _post(url: str, body: dict, api_key: str) -> dict:
    """One HTTPS call to Google. Tests replace it."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            why = json.loads(exc.read() or b"{}").get("error", {}).get("message", "")
        except ValueError:
            why = ""
        raise Refused(f"Google refused the voice session ({exc.code}){': ' + why if why else ''}", exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise Refused(f"Google could not be reached: {getattr(exc, 'reason', exc)}") from None


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clip(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _thread_text(t: dict, last: int = 30) -> str:
    from . import agent
    lines = []
    for m in t["messages"][-last:]:  # a reply signed with the old shared name reads as the agent's own
        who = "Owner" if m["role"] == "user" else agent.named(t["workspace"], m.get("who") or agent.AGENT)
        lines.append(f"[{m['id']}] {who}: {_clip(m.get('text') or '', 1500)}")
    return "\n".join(lines) or "(nothing said yet)"


def _projections(t: dict) -> list[str]:
    return list(dict.fromkeys(p["title"] for p in t.get("projections") or [] if p.get("title")))


def _knowledge(wid: str) -> str:
    items = store.list_knowledge(wid)
    return "\n".join(f"- {k['name']}: {k['summary']}" for k in items if k["name"].endswith(".md")) or "(empty)"


def _history(wid: str) -> str:
    out = [history.recent(wid)]
    digests = sorted((history.place(wid) / "digests").glob("*.md"), reverse=True)[:6]
    out += [f"### {p.stem}\n{_clip(p.read_text(encoding='utf-8'), 1200)}" for p in digests]
    return "\n\n".join(out)


def follow(t: dict) -> list[dict]:
    """The work this thread started elsewhere (Zero's agent starts threads in the projects, `started`), each as the
    voice follows it: whose it is, by its agent's name, how it is going, and its agent's last reply."""
    from . import agent
    names, out = {w["id"]: w["name"] for w in store.workspaces()}, []
    for link in (t.get("started") or [])[-FOLLOWED:]:
        try:
            x = store.get_thread(link["workspace"], link["id"])
        except KeyError:
            continue  # deleted since
        if x.get("archived"):
            continue
        last = next((m for m in reversed(x["messages"]) if m["role"] == "agent"), None)
        state = "working" if agent.running(x) else "waiting" if x.get("needs_you") else "done" if last else "working"
        out.append({"key": f"{link['workspace']}/{x['id']}", "project": names.get(link["workspace"], link["workspace"]),
                    "agent": agent.who(x), "title": x["title"], "state": state, "why": x.get("why") or "",
                    "told": link.get("told") or "", "unread": bool(x.get("unread")),
                    "last": last["id"] if last else 0, "text": _clip(last.get("text") or "", FOLLOW_MAX) if last else ""})
    return out


def language(wid: str, t: dict) -> str:
    """The language the voice speaks, French or English and no other: the one of the owner's words in the thread;
    in a thread with none yet (started by voice), the one of their last message in the workspace."""
    if not any(m.get("role") == "user" for m in t.get("messages") or []):
        t = next(({"messages": h["messages"]} for h in store.thread_heads(wid)
                  if h["messages"] and h["messages"][-1].get("role") == "user"), t)
    return "FRENCH" if french(t) else "ENGLISH"


def instructions(wid: str, t: dict) -> str:
    """What the voice model knows when the session opens: how to talk, the thread, the knowledge index, the history."""
    from . import agent
    started = "\n".join(f"- {f['agent']} ({f['project']}), \"{f['title']}\": {SAYS[f['state']]}" for f in follow(t))
    return RULES.format(workspace=store.workspace(wid)["name"], language=language(wid, t), agent=agent.who(t), title=t["title"], thread=_thread_text(t),
                        started=started or "(none yet)",
                        projections="\n".join(f"- {p}" for p in _projections(t)) or "(none yet)",
                        knowledge=_knowledge(wid), history=_history(wid))


def _who(t: dict) -> str:
    from . import agent
    return agent.who(t)


def setup(wid: str, t: dict) -> dict:
    """The session's setup, as the Live API takes it. Locked into the token: the page cannot change it."""
    return {
        "model": f"models/{MODEL}",
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE}}}},
        "systemInstruction": {"parts": [{"text": instructions(wid, t)}]},
        "tools": [{"functionDeclarations": tools(_who(t))}],
        "inputAudioTranscription": {},  # the owner's words, where Swim looks for an approval's word
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},  # past 15 minutes of audio
        # sessionResumption is left to the page, which carries the handle when it opens the session again
    }


def open_session(wid: str, tid: str, now: datetime | None = None) -> dict:
    """Mint the token the page opens its Live session with, and make the thread a voice thread."""
    api_key = key(wid)
    if not api_key:
        raise NoKey("Add a Gemini API key, named GEMINI_API_KEY, in Settings → Keys to talk with a thread.")
    t = store.get_thread(wid, tid)
    now = now or datetime.now(timezone.utc)
    token = {"uses": 1, "expireTime": _iso(now + TOKEN_LIFE), "newSessionExpireTime": _iso(now + TOKEN_START),
             "bidiGenerateContentSetup": setup(wid, t)}
    try:  # the body as the API reference has it
        got = _post(f"{API}/v1beta/auth_tokens", {"authToken": token}, api_key)
    except Refused as exc:  # the ephemeral-token guide's example sends the fields bare (docs/VOICE.md)
        if exc.code != 400:
            raise
        got = _post(f"{API}/v1beta/auth_tokens", token, api_key)
    token_name = got.get("name") or (got.get("authToken") or {}).get("name")
    if not token_name:
        raise Refused("Google answered without a token.")
    first = {} if "voice_told" in t else {"voice_told": t["messages"][-1]["id"] if t["messages"] else 0}
    store.update_thread(wid, tid, voice=store.now(), **first)  # from the first session on, Swim knows what the voice told
    return {"token": token_name, "url": SOCKET, "model": MODEL, "expires": token["expireTime"],
            "setup": {"model": f"models/{MODEL}"}}


def resume_session(wid: str, tid: str, handle: str) -> dict:
    """A fresh token to carry the same conversation on (the connection was closed: goAway, the network)."""
    out = open_session(wid, tid)
    out["setup"] = {**out["setup"], "sessionResumption": {"handle": handle}}
    return out


def close_session(wid: str, tid: str) -> dict:
    return store.update_thread(wid, tid, voice=None)


# --------------------------------------------------------------- the tools

def look_up(wid: str, query: str, limit: int = 8) -> list[dict]:
    """The lines of the knowledge base and the history that hold most of the query's words, best first."""
    words = [w for w in re.findall(r"\w{3,}", query.lower())]
    if not words:
        return []
    found = []
    for base, kind in ((store.state_dir(wid) / "knowledge", "knowledge"), (history.place(wid), "history")):
        if not base.is_dir():
            continue
        for p in base.rglob("*.md"):
            rel = p.relative_to(base).as_posix()
            if any(part.startswith(".") for part in p.relative_to(base).parts):
                continue
            try:
                lines = p.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            for i, line in enumerate(lines):
                low = line.lower()
                score = sum(1 for w in words if w in low)
                if score:
                    found.append((score + (0.5 if any(w in rel.lower() for w in words) else 0),
                                  {"where": f"{kind}/{rel}", "line": i + 1, "text": _clip(line, 300)}))
    found.sort(key=lambda f: -f[0])
    return [f for _, f in found[:limit]]


def news(wid: str, tid: str, since: int) -> dict:
    """What the page tells the voice model about: the agent's name and its replies after message `since`, what it
    is doing, the approvals it waits on (each with its word), the projections, and the work it started in other
    projects (`follow`), which the page queues as follow-ups when it comes back (web/voice.js)."""
    from . import agent, permissions
    t = store.get_thread(wid, tid)
    replies = [{"id": m["id"], "text": _clip(m.get("text") or "", REPLY_MAX)}
               for m in t["messages"] if m["id"] > since and m["role"] == "agent"]
    waiting = [{"id": a["id"], "tool": a["tool"], "what": _clip(a.get("what") or "", 300), "word": a.get("word")}
               for a in permissions.pending(t)]
    return {"last": t["messages"][-1]["id"] if t["messages"] else 0, "replies": replies,
            "agent": agent.who(t), "title": t["title"], "follow": follow(t),
            "told": t.get("voice_told"), "unread": bool(t.get("unread")),
            "running": agent.running(t), "activity": t.get("activity") or "", "approvals": waiting,
            "projections": [{"id": p["id"], "title": p.get("title") or "", "url": p.get("url") or ""}
                            for p in t.get("projections") or []]}


def told(wid: str, tid: str, last: int | None = None, follow: dict | None = None) -> dict:
    """What the voice has told the owner, kept on the thread so the queue outlives a session: its own agent's replies
    up to message `last` (`voice_told`), and for each thread followed, how it stood when told (`told` on its link in
    `started`: "<state>:<last reply>"). What a session did not get to say, the next one opens with."""
    with store.lock:
        t = store.get_thread(wid, tid)
        if last is not None:
            t["voice_told"] = max(int(last), 0)
        for link in t.get("started") or []:
            sig = (follow or {}).get(f"{link['workspace']}/{link['id']}")
            if sig:
                link["told"] = str(sig)[:40]
        store.save_thread(t)
    return {"ok": True}


# --------------------------------------------------------------- approvals

def french(t: dict | None) -> bool:
    """Does the owner speak French in this thread? Their last few messages hold more French words than not."""
    text = " ".join(m.get("text") or "" for m in (t or {}).get("messages", []) if m.get("role") == "user")
    words = re.findall(r"[\w']+", text[-600:].lower())
    return sum(w in FRENCH for w in words) * 5 >= len(words) > 0


def word(taken: set[str] | None = None, t: dict | None = None) -> str:
    """A fun word for an approval, not one in use on another of the thread's approvals, in the owner's language."""
    pool = WORDS_FR if french(t) else WORDS
    left = [w for w in pool if w not in (taken or set())] or pool
    return secrets.choice(left)


def _plain(text: str) -> str:
    """Lower case, no accents: French speech is written with or without them."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def said(transcript: str, w: str) -> bool:
    """Did the owner say the word? Their transcript, as Gemini heard it: any case, any punctuation around it."""
    return bool(w) and re.search(rf"(?<![a-z]){re.escape(_plain(w))}[sx]?(?![a-z])", _plain(transcript)) is not None


def heard(wid: str, tid: str, aid: str, transcript: str) -> dict:
    """The voice model passed an approval's id; the page sends what the owner said since the question. The word
    in it is the yes (once). Anything else leaves the approval as a card."""
    from . import permissions
    t = store.get_thread(wid, tid)
    a = next((a for a in permissions.pending(t) if a["id"] == aid), None)
    if a is None:
        return {"decision": "gone", "say": "That approval is no longer waiting."}
    if not a.get("word"):
        return {"decision": "wait", "say": "This approval has no word: it stays on screen for the owner's click."}
    if not said(transcript, a["word"]):
        return {"decision": "wait", "say": f"The owner did not say {a['word']}: the approval stays on screen for later."}
    permissions.answer(wid, tid, aid, "once")
    return {"decision": "allow", "say": f"Allowed: {a['tool']}."}
