"""Form 1040 totals, from a PDF drawn the way tax software draws one. All values are made up."""

from pathlib import Path

import pytest

from cogdex import taxform
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.memory.semantic import SemanticMemory

# (row height, label, boxed line number, amount)
PAGE_ONE = [
    (700, "1040 U.S. Individual Income Tax Return 2025", "", ""),
    (680, "For the year Jan. 1-Dec. 31, 2025, or other tax year beginning", "", ""),
    (100, "Subtract line 10 from line 9. This is your adjusted gross income", "11a", "90,500"),
]
REFUND = [
    (700, "Form 1040 (2025)", "", ""),
    (600, "Subtract line 14 from line 11b. This is your taxable income", "15", "59,000"),
    (588, "Add lines 22 and 23. This is your total tax", "24", "6,600"),
    (576, "Add lines 25a through 25c", "25d", "7,850"),
    (564, "Add lines 25d, 26, and 32. These are your total payments", "33", "7,850"),
    (552, "Subtract line 24 from line 33. This is the amount you overpaid", "34", "1,250"),
    (540, "Amount of line 34 you want refunded to you.", "35a", "1,250"),
    (528, "Subtract line 33 from line 24. This is the amount you owe.", "", ""),
    (516, "For details on how to pay, see instructions", "37", ""),
]
OWES = [
    *REFUND[:3],
    (576, "Add lines 25a through 25c", "25d", "6,000"),
    (564, "Add lines 25d, 26, and 32. These are your total payments", "33", "6,000"),
    (552, "Subtract line 24 from line 33. This is the amount you overpaid", "34", ""),
    (540, "Amount of line 34 you want refunded to you.", "35a", ""),
    (528, "Subtract line 33 from line 24. This is the amount you owe.", "", ""),
    (516, "For details on how to pay, see instructions", "37", "600"),
]


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _form_pdf(pages: list[list[tuple[int, str, str, str]]], *, watermark: bool = False) -> bytes:
    """Every label first, then every amount, so text order separates the two."""
    objects = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for page in pages:
        draw = [f"BT /F1 8 Tf 1 0 0 1 60 {y} Tm ({_escape(label)}) Tj ET" for y, label, _, _ in page]
        draw += [f"BT /F1 8 Tf 1 0 0 1 480 {y} Tm ({box}) Tj ET" for y, _, box, _ in page if box]
        # The filled-in font sits about a point off the label's baseline.
        draw += [f"BT /F1 9 Tf 1 0 0 1 540 {y - 1} Tm ({amount}) Tj ET" for y, _, _, amount in page if amount]
        if watermark:
            draw.append("BT /F1 60 Tf 0.7 0.7 -0.7 0.7 120 420 Tm (Preparer Copy) Tj ET")
        stream = "\n".join(draw).encode()
        objects.append(b"<< /Length %d >>stream\n" % len(stream) + stream + b"\nendstream")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> >> >>" % len(objects)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _read(tmp_path: Path, data: bytes) -> str:
    path = tmp_path / "return.pdf"
    path.write_bytes(data)
    with Database(tmp_path / "t.db", embedding_dim=Settings().embedding_dim) as conn:
        return SemanticMemory(conn, Settings())._read_pdf(path)


@pytest.mark.parametrize("watermark", [False, True])
def test_refund_is_labelled_at_the_top_of_the_text(tmp_path: Path, watermark: bool) -> None:
    text = _read(tmp_path, _form_pdf([PAGE_ONE, REFUND], watermark=watermark))
    assert text.split("\n\n")[0].splitlines() == [
        "2025 FEDERAL TAX RETURN TOTALS (Form 1040):",
        "Adjusted gross income (AGI): $90,500",
        "Taxable income: $59,000",
        "Total tax: $6,600",
        "Federal income tax withheld: $7,850",
        "Total payments: $7,850",
        "Amount overpaid: $1,250",
        "Tax refund amount (refunded to you): $1,250",
    ]
    assert len(text.split("\n\n")[0]) < Settings().chunk_size


def test_amount_owed_is_read_from_the_row_below_its_label(tmp_path: Path) -> None:
    text = _read(tmp_path, _form_pdf([PAGE_ONE, OWES]))
    assert "Amount you owe: $600" in text
    assert "refund amount" not in text
    assert "Amount overpaid" not in text


def test_a_blank_form_gets_no_totals(tmp_path: Path) -> None:
    blank = [(y, label, box, "") for y, label, box, _ in REFUND]
    assert "TOTALS" not in _read(tmp_path, _form_pdf([blank]))


def test_schedules_and_other_documents_are_not_returns() -> None:
    assert taxform.is_return_page("Form 1040 (2025) Page 2")
    assert not taxform.is_return_page("Schedule 2 (Form 1040) 2025\nForm 1040 (2025)")
    assert not taxform.is_return_page("Attach to Form 1040, 1040-SR, or 1040-NR.")
    assert not taxform.is_return_page("Passport number N1234567")


