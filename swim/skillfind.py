"""Find skills: GitHub repos the owner searches and installs skills from. A repo is listed once an hour (one call to
GitHub's tree API: every folder that holds a SKILL.md is a skill), and a skill's header is read from raw.githubusercontent
once and kept. The repos are data: Swim's own (`REPOS`) and the owner's, in Zero's `.swim/skillrepos.json`. Installing is
`agents.put_skill` with the skill's folder address. Standard library only."""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import agents, store

REPOS = ["anthropics/skills", "anthropics/knowledge-work-plugins", "obra/superpowers"]
KEEP = 3600  # seconds a repo's list is kept
READ = 80  # headers read at once for one repo; a larger repo is searched by name beyond that
_trees: dict[str, tuple[float, list[str]]] = {}
_heads: dict[tuple[str, str], dict] = {}
_lock = threading.Lock()


def _file():
    return store.state_dir("zero") / "skillrepos.json"


def repos() -> list[dict]:
    """Every repo to search: `{"repo": "owner/name", "own": True}` for one the owner added."""
    mine = store.read_json(_file()) or []
    return [{"repo": r, "own": False} for r in REPOS if r not in mine] + [{"repo": r, "own": True} for r in mine]


def _name(repo: str) -> str:
    m = re.fullmatch(r"(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?", repo.strip())
    if not m:
        raise ValueError("give a GitHub repo, like owner/name")
    return f"{m.group(1)}/{m.group(2)}"


def add_repo(repo: str) -> list[dict]:
    repo = _name(repo)
    skills_in(repo)  # refused here when it does not exist or holds no skill
    mine = store.read_json(_file()) or []
    if repo not in mine and repo not in REPOS:
        store.write_json(_file(), mine + [repo])
    return repos()


def remove_repo(repo: str) -> list[dict]:
    mine = store.read_json(_file()) or []
    store.write_json(_file(), [r for r in mine if r != repo])
    return repos()


def skills_in(repo: str) -> list[str]:
    """The folders of a repo that hold a SKILL.md."""
    with _lock:
        hit = _trees.get(repo)
    if hit and time.time() - hit[0] < KEEP:
        return hit[1]
    try:
        tree = json.loads(agents._get(f"https://api.github.com/repos/{repo}/git/trees/HEAD?recursive=1"))["tree"]
    except (ValueError, KeyError, TypeError) as exc:
        if hit:
            return hit[1]
        raise ValueError(f"could not read {repo}: {exc}")
    found = sorted(t["path"][: -len("/SKILL.md")] for t in tree if t.get("type") == "blob" and t["path"].endswith("/SKILL.md"))
    if not found:
        raise ValueError(f"{repo} holds no skill")
    with _lock:
        _trees[repo] = (time.time(), found)
    return found


def _head(repo: str, path: str) -> dict:
    """A skill's name, description and tags as its header says; empty when unreadable (tried again next time)."""
    key = (repo, path)
    with _lock:
        if key in _heads:
            return _heads[key]
    try:
        meta, body = agents.parse(agents._get(f"https://raw.githubusercontent.com/{repo}/HEAD/{path}/SKILL.md").decode("utf-8", errors="replace"))
    except ValueError:
        return {}
    first = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
    got = {"name": meta.get("name") or path.split("/")[-1], "description": meta.get("description") or first[:200], "tags": agents.tag_list(meta.get("tags"))}
    with _lock:
        _heads[key] = got
    return got


def _tags(path: str, head: dict) -> list[str]:
    return agents.tag_list(head.get("tags", []) + agents.path_tags(path))


def find(wid: str, query: str = "", repo: str = "", tag: str = "", limit: int = 30) -> dict:
    """Skills of the repos matching `query` (words, each in its name, path, tags or description), newest search first
    by name. Each says whether it is installed in this workspace's library."""
    words = query.lower().split()
    chosen = [r["repo"] for r in repos() if not repo or r["repo"] == repo]
    have = {s["source"].split("?")[0].rstrip("/") for s in agents.library(wid) if s["source"]}
    errors, rows = [], []

    def one(r: str):
        try:
            paths = skills_in(r)
        except ValueError as exc:
            errors.append(str(exc))
            return []
        with ThreadPoolExecutor(8) as pool:  # headers of the first READ skills, read in parallel, once each
            heads = list(pool.map(lambda p: _head(r, p), paths[:READ])) + [{}] * max(0, len(paths) - READ)
        return [(r, p, h) for p, h in zip(paths, heads)]

    for r, p, h in sum((one(r) for r in chosen), []):
        tags = _tags(p, h)
        blob = " ".join([p, h.get("name", ""), h.get("description", ""), " ".join(tags)]).lower()
        if all(w in blob for w in words) and (not tag or tag in tags):
            url = f"https://github.com/{r}/tree/HEAD/{p}"
            rows.append({"repo": r, "path": p, "name": h.get("name") or p.split("/")[-1], "description": h.get("description", ""),
                         "tags": tags, "url": url, "installed": url in have})
    rows.sort(key=lambda x: (x["name"].lower() not in words and not any(w == x["name"].lower() for w in words), x["name"].lower()))
    return {"skills": rows[:limit], "total": len(rows), "errors": errors}
