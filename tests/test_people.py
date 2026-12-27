from cogdex.people import (
    cites_only_other_people,
    name_the_spouse,
    relation_answered_with_own_id,
    cites_only_other_people,
    name_the_spouse,
    relation_answered_with_own_id,
    answer_about_someone_else,
    answer_names_other_holder,
    clarify_or_unknown,
    clarify_whose,
    close_names,
    confirmed_name_question,
    confirmed_whose_question,
    known_given_names,
)


def test_my_passport_asks_whose_when_several_people_have_one() -> None:
    docs = {
        "/x/Maya_Passport.pdf": "PASSPORT\nFull name: MAYA ELENA RIVERA\nGiven names: MAYA\n",
        "/x/Ava_Passport.pdf": "PASSPORT\nFull name: AVA GRACE RIVERA\nGiven names: AVA\n",
        "/x/Leo_Passport.pdf": "PASSPORT\nFull name: LEO JAMES RIVERA\nGiven names: LEO\n",
    }
    reply = clarify_whose("When does my passport expire?", docs)
    assert reply is not None and reply.startswith("Whose passport")
    assert "Maya" in reply and "Ava" in reply and "Leo" in reply
    assert clarify_whose("What is Maya's passport number?", docs) is None


def test_whose_passport_rewrites_my_to_the_chosen_name() -> None:
    prior = "When does my passport expire?"
    clarify = "Whose passport — Ava, Leo, or Maya?"
    assert confirmed_whose_question("Maya", clarify, prior) == (
        "When does Maya's passport expire?"
    )
    assert confirmed_whose_question("yes", clarify, prior) is None
    assert confirmed_whose_question("me", clarify, prior) is None


def test_answer_that_names_the_wrong_person_on_a_citation() -> None:
    chunks = [
        {
            "content": "PASSPORT\nFull name: MAYA ELENA RIVERA\nPassport number: A47291836\n",
            "source_path": "/x/Maya_Passport.pdf",
        }
    ]
    assert answer_names_other_holder(
        "Ava's passport number is A47291836.",
        ["Maya_Passport.pdf"],
        chunks,
    )
    assert not answer_names_other_holder(
        "Maya's passport number is A47291836.",
        ["Maya_Passport.pdf"],
        chunks,
    )
    assert not answer_names_other_holder(
        "Maya Elena Rivera's passport number is A47291836.",
        ["Maya_Passport.pdf"],
        chunks,
    )


def test_ordinary_words_before_a_possessive_are_not_people() -> None:
    licence = [{"source_path": "/x/Leo_Drivers_Licence.txt", "content": "DRIVER LICENSE\nLEO\n"}]
    for answer in (
        "Leo's driver's licence number is 41827365.",
        "The licence number on Leo's card is 41827365.",
        "Driver's licence number: 41827365.",
    ):
        assert not answer_names_other_holder(answer, ["Leo_Drivers_Licence.txt"], licence)
    assert answer_names_other_holder(
        "The number on Ava's licence is 41827365.", ["Leo_Drivers_Licence.txt"], licence
    )
    card = [{"source_path": "/x/Credit_Card_Statement.txt", "content": "Visa\nCardholder  Maya\n"}]
    assert not answer_names_other_holder(
        "The new balance on Maya's card is $1,246.40.", ["Credit_Card_Statement.txt"], card
    )


def test_a_relation_question_may_be_answered_with_another_name() -> None:
    docs = {
        "/x/Maya_Passport.pdf": "Full name: MAYA RIVERA\n",
        "/x/Sam_Passport.pdf": "Full name: SAM RIVERA\n",
    }
    answer = "Maya's passport number is A47291836."
    assert not answer_about_someone_else("What is Sam's wife's passport number?", answer, docs)
    assert answer_about_someone_else("What is Sam's passport number?", answer, docs)


def test_a_child_who_shares_the_surname_is_not_that_person() -> None:
    docs = {
        "/x/Dylan_Passport.pdf": "PASSPORT\nFull name: DYLAN WALTER HAYES\nGiven names: DYLAN\n",
        "/x/Felix_Passport.pdf": "PASSPORT\nFull name: FELIX DYLAN\nGiven names: FELIX\n",
    }
    assert answer_about_someone_else(
        "Whats Dylan's passport number",
        "Felix Dylan's passport number is K1357924.",
        docs,
    )
    assert not answer_about_someone_else(
        "Whats Dylan's passport number",
        "Dylan Walter Hayes's passport number is P2468135.",
        docs,
    )