def test_result_questions() -> None:
    for question in (
        "whats my 2025 tax return amount ?",
        "how much is my tax return for 2025",
        "do I owe any tax for 2025?",
        "How much did we owe on our 2025 taxes?",
    ):
        assert taxform.asks_for_result(question), question
    for question in (
        "What was the total tax amount on my 2025 tax return?",
        "How much income is on my tax return?",
        "How much do we owe on the property tax bill?",
        "How much do I owe on the car loan?",
        "Who prepared my tax return?",
    ):
        assert not taxform.asks_for_result(question), question


def _totals(path: str, body: str, year: str = "2025") -> dict:
    return {"source_path": path, "content": f"{year} FEDERAL TAX RETURN TOTALS (Form 1040):\n{body}\n"}


REFUNDED = _totals("/x/a.pdf", "Tax refund amount (refunded to you): $1,250\nAmount you owe: $0")
OWED = _totals("/x/b.pdf", "Amount you owe: $600")


def test_result_is_read_from_the_return_when_the_model_gives_up() -> None:
    ask = "do I owe any tax for 2025?"
    assert taxform.result_answer(ask, [REFUNDED]) == (
        "Your 2025 federal tax return shows a refund of $1,250.",
        "/x/a.pdf",
    )
    assert taxform.result_answer(ask, [OWED]) == (
        "Your 2025 federal tax return shows $600 owed.",
        "/x/b.pdf",
    )


def test_result_is_not_guessed() -> None:
    # Two returns, another year, another person, or no totals on file.
    assert taxform.result_answer("do I owe any tax for 2025?", [REFUNDED, OWED]) is None
    assert taxform.result_answer("do I owe any tax for 2024?", [REFUNDED]) is None
    assert taxform.result_answer("what is Maya's tax return amount in our files", [REFUNDED]) is None
    assert taxform.result_answer("what is Maya tax return amount", [REFUNDED]) is None
    assert taxform.result_answer("do I owe any tax?", [{"source_path": "/x/c.pdf", "content": "tax"}]) is None


JOINT = REFUNDED["content"] + (
    "AVA RIVERA 987-65-4329\n"
    + "MAYA ELENA RIVERA & SAM RIVERA 123-45-6789\nSCHEDULE\n" * 3
)


def test_a_named_persons_return_is_read_from_the_form() -> None:
    documents = {"/x/a.pdf": JOINT, "/x/b.pdf": OWED["content"]}
    expected = (
        "The 2025 federal tax return for Maya Elena Rivera and Sam Rivera shows a refund of $1,250.",
        "/x/a.pdf",
    )
    for question in (
        "whats Maya's tax return ?",
        "whats Maya's tax return amount ?",
        "whats mayas tax refund",
        "what is Sam's 2025 tax return amount?",
        "what is Maya Rivera's tax refund for 2025?",
    ):
        assert taxform.named_result(question, documents) == expected, question


def test_a_named_persons_return_is_not_guessed() -> None:
    documents = {"/x/a.pdf": JOINT}
    for question in (
        "whats Ava's tax return?",  # a dependent, who did not file it
        "whats Leo's tax return?",
        "what is Maya's son's tax return amount?",
        "whats Maya's 2024 tax return?",
        "whats Maya's state tax return amount?",
        "what is the date on Maya's tax return?",
        "what is the status of Maya's tax return?",
        "who prepared Maya's tax return?",
        "what is a tax return?",
    ):
        assert taxform.named_result(question, documents) is None, question
    two = {**documents, "/x/c.pdf": JOINT.replace("2025", "2024")}
    assert taxform.named_result("whats Maya's tax return?", two) is None


def test_other_totals_are_read_from_the_form() -> None:
    body = JOINT.replace("\nTax refund", "\nTotal tax: $9,100\nTaxable income: $70,250\nTax refund", 1)
    documents = {"/x/a.pdf": body}
    of = "The 2025 federal tax return for Maya Elena Rivera and Sam Rivera shows "
    for question, shown in {
        "whats Maya's total tax for 2025": "total tax of $9,100.",
        "what is Sam's taxable income on the 2025 tax return?": "taxable income of $70,250.",
    }.items():
        assert taxform.named_result(question, documents) == (of + shown, "/x/a.pdf"), question
    mine = [{"source_path": "/x/a.pdf", "content": body}]
    assert taxform.result_answer("What's my total tax?", mine) == (
        "Your 2025 federal tax return shows total tax of $9,100.",
        "/x/a.pdf",
    )
    for question in (
        "what's my total tax on my hotel receipt?",
        "what's my total tax for the car?",
        "what's my AGI?",  # not printed on this return
        "what's my total tax for 2024?",
    ):
        assert taxform.result_answer(question, mine) is None, question
