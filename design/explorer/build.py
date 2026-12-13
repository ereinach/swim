"""Builds each explorer mockup as one self-contained HTML file: src/shared.css and src/shared.js inlined with its own script.

Run: python3 design/explorer/build.py
"""
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "src"
VIEWS = {"a-columns": "Columns", "b-tree": "Tree and list", "c-grid": "Grid", "d-palette": "Palette", "e-explorer": "Columns and grid"}

for slug, name in VIEWS.items():
    view = SRC / f"{slug}.js"
    if not view.exists():
        continue
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Explorer · {name}</title>
<style>
{(SRC / "shared.css").read_text()}
</style></head>
<body>
<script>
{(SRC / "shared.js").read_text()}
{view.read_text()}
</script>
</body></html>
"""
    (HERE / f"{slug}.html").write_text(page)
    print("built", slug + ".html")
