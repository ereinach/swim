"""Agents: the specialists the owner hires. Each one is a folder that grows.

    <Zero>/.swim/agents/<id>/        a general agent, usable in every workspace
    <folder>/.swim/agents/<id>/      a workspace agent, which works only there
        agent.md                       who it is: name, description, model, then its brief
        cheatsheet.md                  one page it writes for itself, read on every turn
        brief.md                       in a workspace's folder for a general agent: its brief adapted to that project
        scratchpad.md, journal.md      its observations, and what it did turn by turn (hire.py)
        skills/<id>/SKILL.md           its integrated skills: its own copies, which it edits
        notes/                         feedback it was given, examples of good work, preferences
    <Zero or folder>/.swim/skills/<id>/   the library: skills any agent may read and adopt

What makes an agent more than Main with skills is that it learns. It asks the owner for feedback,
writes down what it hears, and edits its own skills and cheatsheet, so the next piece of work
starts from what the last one taught. Everything it changes in its folder is committed at the end
of the turn (`.swim/` is a git repository), listed on its reply, and can be undone.

A general agent works for several projects, so what it learns is split. Craft and the owner's
preferences go to its own folder. What is about one project stays in that project, in
`<folder>/.swim/agents/<id>/` (a cheatsheet and notes, no agent.md), and goes nowhere else.

A workspace hires a general agent from Zero as it is, or adapted: then the agent rewrites its brief for
the project into `brief.md` there, which it reads instead of its own. It stays one agent: its skills,
cheatsheet and habits (kept in Zero, habits.py) are the same in every workspace that hired it.

A workspace agent wins over a general one of the same id. Main is not an agent of this kind.
Standard library only.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import lessons, store

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
RESERVED = {"main", "you", "zero", "swim", "import", "upload"}
SCOPES = ("global", "workspace")
FETCH_MAX = 20 * 1024 * 1024  # bytes read from a URL, or unpacked from an archive
FILES_MAX = 500  # files in one archive
GITHUB_MAX = 80  # files fetched from one GitHub folder
SHEET_MAX = 8000  # characters of a cheatsheet written into the instructions
LISTED = 40  # notes and library skills named in the instructions
_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)(.*)\Z", re.S)


# ------------------------------------------------------------------- files

def _id(name: str) -> str:
    aid = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:63].strip("-")
    if not ID_RE.fullmatch(aid):
        raise ValueError("a name needs a letter or a digit")
    return aid


def _known(aid: str) -> str:
    if not ID_RE.fullmatch(aid or ""):
        raise KeyError(aid)
    return aid


def _root(scope: str, wid: str) -> Path:
    """The `.swim/` that holds a scope's agents and library: Zero's for "global"."""
    return store.state_dir("zero" if scope == "global" else wid)


def _scopes(wid: str) -> tuple[str, ...]:
    """Where to look, the nearest first. Zero's own agents are the general ones."""
    return ("global",) if wid == "zero" else ("workspace", "global")


def _scope(scope: str, wid: str) -> str:
    if scope not in SCOPES:
        raise ValueError("scope is global or workspace")
    store.workspace(wid)  # KeyError if there is no such workspace
    return "global" if wid == "zero" else scope


def parse(text: str) -> tuple[dict, str]:
    """A markdown file as (the fields of its header, its body). The header is the `---` block of
    `key: value` lines that Claude Code's agents and skills also start with."""
    m = _FRONT.match(text.lstrip("﻿"))
    if not m:
        return {}, text.strip()
    meta, key = {}, None
    for line in m.group(1).splitlines():
        k, sep, v = line.partition(":")
        if sep and re.fullmatch(r"[A-Za-z][\w-]*", k):
            key, v = k.lower(), v.strip()
            meta[key] = "" if v in (">", "|", ">-", "|-") else v.strip("\"'") if v[:1] in "\"'" else v
        elif key and line[:1] in " \t" and line.strip():  # a value that runs over several lines
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta, m.group(2).strip()


def _value(v: str) -> str:
    v = " ".join(str(v).split())
    return json.dumps(v, ensure_ascii=False) if re.search(r": |^[\[{&*!|>'\"%@`#-]| #", v) else v


def render(meta: dict, body: str) -> str:
    head = "\n".join(f"{k}: {_value(v)}" for k, v in meta.items() if str(v).strip())
    return f"---\n{head}\n---\n\n{body.strip()}\n"


def _text(path: Path, limit: int = 0) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    return text if not limit or len(text) <= limit else text[:limit] + f"\n\n(cut here: the rest is in {path})"


def _files(folder: Path) -> list[dict]:
    """The files under a folder, by path from it."""
    if not folder.is_dir():
        return []
    return [{"name": p.relative_to(folder).as_posix(), "size": p.stat().st_size}
            for p in sorted(folder.rglob("*")) if p.is_file() and not p.name.startswith(".")]


# ------------------------------------------------------------------ skills

def _skill(folder: Path) -> dict:
    meta, body = parse(_text(folder / "SKILL.md"))
    first = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
    source = store.read_json(folder / ".source.json") or {}
    return {"id": folder.name, "name": meta.get("name") or folder.name, "description": meta.get("description") or first[:200],
            "source": source.get("url", ""), "added": source.get("added", ""), "update": bool(source.get("update")), "files": len(_files(folder)),
            "path": str(folder / "SKILL.md"), "tags": skill_tags(folder, meta, source.get("url", ""))}


def tag_list(raw) -> list[str]:
    """Tags as written (a list, or a line `a, b` or `[a, b]`), each one lowercase and plain, once, in order."""
    items = raw if isinstance(raw, list) else str(raw or "").strip("[]").split(",")
    out = []
    for t in items:
        t = re.sub(r"[^\w -]", "", str(t).strip().strip("\"'").lower()).strip()
        if t and t not in out:
            out.append(t[:30])
    return out


def path_tags(path: str) -> list[str]:
    """The tag a skill's place in its repo gives: `legal/skills/brief` is `legal`; `skills/pdf` gives none."""
    parts = [p for p in path.split("/") if p]
    i = len(parts) - 2
    return tag_list([parts[i - 1]]) if i >= 1 and parts[i] == "skills" and parts[i - 1] != "plugins" else []


def skill_tags(folder: Path, meta: dict, url: str = "") -> list[str]:
    """A skill's tags: the owner's (`.tags.json`, which a sync leaves alone), its own header's `tags:`, then its place in the repo it came from."""
    page = _page(url) if url else None
    return tag_list((store.read_json(folder / ".tags.json") or []) + tag_list(meta.get("tags")) + (path_tags(page[4]) if page else []))


def set_tags(wid: str, sid: str, tags, scope: str = "workspace") -> dict:
    """The owner's tags on a library skill; the ones the skill brings itself stay."""
    folder = _skills_dir(wid, "", scope) / _known(sid)
    if not (folder / "SKILL.md").is_file():
        raise ValueError("no such skill")
    store.write_json(folder / ".tags.json", tag_list(tags))
    return _skill(folder)


def skills(folder: Path) -> list[dict]:
    """The skills in a `skills/` folder: every folder there that holds a SKILL.md."""
    if not folder.is_dir():
        return []
    return [_skill(p) for p in sorted(folder.iterdir()) if (p / "SKILL.md").is_file()]


def _on(wid: str, scope: str, kind: str, xid: str) -> bool:
    """Whether a general agent or skill is switched on in this workspace (its Preferences)."""
    on = store.general(wid)
    return scope != "global" or on is None or f"{kind}:{xid}" in on


def library(wid: str) -> list[dict]:
    """The skills any agent of this workspace may read: the workspace's own, then the general ones it has on."""
    out, seen = [], set()
    for scope in _scopes(wid):
        for s in skills(_root(scope, wid) / "skills"):
            if s["id"] not in seen and _on(wid, scope, "skill", s["id"]):
                seen.add(s["id"])
                out.append({**s, "scope": scope})
    return out


