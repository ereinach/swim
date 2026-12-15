"""Steps: the places where a model has to return typed data.

A step is a DSPy signature: typed input, typed output, and DSPy holds the model to it.
See "Typed data and DSPy" in docs/VISION.md.

    class DiscussionToTasks(dspy.Signature):
        discussion: str = dspy.InputField()
        tasks: list[Task] = dspy.OutputField()

    tasks = steps.run(DiscussionToTasks, ws, discussion=text).tasks

A step's model call goes through Claude Code itself: one `claude -p` run with every tool off.
It is paid the way the workspace's agents are (its sign-in, or its key) and needs no key of its own.
DSPy ships a Claude Code model of its own. Swim does not use it: it takes the login Claude Code
saved and calls the API directly in Claude Code's name, which is not Claude Code running.

On a computer with Codex and no Claude Code, a step runs on Codex instead (`Codex`): one `codex exec`
in a read-only sandbox, no connection, its last message the answer.

DSPy takes seconds to import, so it is imported when a step runs, never when Swim starts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import confine, settings


class ClaudeCode:
    """A DSPy engine: one model call is one Claude Code run that can only answer."""

    def __init__(self, ws: dict, model: str = "", timeout: int = 300, files: list | None = None):
        self.ws, self.model, self.timeout, self.files = ws, model, timeout, [Path(f) for f in files or []]

    def complete(self, request):
        from dspy.lm15 import Message, Response, Usage
        claude = shutil.which("claude")
        if not claude:
            raise RuntimeError("Claude Code is not installed or not on the PATH.")
        eff = settings.effective(self.ws)
        model = self.model or eff["model"]
        turns = request.messages
        prompt = _text(turns[0].parts) if len(turns) == 1 else \
            "\n\n".join(f"[{m.role}]\n{_text(m.parts)}" for m in turns)  # examples and earlier turns
        cmd = [claude, "-p", "--output-format", "json",
               "--system-prompt", _text(request.system) or "Answer exactly as asked.",
               "--tools", "Read" if self.files else "",  # a model call, not an agent; with files, it may only read them
               "--strict-mcp-config",                  # no connection
               "--setting-sources", "project,local",   # not the owner's hooks, plugins and rules
               "--disable-slash-commands", "--no-session-persistence"]
        if model:
            cmd += ["--model", model]
        # An empty folder: no CLAUDE.md and no project settings reach the call.
        with tempfile.TemporaryDirectory(prefix="swim-step-") as cwd:
            if self.files:  # copies, alone in the folder the call runs in: a PDF or a picture the model reads itself
                cmd += ["--allowedTools", "Read"]
                names = [f"file{i + 1}{f.suffix.lower()}" for i, f in enumerate(self.files)]
                for f, n in zip(self.files, names):
                    shutil.copyfile(f, Path(cwd) / n)
                prompt = "Before you answer, read with the Read tool: " + ", ".join(f"./{n}" for n in names) + \
                    ". Then answer exactly in the format asked, and nothing else.\n\n" + prompt
            try:
                done = subprocess.run(confine.wrap(cmd, "step"), input=prompt, text=True, capture_output=True, cwd=cwd,
                                      env=_env(eff), timeout=self.timeout)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"Claude Code did not answer within {self.timeout} seconds.") from None
        try:
            out = json.loads(done.stdout)
        except ValueError:
            raise RuntimeError(f"Claude Code did not answer: {(done.stderr or done.stdout).strip()[:500]}") from None
        if out.get("is_error") or "result" not in out:
            raise RuntimeError(f"Claude Code failed: {str(out.get('result') or out)[:500]}")
        u = out.get("usage") or {}
        read, write = u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0
        return Response(id=out.get("session_id"), model=model or request.model,
                        message=Message.assistant(out["result"]), finish_reason="stop",
                        # Claude Code counts cached tokens apart; DSPy counts them inside the input
                        usage=Usage(input_tokens=(u.get("input_tokens") or 0) + read + write,
                                    output_tokens=u.get("output_tokens"),
                                    cache_read_tokens=read, cache_write_tokens=write))


class Codex:
    """A DSPy engine on Codex: one `codex exec`, read-only, in an empty folder, its last message the answer.
    Built to Codex's documentation; Swim's tests run it against a stand-in."""

    def __init__(self, ws: dict, model: str = "", timeout: int = 300, files: list | None = None):
        self.ws, self.model, self.timeout, self.files = ws, model, timeout, [Path(f) for f in files or []]

    def complete(self, request):
        from dspy.lm15 import Message, Response, Usage
        from .runners import codex
        program = shutil.which(codex.PROGRAM)
        if not program:
            raise RuntimeError("Neither Claude Code nor Codex is installed or on the PATH.")
        eff = settings.effective(self.ws)
        model = codex.model_of(self.model or eff["model"])
        turns = request.messages
        prompt = _text(turns[0].parts) if len(turns) == 1 else \
            "\n\n".join(f"[{m.role}]\n{_text(m.parts)}" for m in turns)
        with tempfile.TemporaryDirectory(prefix="swim-step-") as cwd:
            cmd = [program, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "-C", cwd,
                   "--sandbox", "read-only", "-c", 'approval_policy="never"',
                   "-c", f"developer_instructions={codex.toml(_text(request.system) or 'Answer exactly as asked.')}"]
            if model:
                cmd += ["-m", model]
            if self.files:  # copies, alone in the folder: read with its shell (read-only), a picture attached
                names = [f"file{i + 1}{f.suffix.lower()}" for i, f in enumerate(self.files)]
                for f, n in zip(self.files, names):
                    shutil.copyfile(f, Path(cwd) / n)
                    if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
                        cmd += ["-i", str(Path(cwd) / n)]
                prompt = "Before you answer, read: " + ", ".join(f"./{n}" for n in names) + \
                    ". Then answer exactly in the format asked, and nothing else.\n\n" + prompt
            cmd += ["-"]
            try:
                done = subprocess.run(confine.wrap(cmd, "step"), input=prompt, text=True, capture_output=True, cwd=cwd,
                                      env=_env(eff), timeout=self.timeout)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"Codex did not answer within {self.timeout} seconds.") from None
        said, tokens, failed, seen = "", {}, "", set()
        for raw in done.stdout.splitlines():
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            for e in codex.read(ev, seen) if isinstance(ev, dict) else []:
                if e["kind"] == "text":
                    said = e["text"]
                elif e["kind"] == "tokens":
                    tokens = e
                elif e["kind"] == "done" and e.get("error"):
                    failed = e["error"]
                elif e["kind"] == "error" and not said:
                    failed = failed or e["text"]
        if not said:
            raise RuntimeError(f"Codex failed: {(failed or done.stderr or done.stdout).strip()[:500]}")
        return Response(id=None, model=model or request.model, message=Message.assistant(said), finish_reason="stop",
                        usage=Usage(input_tokens=tokens.get("input") or 0, output_tokens=tokens.get("output") or 0,
                                    cache_read_tokens=tokens.get("cached") or 0, cache_write_tokens=0))


def engine(ws: dict, model: str = "", files: list | None = None):
    """Claude Code when it is installed; else Codex when it is; else Claude Code, which says it is missing."""
    if not shutil.which("claude") and shutil.which("codex"):
        return Codex(ws, model, files=files)
    return ClaudeCode(ws, model, files=files)


def _text(parts) -> str:
    if not parts or isinstance(parts, str):
        return parts or ""
    return "\n".join(p.text for p in parts if getattr(p, "text", None))


def _env(eff: dict) -> dict:
    """The workspace's account and nothing else of it: a step has no tool to use its other keys with."""
    env = {k: v for k, v in os.environ.items() if k not in eff["unset"]}
    env.setdefault("ENABLE_CLAUDEAI_MCP_SERVERS", "false")
    env.setdefault("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "1")
    if settings.API_KEY in eff["env"]:
        env[settings.API_KEY] = eff["env"][settings.API_KEY]
    return env


def lm(ws: dict, model: str = "", files: list | None = None):
    """The model a step of this workspace runs on. `model` overrides the workspace's own."""
    import dspy
    # No cache: DSPy would keep answers in the owner's home folder, outside Swim.
    return dspy.BaseLM(model=model or "claude-code", engine=engine(ws, model, files), cache=False)


def run(signature, ws: dict, model: str = "", files: list | None = None, **inputs):
    """Run one step and return its typed outputs. `files` are documents the model reads itself (a PDF, a
    picture): the one case where the call has a tool, Read, in a folder that holds only their copies.

    Raises DSPy's `AdapterParseError` when the answer does not fit the signature, and its `LMError`
    when Claude Code fails; a failed call is not tried again.
    """
    import dspy
    with dspy.context(lm=lm(ws, model, files)):
        return dspy.Predict(signature)(**inputs)
