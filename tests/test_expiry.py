from datetime import date

from cogdex.config import Settings
from cogdex.db.connection import Database
from cogdex.expiry import Expiry, _display_name, expiry_date, find_expiries
from cogdex.notify.ticker import expiry_message, notification_script, notify_expiries

# Wording as it comes out of typical documents' text layer or OCR.
PASSPORT = (
    "PASSPORT DETAILS\nDate of birth: 1985-09-05\nDate of expiry: 2027-05-19\n"
    "/a / Date of Expiry\n19/05/2027"
)
US_PASSPORT = "Date of expiration/ Date d'expiration / Fecha de caducidad Department of State\n23 Dec 2026"
VISA = "Given Name\nKEVIN\n18MAR 1992\nExpiration Date\n14OCT2028\nVisa Type /Class"
LICENCE = "4b. Exp:\n09/11/2028\n3. DOB: 09/05/1985\n4a. Iss: 07/22/2025"
I797 = "Class: H1B\nValid from 10/06/2025 to 10/14/2028\nVALID FROM 10/06/2025 UNTIL 10/14/2028"
TRAVEL = (
    "View Travel History\nTravel History Results\n2024-04-17\nArrival\nATL\n"
    "OMB No. 1651-0111 Expiration Date: 07/31/2025"
)


def test_reads_each_documents_own_wording() -> None:
    assert expiry_date(PASSPORT) == date(2027, 5, 19)
    assert expiry_date(US_PASSPORT) == date(2026, 12, 23)
    assert expiry_date(VISA) == date(2028, 10, 14)
    assert expiry_date(I797) == date(2028, 10, 14)


def test_us_licence_is_read_month_first() -> None:
    """07/22/2025 on the same card shows it writes month-first: September, not November."""
    assert expiry_date(LICENCE) == date(2028, 9, 11)


def test_government_form_expiry_is_not_the_holders() -> None:
    assert expiry_date("Some notice\nOMB No. 1651-0111 Expiration Date: 07/31/2025") is None


def test_travel_history_and_undated_documents_are_skipped() -> None:
    found = find_expiries({"/x/Travel.pdf": TRAVEL, "/x/Aetna.pdf": "Member ID W4815", "/x/Visa.pdf": VISA})
    assert [e.path for e in found] == ["/x/Visa.pdf"]


def test_names_and_kinds_read_plainly() -> None:
    (found,) = find_expiries({"/x/DylanWalter_Hayes_DriversLicence.pdf": LICENCE})
    assert found.name == "Dylan Walter Hayes Drivers Licence"
    assert found.kind == "Driver's licence"
    (visa,) = find_expiries({"/x/Dylan2028_H1B_Visa.pdf": LICENCE})
    assert visa.name == "Dylan 2028 H1B Visa"


def test_status() -> None:
    expiry = Expiry("/x/a.pdf", "Felix Passport", "Passport", date(2026, 12, 23))
    assert expiry.status(date(2026, 9, 24)) == "soon"
    assert expiry.status(date(2026, 6, 1)) == "ok"
    assert expiry.status(date(2027, 1, 1)) == "expired"


def _conn(tmp_path):
    return Database(tmp_path / "n.db", embedding_dim=Settings().embedding_dim).__enter__()


def test_notifies_the_most_urgent_milestone_once(tmp_path) -> None:
    conn = _conn(tmp_path)
    sent: list[tuple[str, str]] = []
    felix = Expiry("/x/Felix_Passport.pdf", "Felix Passport", "Passport", date(2026, 12, 23))

    notify_expiries(conn, [felix], date(2026, 9, 24), send=lambda t, b: sent.append((t, b)))
    notify_expiries(conn, [felix], date(2026, 9, 28), send=lambda t, b: sent.append((t, b)))

    assert sent == [
        (
            "Felix Passport expires in about 3 months",
            "Expiry date: 23 December 2026. Many countries require six months of validity to travel.",
        )
    ]


