"""Office documents read for the screen: spreadsheets as rows, word-processor files as paragraphs.

A file the browser cannot show by itself (a spreadsheet, a Word document) is read here into plain data,
which the page draws as the projector draws a CSV (`view`, asked with `?view=1` on a file's route: the
knowledge base, a projection, an upload). `.xlsx`, `.xlsm`, `.ods`, `.docx` and `.odt` are zipped XML,
read with the standard library. The old binary `.xls` and `.doc` are read by LibreOffice when it is
installed (converted to their zipped kind in a folder of their own), and otherwise refused with why.
Standard library only.
"""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

SHEETS = {".xlsx", ".xlsm", ".ods", ".xls"}
WORDS = {".docx", ".odt", ".doc"}
KINDS = SHEETS | WORDS
ROWS = 5000      # rows kept per sheet: the page shows fewer
COLS = 200       # columns kept per row
CELLS = 400_000  # cells read in all, so a huge file never fills the server's memory

_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_TX = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def view(p: Path) -> dict:
    """What the page draws: {"sheets": [{"name", "rows", "more"}]} or {"paragraphs": [...]}. ValueError says why not."""
    kind = p.suffix.lower()
    if kind not in KINDS:
        raise ValueError(f"{kind or 'this file'} is not a spreadsheet nor a text document")
    if kind in (".xls", ".doc"):
        return _converted(p, "xlsx" if kind == ".xls" else "docx")
    try:
        with zipfile.ZipFile(p) as z:
            if kind in (".xlsx", ".xlsm"):
                return {"sheets": _xlsx(z)}
            if kind == ".ods":
                return {"sheets": _ods(z)}
            if kind == ".docx":
                return {"paragraphs": _docx(z)}
            return {"paragraphs": _odt(z)}
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ValueError(f"this {kind} file could not be read ({e.__class__.__name__})") from None


def _converted(p: Path, to: str) -> dict:
    office = shutil.which("soffice") or shutil.which("libreoffice") \
        or next((c for c in ("/Applications/LibreOffice.app/Contents/MacOS/soffice",) if Path(c).exists()), None)
    if not office:
        raise ValueError(f"an old {p.suffix} file is read with LibreOffice, which is not installed here. "
                         f"Open it and save it as .{to}, or install LibreOffice.")
    with tempfile.TemporaryDirectory() as d:
        try:
            subprocess.run([office, "--headless", "--norestore", f"-env:UserInstallation=file://{d}/profile",
                            "--convert-to", to, "--outdir", d, str(p)], capture_output=True, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            raise ValueError(f"LibreOffice took too long to read this {p.suffix} file") from None
        out = Path(d) / (p.stem + "." + to)
        if not out.is_file():
            raise ValueError(f"LibreOffice could not read this {p.suffix} file")
        return view(out)


class _Budget:
    def __init__(self):
        self.left = CELLS


def _trim(rows: list[list[str]]) -> list[list[str]]:
    """Empty rows at the end and empty columns at the right taken off."""
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((max((i + 1 for i, v in enumerate(r) if v), default=0) for r in rows), default=0)
    return [(r + [""] * width)[:width] for r in rows]


# ---- .xlsx

def _col(ref: str) -> int:
    n = 0
    for c in re.match(r"[A-Z]*", ref).group():
        n = n * 26 + ord(c) - 64
    return n - 1


def _xlsx(z: zipfile.ZipFile) -> list[dict]:
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(_X + "si"):
            shared.append("".join(t.text or "" for t in si.iter(_X + "t")))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).iter(_PR + "Relationship"):
            target = r.get("Target", "")
            rels[r.get("Id")] = target.lstrip("/") if target.startswith("/") else "xl/" + target
    dates = _xlsx_dates(z) if "xl/styles.xml" in names else set()
    budget, out = _Budget(), []
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(_X + "sheet"):
        path = rels.get(s.get(_R + "id"), "")
        if path not in names:
            continue
        rows, more = _xlsx_rows(z.read(path), shared, dates, budget)
        out.append({"name": s.get("name") or f"Sheet {len(out) + 1}", "rows": rows, "more": more})
    return out


