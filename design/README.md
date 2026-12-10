# Design

Source of the Swim design canvas (Claude design artifact).

- `Main.dc.html`: the interactive prototype (inbox, thread, admin; dark and light; one palette per workspace).
- `Palettes.dc.html`: the palette generated from each colour of the bank.
- `canvas.json`: the canvas index.

These files render inside the design canvas, not as standalone pages.
- `logo/`: the Swim wordmark (`swim.svg`, and `swim-dark.svg` for dark backgrounds), the README's animated wordmark, whose cells live a few generations of Conway's Game of Life and come back (`swim.gif`, `swim-dark.gif`, made from `swim.svg` by `scripts/logo-gif.py`), the S on its own (`swim-s.svg`) and the app icon
  (`swim-icon.svg`), drawn from the glyphs in `swim/web/life.js`.
