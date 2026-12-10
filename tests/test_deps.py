"""deps.bring: a worktree gets the folder's node_modules (same lockfile only) and ignored .env files."""
import subprocess
from pathlib import Path

from swim import deps


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=t", *a], cwd=cwd, check=True, capture_output=True)


def make(tmp_path, lock_in_wt="L1"):
    root = tmp_path / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("node_modules/\n.env\n")
    (root / "package-lock.json").write_text("L1")
    (root / "a.txt").write_text("x")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "i.js").write_text("1")
    (root / ".env").write_text("KEY=1\n")
    wt = tmp_path / "wt"
    git(root, "worktree", "add", "-q", str(wt), "-b", "t")
    (wt / "package-lock.json").write_text(lock_in_wt)
    return root, wt


def test_links_modules_and_copies_env(tmp_path):
    root, wt = make(tmp_path)
    assert sorted(deps.bring(root, wt)) == [".env", "node_modules"]
    assert (wt / "node_modules").is_symlink() and (wt / "node_modules" / "pkg" / "i.js").read_text() == "1"
    assert (wt / ".env").read_text() == "KEY=1\n"
    status = subprocess.run(["git", "status", "--porcelain"], cwd=wt, capture_output=True, text=True).stdout
    assert "node_modules" not in status and ".env" not in status  # the link is never committed
    assert deps.bring(root, wt) == []  # again: nothing to add


def test_a_changed_lockfile_keeps_its_own_install(tmp_path):
    root, wt = make(tmp_path, lock_in_wt="L2")
    assert deps.bring(root, wt) == [".env"]
    assert not (wt / "node_modules").exists()


def test_never_overwrites_and_skips_tracked_env(tmp_path):
    root, wt = make(tmp_path)
    (wt / ".env").write_text("MINE=1\n")
    deps.bring(root, wt)
    assert (wt / ".env").read_text() == "MINE=1\n"
