"""Facts a page prints in its own layout. Everyone here is made up."""

from cogdex import accounts, labelled, readout

CARD = """Fern Health
Choice POS II
ID W1111 22222
01 NIA COLE
02 OMAR COLE
RXBIN 610000
GRP: 555012-011-00001
Network
Fern Whole Valley"""


def test_the_people_and_the_plan_on_a_card() -> None:
    pages = {"/d/Fern_Card.pdf": CARD}
    reply, files = readout.covered_people("Who is covered by the Fern plan?", pages)
    assert "Nia Cole" in reply and "Omar Cole" in reply and files == ["/d/Fern_Card.pdf"]
    assert "Choice POS II" in readout.plan_name("What is my Fern plan name?", pages)[0]
    # One name could not be read, so the list would be short.
    assert readout.covered_people("Who is covered by the Fern plan?", {"/d/c.pdf": CARD.replace("01 NIA COLE", "")}) is None
    assert readout.covered_people("Who is covered by the Oak plan?", pages) is None
    two = pages | {"/d/Other_Card.pdf": CARD}
    assert readout.covered_people("Who is covered by my health insurance?", two) is None


def test_a_phone_number_beside_the_name() -> None:
    pages = {
        "/d/school.txt": "Student: Ava Cole\nParent 1: Nia Cole (512) 555-0102\nParent 2: Omar Cole (512) 555-0103",
        "/d/clinic.txt": "FERN CLINIC\nPatient: Omar Cole\nPhone: (512) 555-0144",
    }
    assert "(512) 555-0103" in readout.phone("What is Omar's phone number?", pages)[0]
    assert readout.phone("What is Ava's phone number?", pages) is None


def test_the_deposits_line_of_a_statement() -> None:
    page = "Fern Bank\nBeginning balance on May 1 $100.00\nDeposits and other additions 1,571.83\n05/11 Zelle payment 50.00\nEnding balance $1,621.83"
    pages = {"/d/stmt.pdf": page}
    assert "$1,571.83" in readout.deposits("What were the deposits on the Fern Bank statement?", pages)[0]
    # A PDF may end its lines with a carriage return.
    returns = {"/d/stmt.pdf": page.replace("\n", "\r\n")}
    assert "$1,571.83" in readout.deposits("What were the deposits on the Fern Bank statement?", returns)[0]
    assert readout.deposits("What was the security deposit?", pages) is None
    assert readout.deposits("What were the deposits on May 11?", pages) is None


def test_every_date_of_one_vaccine() -> None:
    pages = {"/d/shots.pdf": "Current\nHepatitis A\nDates on file: 05/03/2023,\n11/22/2022\nHepatitis B\nDates on file: 01/02/2022"}
    said = readout.every_date("When did Ava get hepatitis A vaccines?", "On 3 May 2023.", ["shots.pdf"], pages)
    assert "22 November 2022" in said and "3 May 2023" in said
    assert readout.every_date("When was Ava's last hepatitis A vaccine?", "On 3 May 2023.", ["shots.pdf"], pages) is None
    assert readout.every_date("When did Ava get hepatitis B?", "On 2 January 2022.", ["shots.pdf"], pages) is None


def test_the_last_four_digits() -> None:
    assert readout.without_last_four("What are the last four digits of Nia's social?") == "what is Nia's Social Security number?"
    assert readout.without_last_four("What is Nia's SSN?") is None
    assert "4418" in readout.last_four("Nia's Social Security number is **\\*\\*\\*-\\*\\*-4418**.")
    assert "4418" in readout.last_four("It is ***-**-4418.")
    assert "4418" in readout.last_four("It is **555-66-4418**.")
    assert readout.last_four("It is 4418 or 9182.") is None


