"""Setting up a workspace made from a folder that already holds a project.

A small workflow of three steps. It starts when the owner adds such a folder, and again when
they ask for it in the workspace's Preferences:

1. `found`: plain code. The files in the folder that say what the project is and how it runs.
2. Main, in a first thread: reads them, writes what it learns to the knowledge base, and
   replies with a `launch` block.
3. `agent._finish`: plain code, as for any reply. The block becomes the workspace's launch
   buttons (terminal.py), so that one click starts the whole project.

Main only reads here, with the tools that need no approval: it installs nothing and starts nothing,
and the owner is not asked anything on the way.
"""
from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path

from . import agent, store

# Names, in lower case, of the files that tell how a project is built and run.
TELLING = ("readme*", "claude.md", "agents.md", "contributing*", "package.json", "pnpm-workspace.yaml", "turbo.json",
           "pyproject.toml", "requirements*.txt", "manage.py", "cargo.toml", "go.mod", "gemfile", "composer.json",
           "mix.exs", "pom.xml", "build.gradle*", "makefile", "justfile", "taskfile.y*ml", "procfile*",
           "dockerfile*", "compose*.y*ml", "docker-compose*.y*ml", ".env.example", ".env.sample", ".tool-versions",
           ".nvmrc", "mise.toml")
# The same, for files that sit in a folder of their own.
NESTED = (".claude/launch.json", ".vscode/launch.json", ".vscode/tasks.json", ".devcontainer/devcontainer.json",
          "bin/dev", "bin/setup")
SKIP = {"node_modules", "__pycache__", "venv", "env", "dist", "build", "target", "vendor"}
MAX_FOUND = 60


def wanted(folder: str | Path) -> bool:
    """Whether a folder is a project to set up: it holds something, and Swim has not been pointed at it before."""
    root = Path(folder).expanduser()
    try:
        return not (root / ".swim" / "workspace.json").exists() and any(
            not p.name.startswith(".") for p in root.iterdir())
    except OSError:
        return False


def found(root: Path) -> list[str]:
    """The telling files of the folder and of the folders right inside it (a monorepo's apps), by path."""
    def telling(folder: Path) -> list[str]:
        try:
            return sorted(p.name for p in folder.iterdir() if p.is_file() and any(fnmatch(p.name.lower(), t) for t in TELLING))
        except OSError:
            return []
    out = telling(root) + [n for n in NESTED if (root / n).is_file()]
    try:
        inside = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP)
    except OSError:
        inside = []
    for folder in inside:
        out += [f"{folder.name}/{name}" for name in telling(folder)]
    return out[:MAX_FOUND]


def brief(ws: dict) -> str:
    """What Main is asked in the setup thread. Its first line is the thread's title."""
    files = "\n".join(f"- {f}" for f in found(Path(ws["path"]))) or "- (none of the usual ones: look around)"
    return f"""Set up this workspace

Swim was pointed at this folder, which already holds a project. Get to know it, so that I can run it from here.

Read the README, then the files that say how the project is built and run. These look telling:
{files}

Then:
- Write what you learn to the knowledge base as `project.md`: what the project is, its parts, how it is run, tested and deployed, and what it needs (services, tool versions, keys). Keep it short and point to the files. Do not copy the README.
- Set the launch buttons with a launch block. One button named Start brings the whole project up for development: the services first (Docker, databases), then the app. Add another button only for something I would start on its own, such as the tests on watch. If nothing here is run (documents, notes), set no button.

Only read, and with the Read, Glob and Grep tools, not the shell: that way nothing waits for my approval. Install nothing and start nothing.

In your reply, tell me in a few lines what the project is, what each button starts, and what I still have to do by hand before Start works (a key to fill in, a tool to install)."""


def start(wid: str, port: int) -> str:
    """Open the setup thread and send it to Main. Returns the thread's id."""
    t = store.create_thread(wid, brief(store.workspace(wid)), who="Swim")
    agent.start(wid, t["id"], port)
    return t["id"]
