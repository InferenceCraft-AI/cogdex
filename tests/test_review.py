from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.extract import ExtractedField
from cogdex.memory.episodic import EpisodicMemory
from cogdex.review import confirm, dismiss, list_reviews, upsert_from_text

MRZ = (
    "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<\n"
    "N1234567<7IND9203181F31061101234567890123<36"
)


def _conn(tmp_path):
    return Database(tmp_path / "r.db", embedding_dim=Settings().embedding_dim).__enter__()


def test_confirm_writes_facts_and_leaves_unselected_out(tmp_path) -> None:
    conn = _conn(tmp_path)
    review = upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ)
    assert review is not None
    assert review.status == "pending"

    chosen = [
        ExtractedField("passport number", "N1234567"),
        ExtractedField("date of birth", "1992-03-18"),
    ]
    confirm(conn, review.id, "Kevin Marlow", chosen)

    facts = EpisodicMemory(conn).recall(subject="Kevin Marlow")
    assert {(row["predicate"], row["object"]) for row in facts} == {
        ("passport number", "N1234567"),
        ("date of birth", "1992-03-18"),
    }
    assert list_reviews(conn, status="pending") == []
    assert list_reviews(conn, status="confirmed")[0].subject == "Kevin Marlow"


def test_confirm_replaces_an_earlier_value_for_the_same_label(tmp_path) -> None:
    conn = _conn(tmp_path)
    review = upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ)
    confirm(conn, review.id, "Kevin", [ExtractedField("passport number", "WRONG")])

    again = upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ)
    assert again is not None
    confirm(conn, again.id, "Kevin", [ExtractedField("passport number", "N1234567")])

    facts = EpisodicMemory(conn).recall(subject="Kevin", predicate="passport number")
    assert [row["object"] for row in facts] == ["N1234567"]


def test_same_extraction_is_not_requeued_after_dismiss(tmp_path) -> None:
    conn = _conn(tmp_path)
    review = upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ)
    dismiss(conn, review.id)

    assert upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ) is None
    assert list_reviews(conn, status="pending") == []


def test_dismiss_saves_nothing(tmp_path) -> None:
    conn = _conn(tmp_path)
    review = upsert_from_text(conn, "/docs/Kevin_Passport.pdf", MRZ)
    dismiss(conn, review.id)
    assert EpisodicMemory(conn).recall() == []


def test_two_policies_for_one_person_are_kept_apart(tmp_path) -> None:
    from cogdex.extract import Extraction
    from cogdex.review import upsert

    with Database(tmp_path / "policies.db", embedding_dim=768) as conn:
        for kind, label, number in (
            ("car", "Car insurance", "HA-5521"),
            ("renters", "Renters insurance", "HO4-778201"),
        ):
            fields = (
                ExtractedField("policy number", number),
                ExtractedField("insurance kind", label),
            )
            review = upsert(conn, Extraction(f"/docs/{kind}.pdf", kind, "Sam Rivera", fields))
            assert review is not None
            confirm(conn, review.id, "Sam Rivera", list(fields))
        saved = {f["predicate"]: f["object"] for f in EpisodicMemory(conn).recall()}
    assert saved == {
        "car insurance policy number": "HA-5521",
        "renters insurance policy number": "HO4-778201",
    }
