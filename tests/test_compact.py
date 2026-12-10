"""A manual compaction: /compact sent alone on the thread's session."""
from swim import agent, store


def test_compact_needs_a_session_and_a_rest(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: sent.append(tid) or store.get_thread(wid, tid))
    monkeypatch.setattr(store, "get_thread", lambda wid, tid: {"id": tid, "session_id": None})
    assert agent.compact("w", "t", 1) == {"id": "t", "session_id": None}
    assert not sent


def test_compact_sends_the_command_alone(monkeypatch):
    added = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: {"id": tid})
    monkeypatch.setattr(store, "get_thread", lambda wid, tid: {"id": tid, "session_id": "s"})
    monkeypatch.setattr(store, "add_message", lambda *a, **k: added.append((a, k)))
    agent.compact("w", "t", 1, " keep the plan ")
    (a, k), = added
    assert a[4] == "/compact keep the plan" and k["pending"] and k["extra"] == {"compact": True}
