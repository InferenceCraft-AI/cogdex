"""Spreadsheets, slides, saved emails and web pages, as text.

A table row is written with its column names ("Coach: Priya; Monday: 4:00 pm"), so
that a row still makes sense when it is found on its own.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

TABLE_SUFFIXES = {".xlsx", ".csv", ".tsv"}
SUFFIXES = TABLE_SUFFIXES | {".pptx", ".eml", ".html", ".htm"}

# A spreadsheet of a few thousand rows is a list worth asking about. Hundreds of
# thousands is an export that would keep the assistant busy for hours.
MAX_ROWS = 5_000
# A small file can unpack to gigabytes.
MAX_UNPACKED = 200_000_000


def read(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix == ".xlsx":
            return _workbook(path)
        if suffix in {".csv", ".tsv"}:
            return _delimited(path)
        if suffix == ".pptx":
            return _slides(path)
        if suffix == ".eml":
            return _email(path)
        return _page(_decode(path.read_bytes()))
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise ValueError(f"{path.name} is damaged or is not really a {suffix} file.") from exc


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


# --- tables -----------------------------------------------------------------------


def _is_number(value: str) -> bool:
    return bool(re.fullmatch(r"[-+($€£]*\d[\d.,%)\s]*", value))


def table(rows: Iterable[list[str]]) -> list[str]:
    """One line per row, each value named by its column when there is a header row."""
    kept = [[cell.strip() for cell in row] for row in rows]
    kept = [row for row in kept if any(row)]
    if not kept:
        return []
    width = max(sum(map(bool, row)) for row in kept)
    lines: list[str] = []
    header: list[str] | None = None
    for row in kept:
        filled = [cell for cell in row if cell]
        if header is None:
            names = width > 1 and len(filled) == width and not any(map(_is_number, filled))
            if names and len(kept) > 1:
                header = row
            lines.append(" | ".join(filled))
            continue
        lines.append(
            "; ".join(
                f"{header[i]}: {cell}" if i < len(header) and header[i] else cell
                for i, cell in enumerate(row)
                if cell
            )
        )
    return lines


def _delimited(path: Path) -> str:
    text = _decode(path.read_bytes())
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:8192], ",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if path.suffix.lower() == ".tsv" else csv.excel
    rows = []
    for row in csv.reader(io.StringIO(text), dialect):
        rows.append(row)
        if len(rows) > MAX_ROWS:
            break
    return "\n".join(table(rows))


# --- Office files -----------------------------------------------------------------


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _all(node: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in node.iter() if _name(child.tag) == name]


def _open(path: Path) -> zipfile.ZipFile:
    package = zipfile.ZipFile(path)
    if sum(item.file_size for item in package.infolist()) > MAX_UNPACKED:
        package.close()
        raise ValueError(f"{path.name} is too large to read.")
    return package


def _xml(package: zipfile.ZipFile, name: str) -> ET.Element:
    data = package.read(name)
    # Office never writes a DTD. One could expand to fill memory.
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data:
        raise ValueError("This file is not a valid Office document.")
    return ET.fromstring(data)


def _targets(package: zipfile.ZipFile, part: str) -> dict[str, str]:
    """Relationship id to the part it points at."""
    folder, _, name = part.rpartition("/")
    rels = f"{folder}/_rels/{name}.rels"
    if rels not in package.namelist():
        return {}
    found = {}
    for rel in _all(_xml(package, rels), "Relationship"):
        target = rel.get("Target", "")
        pieces: list[str] = [] if target.startswith("/") else folder.split("/")
        for piece in target.strip("/").split("/"):
            if piece == "..":
                pieces = pieces[:-1]
            else:
                pieces.append(piece)
        found[rel.get("Id", "")] = "/".join(pieces)
    return found


def _rel_id(node: ET.Element) -> str:
    return next((v for k, v in node.attrib.items() if k.endswith("}id")), "")


_BUILTIN_DATES = {*range(14, 18), 22}
_BUILTIN_TIMES = {*range(18, 22), *range(45, 48)}


def _number_kinds(package: zipfile.ZipFile) -> list[str]:
    """For each cell style: "date", "time" or ""."""
    if "xl/styles.xml" not in package.namelist():
        return []
    styles = _xml(package, "xl/styles.xml")
    custom = {}
    for fmt in _all(styles, "numFmt"):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", fmt.get("formatCode", "")).lower()
        kind = "date" if re.search(r"[yd]", code) else "time" if "h" in code or "ss" in code else ""
        custom[int(fmt.get("numFmtId", 0))] = kind
    cells = next((n for n in styles if _name(n.tag) == "cellXfs"), None)
    kinds = []
    for xf in cells if cells is not None else []:
        number = int(xf.get("numFmtId", 0))
        builtin = "date" if number in _BUILTIN_DATES else "time" if number in _BUILTIN_TIMES else ""
        kinds.append(custom.get(number, builtin))
    return kinds


def _cell_number(raw: str, kind: str, epoch: datetime) -> str:
    try:
        value = float(raw)
    except ValueError:
        return raw
    if kind and 0 <= value < 2_958_466:
        when = epoch + timedelta(seconds=round(value * 86_400))
        clock = f"{when:%H:%M}"
        if kind == "time" and value < 1:
            return clock
        return f"{when:%Y-%m-%d}" + (f" {clock}" if value % 1 else "")
    # 0.1 + 0.2 is stored as 0.30000000000000004.
    return f"{value:.10g}" if abs(value) < 1e10 else raw


def _workbook(path: Path) -> str:
    with _open(path) as package:
        names = package.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [
                "".join(t.text or "" for t in _all(item, "t"))
                for item in _all(_xml(package, "xl/sharedStrings.xml"), "si")
            ]
        kinds = _number_kinds(package)
        book = _xml(package, "xl/workbook.xml")
        old_mac = any(p.get("date1904") in {"1", "true"} for p in _all(book, "workbookPr"))
        # A spreadsheet date has no time zone.
        epoch = datetime(1904, 1, 1) if old_mac else datetime(1899, 12, 30)  # noqa: DTZ001
        targets = _targets(package, "xl/workbook.xml")
        parts, budget = [], MAX_ROWS
        for sheet in _all(book, "sheet"):
            part = targets.get(_rel_id(sheet))
            if part not in names or "worksheet" not in part or budget <= 0:
                continue
            rows = []
            for row in _all(_xml(package, part), "row")[:budget]:
                cells: list[str] = []
                for cell in _all(row, "c"):
                    letters = re.match(r"[A-Z]+", cell.get("r", ""))
                    if letters:
                        column = 0
                        for letter in letters[0]:
                            column = column * 26 + ord(letter) - 64
                        cells += [""] * (min(column, 500) - 1 - len(cells))
                    cells.append(_cell(cell, shared, kinds, epoch))
                rows.append(cells)
            budget -= len(rows)
            lines = table(rows)
            if lines:
                parts.append("\n".join([f"Sheet: {sheet.get('name', '')}", *lines]))
    return "\n\n".join(parts)


def _cell(cell: ET.Element, shared: list[str], kinds: list[str], epoch: datetime) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in _all(cell, "t"))
    raw = next((n.text or "" for n in cell if _name(n.tag) == "v"), "")
    if not raw:
        return ""
    if kind == "s":
        return shared[int(raw)] if int(raw) < len(shared) else ""
    if kind == "b":
        return "Yes" if raw == "1" else "No"
    if kind != "n":
        return raw
    style = int(cell.get("s", 0))
    return _cell_number(raw, kinds[style] if style < len(kinds) else "", epoch)


def _paragraphs(node: ET.Element) -> list[str]:
    lines = ["".join(t.text or "" for t in _all(p, "t")).strip() for p in _all(node, "p")]
    return [line for line in lines if line]


def _slides(path: Path) -> str:
    with _open(path) as package:
        deck = "ppt/presentation.xml"
        targets = _targets(package, deck)
        order = [targets.get(_rel_id(s)) for s in _all(_xml(package, deck), "sldId")]
        parts = []
        for number, part in enumerate(filter(None, order), 1):
            slide = _xml(package, part)
            lines = [f"Slide {number}"]
            in_tables: set[ET.Element] = set()
            for grid in _all(slide, "tbl"):
                in_tables.update(_all(grid, "p"))
            for node in slide.iter():
                if _name(node.tag) == "p" and node not in in_tables:
                    text = "".join(t.text or "" for t in _all(node, "t")).strip()
                    if text:
                        lines.append(text)
                elif _name(node.tag) == "tbl":
                    lines += table(
                        [" ".join(_paragraphs(cell)) for cell in _all(row, "tc")]
                        for row in _all(node, "tr")
                    )
            for notes in _targets(package, part).values():
                if "notesSlide" in notes and notes in package.namelist():
                    said = [t for t in _paragraphs(_xml(package, notes)) if not t.isdigit()]
                    if said:
                        lines.append("Notes: " + " ".join(said))
            if len(lines) > 1:
                parts.append("\n".join(lines))
    return "\n\n".join(parts)


# --- email and web pages ----------------------------------------------------------


class _Text(HTMLParser):
    _HIDDEN = frozenset({"script", "style", "head", "template"})
    _BREAKS = frozenset({"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "hr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0
        self.rows: list[list[str]] = []
        self.depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self._HIDDEN:
            self.hidden += 1
        elif tag in {"td", "th"}:
            self.parts.append("  ")
        elif tag == "tr" or tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag == "tr" or tag in self._BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def _page(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    lines = [line.strip() for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def _email(path: Path) -> str:
    message = message_from_bytes(path.read_bytes(), policy=policy.default)
    head = [f"{name}: {message[name]}" for name in ("From", "To", "Date", "Subject") if message[name]]
    if not head:
        raise ValueError(f"{path.name} is not a saved email.")
    body = message.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        try:
            text = body.get_content()
        except (LookupError, UnicodeError):
            text = _decode(body.get_payload(decode=True) or b"")
        if body.get_content_subtype() == "html":
            text = _page(text)
    files = [part.get_filename() for part in message.iter_attachments() if part.get_filename()]
    if files:
        head.append(f"Attached: {', '.join(files)}")
    return "\n".join(head) + "\n\n" + text.strip()
