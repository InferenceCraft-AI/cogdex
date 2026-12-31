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


BILLS = {
    "/x/cable.pdf": "Please send payment to:\nBRIGHTLINE\nLEO JAMES RIVERA\nAmount Due $64.10\nDue by Jan 08\n"
    "Past due balance $12.00 is charged 30 days after the due date\nVisit Brightline.net/support",
    "/x/citybill.pdf": "millbrooktexas.gov Amount Due $81.20\nAccount Name: LEO RIVERA Bill Date: 12/18/2026\n"
    "Due Date: January 20, 2027\nPrevious Amount Due $77.00\nTotal Amount Due by Due Date $81.20",
    "/x/pec.pdf": "Pinewood Electric Cooperative\nBill Date 12/16/2026\nAutoPay Amount - DO NOT PAY $143.55\n"
    "Credit Card Draft on 01/02/2027\nMember Name: Leo Rivera",
}


def test_each_bill_gives_its_own_amount_and_due_date() -> None:
    known = KNOWN | {"pec", "cable"}
    for asked, value, file in (
        ("when is leos brightline bill due?", "Jan 08", "cable.pdf"),
        ("how much is leos brightline bill?", "$64.10", "cable.pdf"),
        ("What is the due date on my Millbrook bill?", "January 20, 2027", "citybill.pdf"),
        ("how much do I owe Millbrook", "$81.20", "citybill.pdf"),
    ):
        reply, files = accounts.bill(asked, BILLS, known)
        assert f"**{value}**" in reply, asked
        assert files == [f"/x/{file}"]
    # No due date is printed, and the bill's own date is not one.
    reply, files = accounts.bill("when is leos pec bill due?", BILLS, known)
    assert "doesn't print a due date" in reply and "**01/02/2027**" in reply
    # Its amount has another label, so the model reads that bill and no other.
    assert accounts.bill("how much is my pec bill?", BILLS, known) == (None, ["/x/pec.pdf"])


def test_bills_in_two_names_say_whose_each_is() -> None:
    sams = {"/x/Internet_Bill.txt": "BRIGHTLINE\nAccount holder: Sam Rivera\nAmount due: $80.00\nDue: 9 Dec 2026"}
    reply, files = accounts.bill("when is my brightline bill due?", BILLS | sams, KNOWN)
    assert "Internet Bill (Sam Rivera): 9 Dec 2026" in reply and "cable: Jan 08" in reply and len(files) == 2
    assert "**Jan 08**" in accounts.bill("when is leos brightline bill due?", BILLS | sams, KNOWN)[0]
    assert "in the name of Sam Rivera" in accounts.bill("when is leos brightline bill due?", sams, KNOWN)[0]


def test_other_questions_about_a_bill_are_left_alone() -> None:
    for asked in (
        "how much is the late fee on my brightline bill?", "when was my brightline bill paid?", "how much is my rent?",
        "when is my bill due?", "how much is due on my brightline bill and when?", "when is my wife's brightline bill due?",
        "how much was my November brightline bill?", "how much is my Acme bill?",
    ):
        assert accounts.bill(asked, BILLS, KNOWN) is None, asked


def test_the_day_a_bill_was_made_is_not_the_day_it_is_due() -> None:
    page = ["ACME POWER\nBill Date 12/16/2026\nStatement date: Dec 16, 2026\nPay on Jan 5, 2027"]
    assert accounts.is_the_bill_date("It is due on December 16, 2026.", page)
    assert not accounts.is_the_bill_date("It is due on January 5, 2027.", page)
    assert not accounts.is_the_bill_date("Dec 16, 2026", ["Bill date Dec 16, 2026\nDue upon receipt, Dec 16, 2026"])