def _xlsx_dates(z: zipfile.ZipFile) -> set[int]:
    """The style indexes whose number format is a date, so a serial number reads as one."""
    root = ET.fromstring(z.read("xl/styles.xml"))
    custom = {int(f.get("numFmtId")): f.get("formatCode", "") for f in root.iter(_X + "numFmt")}
    is_date = lambda i: 14 <= i <= 22 or 45 <= i <= 47 or (i in custom and re.search(r"[dy]|(?<![\[a-z])m(?!s)", re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom[i].lower())))
    xfs = root.find(_X + "cellXfs")
    return {n for n, xf in enumerate(xfs if xfs is not None else []) if is_date(int(xf.get("numFmtId", 0)))}


def _serial_day(v: str) -> str:
    try:
        f = float(v)
        d = datetime(1899, 12, 30) + timedelta(days=f)
    except (ValueError, OverflowError):
        return v
    return d.strftime("%Y-%m-%d" if f == int(f) else "%Y-%m-%d %H:%M")


def _xlsx_rows(xml: bytes, shared: list[str], dates: set[int], budget: _Budget):
    rows: list[list[str]] = []
    more = False
    for _, el in ET.iterparse(io.BytesIO(xml)):
        if el.tag != _X + "row":
            continue
        if len(rows) >= ROWS or budget.left <= 0:
            more = True
            break
        at = int(el.get("r") or len(rows) + 1) - 1
        while len(rows) < at and len(rows) < ROWS:
            rows.append([])
        row: list[str] = []
        for c in el.iter(_X + "c"):
            i = _col(c.get("r", "")) if c.get("r") else len(row)
            if i >= COLS:
                continue
            t, v = c.get("t"), c.find(_X + "v")
            if t == "s" and v is not None:
                val = shared[int(v.text)] if (v.text or "").isdigit() and int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(_X + "t"))
            elif t == "b" and v is not None:
                val = "TRUE" if v.text == "1" else "FALSE"
            else:
                val = (v.text or "") if v is not None else ""
                if val and int(c.get("s") or 0) in dates:
                    val = _serial_day(val)
            row += [""] * (i - len(row))
            row.append(val)
            budget.left -= 1
        rows.append(row)
        el.clear()
    return _trim(rows[:ROWS]), more


# ---- .ods

def _ods_text(cell) -> str:
    return "\n".join("".join(p.itertext()) for p in cell.iter(_TX + "p"))


def _ods(z: zipfile.ZipFile) -> list[dict]:
    root = ET.fromstring(z.read("content.xml"))
    budget, out = _Budget(), []
    for t in root.iter(_T + "table"):
        rows: list[list[str]] = []
        more = False
        for r in t.iter(_T + "table-row"):
            repeat = min(int(r.get(_T + "number-rows-repeated", 1)), ROWS)
            row: list[str] = []
            for c in r:
                if c.tag not in (_T + "table-cell", _T + "covered-table-cell"):
                    continue
                n = min(int(c.get(_T + "number-columns-repeated", 1)), COLS)
                kind = c.get(_O + "value-type")
                val = c.get(_O + "date-value") if kind == "date" else _ods_text(c)
                row += [val or ""] * n
                if len(row) >= COLS:
                    break
            row = row[:COLS]
            for _ in range(repeat if any(row) else min(repeat, 1)):
                if len(rows) >= ROWS or budget.left <= 0:
                    more = True
                    break
                rows.append(list(row))
                budget.left -= len(row)
            if more:
                break
        out.append({"name": t.get(_T + "name") or f"Sheet {len(out) + 1}", "rows": _trim(rows), "more": more})
    return out


# ---- .docx, .odt

PARAGRAPHS = 20_000


def _docx(z: zipfile.ZipFile) -> list[str]:
    out = []
    body = ET.fromstring(z.read("word/document.xml")).find(_W + "body")
    for p in (body.iter(_W + "p") if body is not None else []):
        text = "".join(t.text or "" if t.tag == _W + "t" else "\t" if t.tag == _W + "tab" else "\n"
                       for t in p.iter() if t.tag in (_W + "t", _W + "tab", _W + "br"))
        out.append(text)
        if len(out) >= PARAGRAPHS:
            break
    return out


def _odt(z: zipfile.ZipFile) -> list[str]:
    root = ET.fromstring(z.read("content.xml"))
    return ["".join(p.itertext()) for p in root.iter() if p.tag in (_TX + "p", _TX + "h")][:PARAGRAPHS]
