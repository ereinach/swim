"""Surfaces: an interface an agent draws in its reply as A2UI, compiled and checked by A2UI's own SDK."""
import pytest

from swim import agent, agents, blocks, store, surfaces
from test_swim import home  # noqa: F401

pytest.importorskip("a2ui")

FORM = '''$/form/rep = "John Doe"
root = Card(Column([
  Text("Confirm your rep", "caption"),
  TextField("Representative", $/form/rep),
  Button(Text("Submit"), action=Event("submit", {rep: $/form/rep}))
]))'''
REPLY = f"""Fill this in. The tags `<a2ui>` and `</a2ui>` are only named here.

<a2ui>
{FORM}
</a2ui>

```
<a2ui>
root = Text("Only shown")
</a2ui>
```

<a2ui>
root = Nope("x")
</a2ui>
Thanks."""


def test_surfaces_are_read_out_of_the_reply():
    body, found = surfaces.parse(REPLY)
    assert body == "Fill this in. The tags `<a2ui>` and `</a2ui>` are only named here.\n\nThanks."
    form, shown, bad = found
    made = form["messages"][0]["createSurface"]
    assert form["messages"][0]["version"] == "1.0" and made["dataModel"] == {"form": {"rep": "John Doe"}}
    assert {c["component"] for c in made["components"]} == {"Card", "Column", "Text", "TextField", "Button"}
    field = next(c for c in made["components"] if c["component"] == "TextField")
    assert field["value"] == {"@path": "/form/rep"}  # bound to the data model, as v1.0 writes it
    assert form["asks"] and not shown["asks"]  # a button's event answers; a text only shows
    assert "Nope" in bad["error"] and bad["source"] == 'root = Nope("x")'  # refused by the catalog, kept with why
    assert surfaces.parse("No surface here, only `<a2ui>` in a sentence.") == ("No surface here, only `<a2ui>` in a sentence.", None)


def test_a_block_that_draws_nothing_or_is_too_long_is_an_error():
    assert surfaces.compile("$/a = 1")["error"] and "messages" not in surfaces.compile("$/a = 1")
    assert "too long" in surfaces.compile("root = Text(\"" + "x" * surfaces.LONGEST + "\")")["error"]


def test_a_surface_waits_for_the_owner_only_when_it_can_answer():
    _, (form, shown, bad) = surfaces.parse(REPLY)
    assert blocks.waits({"surfaces": [form]}) and blocks.waits({"surfaces": [bad]})
    assert not blocks.waits({"surfaces": [shown]})


def test_the_reply_keeps_its_surfaces_on_the_message(home):  # noqa: F811
    t = agent._finish("zero", store.create_thread("zero", "A quote")["id"], REPLY)
    m = t["messages"][-1]
    assert "<a2ui>" not in m["text"].replace("`<a2ui>`", "") and len(m["surfaces"]) == 3
    assert t["needs_you"]
    t = agent._finish("zero", store.create_thread("zero", "A note")["id"], "Here.\n\n<a2ui>\nroot = Text(\"Only shown\")\n</a2ui>")
    assert t["messages"][-1]["surfaces"][0]["asks"] is False and not t["needs_you"]


def test_every_run_gets_the_a2ui_skill_written_from_the_sdk(home):  # noqa: F811
    folder = surfaces.skill()
    text = (folder / "SKILL.md").read_text()
    assert text.startswith("---\nname: a2ui\n") and "Surfaces in a Swim reply" in text
    assert "TextField(" in text and "Event(" in text  # the SDK's own contract: the components and the notation
    stamp = (folder / "SKILL.md").stat().st_mtime_ns
    assert surfaces.skill() == folder and (folder / "SKILL.md").stat().st_mtime_ns == stamp  # not written again
    assert (agents.plugin("zero") / "skills" / "a2ui" / "SKILL.md").is_file()
    used = agents.used("zero", "", "Skill", {"skill": "swim:a2ui"})
    assert used["name"] == "a2ui" and agents.skill_text("zero", used["path"]).strip() == text.strip()
    assert "Use the `a2ui` skill" in agent.system_prompt(store.workspace("zero"), 4747)  # one line in the prompt, no more


def test_without_the_sdk_a_reply_is_left_as_written(monkeypatch):
    monkeypatch.setattr(surfaces, "available", lambda: False)
    assert surfaces.parse(REPLY) == (REPLY, None) and surfaces.skill() is None
