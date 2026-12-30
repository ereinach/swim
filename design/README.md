# Design

Source of the Swim design canvas (Claude design artifact).

- `Main.dc.html`: the interactive prototype (inbox, thread, admin; dark and light; one palette per workspace).
- `Palettes.dc.html`: the palette generated from each colour of the bank.
- `canvas.json`: the canvas index.

These files render inside the design canvas, not as standalone pages.
- `logo/`: the Swim wordmark (`swim.svg`, and `swim-dark.svg` for dark backgrounds), the README's animated wordmark, whose cells live a few generations of Conway's Game of Life and come back (`swim.gif`, `swim-dark.gif`, made from `swim.svg` by `scripts/logo-gif.py`), the S on its own (`swim-s.svg`) and the app icon
  (`swim-icon.svg`), drawn from the glyphs in `swim/web/life.js`.
- The README's screenshots (`docs/images/*-light.png`, `*-dark.png`) are taken on a made-up world, never on real data: `uv run --with playwright python scripts/screenshots.py` builds it (`scripts/demo/world.py`), starts a separate Swim on it and photographs each screen. When a screen worth showing changes, add its data to the world and run it again.
- The storybook, `/storybook.html` in a running Swim (`swim/web/storybook.html`): every piece of the design as the app draws it, one story each, with the file that draws it.