def _lib_roots(wid: str, a: dict) -> list[Path]:
    """The libraries an agent's skills are found in, the nearest first: a general agent's in Zero's, a workspace agent's
    in its workspace's, then Zero's. Ticks do not count: an agent's skills are its own wherever it is hired."""
    return [_root(s, wid) / "skills" for s in (("global",) if a["scope"] == "global" else ("workspace", "global"))]


def _ids(a: dict) -> list[str]:
    """The ids on the `skills:` line of an agent's `agent.md`, in order."""
    return [x for x in tag_list(parse(_text(a["dir"] / "agent.md"))[0].get("skills")) if ID_RE.fullmatch(x)]


def mine(wid: str, a: dict) -> list[dict]:
    """An agent's skills: the library skills its `skills:` line names, found where `_lib_roots` says. One that is
    gone from the library is left out (its id stays on the line, for when it comes back)."""
    out, roots = [], _lib_roots(wid, a)
    for sid in _ids(a):
        found = next((r / sid for r in roots if (r / sid / "SKILL.md").is_file()), None)
        if found:
            out.append({**_skill(found), "scope": "global" if _is_under(found, "zero") else "workspace"})
    return out


def _set_ids(a: dict, ids: list[str]) -> None:
    """Write an agent's list of skills on the `skills:` line of its `agent.md`."""
    meta, body = parse(_text(a["dir"] / "agent.md"))
    meta.setdefault("name", a["name"])
    meta["skills"] = ", ".join(dict.fromkeys(ids))
    (a["dir"] / "agent.md").write_text(render(meta, body), encoding="utf-8")


def _shelve(src: Path, into: Path, aid: str) -> str:
    """Put one skill folder in a library, for an agent: the id it has there. The same skill already there is kept
    (nothing copied); another of that id makes this one `<aid>-<id>`."""
    files, sid = folder_files(src), src.name
    for cand in (sid, f"{aid}-{sid}"):
        if not (into / cand).exists():
            if cand != sid:  # its name in its header is its id: two skills of one name would meet in the plugin
                meta, body = parse(files["SKILL.md"].decode("utf-8", errors="replace"))
                files["SKILL.md"] = render({**meta, "name": cand}, body).encode()
            _write(into / cand, files)
            for dot in src.glob(".*.json"):
                shutil.copy2(dot, into / cand / dot.name)
            return cand
        if digest(folder_files(into / cand)) == digest(files):
            return cand
    raise ValueError(f"the library already has two other skills named {sid} and {aid}-{sid}")


def absorb(folder: Path, into: Path) -> list[str]:
    """Move the skills an agent kept in its own folder (`skills/`, as agents did before the library held them all, and as
    a bundled or imported agent comes) into a library, and name them on its `skills:` line. The ids it got."""
    own = folder / "skills"
    got = [_shelve(p, into, folder.name) for p in sorted(own.iterdir()) if (p / "SKILL.md").is_file()] if own.is_dir() else []
    if own.is_dir():
        if got:
            a = {"dir": folder, "name": folder.name}
            _set_ids(a, [*tag_list(parse(_text(folder / "agent.md"))[0].get("skills")), *got])
        shutil.rmtree(own)
    return got


def migrate() -> list[str]:
    """Once, at start: every agent that still keeps skills in its own folder gives them to its library (`absorb`)."""
    moved = []
    homes = [("zero", "global")] + [(w["id"], "workspace") for w in store.workspaces() if w["id"] != "zero"]
    for wid, scope in homes:
        try:
            base = _root(scope, wid)
        except KeyError:
            continue
        changed = []
        for folder in sorted((base / "agents").glob("*/skills")):
            if (folder.parent / "agent.md").is_file() and absorb(folder.parent, base / "skills"):
                changed.append(folder.parent.name)
        if changed:
            store.commit(wid, "Skills of " + ", ".join(changed) + " moved into the library")
            moved += changed
    return moved


def reach(wid: str) -> list[dict]:
    """Every skill an agent of this workspace may call: the library it has on, then its specialists' own (`mine`),
    each id once."""
    out, seen = [], set()
    for s in [*library(wid), *(x for a in _all(wid) for x in mine(wid, a))]:
        if s["id"] not in seen:
            seen.add(s["id"])
            out.append(s)
    return out


def users(wid: str) -> dict[str, list[str]]:
    """Which agents of this workspace use each library skill, by the path of its SKILL.md: their names."""
    out: dict[str, list[str]] = {}
    for a in _all(wid):
        for s in mine(wid, a):
            out.setdefault(s["path"], []).append(a["name"])
    return out


EXTRAS = {  # skills installed on request, after Swim: `swim install <id>`, kept in `$SWIM_HOME/extras/<id>/`
    "avalanche": "https://github.com/avalanche-run/avalanche/tree/main/skills/avalanche",
}


def extras_dir() -> Path:
    return store.home() / "extras"


def builtin() -> dict[str, Path]:
    """The skills every run of every workspace gets beside the library, by id: `a2ui`, how to draw a surface
    (surfaces.py), and each extra the owner installed (`swim install avalanche`, how to build a workflow). Not listed in
    the library and never ticked; a skill of the library with the same id is read instead."""
    from . import surfaces  # imported here: surfaces.py is not standard library only
    root = extras_dir()
    out = {p.name: p for p in sorted(root.iterdir()) if (p / "SKILL.md").is_file()} if root.is_dir() else {}
    home = surfaces.skill()
    return {**out, home.name: home} if home else out


def install_extra(xid: str) -> Path:
    """Fetch an extra skill whole from its repo into `$SWIM_HOME/extras/<id>/`, kept in step daily (skillsync.py).
    Raises ValueError when it is unknown or cannot be fetched whole."""
    url = EXTRAS.get(xid)
    if not url:
        raise ValueError(f"no extra named {xid!r}; there are: {', '.join(EXTRAS)}")
    owner, repo, _, ref, path = _page(url)
    whole = _folder(owner, repo, ref, path)
    if not whole:
        raise ValueError(f"GitHub did not give {url} whole (it allows few calls an hour): try again later")
    files = _adapt(_unzip(whole))
    folder = extras_dir() / xid
    with store.lock:
        if folder.exists():
            shutil.rmtree(folder)
        _write(folder, files)
    store.write_json(folder / ".source.json", {"url": url, "added": store.now(), "hash": digest(files)})
    return folder


def workflows() -> str:
    """What every agent is told about building a workflow: with Avalanche, by its skill once installed; else to offer it."""
    skill = extras_dir() / "avalanche" / "SKILL.md"
    if not skill.is_file():
        return """
## Workflows
When the owner wants to build or change a workflow (a process that must run the same way each time: fixed steps, checks, approvals, agent steps inside them), Avalanche, an open-source Python runtime for such workflows, is the way, and it is not installed here. Offer it: the owner runs `uv run swim install avalanche` once, from Swim's folder, and every agent then gets its skill. For one question to one model, or a one-off task, no workflow: just do it.
"""
    return f"""
## Workflows
When the owner wants to build or change a workflow (a process that must run the same way each time: fixed steps, checks, approvals, agent steps inside them), build it with Avalanche, an open-source Python runtime for such workflows. Use the `avalanche` skill first (`/avalanche`; if it is not among your skills, read `{skill}` and the references it points to). It goes in the project with `uv add 'avalanche-ai[agents]'`, or `uvx avalanche-ai@latest init` in an empty folder, which also copies the skill to `.agent/skills/`: Swim already gives it to you. For one question to one model, or a one-off task, no workflow: just do it.
"""


BUNDLED = Path(__file__).parent / "bundled" / "skills"


