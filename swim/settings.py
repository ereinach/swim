"""Global and workspace settings: preferences, connections and keys.

The global admin defines them once, in `$SWIM_HOME`:

    config.json    `preferences` (default permission mode, model and where the model runs)
                   and `connections`
    secrets.json   `keys`: named secrets. Values are never sent back by the API.

A workspace's admin fine-tunes them, in its `.swim/`:

    workspace.json  `permission_mode`, `model` and `model_source` ("" follows the global preference),
                    `connections` and `keys`: the global ones this workspace may use
    secrets.json    keys of its own (git-ignored)

A workspace gets no connection and no key until it is switched on in that workspace.
Zero is the global level: its permission mode and model are the global preferences, never its own.

A key reaches the workspace's agents as an environment variable of the same name.
A connection is an MCP server: agents in the workspace are started with it. A remote one is an
address, and can name a global key, sent to the server as `Authorization: Bearer <value>`. A local
one is a command this computer runs (`npx -y resend-mcp`), and can name keys, passed to it as
environment variables (a workspace's own key of the same name wins). Neither hands its keys to the
agent itself. The catalog (catalog.py) adds the usual ones in a click.
The owner's accounts on outside services (a mailbox, a Slack) follow the same rule, through
Composio: connected once, ticked per workspace. See composio.py.

A model is picked from what the scope has access to: the Claude sign-in of this computer
(a subscription, or a Console login), and `ANTHROPIC_API_KEY` where that key is available.
The source decides who pays: on the sign-in, Swim hides `ANTHROPIC_API_KEY` from the agent
so Claude Code uses the login; on the key, Claude Code bills the key. Keys for other
providers are recognised and listed, but Main runs on Claude Code, which runs Claude models only.
"""
from __future__ import annotations

import os
import re
import secrets
import shlex
import shutil
from pathlib import Path

from . import auth, store

KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
RESERVED = {"PATH", "HOME", "SHELL", "USER", "PWD", "MCP_TOOL_TIMEOUT"}
DEFAULTS = {"permission_mode": "acceptEdits", "model": "", "model_source": "", "quick_keys": "Alt+Space",
            "runner": "claude", "agent_reserve": 30, "auto_at_once": 1, "agent_room": 1000, "onward_turns": 10, "agent_load": 150}  # agent_load: % of the cores above which a turn waits (ram.py)  # onward_turns: turns in a row an agent takes by itself, 0 for none (onward.py)  # agent_room: MB of memory kept free (ram.py)  # auto_at_once: automated turns at a time (waitline.py)  # agent_reserve: % of each window kept for the owner (budget.py)  # what agents run on: an entry of runners.RUNNERS
# The quick bar's keys, as Electron names them (desktop/quick.js): modifiers, then one key. At least one modifier,
# but for a function key alone.
KEYS_RE = re.compile(r"((Command|Control|Alt|Shift|Super)\+){1,4}([A-Z0-9]|F\d{1,2}|Space|Up|Down|Left|Right|Enter|Tab|"
                     r"Backspace|Delete|Escape|Plus|[`\-=\[\]\\;',./])|F\d{1,2}")

LOGIN, API_KEY = "login", "ANTHROPIC_API_KEY"
# The key to the owner's accounts on outside services (composio.py). Swim uses it to open, for each
# thread, a session limited to its workspace's accounts. It is never handed to an agent as a shared key:
# with it, an agent would reach every account.
APPS_KEY = "COMPOSIO_API_KEY"
# Keys Swim uses for itself and never hands to an agent: the apps' key, and the token reports go to GitHub with (reports.py).
PRIVATE = {APPS_KEY, "GITHUB_REPORTS_TOKEN"}
CLAUDE_MODELS = [{"id": "claude-opus-5-5", "name": "Opus 5.5"}, {"id": "claude-sonnet-5-5", "name": "Sonnet 5.5"},
                 {"id": "claude-haiku-5-5", "name": "Haiku 5.5"}, {"id": "claude-fable-5-2", "name": "Fable 5.2"}]
# Keys that give access to models from other providers. Shown so the owner knows they were seen.
OTHER_PROVIDERS = {"OPENAI_API_KEY": "OpenAI", "GEMINI_API_KEY": "Google Gemini", "GOOGLE_API_KEY": "Google Gemini",
                   "MISTRAL_API_KEY": "Mistral", "OPENROUTER_API_KEY": "OpenRouter", "GROQ_API_KEY": "Groq",
                   "XAI_API_KEY": "xAI", "DEEPSEEK_API_KEY": "DeepSeek"}


