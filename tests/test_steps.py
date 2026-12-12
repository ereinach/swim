import json
import os
import shutil
import subprocess
import sys
from typing import Literal, Optional

import pytest
from pydantic import BaseModel

from swim import auth, settings, steps, store

REAL_WHICH = shutil.which

# Claude Code as a step sees it: it notes how it was called, then answers with what the test prepared.
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "seen.jsonl"), "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(), "files": os.listdir("."),
                        "env": {k: os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "MY_KEY")}}) + "\n")
failed = os.path.exists(os.path.join(here, "fails"))
answer = "Failed to authenticate." if failed else open(os.path.join(here, "answer")).read()
print(json.dumps({"type": "result", "result": answer, "is_error": failed, "session_id": "s-1",
                  "usage": {"input_tokens": 2, "output_tokens": 40, "cache_read_input_tokens": 700}}))
'''


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    return tmp_path


@pytest.fixture
def claude(home, monkeypatch):
    bin_dir = home / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(FAKE_CLAUDE)
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return bin_dir


def _seen(claude):
    return [json.loads(line) for line in (claude / "seen.jsonl").read_text().splitlines()]


def _answers(claude, tasks):
    """The model's answer, in the tagged form DSPy 3.5 asks for: a null is the field's own closed tag."""
    def item(t):
        return "<item>\n" + "\n".join(f"<{k}/>" if v is None else f"<{k}>\n{v}\n</{k}>" for k, v in t.items()) + "\n</item>"
    (claude / "answer").write_text("<tasks>\n" + "".join(item(t) + "\n" for t in tasks) + "</tasks>")


class Task(BaseModel):
    title: str
    owner: Literal["owner", "agent"]
    status: Literal["todo", "doing", "done"]
    blocked_by: Optional[str] = None


def _step():
    import dspy

    class DiscussionToTasks(dspy.Signature):
        """Turn a discussion into the tasks it implies."""
        discussion: str = dspy.InputField()
        tasks: list[Task] = dspy.OutputField()
    return DiscussionToTasks


def test_importing_steps_does_not_load_dspy():
    code = "import sys, swim.steps; assert 'dspy' not in sys.modules"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_a_step_returns_typed_data_through_claude_code(home, claude):
    _answers(claude, [{"title": "Move the domain", "owner": "owner", "status": "todo", "blocked_by": None},
                      {"title": "Test the form", "owner": "agent", "status": "todo", "blocked_by": "Move the domain"}])
    ws = store.update_workspace(store.add_workspace(home / "a", "Lambi")["id"], {"model": "claude-haiku-5-5", "model_source": "login"})  # Zero runs on the global model
    out = steps.run(_step(), ws, discussion="The domain has to move first, then Main tests the form.")
    assert [type(t) for t in out.tasks] == [Task, Task]
    assert (out.tasks[1].title, out.tasks[1].blocked_by) == ("Test the form", "Move the domain")
    (call,) = _seen(claude)
    args = call["args"]
    assert args[:3] == ["-p", "--output-format", "json"] and args[args.index("--model") + 1] == "claude-haiku-5-5"
    assert args[args.index("--tools") + 1] == "" and "--strict-mcp-config" in args  # it can only answer
    assert "The domain has to move first" in call["stdin"]
    assert "tasks" in args[args.index("--system-prompt") + 1]  # the signature reached the model
    assert call["files"] == [] and not os.path.exists(call["cwd"])  # an empty folder, gone afterwards


def test_a_step_can_name_its_own_model(home, claude):
    _answers(claude, [])
    ws = store.update_workspace(store.add_workspace(home / "a", "Lambi")["id"], {"model": "claude-opus-5-5", "model_source": "login"})
    assert steps.run(_step(), ws, model="claude-haiku-5-5", discussion="Nothing to do.").tasks == []
    args = _seen(claude)[0]["args"]
    assert args[args.index("--model") + 1] == "claude-haiku-5-5"


def test_an_answer_that_does_not_fit_is_not_returned(home, claude):
    from dspy.utils.exceptions import AdapterParseError
    _answers(claude, [{"title": "Ship it", "owner": "agent", "status": "maybe"}])
    with pytest.raises(AdapterParseError):
        steps.run(_step(), store.workspace("zero"), discussion="Ship it.")


def test_a_step_is_paid_like_the_workspaces_agents(home, claude, monkeypatch):
    _answers(claude, [])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-the-shell")
    settings.set_key("MY_KEY", "secret-value")
    settings.set_key("ANTHROPIC_API_KEY", "sk-ant-0123456789abcd")
    wid = store.add_workspace(home / "a", "Lambi")["id"]
    ws = store.update_workspace(wid, {"keys": ["MY_KEY", "ANTHROPIC_API_KEY"], "model_source": "login"})
    steps.run(_step(), ws, discussion="Nothing to do.")
    ws = store.update_workspace(wid, {"model_source": "ANTHROPIC_API_KEY"})
    steps.run(_step(), ws, discussion="Nothing to do.")
    on_login, on_key = [c["env"] for c in _seen(claude)]
    assert on_login == {"ANTHROPIC_API_KEY": None, "MY_KEY": None}  # the sign-in pays; the key is hidden
    assert on_key == {"ANTHROPIC_API_KEY": "sk-ant-0123456789abcd", "MY_KEY": None}  # its other keys stay out


def test_a_failed_call_says_why_and_is_not_tried_again(home, claude):
    from dspy.utils.exceptions import LMError
    (claude / "fails").touch()
    with pytest.raises(LMError, match="Claude Code failed: Failed to authenticate"):
        steps.run(_step(), store.workspace("zero"), discussion="Hello.")
    assert len(_seen(claude)) == 1


def test_without_claude_code_a_step_says_so(home, monkeypatch):
    from dspy.utils.exceptions import LMError
    import shutil
    which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name in ("claude", "codex") else which(name, *a, **k))
    with pytest.raises(LMError, match="not installed"):
        steps.run(_step(), store.workspace("zero"), discussion="Hello.")


def test_a_step_given_files_may_only_read_their_copies(home, claude):
    _answers(claude, [])
    doc = home / "receipt.PDF"
    doc.write_bytes(b"%PDF-1.4 a receipt")
    steps.run(_step(), store.workspace("zero"), files=[doc], discussion="Read the file.")
    (call,) = _seen(claude)
    args = call["args"]
    assert args[args.index("--tools") + 1] == "Read" and args[args.index("--allowedTools") + 1] == "Read"
    assert call["files"] == ["file1.pdf"] and "./file1.pdf" in call["stdin"]  # a copy, alone in the folder, named plainly
    assert not os.path.exists(call["cwd"]) and doc.exists()
