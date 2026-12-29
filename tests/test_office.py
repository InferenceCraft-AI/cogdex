import zipfile
from pathlib import Path

import pytest

from cogdex import office

_X = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_RELS = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{}</Relationships>'


def _zip(path: Path, parts: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as package:
        for name, text in parts.items():
            package.writestr(name, text)
    return path


def _workbook(path: Path, rows: str) -> Path:
    return _zip(path, {
        "xl/workbook.xml": f'<workbook {_X}><sheets><sheet name="Bills" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _RELS.format('<Relationship Id="r1" Target="worksheets/sheet1.xml"/>'),
        "xl/sharedStrings.xml": f"<sst {_X}><si><t>Bill</t></si><si><t>Due</t></si><si><t>Amount</t></si><si><r><t>Wa</t></r><r><t>ter</t></r></si></sst>",
        "xl/styles.xml": f'<styleSheet {_X}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f"<worksheet {_X}><sheetData>{rows}</sheetData></worksheet>",
    })


def test_a_spreadsheet_row_names_its_columns(tmp_path) -> None:
    book = _workbook(
        tmp_path / "Bills.xlsx",
        '<row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
        '<row><c r="A2" t="s"><v>3</v></c><c r="B2" s="1"><v>46402</v></c><c r="C2"><v>61.199999999999996</v></c></row>'
        '<row><c r="A3" t="s"><v>3</v></c><c r="C3"><v>58</v></c></row>',
    )
    assert office.read(book).splitlines() == [
        "Sheet: Bills", "Bill | Due | Amount",
        "Bill: Water; Due: 2027-01-15; Amount: 61.2",
        "Bill: Water; Amount: 58",
    ]


def test_a_csv_from_another_country_is_read(tmp_path) -> None:
    path = tmp_path / "list.csv"
    path.write_bytes("Name;Città\nZoë;Forlì\n".encode("cp1252"))
    assert office.read(path).splitlines()[-1] == "Name: Zoë; Città: Forlì"


def test_slides_come_in_the_order_they_are_shown(tmp_path) -> None:
    a = 'xmlns:a="a"'
    slide = f"<sld {a}><a:p><a:r><a:t>{{}}</a:t></a:r></a:p></sld>"
    deck = _zip(tmp_path / "talk.pptx", {
        "ppt/presentation.xml": '<p xmlns:r="r"><sldId id="256" r:id="r2"/><sldId id="257" r:id="r1"/></p>',
        "ppt/_rels/presentation.xml.rels": _RELS.format(
            '<Relationship Id="r1" Target="slides/slide1.xml"/><Relationship Id="r2" Target="slides/slide2.xml"/>'),
        "ppt/slides/slide1.xml": slide.format("Second"),
        "ppt/slides/slide2.xml": slide.format("First"),
    })
    assert office.read(deck) == "Slide 1\nFirst\n\nSlide 2\nSecond"


def test_an_email_keeps_who_when_and_what_was_attached(tmp_path) -> None:
    path = tmp_path / "trip.eml"
    path.write_text(
        "From: Ava <ava@example.com>\nTo: sam@example.com\nSubject: Trip\nMIME-Version: 1.0\n"
        'Content-Type: multipart/mixed; boundary="b"\n\n--b\nContent-Type: text/html\n\n'
        "<style>p{color:red}</style><p>Gate <b>12</b></p><script>x()</script>\n--b\n"
        'Content-Type: application/pdf\nContent-Disposition: attachment; filename="ticket.pdf"\n\nx\n--b--\n'
    )
    assert office.read(path) == (
        "From: Ava <ava@example.com>\nTo: sam@example.com\nSubject: Trip\nAttached: ticket.pdf\n\nGate 12"
    )


@pytest.mark.parametrize("name", ["a.xlsx", "a.pptx"])
def test_a_damaged_office_file_is_refused(tmp_path, name) -> None:
    (tmp_path / name).write_bytes(b"PK not really")
    with pytest.raises(ValueError, match="damaged"):
        office.read(tmp_path / name)


def test_a_spreadsheet_that_would_expand_in_memory_is_refused(tmp_path) -> None:
    bomb = _zip(tmp_path / "a.xlsx", {"xl/workbook.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><workbook>&a;</workbook>'})
    with pytest.raises(ValueError):
        office.read(bomb)