# ------------------------------------------------------------ preferences

def preferences() -> dict:
    return {**DEFAULTS, **store._load_config().get("preferences", {})}


def set_preferences(permission_mode: str | None = None, model: str | None = None,
                    model_source: str | None = None, quick_keys: str | None = None, runner: str | None = None,
                    agent_reserve: int | None = None, auto_at_once: int | None = None,
                    agent_room: int | None = None, onward_turns: int | None = None,
                    agent_load: int | None = None) -> dict:
    with store.lock:
        cfg = store._load_config()
        prefs = {**DEFAULTS, **cfg.get("preferences", {})}
        if permission_mode is not None:
            if permission_mode not in store.PERMISSION_MODES:
                raise ValueError("unknown permission mode")
            prefs["permission_mode"] = permission_mode
        if model is not None:
            prefs["model"] = model.strip()
        if model_source is not None:
            if model_source not in ("", LOGIN, API_KEY):
                raise ValueError("unknown model source")
            prefs["model_source"] = model_source
        if runner is not None:
            from .runners import RUNNERS
            if runner not in RUNNERS:
                raise ValueError("unknown runner")
            prefs["runner"] = runner
        if agent_reserve is not None:
            if not 0 <= int(agent_reserve) <= 90:
                raise ValueError("the reserve is a share of the window, from 0 to 90 %")
            prefs["agent_reserve"] = int(agent_reserve)
        if auto_at_once is not None:
            if not 0 <= int(auto_at_once) <= 50:
                raise ValueError("automated threads at a time: from 0 (no limit) to 50")
            prefs["auto_at_once"] = int(auto_at_once)
        if agent_load is not None:  # the load, in % of the cores, above which another turn waits (ram.py); 0: never
            if not 0 <= int(agent_load) <= 10_000:
                raise ValueError("the load is a share of the cores in %, 0 for never")
            prefs["agent_load"] = int(agent_load)
        if agent_room is not None:  # MB of memory kept available before another turn starts (ram.py); 0: no queue
            if not 0 <= int(agent_room) <= 1_000_000:
                raise ValueError("the memory kept free is a number of megabytes, 0 for no queue")
            prefs["agent_room"] = int(agent_room)
        if onward_turns is not None:
            if not 0 <= int(onward_turns) <= 100:
                raise ValueError("turns in a row an agent takes by itself: from 0 (none) to 100")
            prefs["onward_turns"] = int(onward_turns)
        if quick_keys is not None:
            if not KEYS_RE.fullmatch(quick_keys):
                raise ValueError("those keys cannot open the quick bar: hold a modifier (⌘, ⌃, ⌥ or ⇧) and press one key")
            prefs["quick_keys"] = quick_keys
        cfg["preferences"] = prefs
        store.write_json(store._config_path(), cfg)
    return prefs


# ------------------------------------------------------------ connections

def connections() -> list[dict]:
    return store._load_config().get("connections", [])


def add_connection(name: str, url: str = "", key: str = "", command: str = "", keys: list[str] | None = None,
                   args: list[str] | None = None, service: str = "") -> dict:
    """A remote MCP server (`url`, with `key` sent as a bearer token), or a local one: `command`, a
    command line this computer runs (or the program, with `args`), with `keys` passed to it as
    environment variables."""
    name, url, key, command = name.strip(), url.strip(), key.strip(), command.strip()
    if not name:
        raise ValueError("a connection needs a name")
    shared = _read_keys(_global_secrets())
    conn = {"id": secrets.token_hex(4), "name": name}
    if command:
        try:
            words = [command, *args] if args is not None else shlex.split(command, posix=os.name != "nt")
        except ValueError:
            words = []
        if not words:
            raise ValueError("a local connection needs the command that starts it, like npx -y resend-mcp")
        keys = [k.strip() for k in keys or [] if k.strip()]
        if any(k not in shared for k in keys):
            raise ValueError("unknown key")
        conn.update(command=words[0], args=words[1:], keys=keys)
    else:
        if not re.match(r"https?://\S+$", url):
            raise ValueError("a connection needs an http or https address, or a command")
        if key and key not in shared:
            raise ValueError("unknown key")
        conn.update(url=url, key=key)
    if service:
        conn["service"] = service
    with store.lock:
        cfg = store._load_config()
        cfg["connections"] = [*cfg.get("connections", []), conn]
        store.write_json(store._config_path(), cfg)
    return conn


