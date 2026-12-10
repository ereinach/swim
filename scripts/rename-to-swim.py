#!/usr/bin/env python3
"""Rename Swarmy to Swim in a checkout: the package, the files named after it, and every word in the tracked text files.

Run it from the root of a checkout, on any branch: `python3 scripts/rename-to-swim.py`. Safe to run again: what is
renamed already stays. A branch started before the rename is brought up to it this way before it is merged, so the
merge does not conflict on every line that says the old name.

Left as they are:
- a line holding the marker `legacy-name`: it names the old name on purpose (what still accepts it, swim/legacy.py);
- the files of KEEP, and what is under `swarmy/` once the package has moved: the old name's shims;
- binary files.

Standard library only. It does not commit: look at `git diff`, run the tests, commit.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

KEEP = {"scripts/rename-to-swim.py", "swim/legacy.py", "desktop/legacy.js", "tests/test_legacy.py"}
MARK = "legacy-name"
WORDS = [("SWARMY", "SWIM"), ("Swarmy", "Swim"), ("swarmy", "swim")]
PATTERN = re.compile("|".join(old for old, _ in WORDS))
NEW = dict(WORDS)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def rename(text: str) -> str:
    return "".join(line if MARK in line else PATTERN.sub(lambda m: NEW[m.group(0)], line)
                   for line in text.splitlines(keepends=True))


def main() -> int:
    if not Path(".git").exists() and not git("rev-parse", "--show-toplevel").strip():
        print("Run it from the root of a checkout.", file=sys.stderr)
        return 1
    moved = []
    if Path("swarmy/server.py").exists():  # the package, still under its old name  # legacy-name
        if Path("swim").exists():
            print("Both swarmy/ and swim/ hold the package: merge them by hand first.", file=sys.stderr)  # legacy-name
            return 1
        git("mv", "swarmy", "swim")  # legacy-name
        moved.append("swarmy/ -> swim/")  # legacy-name
    for path in git("ls-files").splitlines():
        name = Path(path).name
        if path in KEEP or path.startswith("swarmy/") or not PATTERN.search(name):  # legacy-name
            continue
        target = str(Path(path).with_name(rename(name)))
        git("mv", path, target)
        moved.append(f"{path} -> {target}")
    changed = 0
    for path in git("ls-files").splitlines():
        if path in KEEP or path.startswith("swarmy/"):  # legacy-name
            continue
        p = Path(path)
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8000]:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        new = rename(text)
        if new != text:
            p.write_text(new, encoding="utf-8")
            changed += 1
    for line in moved:
        print(line)
    print(f"{changed} files rewritten.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
