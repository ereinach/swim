"""The gate at its old path, which agents started before the rename still call: Swim's gate, with the old names read as
the new (swim/legacy.py). Standard library only, as the gate is."""
import os
import runpy
import sys
from pathlib import Path

for k, v in list(os.environ.items()):
    if k.startswith("SWARMY_"):
        os.environ.setdefault("SWIM_" + k[7:], v)
here = Path(__file__).resolve().parent.parent / "swim" / "gate.py"
sys.path[0] = str(here.parent)
sys.argv[0] = str(here)
runpy.run_path(str(here), run_name="__main__")
