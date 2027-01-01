"""Questions asked in the middle of a chat. Everyone here is made up."""

import pytest

from cogdex import followup, grounded, readout

KNOWN = {"nia", "omar", "ava"}


def _chat(*asked: str) -> list[dict[str, str]]:
    return [turn for q in asked for turn in ({"role": "user", "content": q}, {"role": "assistant", "content": "ok"})]


@pytest.mark.parametrize(
    ("before", "asked", "whole"),
    [
        (["When does Nia's passport expire?"], "what about Omar's?", "When does Omar's passport expire?"),
        (["When does Nia's passport expire?", "what about Omar's?"], "and Ava's?", "When does Ava's passport expire?"),
        (["When does Nia's passport expire?", "and Ava's?"], "give the number", "What is Ava's passport number?"),
        (["How much is the Fernway bill?"], "when is it due?", "when is the Fernway bill due?"),
        (["When is Omar's jury duty?"], "where is it?", "where is Omar's jury duty?"),
        (["What is Nia's passport number?"], "when does it expire?", "when does Nia's passport expire?"),
        # Nothing to go on, so nothing is guessed.
        (["When do Nia and Omar fly?"], "and Ava's?", "and Ava's?"),
        (["Write a letter"], "make it shorter", "make it shorter"),
        (["How much is the Fernway bill?"], "thanks", "thanks"),
        ([], "when is it due?", "when is it due?"),
    ],
)
def test_a_short_follow_up_is_spelled_out(before: list[str], asked: str, whole: str) -> None:
    assert followup.spelled_out(asked, _chat(*before), KNOWN) == whole


@pytest.mark.parametrize(
    "question",
    ["What was the ending balance on my Fern Bank statement?", "What dose of lisinopril does Nia take?",
     "When did Omar go to the ER?", "What is the capital of France?"],
)
def test_a_whole_question_needs_no_chat(question: str) -> None:
    assert followup.stands_alone(question, KNOWN)


@pytest.mark.parametrize(
    "question",
    ["When does Ava's expire?", "Who is her teacher?", "what is the total?", "make my letter shorter",
     "What about my insurance?", "health", "when is it due?"],
)
def test_a_question_that_leans_on_the_chat_keeps_it(question: str) -> None:
    assert not followup.stands_alone(question, KNOWN)


def test_a_dose_that_is_not_printed_is_refused() -> None:
    page = "Patient: Nia Cole\nLisinopril 10mg\nAddress: 40 Fern Street"
    assert grounded.unsupported("Nia takes 40 mg of lisinopril.", page)
    assert not grounded.unsupported("Nia takes 10 mg of lisinopril.", page)


def test_a_number_is_not_a_day() -> None:
    assert grounded.is_not_a_date("Nia's licence expires on **12345678**.")
    assert not grounded.is_not_a_date("Nia's licence expires on **12 May 2027**.")
    assert not grounded.is_not_a_date("It expires on 2027-05-12.")


def test_where_the_password_is_kept_is_not_the_password() -> None:
    page = {"/d/Wifi_Card.txt": "HOME NETWORK\nSSID: FernLane-5G\nPassword location: on the back of the router"}
    assert "back of the router" in readout.password("What is the wifi password?", page)[0]
    assert readout.password("What is the wifi password?", {"/d/w.txt": "SSID: Fern\nPassword: abc123\nPassword hint: pet"}) is None


@pytest.mark.parametrize(
    ("before", "asked", "whole"),
    [
        (["How old is Omar?"], "Who is his doctor?", "Who is Omar's doctor?"),
        (["How old is Omar?", "Who is his doctor?"], "What car does he drive?", "What car does Omar drive?"),
        (["What is Nia's gym number?", "What is her date of birth?"], "and Omar's?", "What is Omar's date of birth?"),
        (["What type of visa does Omar have?"], "when does it expire?", "when does Omar's visa expire?"),
        (["What type of visa does Omar have?", "when does it expire?"], "and Nia's?", "when does Nia's visa expire?"),
        (["What was Nia's total cholesterol?"], "What was Omar's?", "What was Omar's total cholesterol?"),
        # Two people came before, so "his" is not settled here.
        (["When did Nia and Omar move?"], "Who is his doctor?", "Who is his doctor?"),
        (["How old is Omar?"], "Write his teacher a note", "Write his teacher a note"),
    ],
)
def test_his_and_her_mean_the_person_just_asked_about(before: list[str], asked: str, whole: str) -> None:
    assert followup.spelled_out(asked, _chat(*before), KNOWN) == whole