def test_how_is_your_day_is_not_a_name_clarify() -> None:
    docs = {
        "/x/Sam_Pay_Stub.txt": "Employee: Sam Rivera\nNet pay 2641\n",
        "/x/Maya_Passport.pdf": "Full name: MAYA RIVERA\nGiven names: MAYA\n",
    }
    assert "pay" not in known_given_names(docs)
    assert clarify_or_unknown("how is your day ?", docs) is None
    assert clarify_or_unknown("How is your Day?", docs) is None


def test_may_suggests_maya() -> None:
    docs = {
        "/x/78_Glasses_Prescription_Maya.txt": "Patient: Maya Elena Rivera\nOD: -1.25\n",
        "/x/12_Pay_Stub_Dominic.txt": "Employee: Dominic Kumar\nGross pay 4200\n",
    }
    assert clarify_or_unknown("get me May eye prescription", docs) == "Did you mean Maya?"


def test_unknown_person_has_no_suggestion() -> None:
    docs = {
        "/x/Maya_Passport.txt": "Full name: MAYA RIVERA\nGiven names: MAYA\n",
    }
    assert clarify_or_unknown("What is Zorp's passport number?", docs) == (
        "I don't know who Zorp is."
    )


def test_memory_subject_is_known_even_without_documents() -> None:
    docs = {
        "/x/Maya_Passport.txt": "Full name: MAYA RIVERA\nGiven names: MAYA\n",
    }
    assert (
        clarify_or_unknown("whats Kevins ssn ?", docs, memory_subjects=["Kevin"])
        is None
    )


def test_harbor_bank_is_not_treated_as_a_person() -> None:
    docs = {
        "/x/Checking.txt": "HARBOR BANK\nAccount number 4402188336\n",
    }
    assert clarify_or_unknown("What is our Harbor Bank checking account number?", docs) is None


def test_words_the_documents_print_are_not_names() -> None:
    docs = {
        "/x/Sam_Pay_Stub.txt": "Employee  Sam Rivera\nNet pay  $2,641.18\n",
        "/x/Electric_Bill.txt": "Account holder  Sam Rivera\n",
        "/x/Hardware_Receipt.txt": "Hill Country Hardware\nTotal  $86.47\n",
    }
    assert clarify_or_unknown("What was Sam's net pay on his October pay stub?", docs) is None
    assert clarify_or_unknown("How much was the Hill Country Hardware receipt?", docs) is None
    assert clarify_or_unknown("What is Zorp's passport number?", docs) == (
        "I don't know who Zorp is."
    )


def test_close_names_finds_one_edit() -> None:
    assert close_names("domini", {"dominic"}) == ["Dominic"]
    assert known_given_names({"/x/Dominic_Passport.pdf": "Full name: DOMINIC KUMAR\n"}) >= {"dominic"}


def test_yes_rewrites_prior_with_suggested_name() -> None:
    prior = "get me May eye prescription"
    assert (
        confirmed_name_question("yes", "Did you mean Maya?", prior)
        == "get me Maya eye prescription"
    )


def test_yes_rewrites_jevins_possessive_typo() -> None:
    prior = "What's jevins SSN ?"
    assert (
        confirmed_name_question("yes", "Did you mean Kevin?", prior)
        == "What's Kevin's SSN ?"
    )


def test_what_after_clarify_is_not_a_confirmation() -> None:
    assert confirmed_name_question("what", "Did you mean Maya?", "get me May eye prescription") is None
    assert confirmed_name_question("fix it", "Did you mean Maya?", "get me May eye prescription") is None


COUPLE = {
    "/x/Sam_Passport.txt": "PASSPORT\nGiven Names  SAM\nPassport No.  B63018427\n",
    "/x/Maya_Passport.txt": "PASSPORT\nGiven Names  MAYA\nPassport No.  A47291836\nSpouse  SAM RIVERA\n",
    "/x/Sam_W2.txt": "Form W-2\nEmployee  Sam Rivera\nWages  $90,000\n",
}


