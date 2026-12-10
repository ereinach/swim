#!/usr/bin/env python3
"""The README's animated logo: the wordmark's cells live a few generations of Conway's Game of Life, then come back.

    python3 scripts/logo-gif.py          writes design/logo/swim.gif and swim-dark.gif

The wordmark is already a grid of cells (design/logo/swim.svg, one 8-unit square every 10 units). The animation holds
it, lets it live (each cell that dies fades out over a few frames), then plays that life backwards, so the soup gathers
back into the word and the loop closes on itself. Standard library only: the GIF is written here (LZW and all).
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "design" / "logo"
PAD = 2  # cells of room around the word, in the picture
FIELD = 30  # cells of room beyond the picture, so what leaves it does not bounce back
SCALE = 2  # pixels per unit of the SVG: a cell is 20 px, its square 16 px (shown at half size, sharp on a retina screen)
GENS = 36  # generations lived before going back
FADE = 4  # frames a dead cell takes to fade out
HOLD, STEP = 250, 9  # hundredths of a second: the word held, each generation
THEMES = {"swim.gif": ("#111111", "#ffffff"), "swim-dark.gif": ("#f5f5f5", "#0d1117")}  # cells, GitHub's page


def cells() -> set[tuple[int, int]]:
    svg = (LOGO / "swim.svg").read_text()
    return {((int(x) - 1) // 10, (int(y) - 1) // 10) for x, y in re.findall(r'<rect x="(\d+)" y="(\d+)"', svg)}


def lives(start: set) -> list[set]:
    w = max(x for x, _ in start) + 1 + 2 * PAD
    h = max(y for _, y in start) + 1 + 2 * PAD
    inside = lambda x, y: -FIELD <= x < w + FIELD and -FIELD <= y < h + FIELD
    gen = {(x + PAD, y + PAD) for x, y in start}
    out = [gen]
    for _ in range(GENS):
        count: dict[tuple[int, int], int] = {}
        for x, y in gen:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx or dy:
                        count[(x + dx, y + dy)] = count.get((x + dx, y + dy), 0) + 1
        gen = {c for c, n in count.items() if inside(*c) and (n == 3 or (n == 2 and c in gen))}
        out.append(gen)
    return out


def shades(gens: list[set]) -> list[dict]:
    """Each frame's cells and their shade: 0 alive, 1..FADE dead that many generations ago."""
    frames, last = [], {}
    for i, gen in enumerate(gens):
        for c in gen:
            last[c] = i
        frames.append({c: i - at for c, at in last.items() if i - at <= FADE})
    return frames


def rgb(hex_: str) -> tuple[int, int, int]:
    return tuple(int(hex_[i:i + 2], 16) for i in (1, 3, 5))


def palette(fg: str, bg: str) -> bytes:
    f, b = rgb(fg), rgb(bg)
    cols = [b]  # 0: transparent
    for s in range(FADE + 1):  # 1 + shade
        t = s / (FADE + 1)
        cols.append(tuple(round(f[k] + (b[k] - f[k]) * t) for k in range(3)))
    cols += [b] * (8 - len(cols))
    return b"".join(bytes(c) for c in cols)


def square() -> list[tuple[int, int]]:
    """The pixels of one cell's square, its corners rounded as the SVG's rx=2."""
    side, r = 8 * SCALE, 2 * SCALE
    px = []
    for y in range(side):
        for x in range(side):
            cx = min(max(x + 0.5, r), side - r)
            cy = min(max(y + 0.5, r), side - r)
            if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r * r:
                px.append((x, y))
    return px


def draw(frame: dict, w: int, h: int, sq) -> bytes:
    cell = 10 * SCALE
    img = bytearray(w * h)
    for (cx, cy), s in frame.items():
        if 0 <= cx < w // cell and 0 <= cy < h // cell:
            ox, oy = cx * cell + SCALE, cy * cell + SCALE
            for x, y in sq:
                img[(oy + y) * w + ox + x] = 1 + s
    return bytes(img)


def lzw(pixels: bytes, size: int = 3) -> bytes:
    clear, end = 1 << size, (1 << size) + 1
    codes: list[tuple[int, int]] = [(clear, size + 1)]  # (code, width)
    table: dict[tuple[int, int], int] = {}  # (prefix code, pixel) → code
    nxt, width = end + 1, size + 1
    cur = pixels[0]
    for p in pixels[1:]:
        code = table.get((cur, p))
        if code is not None:
            cur = code
            continue
        codes.append((cur, width))
        if nxt < 4096:
            table[(cur, p)] = nxt
            nxt += 1
            if nxt > (1 << width) and width < 12:
                width += 1
        else:
            codes.append((clear, width))
            table, nxt, width = {}, end + 1, size + 1
        cur = p
    codes.append((cur, width))
    codes.append((end, width))
    bits, n, out = 0, 0, bytearray()
    for code, wd in codes:
        bits |= code << n
        n += wd
        while n >= 8:
            out.append(bits & 255)
            bits >>= 8
            n -= 8
    if n:
        out.append(bits & 255)
    return bytes(out)


def gif(frames: list[tuple[bytes, int]], w: int, h: int, pal: bytes) -> bytes:
    out = bytearray(b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF2, 0, 0) + pal)
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    for img, delay in frames:
        out += b"\x21\xf9\x04" + struct.pack("<BHBB", 0x09, delay, 0, 0)  # restore to background, colour 0 transparent
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0) + b"\x03"
        data = lzw(img)
        for i in range(0, len(data), 255):
            out += bytes([len(data[i:i + 255])]) + data[i:i + 255]
        out += b"\x00"
    return bytes(out + b"\x3b")


def main() -> None:
    start = cells()
    cols, rows = max(x for x, _ in start) + 1 + 2 * PAD, max(y for _, y in start) + 1 + 2 * PAD
    w, h = cols * 10 * SCALE, rows * 10 * SCALE
    sq = square()
    life = shades(lives(start))
    pics = [draw(f, w, h, sq) for f in life]
    # the word held, life, then life backwards back to the word; same frames in a row are merged
    seq = [(pics[0], HOLD)] + [(p, STEP) for p in pics[1:]] + [(p, STEP) for p in reversed(pics[1:-1])]
    merged: list[tuple[bytes, int]] = []
    for img, d in seq:
        if merged and merged[-1][0] == img:
            merged[-1] = (img, merged[-1][1] + d)
        else:
            merged.append((img, d))
    for name, (fg, bg) in THEMES.items():
        (LOGO / name).write_bytes(gif(merged, w, h, palette(fg, bg)))
        print(f"{name}: {w}x{h}, {len(merged)} frames, {(LOGO / name).stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