def test_a_day_from_somebody_elses_licence_is_refused() -> None:
    from cogdex import people

    pages = {
        "/d/Omar_Drivers_Licence.txt": "DRIVER LICENSE\nName: Omar Cole\nExp: 09/12/2028",
        "/d/Nia_Passport.txt": "PASSPORT\nFull name: Nia Cole\nDate of expiry: 2030-12-03",
    }
    asked = "When does Nia's driver's license expire?"
    assert people.printed_only_for_others(asked, "Nia Cole's licence expires on **12 September 2028**.", pages)
    assert not people.printed_only_for_others(asked.replace("Nia", "Omar"), "It expires on **12 September 2028**.", pages)


def test_a_word_in_a_filename_is_not_a_person() -> None:
    from cogdex import people

    pages = {"/d/Gym_Membership.txt": "FERN GYM\nMember: Nia Cole", "/d/Loan_Omar.txt": "FERN LOAN\nBorrower: Omar Cole"}
    assert people.named_on_a_page(pages) == {"nia", "omar"}


def test_todays_date_in_an_answer_is_nobodys_detail() -> None:
    from datetime import date

    from cogdex import people

    today = f"{date.today():%d %B %Y}"
    pages = {
        "/d/Omar_Drivers_Licence.txt": f"DRIVER LICENSE\nName: Omar Cole\nExp: {today}",
        "/d/Nia_Passport.txt": "PASSPORT\nFull name: Nia Cole\nDate of expiry: 2020-12-03",
    }
    answer = f"Nia Cole's passport expired on 3 December 2020. Today is {today}."
    assert not people.printed_only_for_others("Is Nia's passport expired?", answer, pages)


@pytest.mark.parametrize(
    ("question", "alone"),
    [("ferncare id", True), ("electric bill fernway", True), ("dental number", False), ("passport number", False),
     ("health", False), ("Nia", False), ("make the bill shorter", False)],
)
def test_bare_words_that_name_one_paper_need_no_chat(question: str, alone: bool) -> None:
    titles = ["Ferncare_Insurance", "fernway", "Dental_Card_Nia", "Passport_Nia", "Water_Bill"]
    assert followup.names_a_paper(question, titles) is alone


def test_half_a_printed_id_is_finished() -> None:
    page = "Member ID W1234 56789\nGroup 555-01\nPolicy 4471 2027"
    assert grounded.finish_numbers("ferncare id", "The ID is **W1234**.", page) == "The ID is **W1234 56789**."
    assert grounded.finish_numbers("ferncare id", "It is W1234 56789.", page) == "It is W1234 56789."
    assert grounded.finish_numbers("policy number", "It is 4471.", page) == "It is 4471."
    assert grounded.finish_numbers("how much is it", "W1234", page) == "W1234"
    # Printed on its own as well, so which is whole is not settled.
    assert grounded.finish_numbers("member id", "W1234", page + "\nW1234") == "W1234"


_POLICIES = {
    "/d/Renters_Insurance.pdf": "FERN RENTERS\nPolicyholder: Omar Cole\nPremium $140.10\n"
    "SECTION I: C. Personal Property $18,000 61.40\nD. Loss of Use $6,500 Included",
    "/d/Renters_Insurance_Nia.txt": "HARBOR RENTERS\nInsured: Nia Cole\nPersonal property: $26,000",
    "/d/Water_Bill.txt": "FERNWAY WATER\nPrevious Amount Due $90.10\nPayments Received -$90.10\nTotal Amount Due $88.20",
}


