"""What someone typed or ticked in a fillable PDF.

The boxes sit on top of the page and are not part of its text, so a filled-in form
otherwise reads as a blank one.
"""

from __future__ import annotations

import ctypes
import re

_TEXT_LIKE = ("FPDF_FORMFIELD_TEXTFIELD", "FPDF_FORMFIELD_COMBOBOX", "FPDF_FORMFIELD_LISTBOX")
_TICKS = ("FPDF_FORMFIELD_CHECKBOX", "FPDF_FORMFIELD_RADIOBUTTON")


def _string(read, *args) -> str:
    size = read(*args, None, 0)
    if size <= 2:
        return ""
    buffer = (ctypes.c_ushort * (size // 2 + 1))()
    read(*args, buffer, size)
    return bytes(buffer).decode("utf-16-le", errors="ignore").split("\0")[0].strip()


def _tidy(text: str) -> str:
    text = re.sub(r"(?:\s*\.){3,}", " ", text)
    return re.sub(r"\s+", " ", text).strip(" :.")


def _printed_label(textpage, left: float, bottom: float, right: float, top: float, tick: bool) -> str:
    """The words printed beside or above a box."""

    def words(*box: float) -> str:
        lines = textpage.get_text_bounded(*box).strip().splitlines()
        return _tidy(" ".join(lines[-2:]))

    beside = (right, bottom - 1, right + 220, top + 1) if tick else (left - 220, bottom, left, top)
    above = (left - 4, top, max(right, left + 200), top + 22)
    for box in (beside, above):
        text = words(*box)
        if re.search(r"[^\W\d_]{2,}", text):
            return text[:160] if tick else text[-160:]
    return ""


def filled_in(form, page) -> list[str]:
    """``Label: value`` for each box on the page that has something in it."""
    import pypdfium2.raw as c

    text_like = {getattr(c, name) for name in _TEXT_LIKE}
    ticks = {getattr(c, name) for name in _TICKS}
    lines: list[str] = []
    textpage = page.get_textpage()
    try:
        for index in range(c.FPDFPage_GetAnnotCount(page)):
            annot = c.FPDFPage_GetAnnot(page, index)
            if not annot:
                continue
            try:
                kind = c.FPDFAnnot_GetFormFieldType(form, annot)
                tick = kind in ticks
                if tick:
                    value = "Yes" if c.FPDFAnnot_IsChecked(form, annot) else ""
                elif kind in text_like:
                    value = _string(c.FPDFAnnot_GetFormFieldValue, form, annot)
                else:
                    continue
                if not value:
                    continue
                box = c.FS_RECTF()
                if not c.FPDFAnnot_GetRect(annot, box):
                    continue
                bottom, top = sorted((box.bottom, box.top))
                label = _tidy(
                    _string(c.FPDFAnnot_GetFormFieldAlternateName, form, annot)
                ) or _printed_label(textpage, box.left, bottom, box.right, top, tick)
                lines.append(f"{label}: {value}" if label else value)
            finally:
                c.FPDFPage_CloseAnnot(annot)
    finally:
        textpage.close()
    return lines