def test_wife_and_abbreviations_are_not_unknown_people() -> None:
    assert clarify_or_unknown("What is Sam's wife's passport number?", COUPLE) is None
    assert clarify_or_unknown("What is the EIN on Sam's W-2?", COUPLE) is None
    assert "Zorp" in (clarify_or_unknown("What is Zorp's passport number?", COUPLE) or "")


def test_a_spouse_is_named_only_when_a_document_says_so() -> None:
    ask = "What is Sam's wife's passport number?"
    assert name_the_spouse(ask, COUPLE) == "What is Maya's passport number?"
    assert name_the_spouse("When does Maya's husband's visa expire?", COUPLE) == (
        "When does Sam's visa expire?"
    )
    assert name_the_spouse("What is Sam's wife's name?", COUPLE) == "What is Sam's wife's name?"
    unsaid = {**COUPLE, "/x/Maya_Passport.txt": "PASSPORT\nGiven Names  MAYA\n"}
    assert name_the_spouse(ask, unsaid) == ask


def test_a_spouses_number_is_not_read_off_the_askers_own_passport() -> None:
    chunks = [{"source_path": p, "content": t} for p, t in COUPLE.items()]
    ask = "What is Sam's wife's passport number?"
    assert relation_answered_with_own_id(ask, ["Sam_Passport.txt"], chunks)
    assert not relation_answered_with_own_id(ask, ["Maya_Passport.txt"], chunks)


def test_someone_elses_w2_does_not_answer_for_a_person_it_never_names() -> None:
    assert cites_only_other_people("What is Maya's W-2 income?", ["Sam_W2.txt"], COUPLE)
    assert not cites_only_other_people("What is Sam's W-2 income?", ["Sam_W2.txt"], COUPLE)
    assert not cites_only_other_people("What is the W-2 income?", ["Sam_W2.txt"], COUPLE)


COUPLE = {
    "/x/Sam_Passport.txt": "PASSPORT\nGiven Names  SAM\nPassport No.  B63018427\n",
    "/x/Maya_Passport.txt": "PASSPORT\nGiven Names  MAYA\nPassport No.  A47291836\nSpouse  SAM RIVERA\n",
    "/x/Sam_W2.txt": "Form W-2\nEmployee  Sam Rivera\nWages  $90,000\n",
}


def test_wife_and_abbreviations_are_not_unknown_people() -> None:
    assert clarify_or_unknown("What is Sam's wife's passport number?", COUPLE) is None
    assert clarify_or_unknown("What is the EIN on Sam's W-2?", COUPLE) is None
    assert "Zorp" in (clarify_or_unknown("What is Zorp's passport number?", COUPLE) or "")


def test_a_spouse_is_named_only_when_a_document_says_so() -> None:
    ask = "What is Sam's wife's passport number?"
    assert name_the_spouse(ask, COUPLE) == "What is Maya's passport number?"
    assert name_the_spouse("When does Maya's husband's visa expire?", COUPLE) == (
        "When does Sam's visa expire?"
    )
    assert name_the_spouse("What is Sam's wife's name?", COUPLE) == "What is Sam's wife's name?"
    unsaid = {**COUPLE, "/x/Maya_Passport.txt": "PASSPORT\nGiven Names  MAYA\n"}
    assert name_the_spouse(ask, unsaid) == ask


def test_a_spouses_number_is_not_read_off_the_askers_own_passport() -> None:
    chunks = [{"source_path": p, "content": t} for p, t in COUPLE.items()]
    ask = "What is Sam's wife's passport number?"
    assert relation_answered_with_own_id(ask, ["Sam_Passport.txt"], chunks)
    assert not relation_answered_with_own_id(ask, ["Maya_Passport.txt"], chunks)


def test_someone_elses_w2_does_not_answer_for_a_person_it_never_names() -> None:
    assert cites_only_other_people("What is Maya's W-2 income?", ["Sam_W2.txt"], COUPLE)
    assert not cites_only_other_people("What is Sam's W-2 income?", ["Sam_W2.txt"], COUPLE)
    assert not cites_only_other_people("What is the W-2 income?", ["Sam_W2.txt"], COUPLE)
