"""The conversation is drawn in pieces (piecesDraw, web/thread.js), never under the owner's cursor: a piece they type in
waits and is drawn when they leave it. Run in a real browser, the server's optional Chromium (Playwright); skipped without it."""
from pathlib import Path

import pytest

SRC = (Path(__file__).parent.parent / "swim" / "web" / "thread.js").read_text(encoding="utf-8")
CODE = SRC[SRC.index("/* Draw the conversation piece by piece"):SRC.index("/* What is on screen already says this")]
CHECK = r"""const box = document.getElementById('msgs'), out = [], ok = (c, w) => out.push((c ? 'PASS ' : 'FAIL ') + w);
const card = (t) => `<div class="m">${t}<input id="f" value="a"><button id="b">x</button></div>`;
piecesDraw(box, ['<p>one</p>', card('v1')]);
const f = document.getElementById('f'); f.focus(); f.value = 'typed';
piecesDraw(box, ['<p>one</p>', card('v2')]);
ok(document.activeElement === f && f.value === 'typed', 'focus and text kept while typing');
ok(box.textContent.includes('v1') && box.pieces[1].wait, 'the piece waits');
piecesDraw(box, ['<p>ONE</p>', card('v3')]);
ok(box.textContent.includes('ONE') && document.activeElement === f, 'other pieces still drawn');
document.getElementById('b').focus();
setTimeout(() => {
  ok(box.textContent.includes('v3') && !box.pieces[1].wait, 'drawn once the owner left the field');
  piecesDraw(box, ['<p>ONE</p>', card('v4')]);
  ok(box.textContent.includes('v4'), 'focus on a button does not hold the redraw');
  box.pieces = null; document.getElementById('f').focus(); piecesDraw(box, ['<p>ONE</p>', card('v5')]);
  ok(box.textContent.includes('v5'), 'an action (pieces reset) draws at once');
  document.getElementById('out').textContent = out.join('\n');
}, 20);
"""


def test_a_piece_the_owner_types_in_waits_until_they_leave_it():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # Playwright without its browser
            pytest.skip(f"no Chromium: {exc}")
        try:
            pg = b.new_page()
            pg.set_content('<div id=main><div id=msgs></div></div><pre id=out></pre>')
            pg.add_script_tag(content=CODE + CHECK)
            pg.wait_for_function("document.getElementById('out').textContent !== ''")
            out = pg.inner_text("#out").splitlines()
        finally:
            b.close()
    assert len(out) == 6 and all(x.startswith("PASS") for x in out), out