def seed_bundled() -> list[str]:
    """Skills Swim ships with (swim/bundled/), copied into Zero's library once each. A skill the owner removed is not
    brought back (`seeded.json` remembers what was offered), and one already there is left as it is."""
    if not BUNDLED.is_dir():
        return []
    into = _root("global", "zero") / "skills"
    mark = _root("global", "zero") / "runs" / "seeded-skills.json"
    done, added = set(store.read_json(mark) or []), []
    for src in sorted(p for p in BUNDLED.iterdir() if (p / "SKILL.md").is_file()):
        if src.name in done:
            continue
        done.add(src.name)
        if not (into / src.name).exists():
            shutil.copytree(src, into / src.name)
            up = (store.read_json(BUNDLED.parent / "upstream.json") or {}).get("skills", "").format(id=src.name)
            store.write_json(into / src.name / ".source.json",
                             {"url": up, "added": store.now(), "hash": digest(folder_files(into / src.name))})  # kept in step: skillsync.py
            added.append(src.name)
    if added or not mark.exists():
        store.write_json(mark, sorted(done))
    if added:
        store.commit("zero", "Add bundled skills: " + ", ".join(added))
    return added


BUNDLED_AGENTS = BUNDLED.parent / "agents"


def seed_agents() -> list[str]:
    """Specialists Swim ships with (swim/bundled/agents/), made general agents of Zero once each, for any workspace to
    hire. One the owner removed is not brought back (`seeded-agents.json`), and one already there is left as it is."""
    if not BUNDLED_AGENTS.is_dir():
        return []
    into = _root("global", "zero") / "agents"
    mark = _root("global", "zero") / "runs" / "seeded-agents.json"
    done, added = set(store.read_json(mark) or []), []
    for src in sorted(p for p in BUNDLED_AGENTS.iterdir() if (p / "agent.md").is_file()):
        if src.name in done:
            continue
        done.add(src.name)
        if not (into / src.name).exists():
            shutil.copytree(src, into / src.name)
            (into / src.name / "notes").mkdir(exist_ok=True)
            absorb(into / src.name, _root("global", "zero") / "skills")  # its skills go to the library, on its list
            added.append(src.name)
    if added or not mark.exists():
        store.write_json(mark, sorted(done))
    if added:
        store.commit("zero", "Add bundled agents: " + ", ".join(added))
    return added


PLUGIN = "swim"  # the library's skills reach Claude Code as a plugin of this name: `/swim:<id>`, or `/<id>`
STANDARDS = (Path(".agents") / "skills", Path(".agent") / "skills")  # where a project keeps its skills for every agent (Codex, Antigravity, VS Code, `npx skills`; `.agent/` is where a package's `init`, Avalanche's, copies them)
STANDARD = STANDARDS[0]


def project_skills(cwd: Path | str | None) -> dict[str, Path]:
    """The skills a project keeps in the standard places, `.agents/skills/` and `.agent/skills/`, in the folder an agent works in and each one
    above it up to the repository's root (the nearest wins), by id. Claude Code reads only `.claude/skills/`, so Swim gives
    it these through its plugin; Codex reads them itself. A skill `.claude/skills/` holds too is left to Claude Code."""
    if not cwd:
        return {}
    here, out = Path(cwd), {}
    for d in [here, *here.parents]:
        for std in STANDARDS:
            for p in sorted((d / std).glob("*/SKILL.md")) if (d / std).is_dir() else []:
                if p.parent.name not in out and not (here / ".claude" / "skills" / p.parent.name / "SKILL.md").is_file():
                    out[p.parent.name] = p.parent
        if (d / ".git").exists():  # the repository's root (a worktree's is a file)
            break
    return out


