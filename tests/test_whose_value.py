"""One person's detail must not be given as another's. Everyone here is made up."""

from datetime import date

import pytest

from cogdex import addresses, expiry, iddates, labelled, people

DOCS = {
    "/d/Nia_Passport.txt": "PASSPORT DETAILS\nFull name: NIA COLE\nGiven names: NIA\nPassport number: K1234567\nDate of birth: 1990-02-03",
    "/d/Omar_Passport.txt": "PASSPORT DETAILS\nFull name: OMAR COLE\nGiven names: OMAR\nPassport number: K7654321\nDate of expiry: 2026-12-26",
    "/d/Social_Security_Card_Omar.txt": "SOCIAL SECURITY\nName: Omar Cole\nNumber: ***-**-7788",
    "/d/Blood_Type_Card_Tess.txt": "BLOOD TYPE CARD\nPatient: Tess Lund\nBlood type: AB positive",
    "/d/Family_Blood_Types.txt": "FAMILY BLOOD TYPES\nNia Cole: O positive\nOmar Cole: A negative",
}
KNOWN = {"nia", "omar", "tess"}


@pytest.mark.parametrize(
    ("question", "answer", "wrong"),
    [
        ("What is Nia's social security number?", "***-**-7788", True),
        ("What is Omar's social security number?", "***-**-7788", False),
        ("What is Nia's blood type?", "Nia Cole's blood type is AB positive.", True),
        ("What is Nia's blood type?", "Nia Cole's blood type is **O positive**.", False),
        ("What is Nia's passport number?", "K7654321", True),
        ("What is the blood type?", "AB positive", False),
        # The model's own words, printed nowhere or in nobody's document.
        ("Is Nia's passport valid?", "Yes, it is.", False),
        ("Is Nia's licence expired?", "It expires on 1 May 2026, which is today", False),
    ],
)
def test_a_value_printed_only_for_others_is_refused(question, answer, wrong) -> None:
    assert people.printed_only_for_others(question, answer, DOCS) is wrong


def test_a_list_of_people_is_read_by_name() -> None:
    reply, files = labelled.answer("What is Omar's blood type?", DOCS, KNOWN)
    assert "A negative" in reply and files == ["/d/Family_Blood_Types.txt"]
    reply, _ = labelled.answer("What is Tess's blood type?", DOCS, KNOWN)
    assert "AB positive" in reply


def test_mine_is_answered_with_the_name_on_the_card() -> None:
    card = {"/d/scan.pdf": "SOCIAL SECURITY CARD DETAILS\nFull name: Omar\nSocial Security number: 900-12-3456"}
    asked = "What is my Social Security number?"
    said = people.name_whose_it_is(asked, "Your Social Security number is 900-12-3456.", ["scan.pdf"], card)
    assert said == "Omar's Social Security number is 900-12-3456."
    # Nobody's personal detail, and a question that names its person, stay as they are.
    bill = "Your bill is $20."
    assert people.name_whose_it_is("How much is my bill?", bill, ["scan.pdf"], card) == bill


def test_my_social_security_number_with_two_cards_asks_whose() -> None:
    cards = {
        f"/d/{name}_SSN.pdf": f"SOCIAL SECURITY CARD DETAILS\nFull name: {name}\nSocial Security number: 900-12-345{at}"
        for at, name in enumerate(("Omar", "Tess"))
    }
    assert people.clarify_whose("What is my Social Security number?", cards) == (
        "Whose Social Security number — Omar, or Tess?".replace(", or", " or")
    )
    assert people.clarify_whose("How much is my social security benefit?", cards) is None


def test_the_eye_asked_about() -> None:
    page = {"/d/Glasses_Prescription_Nia.txt": "EYEGLASS PRESCRIPTION\nPatient: Nia Cole\nOD: -3.25\nOS: -3.00"}
    for side, value in (("right", "-3.25"), ("left", "-3.00")):
        reply, _ = labelled.answer(f"What is Nia's {side} eye prescription?", page, {"nia"})
        assert f"{side} eye" in reply and value in reply


TODAY = date(2026, 12, 31)


@pytest.mark.parametrize(
    ("question", "today", "starts"),
    [
        ("Is Omar's passport expired?", TODAY, "Yes. It expired on **26 December 2026**, 5 days ago"),
        ("Is Omar's passport still valid?", TODAY, "No. It expired"),
        ("Is Omar's passport expired?", date(2026, 12, 26), "No. It expires today"),
        ("Has Omar's passport expired yet?", date(2026, 1, 2), "No. It expires on"),
    ],
)
def test_expired_or_not_is_worked_out_from_the_date(question, today, starts) -> None:
    said = "No, it is not expired. It expires on December 26, 2026, which is today (December 31, 2026)."
    assert expiry.in_date_or_not(question, said, DOCS, ["Omar_Passport.txt"], today).startswith(starts)


