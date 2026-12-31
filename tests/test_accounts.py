from cogdex import accounts
from cogdex.agent import NOT_FOUND_REPLY, Agent
from cogdex.config import Settings
from cogdex.db.connection import Database

ELECTRIC = "Pinewood Electric Cooperative, Inc.\nAccount # 4001557720\nAccount number: 4001557720 Service address: 12 Elm St\nLEO RIVERA"
CITY = (
    "STARTPAGE\nVisit:\nmillbrooktexas.gov Amount Due $81.20\nAccount Number 20417733\n"
    "Account Name: LEO RIVERA Bill Date: 12/18/2026 Account Number: 20417733\n"
    "Make your check payable to City of Millbrook"
)
CABLE = (
    "PAGE\n1 of 4\nPlease send payment to:\nBRIGHTLINE\nLEO JAMES RIVERA\nAccount Number 8260 16 043 0551234\n"
    "8260 16 043 0551234 Dec 22, 2026\nBrightline Internet 500 $60.00\nVisit Brightline.net/support"
)
SAMS_CABLE = "BRIGHTLINE\nAccount holder: Sam Rivera\nAccount: BL-7741203\nInternet bill"
CHECKING = "Harbor Bank\nChecking statement\nLeo Rivera\nAccount number: 000123456789\nBRIGHTLINE 12/03 60.00"
DOCS = {
    "/x/pec.pdf": ELECTRIC, "/x/citybill.pdf": CITY, "/x/statement.pdf": CABLE,
    "/x/Internet_Bill.txt": SAMS_CABLE, "/x/Checking.txt": CHECKING,
}
KNOWN = {"leo", "sam"}


def test_each_company_gives_its_own_account_number() -> None:
    for asked, number, file in (
        ("Whats leos pec electric account number ?", "4001557720", "/x/pec.pdf"),
        ("Whats leos city of Millbrook account number ?", "20417733", "/x/citybill.pdf"),
        ("Whats leos brightline internet account number ?", "8260 16 043 0551234", "/x/statement.pdf"),
        ("Sam's Brightline account number", "BL-7741203", "/x/Internet_Bill.txt"),
        ("what is my Harbor Bank account number?", "000123456789", "/x/Checking.txt"),
    ):
        reply, files = accounts.answer(asked, DOCS, KNOWN)
        assert f"**{number}**" in reply, asked
        assert files == [file]


def test_two_accounts_with_one_company_are_both_listed() -> None:
    reply, files = accounts.answer("my brightline account number", DOCS, KNOWN)
    assert "statement: 8260 16 043 0551234" in reply
    assert "Internet Bill (Sam Rivera): BL-7741203" in reply
    assert len(files) == 2


def test_what_it_cannot_settle_is_left_to_the_model() -> None:
    for asked in (
        "what is my account number", "my wife's brightline account number", "my Acme account number",
        "when did my brightline account number change?", "how much is the brightline bill?",
    ):
        assert accounts.answer(asked, DOCS, KNOWN) is None, asked
    masked = {"/x/Acme.txt": "ACME\nAccount number: ****4321"}
    assert accounts.answer("acme account number", masked, KNOWN) is None
    two = {"/x/Acme.txt": "ACME\nAccount number: 11223344\nAccount number: 99887766"}
    assert accounts.answer("acme account number", two, KNOWN) is None
    assert accounts.answer("acme account number", {"/x/Acme.txt": "ACME\nAccount number 11223344 01/05/2026"}, KNOWN)[0] == (
        "The account number is **11223344**."
    )


def test_a_number_repeated_from_the_last_answer_is_not_the_next_companys(tmp_path) -> None:
    conn = Database(tmp_path / "a.db", embedding_dim=Settings().embedding_dim).__enter__()
    agent = Agent(conn, Settings())
    # Two numbers printed, so the page is left to the model.
    docs = {"/x/pec.pdf": ELECTRIC, "/x/citybill.pdf": f"{CITY}\nAccount Number: 555666777"}
    agent.semantic.document_texts = lambda: docs  # type: ignore[method-assign]
    agent.semantic.search = lambda _q: [  # type: ignore[method-assign]
        {"content": text, "source_path": path, "chunk_index": 0} for path, text in docs.items()
    ]
    agent.inference.generate = (  # type: ignore[method-assign]
        lambda *_a, history=None, **_k: "4001557720" if history else "The account number is 20417733."
    )
    history = [
        {"role": "user", "content": "whats the pec account number"},
        {"role": "assistant", "content": "4001557720"},
    ]
    result = agent.ask("whats the Millbrook account number", history=history)
    assert "20417733" in result["answer"]
    assert result["citations"] == ["citybill.pdf"]

    agent.inference.generate = lambda *_a, **_k: "4001557720"  # type: ignore[method-assign]
    assert agent.ask("whats the Millbrook account number", history=history)["answer"] == NOT_FOUND_REPLY