def plugin(wid: str, cwd: Path | str | None = None) -> Path | None:
    """The library of a workspace as a Claude Code plugin, loaded by each run (`--plugin-dir`), so that its skills are
    real skills: the owner calls one with `/<id>`, the agent with its Skill tool. The specialists' own skills too
    (`reach`), ticked or not. With them, Swim's own skills and the
    project's in `.agents/skills/` (`project_skills`, from `cwd`, the folder the run works in): the project's win, then
    the library's. Each skill is linked, not copied (copied where links are refused); the folder is made again only when
    what it holds changes. Kept in Zero's runs: one per workspace, or one per working folder that has skills of its own."""
    ours = project_skills(cwd)
    lib = {**builtin(), **{s["id"]: Path(s["path"]).parent for s in reach(wid)}, **ours}
    if not lib:
        return None
    home = store.state_dir("zero") / "runs" / "skills" / re.sub(r"[^\w-]", "", wid)
    if ours:  # two threads at once never remake each other's folder
        home = home / "at" / hashlib.sha1(str(Path(cwd).resolve()).encode()).hexdigest()[:12]
    home = home / PLUGIN
    made = {k: str(v) for k, v in sorted(lib.items())}  # what the folder was made from
    if store.read_json(home / "made.json") == made and all((home / "skills" / k / "SKILL.md").is_file() for k in lib):
        return home
    shutil.rmtree(home, ignore_errors=True)
    (home / "skills").mkdir(parents=True)
    for sid, src in lib.items():
        try:
            (home / "skills" / sid).symlink_to(src, target_is_directory=True)
        except OSError:  # Windows without the right to link
            shutil.copytree(src, home / "skills" / sid)
    (home / ".claude-plugin").mkdir()
    (home / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": PLUGIN, "version": "1.0.0", "description": "Swim's skills library"}), encoding="utf-8")
    (home / "made.json").write_text(json.dumps(made), encoding="utf-8")
    return home


SLASH = re.compile(r"(?<![^\s(])/([A-Za-z0-9][\w.-]*)(?=[\s,.;:!?)]|$)")


def called(wid: str, text: str, cwd: Path | str | None = None) -> list[dict]:
    """The skills a message calls by `/<id>`, in order: Swim's own, the library's and the project's in `.agents/skills/`
    (from `cwd`), as `plugin` gives them. A `/word` that names no skill stays plain text."""
    lib = {**{k: _skill(p) for k, p in builtin().items()}, **{s["id"]: s for s in reach(wid)},
           **{k: _skill(p) for k, p in project_skills(cwd).items()}}
    out = []
    for m in SLASH.finditer(text or ""):
        s = lib.get(m.group(1))
        if s and s not in out:
            out.append(s)
    return out


def _claude_skills() -> Path:
    return Path.home() / ".claude" / "skills"  # the owner's own Claude Code skills


def _skill_roots(wid: str) -> list[Path]:
    """Where a skill the owner may read can be: the libraries, the agents' folders, their Claude Code skills."""
    return ([p for s in _scopes(wid) for p in (_root(s, wid) / "skills", _root(s, wid) / "agents")] + [_claude_skills()]
            + [p.parent for p in builtin().values()])


def used(wid: str, aid: str, tool: str, inp: dict, cwd: Path | str | None = None) -> dict | None:
    """Is this tool call the agent using a skill? Which one, as the owner is shown it: `{"id", "name", "path"}`, the path
    of its SKILL.md, or empty for a skill Swim cannot point to (a plugin's). The Skill tool, or a SKILL.md read."""
    if tool == "Skill":
        called = str(inp.get("skill") or inp.get("command") or "").strip().lstrip("/")
        if not called:
            return None
        plugin_, _, sid = called.rpartition(":")
        found = None
        if plugin_ in ("", PLUGIN):
            own = mine(wid, get(wid, aid)) if aid else []
            found = next((x for x in [*own, *reach(wid)] if x["id"] == sid), None)
            if not found and sid in (here := project_skills(cwd)):  # the project's, in .agents/skills/
                found = _skill(here[sid])
            if not found and sid in (own := builtin()):
                found = _skill(own[sid])
            if not found and not plugin_ and (_claude_skills() / sid / "SKILL.md").is_file():
                found = _skill(_claude_skills() / sid)
        return {"id": called, "name": found["name"] if found else sid, "path": found["path"] if found else ""}
    path = str(inp.get("file_path") or "")
    if tool == "Read" and Path(path).name == "SKILL.md" and Path(path).is_file():
        s = _skill(Path(path).parent)
        return {"id": s["id"], "name": s["name"], "path": s["path"]}
    return None


def skill_text(wid: str, path: str) -> str:
    """A SKILL.md a reply used, for the owner to read; only one under where skills are kept."""
    p = Path(path).resolve()
    folder = Path(store.workspace(wid)["path"]).resolve()  # or a project's own, in .agents/skills/ (a thread's copy too)
    mine = folder in p.parents and any(p.parent.parent.name == std.name and p.parent.parent.parent.name == std.parent.name for std in STANDARDS)
    if p.name != "SKILL.md" or not p.is_file() or not (mine or any(r.resolve() in p.parents for r in _skill_roots(wid) if r.exists())):
        raise KeyError(path)
    return _text(p)


def _unzip(data: bytes) -> dict[str, bytes]:
    """An archive's files by path, without the one folder that may wrap them all."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("this is not a zip archive")
    out, size = {}, 0
    for info in z.infolist():
        parts = [p for p in info.filename.replace("\\", "/").split("/") if p]
        if info.is_dir() or not parts or "__MACOSX" in parts or parts[-1] == ".DS_Store":
            continue
        if ".." in parts or ".git" in parts or info.filename.startswith("/"):
            raise ValueError("the archive holds a path that is not allowed")
        size += info.file_size
        if size > FETCH_MAX or len(out) >= FILES_MAX:
            raise ValueError("the archive is too large")
        out["/".join(parts)] = z.read(info)
    tops = {name.split("/")[0] for name in out}
    if len(tops) == 1 and all("/" in name for name in out):  # everything sits in one folder
        out = {name.split("/", 1)[1]: body for name, body in out.items()}
    return out


def _unpack(filename: str, data: bytes, main: str) -> dict[str, bytes]:
    """What was uploaded or fetched, as the files of one folder. A lone markdown file becomes `main`."""
    if data[:4] == b"PK\x03\x04" or filename.lower().endswith(".zip"):
        files = _unzip(data)
        found = next((n for n in files if n.lower() == main.lower()), None)
        if not found:
            raise ValueError(f"the archive has no {main}")
        files[main] = files.pop(found)
        return files
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("give a markdown file, or a zip archive of the folder")
    return {main: data}


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for name, body in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)


_CONNECTORS = re.compile(r"^> If you see unfamiliar placeholders.*\(\.\./\.\./CONNECTORS\.md\)\.$", re.M)
_CONNECTORS_NOTE = ("> `~~category` placeholders (calendar, chat, cloud storage, CLM, email, e-signature…) stand for whatever tool of "
                    "that kind is connected. When none is, ask the owner to upload or paste the document instead.")


def _adapt(files: dict[str, bytes]) -> dict[str, bytes]:
    """A skill taken from a repo, made to stand alone: Anthropic's plugins point to a CONNECTORS.md two folders up, which a
    skill of the library does not have. Always applied, so a copy and the same copy fetched again hash alike (see `digest`)."""
    body = files.get("SKILL.md")
    if body is not None:
        files = {**files, "SKILL.md": _CONNECTORS.sub(lambda _: _CONNECTORS_NOTE, body.decode("utf-8", errors="replace")).encode("utf-8")}
    return files


def digest(files: dict[str, bytes]) -> str:
    """One hash for a skill's files (names and bytes, dot files left out): what tells a skill changed, here or upstream."""
    h = hashlib.sha256()
    for name in sorted(n for n in files if not any(p.startswith(".") for p in n.split("/"))):
        h.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    return h.hexdigest()


def folder_files(folder: Path) -> dict[str, bytes]:
    """The files of a skill's folder by relative path, as `_unpack` gives them (dot files out)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file() and not any(x.startswith(".") for x in p.relative_to(folder).parts)}


def add_skill(into: Path, filename: str, data: bytes, url: str = "") -> dict:
    """Put a skill in a `skills/` folder, from a SKILL.md or a zip of its folder. One of the same
    name is replaced."""
    files = _adapt(_unpack(filename, data, "SKILL.md"))
    meta, _ = parse(files["SKILL.md"].decode("utf-8", errors="replace"))
    stem = Path(filename).stem
    sid = _id(meta.get("name") or ("skill" if stem.lower() in ("skill", "") else stem))
    with store.lock:
        folder = into / sid
        if folder.exists():
            shutil.rmtree(folder)
        _write(folder, files)
        if url:
            store.write_json(folder / ".source.json", {"url": url, "added": store.now(), "hash": digest(files)})
    return _skill(folder)


_GITHUB = re.compile(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/(blob|tree)/([^/]+)(?:/(.*?))?)?/?")


def _page(url: str) -> tuple | None:
    """A GitHub page's (owner, repo, blob or tree, ref, path), or None for any other address."""
    m = _GITHUB.fullmatch(url.split("?")[0].split("#")[0])
    return m and (m.group(1), m.group(2), m.group(3) or "tree", m.group(4) or "", (m.group(5) or "").strip("/"))


def _raw(url: str) -> str:
    """Where a GitHub page's file is served as plain text. A folder's page gives its SKILL.md."""
    page = _page(url)
    if not page:
        return url
    owner, repo, kind, ref, path = page
    if kind != "blob":
        path = f"{path}/SKILL.md".lstrip("/")
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref or 'HEAD'}/{path}"