def test_coverage_is_the_limit_on_that_persons_policy() -> None:
    reply = readout.coverage("How much personal property coverage does Omar have?", _POLICIES)
    assert reply == ("The personal property coverage is **$18,000**.", ["/d/Renters_Insurance.pdf"])
    assert "$26,000" in readout.coverage("What is Nia's personal property coverage?", _POLICIES)[0]
    # Two policies and no name, so which is meant is not settled.
    assert readout.coverage("How much personal property coverage do I have?", _POLICIES) is None


def test_the_previous_amount_is_not_the_one_due_now() -> None:
    asked = "What was the previous amount due on the Fernway bill?"
    assert "$90.10" in readout.previous_amount(asked, _POLICIES)[0]
    assert followup.stands_alone(asked, KNOWN)
    assert not followup.stands_alone("What was the previous one for Nia?", KNOWN)


def test_an_amount_from_somebody_elses_policy_is_refused() -> None:
    from cogdex import people

    asked = "How much personal property coverage does Omar have?"
    assert people.somebody_elses_amount(asked, "Omar Cole has $26,000 in personal property coverage.", _POLICIES)
    assert not people.somebody_elses_amount(asked, "Omar Cole has $18,000.00 in coverage.", _POLICIES)
    assert not people.somebody_elses_amount("How much is Omar's water bill?", "It is $88.20.", _POLICIES)


@pytest.mark.parametrize(
    ("answer", "refused"),
    [("Omar's social security number is 55120.", True), ("It is **FC228104**.", False), ("It is 900-12-3456.", False),
     ("It is ***-**-3456.", False), ("It ends in 3456.", False), ("I couldn't find that.", False)],
)
def test_a_short_number_is_not_a_social_security_number(answer: str, refused: bool) -> None:
    assert grounded.is_not_an_ssn("What is Omar's social security number?", answer) is refused
    assert not grounded.is_not_an_ssn("When was Omar's social security card issued?", answer)


def test_mmr_is_looked_up_by_its_three_names_too() -> None:
    from cogdex.agent import expand_abbreviations

    assert expand_abbreviations("When was Nia's MMR vaccine?") == "When was Nia's MMR (measles mumps rubella) vaccine?"
    spelled = "When was Nia's MMR (measles mumps rubella) vaccine?"
    assert expand_abbreviations(spelled) == spelled


def test_a_social_security_number_beside_a_name_on_a_tax_return() -> None:
    page = (
        "Form 1040\nOMAR RAJ COLE 900-12-3456\nNIA COLE 900-65-4321\nOMAR RAJ COLE & NIA COLE 900-12-3456\n"
        "AVA OMAR 900-11-1111\nOLE 900-12-3456"
    )
    pages = {"/d/Tax_2025.pdf": page}
    assert readout.ssn_beside_a_name("What is Omar\u2019s ssn ?", pages) == (
        "Omar Raj Cole's Social Security number is **900-12-3456**.", ["/d/Tax_2025.pdf"]
    )
    # A PDF's lines may end in a carriage return.
    assert readout.ssn_beside_a_name("What is Omar's SSN?", {"/d/Tax_2025.pdf": page.replace("\n", "\r\n")})
    assert "900-65-4321" in readout.ssn_beside_a_name("whats nia's social security number", pages)[0]
    assert readout.ssn_beside_a_name("What is Leo's SSN?", pages) is None
    assert readout.ssn_beside_a_name("When was Omar's SSN card issued?", pages) is None
    # Two numbers for one name, so neither is given.
    assert readout.ssn_beside_a_name("What is Omar's SSN?", {**pages, "/d/b.pdf": "OMAR COLE 900-77-7777"}) is None


def test_an_answer_in_capitals_is_put_in_normal_case() -> None:
    assert readout.not_shouted("OMAR COLE'S SOCIAL SECURITY NUMBER IS 900-12-3456.") == (
        "Omar Cole's Social Security number is 900-12-3456."
    )
    assert readout.not_shouted("Omar Cole's visa type is H1B.") == "Omar Cole's visa type is H1B."
    assert readout.not_shouted("W1234 56789") == "W1234 56789"
