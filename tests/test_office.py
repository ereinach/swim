"""Office documents read for the screen (swim/office.py): spreadsheets as rows, documents as paragraphs."""
import shutil
import zipfile

import pytest

from swim import office

X = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _xlsx(p):
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {X} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<sheets><sheet name="Money" r:id="rId1"/><sheet name="Empty" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f"<sst {X}><si><t>Name</t></si><si><r><t>Am</t></r><r><t>ount</t></r></si><si><t>Day</t></si></sst>")
        z.writestr("xl/styles.xml", f'<styleSheet {X}><numFmts><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
                   '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {X}><sheetData>'
                   '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="D1" t="s"><v>2</v></c></row>'
                   '<row r="3"><c r="A3" t="inlineStr"><is><t>Jane</t></is></c><c r="B3"><v>12.5</v></c><c r="D3" s="1"><v>46000</v></c>'
                   '<c r="E3" t="b"><v>0</v></c></row><row r="4"/></sheetData></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet {X}><sheetData/></worksheet>")


def test_xlsx_sheets_rows_and_dates(tmp_path):
    p = tmp_path / "books.xlsx"
    _xlsx(p)
    money, empty = office.view(p)["sheets"]
    assert money["name"] == "Money" and not money["more"]
    assert money["rows"] == [["Name", "Amount", "", "Day", ""], ["", "", "", "", ""], ["Jane", "12.5", "", "2025-12-09", "FALSE"]]
    assert empty == {"name": "Empty", "rows": [], "more": False}


T = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
     'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')


def test_ods_repeats_and_dates(tmp_path):
    p = tmp_path / "plan.ods"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("content.xml", f'<office:document-content {T}><office:body><office:spreadsheet><table:table table:name="Plan">'
                   '<table:table-row><table:table-cell><text:p>Task</text:p></table:table-cell>'
                   '<table:table-cell office:value-type="date" office:date-value="2026-12-16"><text:p>16/12</text:p></table:table-cell>'
                   '<table:table-cell table:number-columns-repeated="1000"/></table:table-row>'
                   '<table:table-row table:number-rows-repeated="2"><table:table-cell><text:p>x</text:p></table:table-cell></table:table-row>'
                   '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1000"/></table:table-row>'
                   '</table:table></office:spreadsheet></office:body></office:document-content>')
    (sheet,) = office.view(p)["sheets"]
    assert sheet["name"] == "Plan"
    assert sheet["rows"] == [["Task", "2026-12-16"], ["x", ""], ["x", ""]]


def test_documents_as_paragraphs(tmp_path):
    d = tmp_path / "letter.docx"
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   '<w:p><w:r><w:t>Dear </w:t></w:r><w:r><w:t>Jane,</w:t></w:r></w:p><w:p/><w:p><w:r><w:t>A</w:t><w:tab/><w:t>B</w:t></w:r></w:p>'
                   '</w:body></w:document>')
    assert office.view(d) == {"paragraphs": ["Dear Jane,", "", "A\tB"]}
    o = tmp_path / "note.odt"
    with zipfile.ZipFile(o, "w") as z:
        z.writestr("content.xml", f'<office:document-content {T}><office:body><office:text><text:h>Title</text:h>'
                   '<text:p>One <text:span>two</text:span></text:p></office:text></office:body></office:document-content>')
    assert office.view(o) == {"paragraphs": ["Title", "One two"]}


def test_refused_with_why(tmp_path, monkeypatch):
    bad = tmp_path / "broken.xlsx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="could not be read"):
        office.view(bad)
    with pytest.raises(ValueError, match="not a spreadsheet"):
        office.view(tmp_path / "a.txt")
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(office.Path, "exists", lambda self: False)
    old = tmp_path / "old.xls"
    old.write_bytes(b"\xd0\xcf")
    with pytest.raises(ValueError, match="LibreOffice"):
        office.view(old)
