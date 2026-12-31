"""After an update, details the older version missed are offered. All made up."""

from cogdex import review
from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.extract import ExtractedField, Extraction

PATH = "/x/Leo_Drivers_Licence.txt"
PAGE = {PATH: "DRIVER LICENSE\nFull name: Leo James Rivera\nDL number: 41827365\nExpires: 06/02/2027"}


def _read_by_an_older_version(conn):
    old = Extraction(PATH, "licence", "Leo", (ExtractedField("date of expiry", "2027-06-03"),))
    return review.upsert(conn, old).id


def _database(tmp_path):
    return Database(tmp_path / "t.db", embedding_dim=Settings().embedding_dim)


def test_new_details_are_offered_once_and_corrections_kept(tmp_path):
    with _database(tmp_path) as conn:
        number = _read_by_an_older_version(conn)
        review.confirm(conn, number, "Leo", [ExtractedField("date of expiry", "2027-06-03")])

        offered = review.backfill(conn, PAGE)
        fields = {f.predicate: f.object for f in offered[0].fields}
        assert fields["licence number"] == "41827365"
        assert fields["date of expiry"] == "2027-06-03"

        review.confirm(conn, number, "Leo James Rivera", [ExtractedField("date of expiry", "2027-06-03")])
        assert review.backfill(conn, PAGE) == []


def test_a_waiting_one_is_refreshed(tmp_path):
    with _database(tmp_path) as conn:
        number = _read_by_an_older_version(conn)
        review.backfill(conn, PAGE)
        assert "licence number" in {f.predicate for f in review.get(conn, number).fields}


def test_one_turned_down_comes_back_only_with_something_new(tmp_path):
    with _database(tmp_path) as conn:
        number = _read_by_an_older_version(conn)
        review.dismiss(conn, number)
        assert [item.id for item in review.backfill(conn, PAGE)] == [number]
        review.dismiss(conn, number)
        conn.execute("DELETE FROM settings WHERE key = 'details_version'")
        assert review.backfill(conn, PAGE) == []