def _local(c: dict, values: dict) -> dict:
    """The MCP server entry of a local connection. The command is looked up here, so a window opened
    from the desktop, whose PATH is short, still finds it; its folder goes first on the server's PATH,
    so `npx` finds the `node` installed beside it."""
    found = shutil.which(c["command"])
    command, args = found or c["command"], list(c.get("args", []))
    env = {k: values[k] for k in c.get("keys", []) if k in values}
    if found:
        env["PATH"] = os.pathsep.join([str(Path(found).parent), os.environ.get("PATH", "")])
        if os.name == "nt" and found.lower().endswith((".cmd", ".bat")):  # npx.cmd starts through cmd on Windows
            command, args = "cmd", ["/c", found, *args]
    return {"type": "stdio", "command": command, "args": args, "env": env}


def missing(c: dict, requires: list[str] = ()) -> list[str]:
    """The programs a local connection needs that this computer does not have."""
    return [p for p in [c.get("command", ""), *requires] if p and not shutil.which(p)]


def remove_connection(cid: str) -> None:
    with store.lock:
        cfg = store._load_config()
        cfg["connections"] = [c for c in cfg.get("connections", []) if c["id"] != cid]
        store.write_json(store._config_path(), cfg)


# ------------------------------------------------------------------- keys

def _global_secrets() -> Path:
    return store.home() / "secrets.json"


def _workspace_secrets(wid: str) -> Path:
    return store.state_dir(wid) / "secrets.json"


def _read_keys(path: Path) -> dict:
    return (store.read_json(path) or {}).get("keys", {})


def _write_keys(path: Path, keys: dict) -> None:
    store.write_json(path, {"keys": keys})
    os.chmod(path, 0o600)


def _listing(keys: dict) -> list[dict]:
    """Names only, with the last characters of long values so the owner can tell keys apart."""
    return [{"name": n, "hint": v[-4:] if len(v) >= 12 else ""} for n, v in sorted(keys.items())]


def _key_name(name: str) -> str:
    name = name.strip()
    if not KEY_RE.fullmatch(name) or name in RESERVED or name.startswith("SWIM_"):
        raise ValueError("a key name is capital letters, digits and underscores, like STRIPE_API_KEY")
    return name


def _set(path: Path, name: str, value: str | None) -> None:
    name = _key_name(name)
    with store.lock:
        keys = _read_keys(path)
        if value is None:
            keys.pop(name, None)
        elif not value.strip():
            raise ValueError("a key needs a value")
        else:
            keys[name] = value.strip()
        _write_keys(path, keys)


def keys() -> list[dict]:
    return _listing(_read_keys(_global_secrets()))


def global_values() -> dict:
    """The global keys with their values, for Swim's own calls (never sent to a page)."""
    return _read_keys(_global_secrets())


def set_key(name: str, value: str | None) -> list[dict]:
    """Save a global key, or remove it with `value=None`."""
    _set(_global_secrets(), name, value)
    return keys()


def workspace_keys(wid: str) -> list[dict]:
    return _listing(_read_keys(_workspace_secrets(wid)))


def set_workspace_key(wid: str, name: str, value: str | None) -> list[dict]:
    """Save a key that only this workspace has, or remove it with `value=None`."""
    ignore = store.state_dir(wid) / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if "secrets.json" not in text.split():  # never commit values to the state repo
        ignore.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "secrets.json\n", encoding="utf-8")
        store.commit(wid, "Ignore workspace keys")
    _set(_workspace_secrets(wid), name, value)
    return workspace_keys(wid)


def key(ws: dict, name: str) -> str:
    """A key's value as this workspace has it, for Swim's own calls: its own, or the global one ticked for it. "" when none."""
    own = _read_keys(_workspace_secrets(ws["id"]))
    return own.get(name) or (_read_keys(_global_secrets()).get(name, "") if name in ws.get("keys", []) or ws["id"] == "zero" else "")


# ----------------------------------------------------------------- models