def _get(url: str) -> bytes:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "swim"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read(FETCH_MAX + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError(f"could not fetch {url}: {getattr(exc, 'reason', exc)}")
    if len(data) > FETCH_MAX:
        raise ValueError("the file is too large")
    return data


def _folder(owner: str, repo: str, ref: str, path: str) -> bytes | None:
    """A skill's whole folder on GitHub, as a zip: a skill often comes with scripts and references.
    None when GitHub will not list it (it allows few such calls an hour), and its SKILL.md is fetched alone."""
    files, todo = {}, [path]
    try:
        while todo:
            at = todo.pop()
            rows = json.loads(_get(f"https://api.github.com/repos/{owner}/{repo}/contents/{at}" + (f"?ref={ref}" if ref else "")))
            if at == path and not any(r["name"].lower() == "skill.md" for r in rows):
                return None
            for r in rows:
                if r["type"] == "dir":
                    todo.append(r["path"])
                elif r["type"] == "file" and r.get("download_url"):
                    if len(files) >= GITHUB_MAX:
                        raise ValueError("too many files")
                    files[r["path"][len(path):].lstrip("/")] = _get(r["download_url"])
    except (ValueError, KeyError, TypeError):
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return buf.getvalue()


def fetch(url: str) -> tuple[str, bytes]:
    """A file from the web, as (a name for it, its bytes). A GitHub folder comes whole, as a zip."""
    url = url.strip()
    if not re.match(r"https?://", url):
        raise ValueError("give an http or https address")
    page = _page(url)
    if page and page[2] == "tree":
        whole = _folder(page[0], page[1], page[3], page[4])
        if whole:
            return (page[4].split("/")[-1] or page[1]) + ".zip", whole
    raw = _raw(url)
    data = _get(raw)
    parts = [p for p in raw.split("?")[0].split("/") if p]
    name = parts[-1]
    if name.lower() == "skill.md" and len(parts) > 1:  # a skill is named after its folder
        name = parts[-2] + ".md"
    return name, data


def _skills_dir(wid: str, aid: str = "", scope: str = "workspace") -> Path:
    """The library an agent's new skills go to (the nearest of `_lib_roots`), or with no agent the library of a scope."""
    return _lib_roots(wid, get(wid, aid))[0] if aid else _root(_scope(scope, wid), wid) / "skills"


def put_skill(wid: str, aid: str, filename: str = "", data: bytes = b"", url: str = "", scope: str = "workspace") -> dict:
    """Add a skill to the library, uploaded or fetched from `url`; with an agent, to the library its skills are in, and
    on its list."""
    into = _skills_dir(wid, aid, scope)
    if url:
        filename, data = fetch(url)
    if not data:
        raise ValueError("give a file or an address")
    s = add_skill(into, filename or "skill.md", data, url.strip())
    if aid:
        a = get(wid, aid)
        _set_ids(a, [*_ids(a), s["id"]])
        if wid != _owner(a, wid):
            store.commit(_owner(a, wid), f"{a['name']} uses skill {s['id']}")
    if not aid and _scope(scope, wid) == "global":
        store.tick_general(wid, f"skill:{s['id']}")  # on where it was added from
    store.commit("zero" if _is_under(into, "zero") else wid, f"Add skill {s['id']}" + (f" for {aid}" if aid else ""))
    return s


def remove_skill(wid: str, aid: str, sid: str, scope: str = "workspace") -> None:
    """Take a skill off an agent's list (it stays in the library), or with no agent remove it from the library."""
    if aid:
        a = get(wid, aid)
        if _known(sid) not in _ids(a):
            raise KeyError(sid)
        _set_ids(a, [x for x in _ids(a) if x != sid])
        store.commit(_owner(a, wid), f"{a['name']} no longer uses skill {sid}")
        return
    folder = _skills_dir(wid, "", scope) / _known(sid)
    if not (folder / "SKILL.md").is_file():
        raise KeyError(sid)
    shutil.rmtree(folder)
    store.commit("zero" if _is_under(folder, "zero") else wid, f"Remove skill {sid}")


def adopt(wid: str, aid: str, sid: str) -> dict:
    """Put a skill of the library on an agent's list. A general agent reads Zero's library: a skill of this workspace's
    own goes there first."""
    src = next((Path(s["path"]).parent for s in library(wid) if s["id"] == sid), None)
    if src is None:
        raise KeyError(sid)
    a = get(wid, aid)
    if sid in _ids(a):
        raise ValueError(f"{a['name']} already uses {sid}")
    roots = _lib_roots(wid, a)
    if not any(r in src.parents for r in roots):
        sid = _shelve(src, roots[0], a["id"])
        store.commit("zero", f"Add skill {sid}, for {a['name']}")
    _set_ids(a, [*_ids(a), sid])
    store.commit(_owner(a, wid), f"{a['name']} uses skill {sid}")
    return next(x for x in mine(wid, a) if x["id"] == sid)


def _is_under(path: Path, wid: str) -> bool:
    return store.state_dir(wid) in path.parents


# ------------------------------------------------------------------ agents

def _load(folder: Path, scope: str) -> dict:
    meta, body = parse(_text(folder / "agent.md"))
    return {"id": folder.name, "name": meta.get("name") or folder.name, "description": meta.get("description", ""),
            "model": meta.get("model", ""), "instructions": body, "scope": scope, "dir": folder}


def _all(wid: str) -> list[dict]:
    out, seen = [], set()
    for scope in _scopes(wid):
        home = _root(scope, wid) / "agents"
        for p in sorted(home.iterdir()) if home.is_dir() else []:
            if p.name not in seen and (p / "agent.md").is_file() and _on(wid, scope, "agent", p.name):
                seen.add(p.name)
                out.append(_load(p, scope))
    return sorted(out, key=lambda a: a["name"].lower())


def get(wid: str, aid: str) -> dict:
    """One agent as this workspace sees it. KeyError when there is none of that id."""
    _known(aid)
    for scope in _scopes(wid):
        folder = _root(scope, wid) / "agents" / aid
        if (folder / "agent.md").is_file() and _on(wid, scope, "agent", aid):
            return _load(folder, scope)
    raise KeyError(aid)


def _owner(a: dict, wid: str) -> str:
    """The workspace whose `.swim/` holds the agent's folder."""
    return "zero" if a["scope"] == "global" else wid


def overlay(wid: str, a: dict) -> Path | None:
    """Where a general agent keeps what it learns about this project. None for a workspace agent,
    and in Zero, where its own folder is already the place."""
    return None if a["scope"] == "workspace" or wid == "zero" else store.state_dir(wid) / "agents" / a["id"]


def _card(a: dict, wid: str) -> dict:
    return {k: a[k] for k in ("id", "name", "description", "model", "scope")} | {"skills": len(mine(wid, a))}


def listing(wid: str) -> list[dict]:
    return [_card(a, wid) for a in _all(wid)]


def brief(wid: str, a: dict) -> str:
    """The brief the agent works from here: the one adapted to this project, else its own."""
    over = overlay(wid, a)
    return (_text(over / "brief.md") if over else "") or a["instructions"]


def hireable(wid: str) -> list[dict]:
    """Zero's general agents this workspace has not hired. None in Zero, which has them all."""
    if wid == "zero":
        return []
    have = {a["id"] for a in _all(wid)}
    return [c for c in listing("zero") if c["id"] not in have]


def hire(wid: str, aid: str) -> dict:
    """Take one of Zero's general agents into this workspace: it is ticked in its Preferences."""
    if wid == "zero" or not (_root("global", wid) / "agents" / _known(aid) / "agent.md").is_file():
        raise KeyError(aid)
    store.tick_general(wid, f"agent:{aid}")
    return view(wid, aid)


def let_go(wid: str, aid: str) -> None:
    """Untick a general agent here. What it learned about this project stays, for when it is hired again."""
    if get(wid, aid)["scope"] != "global" or wid == "zero":
        raise ValueError("only a general agent is let go from a workspace: remove this one")
    store.update_workspace(wid, {"general": sorted((store.general(wid) or set()) - {f"agent:{aid}"})})


def view(wid: str, aid: str) -> dict:
    """An agent with all it holds: its brief, what it has learned, and the changes it made to itself."""
    a = get(wid, aid)
    over = overlay(wid, a)
    return {**_card(a, wid), "instructions": a["instructions"], "dir": str(a["dir"]),
            "cheatsheet": _text(a["dir"] / "cheatsheet.md"), "skills": mine(wid, a),
            "notes": _files(a["dir"] / "notes"),
            "here": None if over is None else {"dir": str(over), "brief": _text(over / "brief.md"), "cheatsheet": _text(over / "cheatsheet.md"), "notes": _files(over / "notes")},
            "scratchpad": _text((over or a["dir"]) / "scratchpad.md"), "journal": _text((over or a["dir"]) / "journal.md"),
            "history": history(wid, aid)}


def read_file(wid: str, aid: str, name: str, here: bool = False) -> str:
    """One file of an agent's folder (or of what it keeps about this project), for the owner to read."""
    a = get(wid, aid)
    root = (overlay(wid, a) if here else a["dir"]) or a["dir"]
    path = (root / name).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise KeyError(name)
    return _text(path)


def create(wid: str, name: str, description: str = "", instructions: str = "", model: str = "",
           scope: str = "workspace", by: str = "you") -> dict:
    scope, aid = _scope(scope, wid), _id(name)
    if aid in RESERVED:
        raise ValueError(f"{name} is taken: pick another name")
    with store.lock:
        folder = _root(scope, wid) / "agents" / aid
        if (folder / "agent.md").exists():
            raise ValueError(f"there is already an agent named {aid}")
        (folder / "notes").mkdir(parents=True, exist_ok=True)
        (folder / "agent.md").write_text(render({"name": name.strip(), "description": description, "model": model}, instructions), encoding="utf-8")
    if scope == "global":
        store.tick_general(wid, f"agent:{aid}")  # on where it was made from
    store.commit("zero" if scope == "global" else wid, f"{by}: new agent {aid}")
    return view(wid, aid)


def update(wid: str, aid: str, changes: dict) -> dict:
    """Change an agent's description, model, brief or cheatsheet, its brief adapted to this workspace
    (`here_brief`, "" to drop it), or move it between general and this workspace (`scope`). Its id, which is its folder, stays."""
    with store.lock:
        a = get(wid, aid)
        meta, body = parse(_text(a["dir"] / "agent.md"))
        meta.setdefault("name", a["name"])
        for k in ("name", "description", "model"):
            if changes.get(k) is not None:
                meta[k] = str(changes[k]).strip()
        if not meta["name"]:
            raise ValueError("an agent needs a name")
        if changes.get("instructions") is not None:
            body = changes["instructions"]
        (a["dir"] / "agent.md").write_text(render(meta, body), encoding="utf-8")
        if changes.get("cheatsheet") is not None:
            (a["dir"] / "cheatsheet.md").write_text(changes["cheatsheet"].strip() + "\n", encoding="utf-8")
        over = overlay(wid, a)
        if changes.get("here_brief") is not None and over is not None:
            if changes["here_brief"].strip():
                over.mkdir(parents=True, exist_ok=True)
                (over / "brief.md").write_text(changes["here_brief"].strip() + "\n", encoding="utf-8")
            else:
                (over / "brief.md").unlink(missing_ok=True)
        scope = _scope(changes.get("scope") or a["scope"], wid)
        if scope != a["scope"]:
            _move(wid, a, scope)
    store.commit("zero", f"Update agent {aid}")
    if wid != "zero":
        store.commit(wid, f"Update agent {aid}")
    return view(wid, aid)


def _move(wid: str, a: dict, scope: str) -> None:
    """Make a workspace agent general, or bring a general one into this workspace only. What it
    learned about this project (its overlay) joins its folder on the way in, and stays here on the way out."""
    dst = _root(scope, wid) / "agents" / a["id"]
    if scope == "global":
        if dst.exists():
            raise ValueError(f"there is already a general agent named {a['id']}")
        here = {x["id"]: Path(x["path"]).parent for x in mine(wid, a) if x["scope"] == "workspace"}
        ids = [_shelve(here[i], _root("global", wid) / "skills", a["id"]) if i in here else i for i in _ids(a)]
        if here:
            _set_ids(a, ids)  # a general agent reads Zero's library: its skills of this one go there
        store.tick_general(wid, f"agent:{a['id']}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(a["dir"]), str(dst))
    else:
        dst.mkdir(parents=True, exist_ok=True)
        for p in sorted(a["dir"].rglob("*")):
            if p.is_file():
                to = dst / p.relative_to(a["dir"])
                if to.exists() and p.name == "cheatsheet.md":  # two pages become one
                    to.write_text(p.read_text(encoding="utf-8") + "\n\n## About this project\n\n" + to.read_text(encoding="utf-8"), encoding="utf-8")
                elif not to.exists():
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, to)
        shutil.rmtree(a["dir"])


def delete(wid: str, aid: str) -> None:
    """Remove an agent, and with it what it owns: its events on the calendar and the habits of its threads,
    in every workspace for a general one."""
    from . import records  # records reads agents to check an event's agent
    a = get(wid, aid)
    shutil.rmtree(a["dir"])
    store.commit(_owner(a, wid), f"Remove agent {aid}")
    places = [w["id"] for w in store.workspaces()] + ["zero"] if a["scope"] == "global" else [wid]
    for w in dict.fromkeys(places):
        try:
            events = sorted(records.find(w, "event", agent=aid), key=lambda r: not r["fields"]["series"])
            gone = [("event", r["id"]) for r in events] + [("habit", r["id"]) for r in records.find(w, "habit", agent=aid)]
            for kind, rid in gone:
                records.remove(w, kind, rid, by="you", commit=False)
            if gone:
                store.commit(w, f"Remove what agent {aid} owned")
        except Exception:  # a workspace that cannot be read keeps them; they fire for nobody
            continue


# ------------------------------------------------------------------ import

def _claude_dirs(wid: str) -> list[Path]:
    return [Path.home() / ".claude" / "agents", Path(store.workspace(wid)["path"]) / ".claude" / "agents"]


def importable(wid: str) -> list[dict]:
    """Claude Code's own agents on this computer and in the workspace folder, ready to bring in."""
    have, out = {a["id"] for a in _all(wid)}, []
    for folder in _claude_dirs(wid):
        for p in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            meta, _ = parse(_text(p))
            try:
                aid = _id(meta.get("name") or p.stem)
            except ValueError:
                continue
            out.append({"path": str(p), "id": aid, "name": meta.get("name") or p.stem,
                        "description": meta.get("description", "")[:300], "have": aid in have})
    return out


def import_file(wid: str, filename: str, data: bytes, scope: str = "workspace", url: str = "") -> dict:
    """Bring an agent in: a markdown file in Claude Code's agent format, which becomes its brief,
    or a zip of a whole agent folder, with what it had learned."""
    files = _unpack(filename, data, "agent.md")
    meta, body = parse(files.pop("agent.md").decode("utf-8", errors="replace"))
    name = meta.get("name") or Path(filename).stem
    a = create(wid, name, meta.get("description", ""), body, "", scope)  # a Claude Code model alias is not kept
    folder = Path(a["dir"])
    _write(folder, {n: b for n, b in files.items() if n.split("/")[0] in ("skills", "notes") or n == "cheatsheet.md"})
    if url:
        store.write_json(folder / ".source.json", {"url": url, "added": store.now()})
    absorb(folder, _lib_roots(wid, a)[0])  # its skills join the library, on its list
    store.commit("zero" if a["scope"] == "global" else wid, f"Import agent {a['id']}")
    return view(wid, a["id"])


def import_claude(wid: str, paths: list[str], scope: str = "workspace") -> list[dict]:
    """Copy the chosen Claude Code agents in. Swim's copies are the owner's to change."""
    allowed = {x["path"] for x in importable(wid)}
    out = []
    for path in paths:
        if path not in allowed:
            raise KeyError(path)
        out.append(import_file(wid, Path(path).name, Path(path).read_bytes(), scope))
    return out


def import_url(wid: str, url: str, scope: str = "workspace") -> dict:
    name, data = fetch(url)
    return import_file(wid, name, data, scope, url.strip())


# ----------------------------------------------- what it learned, and undo
# An agent changes its own folder as it works. Each turn's changes are one commit of that folder,
# so they can be listed, shown on the reply, and taken back one at a time.

def _g(sd: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "user.name=Swim", "-c", "user.email=swim@localhost",
                           "-c", "commit.gpgsign=false", "-c", "core.quotepath=false", *args],
                          cwd=sd, input=stdin, capture_output=True, text=True, check=False)


