"""Mistakes found by asking about a large set of made-up documents."""

import pytest

from cogdex import admission, amounts, brevity, insurance, mrz
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.extract import _policy_number
from cogdex.memory.semantic import SemanticMemory
from cogdex.scan import Line, join_rows


def _memory(tmp_path, pages: dict[str, str]):
    db = Database(tmp_path / "m.db", embedding_dim=8)
    conn = db.__enter__()
    memory = SemanticMemory(conn, Settings(embedding_dim=8, retrieval_max_distance=2.0))
    memory.embed = lambda texts: [[0.2] * 8 for _ in texts]  # type: ignore[method-assign]
    for name, text in pages.items():
        (tmp_path / name).write_text(text)
        memory.ingest_file(tmp_path / name)
    return memory


PASSPORT = "PASSPORT DETAILS\nFull name: LEO RIVERA\nGiven names: LEO\nPassport number: X1234567\nDate of birth: 1984-03-09"


def test_a_named_persons_pay_stub_is_looked_at_and_not_only_their_passport(tmp_path) -> None:
    memory = _memory(tmp_path, {
        "Leo_Passport.txt": PASSPORT,
        "stub.txt": "PINE TIMBER CO\nEarnings statement\nEmployee: Leo Rivera\nPTO balance  62.5 hours",
        "Ava_Passport.txt": "PASSPORT DETAILS\nFull name: AVA RIVERA\nGiven names: AVA\nFather: LEO RIVERA",
    })
    found = {hit["source_path"].rsplit("/", 1)[1] for hit in memory.search("How much PTO does Leo have?", k=4)}
    assert "stub.txt" in found and "Ava_Passport.txt" not in found
    # What only an ID settles still comes from the ID alone.
    found = {hit["source_path"].rsplit("/", 1)[1] for hit in memory.search("What is Leo's date of birth?", k=4)}
    assert found == {"Leo_Passport.txt"}


def test_rows_on_a_crooked_photo_keep_their_amounts() -> None:
    # Positions as Vision gave them: half of the lines are called level.
    lines = [
        Line("Peakline Wireless", 90, 82, 376, 88.8, 31), Line("Account number 207418866", 88, 135, 380, 142.3, 23),
        Line("Trevor Nakashima", 86, 171, 278, 175.8, 22), Line("Line one", 84, 246, 296, 246, 24),
        Line("Line two", 84, 262, 200, 262, 24), Line("Device payment", 84, 282, 254, 282, 24),
        Line("Total due Dec 30", 82, 316, 260, 316, 24), Line("$27.77", 642, 294, 718, 294, 28),
        Line("$117.77", 642, 331, 730, 331, 30),
    ]
    rows = join_rows(lines)
    assert "Device payment  $27.77" in rows
    assert "Total due Dec 30  $117.77" in rows


def test_a_lab_result_stays_with_its_test_and_two_id_numbers_stay_apart() -> None:
    def row(y, *cells):
        return [Line(text, x, y, x + 150, y, 24) for x, text in cells]

    rows = join_rows([*row(100, (0, "Vitamin D"), (300, "24 ng/mL"), (600, "30-100 (Low)")),
                      *row(200, (0, "2 041 776 318"), (300, "18407263"))])
    assert rows == ["Vitamin D  24 ng/mL  30-100 (Low)", "2 041 776 318", "18407263"]


def test_the_sentence_that_answers_is_kept() -> None:
    answer = "Esteban was admitted as a citizen on July 3, 2018. His former nationality was Peru."
    assert "Peru" in brevity.shortened("What was Esteban's former nationality?", answer)
    assert "Peru" not in brevity.shortened("When did Esteban become a citizen?", answer)


def test_a_code_is_not_dressed_up_as_money_or_as_another_code() -> None:
    card = ["PCP Copay\n$25  $55\nRXPCN\n9999"]
    assert amounts.is_a_plain_number("The copay is $9,999.", card)
    assert not amounts.is_a_plain_number("The copay is $55.", card)
    assert not amounts.is_a_plain_number("The rent is $1,890.", ["Rent $1,890 per month"])
    notice = ["Pool gate code: 4182"]
    assert amounts.is_another_code("What is the garage code?", notice)
    assert not amounts.is_another_code("What's the pool gate code?", notice)


@pytest.mark.parametrize("label", ["Admission I-94 Record Number:", "Admission (I-94) Record Number :", "I-94 number"])
def test_the_i94_record_number_label(label) -> None:
    page = f"Most Recent I-94\n{label} 718204638A5\nFirst (Given) Name : KAVITHA"
    assert admission._record("/x/I-94 Kavitha.pdf", page).number == "718204638A5"


def test_letters_before_a_policy_number_belong_to_it() -> None:
    assert _policy_number("Auto Policy\nPolicy number RWC 4182077\nNamed insured: Leo") == "RWC 4182077"
    assert insurance.classify("Auto insurance policy\nPolicy number RWC 4182077") == "car"


def test_quotation_marks_in_a_passports_coded_lines() -> None:
    read = mrz.parse("P«VNMLUONG<<BAO<CHAU<<<<<<<<<<<<<<<<<<<<<<<<\nC7206148<8VNM9412125F2904250<<<<<<<<<<<<<<06")
    assert read and (read.number, read.given_names) == ("C7206148", "BAO CHAU")
