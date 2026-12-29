from pathlib import Path

from cogdex.memory.semantic import SemanticMemory


def _form(path: Path) -> Path:
    """One page: "Full name" beside a filled box, "Email" beside an empty one, a ticked box."""
    page = b"BT /F 12 Tf 50 700 Td (Full name) Tj 0 -40 Td (Email) Tj 30 -40 Td (I am a citizen) Tj ET"
    objects = [
        b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[5 0 R 6 0 R 7 0 R]/DR<</Font<</F 8 0 R>>>>/DA(/F 12 Tf)>>>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Annots[5 0 R 6 0 R 7 0 R]/Resources<</Font<</F 8 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(page), page),
        b"<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/V(Sam Rivera)/Rect[150 695 350 713]/P 3 0 R>>",
        b"<</Type/Annot/Subtype/Widget/FT/Tx/T(b)/Rect[150 655 350 673]/P 3 0 R>>",
        b"<</Type/Annot/Subtype/Widget/FT/Btn/T(c)/V/Yes/AS/Yes/Rect[50 615 65 630]/P 3 0 R/AP<</N<</Yes 9 0 R/Off 9 0 R>>>>>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        b"<</Type/XObject/Subtype/Form/BBox[0 0 15 15]/Length 0>>stream\n\nendstream",
    ]
    out, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj" % number + body + b"endobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
    path.write_bytes(out)
    return path


def test_what_was_typed_and_ticked_is_read_with_its_label(tmp_path) -> None:
    text = SemanticMemory(None).read_text(_form(tmp_path / "form.pdf"))  # type: ignore[arg-type]
    assert text.splitlines()[:2] == ["Full name: Sam Rivera", "I am a citizen: Yes"]
    assert "Email:" not in text