def test_labels_people_ask_for_in_other_words() -> None:
    pages = {
        "/d/Business_Checking.txt": "FERN BANK\nAccount holder: Omar Cole\nDBA: Cole Consulting\nBalance: $9.00",
        "/d/Shots.pdf": "Name: Ava Cole | DOB: 10/28/2021 | PCP: Dr. Lund\nCurrent",
        "/d/Birth_Certificate_Omar.txt": "CERTIFICATE OF LIVE BIRTH\nChild: Omar Cole\nPlace: Fernville, TX",
        "/d/Brokerage_Statement.txt": "OAKGUARD BROKERAGE\nAccount holder: Omar Cole\nTotal value: $96,000.00\nHoldings: AAA $62,000",
        "/d/Hotel.txt": "HOTEL FOLIO\nGuest: Omar Cole\nProperty: Fern Inn Cancun\nStay: 12-19 Jun 2025",
        "/d/School.txt": "ENROLLMENT\nStudent: Ava Cole\nBus: Route 12",
    }
    known = {"omar", "ava"}

    def ask(question: str) -> str:
        found = labelled.answer(question, pages, known)
        return found[0] if found else ""

    assert "Cole Consulting" in ask("What is Omar's business name?")
    assert "Dr. Lund" in ask("Who is Ava's doctor?")
    assert "Fernville" in ask("What is Omar Cole place of birth?")
    assert "$96,000.00" in ask("What is Omar's Oakguard balance?")
    assert "Route 12" in ask("What bus does Ava take?")
    assert ask("What hotel did we stay at in Cancun?") == ""


def test_an_invoice_to_a_company_is_not_that_companys_bill() -> None:
    pages = {
        "/d/Internet_Bill.txt": "FERN FIBER\nAccount: 1\nAmount due: $94.99",
        "/d/Invoice_Tess.txt": "INVOICE\nFrom: Tess Lund\nTo: Fern Fiber\nAmount due: $5,000.00",
    }
    assert "$5,000.00" in accounts.bill("How much is Tess's invoice to Fern Fiber?", pages, {"tess", "fern"})[0]
    assert "$94.99" in accounts.bill("How much is the Fern Fiber bill?", pages, {"tess"})[0]


def test_the_day_a_card_is_charged() -> None:
    pages = {"/d/coop.pdf": "Fern Electric Cooperative\nBill Date 12/16/2026\nCredit Card Draft on 01/05/2027"}
    assert "01/05/2027" in accounts.bill("When will Fern Electric charge my card?", pages, set())[0]


def test_the_deductible_row_of_a_card() -> None:
    pages = {"/d/Fern_Card.pdf": CARD + "\nINN DED  $ 4150  $ 4150\nOON DED  $ 8300  $ 16600"}
    assert "$4150" in readout.deductible("What is my in-network deductible with Fern?", pages)[0]
    assert readout.deductible("What is my out-of-network deductible with Fern?", pages) is None


def test_names_and_initials_the_page_prints_differently() -> None:
    from cogdex import grounded
    from cogdex.agent import printed_in

    page = "OMAR COLE and NIA FERNA LUNDEN\nmarried on 23/08/2017\nAGI: $148,000"
    assert printed_in("Omar Cole and Nia Fernalunden married on 23 August 2017.", page)
    assert grounded.unsupported("They had an Adjusted Gross Income (AGI) of $148,000.", page) == []
    assert grounded.unsupported("They had an Adjusted Gross Income (AGI) of $148,000.", "Income: $148,000")
    assert not printed_in("Omar Cole and Nia Fernaholm married on 23 August 2017.", page)


def test_general_knowledge_is_not_an_answer() -> None:
    from cogdex.grounded import is_a_bare_word_from_nowhere

    assert is_a_bare_word_from_nowhere("Paris", "Fern Bank\nBalance: $4")
    assert not is_a_bare_word_from_nowhere("Fern Bank", "FERN BANK")
    assert not is_a_bare_word_from_nowhere("Yes.", "Fern")


def test_a_masked_number_on_a_social_security_card() -> None:
    pages = {"/d/Social_Security_Card_Ava.txt": "SOCIAL SECURITY\nName: Ava Cole\nNumber: ***-**-9182"}
    assert "9182" in labelled.answer("What is Ava's SSN?", pages, {"ava"})[0]
