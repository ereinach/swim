"""Files written by several threads at once (usage.json from every running agent)."""
import threading

from swim import store, usage


def _together(n, fn):
    errors, gate = [], threading.Barrier(n)

    def run(i):
        gate.wait()
        try:
            for _ in range(50):
                fn(i)
        except Exception as e:  # what a thread raised, kept for the assert
            errors.append(e)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_write_json_from_many_threads_at_once(tmp_path):
    path = tmp_path / "shared.json"
    assert _together(8, lambda i: store.write_json(path, {"by": i})) == []
    assert store.read_json(path)["by"] in range(8)
    assert not list(tmp_path.glob("*.tmp"))  # no temp file left behind


def test_record_limits_from_many_agents_at_once(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    info = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.4, "resetsAt": 1}}}
    assert _together(8, lambda i: usage.record_limits(info)) == []
    assert usage.usage()["windows"]["five_hour"]["used"] == 0.4


def test_a_failed_temp_write_leaves_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "x.json"

    class Odd:
        pass

    try:
        store.write_json(path, {"bad": Odd()})
    except TypeError:
        pass
    assert not path.exists() and not list(tmp_path.iterdir())


def test_every_whole_file_write_goes_through_one_helper():
    """No module keeps a temp name of its own: a fixed one breaks as soon as two threads write the same file."""
    import pathlib
    import re
    root = pathlib.Path(store.__file__).parent
    own = [f"{p.name}:{i}" for p in root.rglob("*.py") for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r'''name \+ ["']\.tmp["']''', line)]
    assert own == []


def test_people_lines_written_from_many_threads(tmp_path):
    from swim import people
    path = tmp_path / "lines.jsonl"
    assert _together(8, lambda i: people._write_lines(path, [{"n": i}])) == []
    assert not list(tmp_path.glob("*.tmp"))