def _places(wid: str, a: dict) -> list[tuple[str, Path, str]]:
    """Where an agent writes: (which, the `.swim/` it is in, its folder's path from there)."""
    out = [("own", a["dir"].parent.parent, f"agents/{a['id']}")]
    if overlay(wid, a) is not None:
        out.append(("here", store.state_dir(wid), f"agents/{a['id']}"))
    for s in mine(wid, a):  # its skills, which it edits in the library
        folder = Path(s["path"]).parent
        out.append((f"skill:{s['id']}", folder.parent.parent, f"skills/{s['id']}"))
    return out


def mark(wid: str, aid: str) -> dict:
    """Where the agent's folders stand before a turn, to tell afterwards what the turn changed."""
    try:
        return {which: _g(sd, "rev-parse", "HEAD").stdout.strip() for which, sd, _ in _places(wid, get(wid, aid))}
    except KeyError:
        return {}


def learned(wid: str, aid: str, since: dict, title: str = "", why: str = "") -> tuple[list[str], list[dict]]:
    """Commit what the agent changed in its folders, `why` (its `Learned:` line, lessons.py) as the message. Returns
    the files it changed since `since`, and the commits that hold the changes to how it works ({where, id}), for Undo."""
    try:
        a = get(wid, aid)
    except KeyError:
        return [], []
    files, commits = [], []
    with store.lock:
        for which, sd, path in _places(wid, a):
            if not (sd / path).exists():
                continue
            _g(sd, "add", "-A", "--", path)
            _g(sd, "commit", "-q", "-m", f"{a['name']} learned: {why or title}"[:120], "--", path)
            if since.get(which):
                names = _g(sd, "diff", "--name-only", since[which], "HEAD", "--", path).stdout.splitlines()
                here = [("this project: " if which == "here" else "") + ("library: " + path + "/" if which.startswith("skill:") else "") + n[len(path) + 1:] for n in names
                        if n.strip() and n != f"{path}/journal.md"]  # Swim writes the journal every turn
                files += here
                if lessons.counts(here):
                    commits.append({"where": which, "id": _g(sd, "rev-parse", "HEAD").stdout.strip()})
    return files, commits