def test_other_yes_or_no_questions_are_left_alone() -> None:
    said = "Yes, until December 26, 2026."
    cited = ["Omar_Passport.txt"]
    assert expiry.in_date_or_not("Is Omar's passport valid for a trip in May?", said, DOCS, cited, TODAY) is None
    assert expiry.in_date_or_not("Is Omar's passport expired?", "It is.", DOCS, cited, TODAY) is None


def test_a_visas_issue_date_is_not_the_passports() -> None:
    documents = {
        # OCR lost the label: "Data of lasue".
        "/d/Nia_Passport.pdf": "PASSPORT DETAILS\nFull name: NIA COLE\nDate of birth: 1990-02-03\nDate of expiry: 2027-05-28\n/ Data of lasue\n29/05/2017\n",
        "/d/Nia_Visa.pdf": "VISA\nGiven Name\nNIA\nPassport Number\nK1234567\nEntries\nM\nIssue Date\n18JUN2026\nExpiration Date\n21SEP2028",
    }
    reply, files, _ = iddates.check(
        "When was Nia's passport issued?", "It was issued on June 18, 2026.", documents, [], []
    )
    assert "29 May 2017" in reply and files == ["Nia_Passport.pdf"]
    # Without that date on the page there is nothing to give.
    documents["/d/Nia_Passport.pdf"] = documents["/d/Nia_Passport.pdf"].replace("29/05/2017", "")
    assert iddates.check("When was Nia's passport issued?", "June 18, 2026.", documents, [], [])[0] == ""


def test_visa_the_bank_card_is_not_a_travel_visa() -> None:
    assert iddates.asked_kind("When is the bank Visa payment due?") is None
    assert iddates.asked_kind("When does Nia's visa expire?") == "visa"


BILL = "9 CABLE PLAZA\n4145 S. DEPOT RD\nRIVERTON, FL 33578\nNIA COLE\n{old}\nPlease send payment to\nCABLECO\nPO BOX 9\nDALLAS, TX 75320"
OLD, NEW = "77 OLD MILL CIR\nAUSTIN TX 78727-6335", "192 FERN ST\nLEANDER, TX 78641-4864"


def test_a_companys_address_is_not_the_persons() -> None:
    documents = {
        "/d/cable.pdf": BILL.format(old=OLD),
        "/d/bank.pdf": f"NIA COLE\nOR OMAR COLE\n{NEW}\n",
        "/d/licence.pdf": "COLE\nNIA\n8. 192 FERN ST\nLEANDER, TX 78641",
    }
    reply, files = addresses.home("What is Nia's address?", documents)
    assert "192 FERN ST" in reply and "DEPOT" not in reply
    assert [path.rsplit("/", 1)[1] for path in files] == ["bank.pdf", "licence.pdf"]
    assert addresses.home("Where does Omar live?", documents) is None  # only one document
    assert addresses.home("What address is on Nia's cable bill?", documents) is None
    # One each way settles nothing.
    documents.pop("/d/licence.pdf")
    assert addresses.home("What is Nia's address?", documents) is None


def test_right_answers_are_not_thrown_away() -> None:
    from cogdex import grounded
    from cogdex.agent import cite
    from cogdex.memory.semantic import wrong_field_number

    card = [{"content": "GRP: 555012-011-00001\nFern Life Insurance\nPAYER NUMBER 60054", "source_path": "/d/card.pdf"}]
    assert not wrong_field_number("What is the group number on the card?", "It is 555012-011-00001.", card)
    assert wrong_field_number("What is the group number on the card?", "It is 60054.", card)
    chunks = [
        {"content": "CERTIFICATE\nOwner: Nia Cole\nAPY: 4.15%", "source_path": "/d/Certificate_of_Deposit.txt"},
        {"content": "Name: Nia Cole", "source_path": "/d/Library_Card_Nia.txt"},
    ]
    assert cite("The APY on Nia Cole's CD is 4.15%.", chunks) == ["Certificate_of_Deposit.txt"]
    said = "Fern LLC's Employer Identification Number (EIN) is 74-1234567."
    assert grounded.unsupported(said, "Employer: Fern LLC\nEIN: 74-1234567") == []


def test_a_service_or_company_word_is_not_a_person() -> None:
    from cogdex import accounts

    documents = {
        "/d/Gas_Bill_Nov.txt": "TEXAS GAS SERVICE\nAmount due: $38.40\nDue date: 28 Nov 2026\nCustomer: Nia Cole",
        "/d/city.pdf": "CITY WATER\nwww.fernvilletexas.gov Amount Due $181.06\nAccount Name: OMAR COLE",
        "/d/Harbor_Fiber_Bill.txt": "HARBOR FIBER\nAccount: HF-77\nAmount due: $94.99",
        "/d/Invoice_Tess.txt": "INVOICE\nFrom: Tess Lund\nTo: Harbor Fiber\nAmount due: $5,000.00",
    }
    known = {"gas", "nia", "omar", "tess", "harbor"}
    assert "$38.40" in accounts.bill("How much is the Texas Gas Service bill?", documents, known)[0]
    assert "28 Nov 2026" in accounts.bill("When is the Texas Gas Service bill due?", documents, known)[0]
    people_known = documents | {"/d/Tess_Passport.txt": "Full name: TESS LUND"}
    assert "$5,000.00" in accounts.bill("How much is Tess's invoice to Harbor Fiber?", people_known, known)[0]