def test_notifies_again_at_the_next_milestone(tmp_path) -> None:
    conn = _conn(tmp_path)
    sent: list[str] = []
    felix = Expiry("/x/Felix_Passport.pdf", "Felix Passport", "Passport", date(2026, 12, 23))

    for today in (date(2026, 9, 24), date(2026, 11, 23), date(2026, 12, 16), date(2026, 12, 23)):
        notify_expiries(conn, [felix], today, send=lambda t, _b: sent.append(t))

    assert sent == [
        "Felix Passport expires in about 3 months",
        "Felix Passport expires in 30 days",
        "Felix Passport expires in 7 days",
        "Felix Passport expires today",
    ]


def test_far_off_and_long_expired_documents_stay_quiet(tmp_path) -> None:
    conn = _conn(tmp_path)
    sent: list[str] = []
    far = Expiry("/x/Kevin_Passport.pdf", "Kevin Passport", "Passport", date(2030, 5, 17))
    old = Expiry("/x/Old_Passport.pdf", "Old Passport", "Passport", date(2020, 1, 1))

    notify_expiries(conn, [far, old], date(2026, 9, 24), send=lambda t, _b: sent.append(t))
    assert sent == []


def test_renewed_document_notifies_afresh(tmp_path) -> None:
    """A new expiry date is a new document as far as reminders go."""
    conn = _conn(tmp_path)
    sent: list[str] = []
    old = Expiry("/x/Visa.pdf", "Visa", "Visa", date(2026, 10, 1))
    new = Expiry("/x/Visa.pdf", "Visa", "Visa", date(2027, 3, 1))

    notify_expiries(conn, [old], date(2026, 9, 24), send=lambda t, _b: sent.append(t))
    notify_expiries(conn, [new], date(2026, 9, 28), send=lambda t, _b: sent.append(t))
    assert len(sent) == 2


def test_expired_message() -> None:
    expiry = Expiry("/x/a.pdf", "Visa", "Visa", date(2026, 9, 20))
    assert expiry_message(expiry, date(2026, 9, 24)) == ("Visa has expired", "It expired on 20 September 2026.")


def test_passport_warns_at_six_months(tmp_path) -> None:
    conn = _conn(tmp_path)
    sent: list[tuple[str, str]] = []
    felix = Expiry("/x/Felix_Passport.pdf", "Felix Passport", "Passport", date(2026, 12, 23))

    notify_expiries(conn, [felix], date(2026, 6, 29), send=lambda t, b: sent.append((t, b)))

    assert sent == [
        (
            "Felix Passport expires in about 6 months",
            "Expiry date: 23 December 2026. Many countries require six months of validity to travel.",
        )
    ]
    assert felix.note(date(2026, 6, 29)) == "Many countries require six months of validity to travel."


def test_notification_script_keeps_spaces() -> None:
    script = notification_script(
        "Ava Passport expires in about 3 months",
        "Expiry date: 23 December 2026. Many countries require six months of validity to travel.",
    )
    # Regular spaces are replaced so Notification Center cannot strip them.
    assert "Ava\u00a0Passport\u00a0expires\u00a0in\u00a0about\u00a03\u00a0months" in script
    assert "Many\u00a0countries\u00a0require\u00a0six\u00a0months" in script
    assert "Script Editor" not in script


def test_send_prefers_cogdex_app_binary(tmp_path, monkeypatch) -> None:
    from cogdex.notify import ticker

    fake = tmp_path / "Cogdex"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setattr(ticker, "cogdex_notify_binary", lambda: fake)
    calls: list[list[str]] = []

    def _run(cmd, **_kwargs):
        calls.append(list(cmd))

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr(ticker.subprocess, "run", _run)
    ticker.send_macos_notification("Title here", "Body here")
    assert calls == [[str(fake), "--notify", "Title here", "Body here"]]