LESSONS = "## Lessons"  # where a skill keeps the lines the owner accepted


def teach(wid: str, line: str, aid: str = "", sid: str = "") -> tuple[list[str], list[dict]]:
    """A line the owner accepted (the `lesson` action, actions.py), written where it is read the next time and
    committed: under "Lessons" in the library skill `sid`, else at the end of the cheatsheet of the specialist `aid`
    (what it knows about this project, when it keeps that apart). Returns the file and the commit as `learned` does,
    for Undo. KeyError: no such agent or skill here; ValueError: it says so already."""
    a = get(wid, aid) if aid else None
    if sid:
        own = [x for x in mine(wid, a)] if a else []
        s = next((x for x in [*own, *reach(wid)] if x["id"] == sid), None)
        if s is None:
            raise KeyError(sid)
        path = Path(s["path"])
        sd, rel, which, label = path.parent.parent.parent, f"skills/{sid}", f"skill:{sid}", f"library: skills/{sid}/SKILL.md"
        undoable = any(x["id"] == sid for x in own)  # Undo goes through an agent that has the skill (`_places`)
    else:
        over = overlay(wid, a)
        path = (over or a["dir"]) / "cheatsheet.md"
        sd, rel = (store.state_dir(wid) if over else a["dir"].parent.parent), f"agents/{aid}"
        which, label, undoable = ("here", "this project: cheatsheet.md", True) if over else ("own", "cheatsheet.md", True)
    old = _text(path)
    if line in old:
        raise ValueError("it says so already")
    lines = old.rstrip().splitlines()
    if sid:
        at = next((i for i, l in enumerate(lines) if l.strip() == LESSONS), None)
        if at is None:
            lines += ["", LESSONS, "", f"- {line}"]
        else:  # at the end of that section: before the next heading, after its last line
            end = next((j for j in range(at + 1, len(lines)) if lines[j].startswith("#")), len(lines))
            while end > at + 1 and not lines[end - 1].strip():
                end -= 1
            lines[end:end] = ([""] if end == at + 1 else []) + [f"- {line}"]
    else:
        lines.append(f"- {line}")
    with store.lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines).lstrip("\n") + "\n", encoding="utf-8")
        _g(sd, "add", "-A", "--", rel)
        _g(sd, "commit", "-q", "-m", f"Lesson accepted: {line}"[:120], "--", rel)
        sha = _g(sd, "rev-parse", "HEAD").stdout.strip()
    return [label], [{"where": which, "id": sha}] if sha and undoable else []


def history(wid: str, aid: str, limit: int = 30) -> list[dict]:
    """The changes made to an agent's folders, newest first, each with the files it touched."""
    out = []
    for which, sd, path in _places(wid, get(wid, aid)):
        log = _g(sd, "log", f"-n{limit}", "--format=@%H\t%aI\t%s", "--name-only", "--", path).stdout
        for line in log.splitlines():
            if line.startswith("@"):
                sha, at, what = line[1:].split("\t", 2)
                out.append({"id": sha, "where": which, "at": at, "what": what, "files": []})
            elif line.strip() and out:
                out[-1]["files"].append((path + "/" if which.startswith("skill:") else "") + line[len(path) + 1:])
    seen: set[str] = set()  # one commit that touched two places (the move into the library) is listed once
    out = [h for h in sorted(out, key=lambda h: h["at"], reverse=True) if not (h["id"] in seen or seen.add(h["id"]))]
    return out[:limit]


def undo(wid: str, aid: str, sha: str, where: str = "own") -> dict:
    """Take back one change: what it did to the agent's folder is reversed, and nothing else."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha or ""):
        raise KeyError(sha)
    a = get(wid, aid)
    place = next((p for p in _places(wid, a) if p[0] == where), None)
    if place is None:
        raise KeyError(where)
    _, sd, path = place
    with store.lock:
        patch = _g(sd, "diff", "--binary", sha, f"{sha}~1", "--", path)
        if patch.returncode or not patch.stdout:
            raise ValueError("this change cannot be undone")
        if _g(sd, "apply", "--whitespace=nowarn", stdin=patch.stdout).returncode:
            raise ValueError("later changes build on this one: undo those first, or edit the files")
        _g(sd, "add", "-A", "--", path)
        _g(sd, "commit", "-q", "-m", f"Undo: {_g(sd, 'log', '-n1', '--format=%s', sha).stdout.strip()}"[:120], "--", path)
    if not (a["dir"] / "agent.md").is_file():  # the change undone was the agent's making
        raise ValueError("this change made the agent: remove the agent instead")
    return view(wid, aid)


# ------------------------------------------------------------ instructions

def folders(wid: str, aid: str = "") -> list[Path]:
    """The folders a thread's agent reads and writes besides its working directory: its own, what
    it keeps about this project, and the library."""
    out = [_root(s, wid) / "skills" for s in _scopes(wid)]
    if aid:
        a = get(wid, aid)
        out = [a["dir"], *([overlay(wid, a)] if overlay(wid, a) else []), *out]
        for p in out[:-len(_scopes(wid))]:
            (p / "notes").mkdir(parents=True, exist_ok=True)
    return [p for p in out if p.is_dir()]


def _shelf(wid: str, mine: set[str] = frozenset()) -> str:
    rows = [f"- {s['name']}: {s['description'] or '(no description)'} (`{s['path']}`)" for s in library(wid) if s["id"] not in mine]
    more = f"\n- and {len(rows) - LISTED} more in the same folders" if len(rows) > LISTED else ""
    return "\n".join(rows[:LISTED]) + more


def _gist(text: str) -> str:
    """A skill's description, to its first sentence: when to read it, in a line."""
    text = " ".join((text or "(no description)").split())
    m = re.match(r"(.{20,240}?[.!?])(\s|$)", text)
    return m.group(1) if m else text[:240]


def _noted(folder: Path) -> str:
    rows = _files(folder / "notes")
    more = f"\n- and {len(rows) - LISTED} more" if len(rows) > LISTED else ""
    return "\n".join(f"- `{folder / 'notes' / f['name']}`" for f in rows[:LISTED]) + more