def test_short_insurance_pages_and_kinds_without_a_name() -> None:
    from cogdex import insurance

    assert insurance.classify("FERN RENTERS\nPolicy: HR-33019\nInsured: Nia Cole\nPersonal property: $25,000") == "home"
    assert insurance.classify("FERN AUTO LOAN\nAccount: AL-22\nVIN: 7FARW2H91KE012345") is None
    pages = {
        "/d/Travel_Insurance_Europe.txt": "WORLDGUARD TRAVEL\nPolicy: WG-9182\nTrip: Europe",
        "/d/Pet_Insurance.txt": "PAWSHIELD\nPet: Biscuit\nPolicy: PS-44821",
        "/d/Health_Card.txt": "FERN HEALTH\nMember: Nia Cole\nMember ID: 448812\ninsurance card",
        "/d/Dental_Card.txt": "FERN DENTAL\nMember: Nia Cole\nMember ID: 448813\ninsurance card",
    }
    named = insurance.only_document_named
    assert named("What is the travel insurance policy number for Europe?", pages).endswith("Europe.txt")
    assert named("What is Biscuit's insurance policy number?", pages).endswith("Pet_Insurance.txt")
    # Still a real choice.
    assert named("What is my insurance number?", pages) is None
    assert named("What is Nia's insurance number?", pages) is None


def test_a_registration_date_is_not_a_birthday() -> None:
    from cogdex import birthdays

    chip = {"/d/chip.txt": "MICROCHIP\nAnimal: Biscuit\nRegistered: 03 Mar 2022"}
    asked, said = "What is Biscuit's birthday?", "Biscuit's birthday is 03 March 2022."
    assert birthdays.is_another_date(asked, said, chip)
    assert not birthdays.is_another_date(asked, said, {"/d/vet.txt": "Date of birth: 03 Mar 2022"})
    assert not birthdays.is_another_date(asked, said, {"/d/note.txt": "Biscuit 03 Mar 2022"})
    assert not birthdays.is_another_date("When was Biscuit registered?", said, chip)


def test_expiries_in_one_month_or_year() -> None:
    documents = {f"/d/P{n}_Passport.txt": f"PASSPORT\nDate of expiry: {day}" for n, day in
                 enumerate(("2027-01-31", "2027-03-14", "2028-01-05"))}
    reply, files = expiry.answer("Which documents expire in January 2027?", documents, TODAY)
    assert files == ["P0_Passport.txt"] and "One of your documents has an expiry date in January 2027" in reply
    assert expiry.answer("Which passports expire in 2027?", documents, TODAY)[1] == ["P0_Passport.txt", "P1_Passport.txt"]
    assert expiry.answer("Which documents expire in May 2027?", documents, TODAY) == (
        "I didn't find an expiry date in May 2027 in your documents.", [])


def test_a_date_printed_above_its_label() -> None:
    card = "Fern Auto\n12-SFP\nPolicy Number\nJuly 24, 2026\nEffective Date\nJanuary 24, 2027\nExpiration Date\nInsured: NIA COLE"
    assert expiry.expiry_date(card) == date(2027, 1, 24)
    # The date above belongs to something else.
    assert expiry.expiry_date("Statement\nJuly 24, 2026\nExpiration Date\nsee back") is None


def test_a_policy_line_is_the_policy_number() -> None:
    page = {"/d/Renters_Insurance_Nia.txt": "FERN RENTERS\nPolicy: HR-33019\nInsured: Nia Cole\nPersonal property: $25,000"}
    reply, _ = labelled.answer("What is Nia's renters insurance policy number?", page, {"nia"})
    assert "HR-33019" in reply
    assert labelled.answer("What is Nia's car insurance policy number?", page, {"nia"}) is None


def test_a_car_loan_is_not_a_bill_from_a_company_called_car() -> None:
    from cogdex import accounts

    documents = {
        "/d/Car_Insurance_Card.txt": "FERN MUTUAL\nInsured: Omar Cole\nPolicy: FM-5521",
        "/d/Auto_Loan_Statement.txt": "FERN AUTO LOAN\nBorrower: Omar Cole\nBalance: $18,300.00",
    }
    asked = "What is Omar's car loan balance?"
    assert accounts.bill(asked, documents, {"omar", "loan"}) is None
    assert "$18,300.00" in labelled.answer(asked, documents, {"omar", "loan"})[0]