def test_w2_wages_are_not_read_off_a_job_offer() -> None:
    docs = {
        "/x/Offer.txt": "Offer of employment\nDear Ingrid,\nAnnual salary: $134,500",
        "/x/tax.pdf": "Form W-2 Wage and Tax Statement 2025\n1 Wages 83,280.00",
        "/x/stub.pdf": "PINE CO\nEarnings Statement\nNet pay $3,470.00",
    }
    assert accounts.not_that_form("What were Ingrid's W-2 wages?", ["Offer.txt"], docs)
    assert not accounts.not_that_form("What were Leo's W2 wages?", ["tax.pdf"], docs)
    assert not accounts.not_that_form("What is Ingrid's salary?", ["Offer.txt"], docs)
    assert not accounts.not_that_form("net pay on my pay stub", ["stub.pdf"], docs)
    assert not accounts.not_that_form("my W-2 wages", ["Saved memory"], docs)


def test_a_file_named_after_the_company_does_not_make_it_a_person() -> None:
    # "pec.pdf" and a statement called "Brightline" put both among the known names.
    known = KNOWN | {"pec", "brightline"}
    for asked, number in (
        ("Whats leos brightline internet account number ?", "8260 16 043 0551234"),
        ("Whats leos pec electric account number ?", "4001557720"),
        ("Whats sams brightline account number", "BL-7741203"),
    ):
        reply, files = accounts.answer(asked, DOCS, known)
        assert reply == f"The account number is **{number}**.", asked
        assert len(files) == 1
    # A person is still a person.
    assert accounts.answer("what is leo account number", DOCS, known) is None
    assert accounts.answer("what is sam's account number", DOCS, known) is None


def test_a_bill_without_their_name_is_never_called_theirs() -> None:
    sams = {"/x/Internet_Bill.txt": SAMS_CABLE}
    unnamed = {"/x/page2.txt": "BRIGHTLINE\nAccount number: 55512399\nAmount due $60.00"}
    reply, files = accounts.answer("Leo's Brightline account number", sams, KNOWN)
    assert "couldn't find a bill from this company with Leo's name" in reply
    assert "in the name of Sam Rivera" in reply
    # Sam's is left out when there is one that could be Leo's.
    reply, files = accounts.answer("Leo's Brightline account number", sams | unnamed, KNOWN)
    assert "55512399" in reply and "BL-7741203" not in reply and "Check whose it is" in reply
    assert files == ["/x/page2.txt"]
    # And both are left out when one has Leo's name.
    reply, files = accounts.answer("Leo's Brightline account number", DOCS | unnamed, KNOWN)
    assert reply == "The account number is **8260 16 043 0551234**." and files == ["/x/statement.pdf"]


def test_an_initial_or_a_joint_account_still_counts_as_theirs() -> None:
    passport = {"/x/Leo_Passport.txt": "PASSPORT DETAILS\nFull name: LEO JAMES RIVERA"}
    short = {"/x/bill.txt": "ACME\nAccount holder: L. Rivera\nAccount number: 11223344"}
    joint = {"/x/bill.txt": "ACME\nAccount holder: Ana Rivera and Leo Rivera\nAccount number: 11223344"}
    for bill in (short, joint):
        assert accounts.answer("Leo's Acme account number", passport | bill, KNOWN)[0] == (
            "The account number is **11223344**."
        )
    stranger = {"/x/bill.txt": "ACME\nAccount holder: L. Okafor\nAccount number: 11223344"}
    assert "in the name of L. Okafor" in accounts.answer("Leo's Acme account number", passport | stranger, KNOWN)[0]