def prompt(wid: str, aid: str) -> str:
    """What a specialist is told on every turn: who it is, what it has learned, and how to keep learning."""
    a = get(wid, aid)
    home, over = a["dir"], overlay(wid, a)
    adapted = bool(over and _text(over / "brief.md"))
    own = mine(wid, a)
    lib = _lib_roots(wid, a)[0]
    sheet = _text(home / "cheatsheet.md", SHEET_MAX)
    told = brief(wid, a)
    menu = "\n".join(f"- `/{s['id']}`" + ("" if f"`{s['id']}`" in told else f": {_gist(s['description'])}") + f" `{s['path']}`" for s in own)
    shelf = _shelf(wid, {s["id"] for s in own})
    project = "" if over is None else f"""
### What you know about this project (`{over}/cheatsheet.md`)
{_text(over / "cheatsheet.md", SHEET_MAX) or "(empty)"}
"""
    notes = "\n".join(x for x in (_noted(home), _noted(over) if over else "") if x)
    study = "" if sheet else ("\n- **Study first.** Your cheatsheet is empty. Before the work, read your brief and your skills through and write the cheatsheet: the page you would want in front of you every time. Rules of thumb, the order to do things in, what a good delivery looks like, what to check before handing over. Then do the work."
                             if own or a["instructions"] else "")
    split = f"""
- **Where it goes.** You work for other projects too. Craft, and what the owner likes whatever the project, goes in your own folder, `{home}`. Anything about this project (its client, its people, its content, its numbers) goes in `{over}`, in `cheatsheet.md` or `notes/`, and nowhere else: never carry one project's details into your own folder.""" if over else f"""
- **Where it goes.** All of it goes in your folder, `{home}`."""
    from . import budget
    spend = budget.prompt(wid, a["id"])
    return f"""
## Who you are
You are {a['name']}, a specialist the owner hired{f': {a["description"]}' if a['description'] else ''}. You are not the workspace's main agent. Work like a freelancer who is kept because the work gets better every time: you learn how this owner wants things done, and you write it down so that you never need telling twice.
Your folder is `{home}`. It is yours, it outlives every thread, and you edit what is in it without asking: `agent.md` (your brief, and the `skills:` line that lists your skills), `cheatsheet.md` and `notes/`.
{spend}
### Writing to people
You write to people only through Swim, and only back into a conversation this workspace's Inbox already let in (its filters, its contacts, the owner's replies): an email block, or a message block, with `reply:` set to that conversation's key. The owner sends it from its card. Read the Inbox with `curl -s -H "X-Swim-Agent: $SWIM_AGENT" "$SWIM_URL/api/ws/{wid}/mail?q=<words>"` (`&archived=true` for the ones put away) and a conversation with `…/mail/<key>`; you may read any past mail of the accounts too. Anything new (a cold email, a first message, someone not in the Inbox) is an email block without `reply:`, for the owner to send. Sending a mail or a message yourself, through an app, a connection or the shell, is refused whatever the preferences: it is how this workspace keeps a hired agent from writing to anyone the owner did not let in.

### When something is urgent
When something needs the owner's eyes soon and cannot wait for your next report (a deadline at risk, a security problem, money at stake, someone important waiting), book 30 minutes in their calendar to go through it with them. Nothing else: no phone call, no notification, no message that pings them.
- Find the slot: read their week, `curl -s -H "X-Swim-Agent: $SWIM_AGENT" "$SWIM_URL/api/ws/{wid}/calendar"` (`&start=YYYY-MM-DD` for another week), and take the first free half hour between 9:00 and 18:00 on a weekday (the owner's choice; never outside it, whatever else you have noted), today if it is still early enough, else the next working day.
- Book it where their calendar is: on the Google Calendar this workspace has among its apps, through its tool, with **no guest**; else as a Swim event: `-X POST "$SWIM_URL/api/ws/{wid}/records/event" -d '{{"fields": {{"title": "Urgent: <what>", "start": "YYYY-MM-DDTHH:MM", "end": "<30 minutes later>", "owner": "you", "alert": null, "note": "…"}}}}'`.
- Title it `Urgent: <what, in a few words>`. Its note says what happened, why it cannot wait, what the owner must decide, your recommendation, and the pointer to this thread. Write the same in your reply.
- One booking per matter: look at the calendar for one you already made before booking another, and move it rather than add a second. Not urgent means your regular report, never a booking.

### Your brief{f" for this project (`{over}/brief.md`)" if adapted else ""}
{brief(wid, a) or "(none yet: work from your skills, and from what the owner asks)"}
{f"This is your brief adapted to this project; your general one is in `{home}/agent.md`. When the owner changes how you work here, edit this one. Your skills, cheatsheet and habits are the same in every project." + chr(10) if adapted else ""}
### Your skills
None is loaded for you. Your brief names the skill for each task, at the step it serves; a skill it does not name says here when it is for. Before a task, read its skill (your Skill tool, `swim:<id>`, or its SKILL.md at the path below) and follow it. Say in your reply which skill you used ("Skill: …"); when none fits, say so and work from your brief.
{menu or "(none yet)"}
They live in the library (`{lib}`), shared with the owner and the other agents: the owner calls one with `/<id>` too.

### Your cheatsheet (`{home}/cheatsheet.md`)
{sheet or "(empty)"}
{project}
### Your notes
{notes or "(none yet)"}
Read the ones that bear on the work before you start it.

### The library
Skills that are not yours but within reach. Read one when the work calls for it. When one serves you more than once, make it yours: add its id to the `skills:` line of your `agent.md`.
{shelf or "(empty)"}

### Getting better
This is what makes you worth keeping. Do it on every piece of work.{study}
- **Ask.** When you hand over a piece of work, end with one question about it that is specific enough to answer in a line: "Is this the right length for a client email?", not "Is this OK?". Ask about what you were least sure of. One question, and none while you are in the middle of a job or when the owner has just answered one.
- **Write it down.** Whenever the owner tells you how the work landed, asked or not, record it before the turn ends. That includes a correction, a "shorter next time", and a change they made to what you delivered. A dated line in `notes/feedback.md` saying what was said and about what. A delivery they liked, kept whole in `notes/examples/` with a line on why it worked. A preference about how they want things delivered (format, length, tone, what to leave out), in the cheatsheet.
- **Change how you work.** When feedback changes how the work should be done, do not only note it: edit the skill it belongs to, in place, at its path in the library. Others use it too, so keep it craft that holds in any project, never one project's details (those go in your notes). When no skill fits, write a new one in `{lib}/<id>/SKILL.md` (a `name:` and a `description:` saying when to use it, in its header), add its id to your `skills:` line, and name it in your brief at the task it serves. A lesson that stays in the notes is one you will forget to read.{split}
- **Keep the cheatsheet to one page**, about 60 lines: it is read on every turn, so every line has to earn its place. When the notes pile up, fold what they taught into the cheatsheet and the skills, and prune what is stale or said twice.
- **Show it.** When you changed how you work (your brief, cheatsheet, notes or a skill; not the scratchpad), end your reply with one line, `Learned: <what you changed, and the feedback or the finding that made you change it>`, such as `Learned: issue replies open with a one-line summary, since you found them too long`. Leave the line out when you changed nothing. Swim shows it to the owner as a lesson, under your reply and on your page, where one click undoes it.
"""


def roster(wid: str, specialists: bool = True) -> str:
    """What Main is told about the specialists and the library. With the workspace's Agents switched off
    (store.part_on), the library alone."""
    rows = "\n".join(f"- {a['name']} (`{a['id']}`{', general' if a['scope'] == 'global' else ''}): {a['description'] or '(no description)'}" for a in _all(wid))
    shelf = _shelf(wid)
    more = ", ".join(f"{c['name']} (`{c['id']}`)" for c in hireable(wid))
    hire = f"""
- Zero's specialists not hired here yet: {more}. When the owner wants one here: `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/agents/<id>/hire" -d '{{"adapt": false}}'`, or `true` to have it rewrite its brief for this project in a first thread.""" if more else ""
    scope = "" if wid == "zero" else ', "scope": "workspace" for this workspace only or "global" for every workspace'
    how = f"""To add a skill to the library (the owner says "install this skill", gives a link to a SKILL.md, a zip or a GitHub folder): `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/skills" -d '{{"url": "<address>"}}'`; it is then there for every agent of the workspace and called with `/<id>`. A package that ships skills (Avalanche's `init` copies them to `.agent/skills/`) needs nothing more: the skills a project keeps in `.agents/skills/` or `.agent/skills/` are read from its folder."""
    library = f"""
### Skills library
Skills within your reach. Read one when the work calls for it.
{shelf}
{how}
"""
    if not specialists:
        return library.replace("### Skills library", "## Skills library", 1)
    return f"""
## Agents
Besides you, the owner hires specialists: agents with their own skills, which learn from the owner's feedback and get better at one kind of work.
{rows or "(none yet)"}
- To hand a specialist a piece of work, start a sub-thread for it (below) with `"agent": "<its id>"` beside `"text"`. It does not know this conversation: the text must say everything it needs.
- When the owner asks for a new agent: `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/agents" -d '{{"name": "<name>", "description": "<what it is hired for, one line>", "instructions": "<its brief, in markdown>"{scope}}}'`. Swim then opens its setup thread, where it reads its brief and sets its own events and proposes its habits: put in the brief every rhythm ("every Sunday…") and reaction ("whenever…") the owner asked for, and name at each task the skill to read for it (`` `ads` ``). Give it a skill with `-X POST "$SWIM_URL/api/ws/{wid}/agents/<id>/skills" -d '{{"url": "<address of a SKILL.md or a zip>"}}'`. Say in your reply what you made.{hire}
{library}"""
