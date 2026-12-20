import threading
import time

from swim import store


def test_one_read_per_folder_at_a_time(tmp_path):
    """Pages that ask for the same folder at once share one read of it (a loaded server answered in minutes)."""
    folder = tmp_path / "threads"
    folder.mkdir()
    (folder / "a.json").write_text("{}")
    calls = []

    def make():
        calls.append(1)
        time.sleep(0.3)
        return [{"id": "a"}]

    got = []
    readers = [threading.Thread(target=lambda: got.append(store.kept_folder(folder, make))) for _ in range(8)]
    for r in readers:
        r.start()
    for r in readers:
        r.join()
    assert len(calls) == 1
    assert got == [[{"id": "a"}]] * 8
    got[0][0]["id"] = "changed"  # each has its own copy
    assert got[1][0]["id"] == "a"


def test_a_failed_read_is_read_again_by_the_others(tmp_path):
    folder = tmp_path / "records"
    folder.mkdir()
    started = threading.Event()
    calls = []

    def make():
        calls.append(1)
        if len(calls) == 1:
            started.set()
            time.sleep(0.2)
            raise OSError("gone")
        return ["ok"]

    errors, got = [], []

    def first():
        try:
            store.kept_folder(folder, make)
        except OSError as exc:
            errors.append(exc)

    a = threading.Thread(target=first)
    a.start()
    started.wait()
    b = threading.Thread(target=lambda: got.append(store.kept_folder(folder, make)))
    b.start()
    a.join()
    b.join()
    assert len(errors) == 1 and got == [["ok"]]
    assert not store._FLIGHTS