def test_visa_keeps_the_generic_renewal_line() -> None:
    expiry = Expiry("/x/a.pdf", "H4 Visa", "Visa", date(2026, 12, 23))
    assert expiry_message(expiry, date(2026, 9, 24)) == (
        "H4 Visa expires in about 3 months",
        "Expiry date: 23 December 2026. Plan the renewal now.",
    )


def test_a_visa_is_not_dated_by_the_passport_it_was_stamped_in() -> None:
    visa = "Expiration Date  14OCT2028\nAnnotation PETITIONER: BRIGHTLINE\nPP EXP 09MAR2032"
    assert expiry_date(visa) == date(2028, 10, 14)


def test_a_policy_period_end_is_its_expiry() -> None:
    policy = "LAKESIDE MUTUAL\nPolicy period  08/01/2026 to 08/01/2027\nAustin, TX 78704"
    assert expiry_date(policy) == date(2027, 8, 1)


def test_listing_questions_go_to_the_alert_dates_and_single_ones_do_not() -> None:
    from cogdex.expiry import lists_expiries

    assert lists_expiries("Which of our documents expire in the next 12 months?")
    assert lists_expiries("Has anything expired?")
    assert not lists_expiries("When does Maya's passport expire?")
    assert not lists_expiries("What's the expiration date on Leo's visa?")


def test_expiry_listing_keeps_to_the_window_asked_for() -> None:
    from cogdex.expiry import answer

    documents = {
        "/x/Maya_Passport.pdf": "PASSPORT DETAILS\nDate of expiry: 2027-03-14",
        "/x/Sam_Passport.pdf": "PASSPORT DETAILS\nDate of expiry: 2030-05-17",
        "/x/Home_Insurance.pdf": "Policy period  08/01/2026 to 08/01/2027\nAustin, TX 78704",
    }
    reply, files = answer("Which documents expire in the next 12 months?", documents, date(2026, 11, 3))
    assert files == ["Maya_Passport.pdf", "Home_Insurance.pdf"]
    assert "Sam" not in reply


def test_a_scan_number_is_left_out_of_the_name() -> None:
    assert _display_name("/docs/106_Drivers_Licence_Leo.pdf") == "Drivers Licence Leo"
    assert _display_name("/docs/2025_Tax_Return.pdf") == "2025 Tax Return"
    assert _display_name("/docs/4471.pdf") == "4471"


# Labels in one column and dates in another, so no label sits beside its date.
SPLIT_POLICY = (
    "Policy Number:\nNamed Insured:\nHomeowners Declaration Page\nHX445566\nSAM RIVERA\n"
    "Effective Date of This Transaction: 3/20/2026\n03/20/2026\n03/20/2027\nPlan Type: HO4\n"
    "Policy Inception:\nPolicy Expiration:\nRenters Protection Policy\nCountersigned 03/19/2026\n"
)


def test_a_policy_whose_dates_sit_apart_from_their_labels_is_listed() -> None:
    (found,) = find_expiries({"/x/Renters Policy.pdf": SPLIT_POLICY})
    assert (found.kind, found.expires_on) == ("Insurance", date(2027, 3, 20))


def test_a_one_year_term_outside_insurance_is_not_an_expiry() -> None:
    text = "School calendar\nReturn policy period:\n03/20/2026\n03/20/2027\n"
    assert find_expiries({"/x/School.pdf": text}) == []


def test_a_policy_without_a_clear_end_is_not_listed() -> None:
    text = SPLIT_POLICY.replace("03/20/2027", "05/02/2027")
    assert find_expiries({"/x/Renters Policy.pdf": text}) == []


def test_a_policy_whose_dates_sit_apart_gets_its_reminder(tmp_path) -> None:
    from cogdex.db.connection import Database
    from cogdex.notify.ticker import claim_due_notices

    found = find_expiries({"/x/Renters Policy.pdf": SPLIT_POLICY})
    with Database(tmp_path / "t.db", embedding_dim=8) as conn:
        (notice,) = claim_due_notices(conn, found, date(2027, 3, 15))
    assert notice["milestone"] == 7