def _login_label(login: dict) -> str:
    if login.get("method") == "claude.ai":
        plan = (login.get("plan") or "").strip()
        label = f"Claude {plan.capitalize()} subscription" if plan else "Claude subscription"
    elif login.get("method"):
        label = "Claude Console sign-in"
    else:
        label = "Claude sign-in"
    return label + (" (signed out)" if login.get("status") == "signed_out" else "")


def model_sources(ws: dict | None = None) -> dict:
    """The models the owner can pick in Settings (`ws=None`) or in one workspace's Preferences.

    `sources` are what Main can run on, each with its models. `other` names keys for other
    providers that are within reach but that Claude Code cannot use.
    """
    shared = _read_keys(_global_secrets())
    if ws is None:
        reach = {n: "shared" for n in shared}
    else:
        reach = {n: "shared" for n in ws.get("keys", []) if n in shared}
        reach.update({n: "this workspace" for n in _read_keys(_workspace_secrets(ws["id"]))})
    sources = [{"id": LOGIN, "name": _login_label(auth.state()), "models": CLAUDE_MODELS}]
    if API_KEY in reach:
        value = _read_keys(_workspace_secrets(ws["id"])).get(API_KEY) if reach[API_KEY] == "this workspace" else shared[API_KEY]
        hint = f", ends in {value[-4:]}" if len(value) >= 12 else ""
        sources.append({"id": API_KEY, "name": f"Anthropic API key ({reach[API_KEY]}{hint})", "models": CLAUDE_MODELS})
    other = sorted({(OTHER_PROVIDERS[n], n) for n in reach if n in OTHER_PROVIDERS})
    return {"sources": sources, "other": [{"provider": p, "key": k} for p, k in other]}


# -------------------------------------------------------------- effective

def public() -> dict:
    """What both admin pages show. No key value leaves the server."""
    conns = [{**c, "missing": missing(c)} if c.get("command") else c for c in connections()]
    return {"preferences": preferences(), "connections": conns, "keys": keys()}


def runner(ws: dict) -> str:
    """What this workspace's agents run on (runners.RUNNERS): its own pick, else Zero's; Zero's is the global one."""
    ws = store.inherited(ws)
    own = "" if ws["id"] == "zero" else ws.get("runner") or ""
    return own or preferences().get("runner") or "claude"


def effective(ws: dict) -> dict:
    """What an agent of this workspace runs with: global settings, fine-tuned by the workspace."""
    ws = store.inherited(ws)  # a project runs with what the workspace it is in has
    prefs, shared = preferences(), _read_keys(_global_secrets())
    env = {n: shared[n] for n in ws.get("keys") or [] if n in shared and n not in PRIVATE}
    own = _read_keys(_workspace_secrets(ws.get("under") or ws["id"]))
    env.update(own)  # the workspace's own keys win
    mcp, on = {}, set(ws.get("connections") or [])
    for c in connections():
        if c["id"] not in on:
            continue
        name = re.sub(r"[^a-z0-9]+", "_", c["name"].lower()).strip("_") or c["id"]
        if name == "swim" or name in mcp:
            name = f"{name}_{c['id']}"
        if c.get("command"):
            mcp[name] = _local(c, {**shared, **own})
            continue
        mcp[name] = {"type": "http", "url": c["url"]}
        if c.get("key") in {**shared, **own}:
            mcp[name]["headers"] = {"Authorization": f"Bearer {({**shared, **own})[c['key']]}"}
    if ws["id"] == "zero":  # Zero's preferences are the global ones: Settings is Zero's Preferences
        ws = {**ws, "permission_mode": "", "model": "", "model_source": ""}
    mine = bool(ws.get("model") or ws.get("model_source"))
    model, source = (ws.get("model", ""), ws.get("model_source", "")) if mine else (prefs["model"], prefs["model_source"])
    # On the sign-in, hide the API key so Claude Code uses the login and the key is not billed.
    # On the key, the key must be within reach here; without it Claude Code falls back to its login.
    unset = [API_KEY] if source == LOGIN else []
    if source == LOGIN:
        env.pop(API_KEY, None)
    from . import shellkeys  # a key that can spend is its server's alone: never in the shell
    env, gone, held = shellkeys.sift(env)
    return {"permission_mode": ws.get("permission_mode") or prefs["permission_mode"],
            "model": model, "env": env, "mcp": mcp, "unset": unset + gone, **({"held": held} if held else {})}
