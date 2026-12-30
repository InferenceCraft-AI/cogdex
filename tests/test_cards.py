from datetime import date

import pytest

from cogdex import cards, mrz
from cogdex.extract import extract

TEXAS = (
    "TEXAS USA DRIVER LICENSE\n4d DL 40718265\n9 Class C\n4a Iss 05/02/2023\n3 DOB 04/16/1978\n4b Exp 04/16/2031\n"
    "1 HOLLOWAY\n8 918 PECAN GROVE LN, WACO TX 76708\n2 DESMOND RAY\n15 Sex M"
)
UK = (
    "UK DRIVING LICENCE\n1. ABERNATHY\n2. MR CALLUM IAN\n3. 27.03.1985 UNITED KINGDOM\n4a. 10.11.2020\n4c. DVLA\n"
    "4b. 09.11.2030\n5. ABERN803275C19KT\n8. 14 ROWAN CLOSE, STIRLING, FK8 1QT"
)
ONTARIO = (
    "ONTARIO CANADA\nDRIVER'S LICENCE PERMIS DE CONDUIRE\n1,2 NAME/NOM\nMACKENZIE, FIONA\n8\n1180 HARBOUR ST\n"
    "4d NUMBER/NUMÉRO\nM0417 - 22609 - 05814\n4a ISS/DÉL\n2023/08/14\n4b EXP/EXP\n2028/08/14\n3 DOB/DDN\n1980/08/14"
)
NEW_YORK = (
    "NEW YORK STATE USA\nDRIVER LICENSE\nID\n640 118 205\nCLASS\nD\nFITZGERALD\nROWAN, PATRICK\n"
    "77 LINDEN BLVD APT 4B BROOKLYN NY 11226\nDOB\n10/03/1996\nISSUED\n09/14/2022\nEXPIRES\n10/03/2030"
)
KARNATAKA = (
    "INDIAN UNION DRIVING LICENCE GOVERNMENT OF KARNATAKA\nDL No. KA05 20140071826\nIssue Date\n16-06-2014\n"
    "Validity (NT)\n15-06-2034\nName\nRAJESH GOWDA\nDate Of Birth\n16-06-1994"
)
JALISCO = (
    "ESTADOS UNIDOS MEXICANOS ESTADO DE JALISCO\nLICENCIA PARA CONDUCIR AUTOMOVILISTA\nNombre\nEMILIANO CASTAÑEDA RUIZ\n"
    "No. de Licencia\nJAL2091847\nFecha de nacimiento\n22/07/1988\nExpedición\n05/02/2024\nVencimiento\n05/02/2028"
)


@pytest.mark.parametrize(
    ("page", "name", "number", "born", "ends"),
    [
        (TEXAS, "Desmond Ray Holloway", "40718265", "1978-04-16", "2031-04-16"),
        # The scan read the initials CI as "C1", which a British number never has.
        (UK, "Callum Ian Abernathy", "ABERN803275CI9KT", "1985-03-27", "2030-11-09"),
        (ONTARIO, "Fiona Mackenzie", "M0417 - 22609 - 05814", "1980-08-14", "2028-08-14"),
        (NEW_YORK, "Rowan Patrick Fitzgerald", "640 118 205", "1996-10-03", "2030-10-03"),
        (KARNATAKA, "Rajesh Gowda", "KA05 20140071826", "1994-06-16", "2034-06-15"),
        (JALISCO, "Emiliano Castañeda Ruiz", "JAL2091847", "1988-07-22", "2028-02-05"),
    ],
)
def test_licences_from_around_the_world(page, name, number, born, ends) -> None:
    read = mrz.prepend_summary(page)
    found = extract("/x/IMG_1.jpg", read)
    assert found and found.kind == "licence" and found.subject == name
    fields = {f.predicate: f.object for f in found.fields}
    assert (fields["licence number"], fields["date of birth"], fields["date of expiry"]) == (number, born, ends)


def test_a_field_with_two_values_is_left_out() -> None:
    assert "Licence number" not in (cards.details(TEXAS + "\n4d DL 99999999") or "")
    assert "Date of expiry" not in (cards.details(TEXAS.replace("2031", "2019")) or "")
    assert cards.details("RESIDENTIAL LEASE\nA driver license was shown.\n" + "Rent is due.\n" * 200) is None


def test_us_cards() -> None:
    ssn = cards.details("SOCIAL SECURITY\n900-45-6718\nTHIS NUMBER HAS BEEN ESTABLISHED FOR\nCARTER JAMES WHITLOCK")
    assert "Full name: Carter James Whitlock\nSocial Security number: 900-45-6718" in ssn
    permit = cards.details(
        "UNITED STATES OF AMERICA EMPLOYMENT AUTHORIZATION CARD\nSurname\nKOWALCZYK\nGiven Name\nZOFIA\nUSCIS#\n219-440-076\n"
        "Card#\nIOE9017724618\nDate of Birth\n19 FEB 1994\nValid From:\n04/11/25\nCategory\nC09\nCard Expires:\n04/10/30"
    )
    assert permit.startswith("WORK PERMIT")
    for line in ("Card number: IOE9017724618", "Date of birth: 1994-02-19", "Valid from: 2025-04-11", "Date of expiry: 2030-04-10"):
        assert line in permit


def test_the_issue_date_of_a_passport_is_never_the_birth_date() -> None:
    page = (
        "Date of birth/Date de naissance (4)\n23 SEP /SEPT 92\nDate of issue/Date de délivrance (7)\n08 FEB /FÉV 22\n"
        "Place of birth/Lieu de naissance (6)\nLEEDS\nDate of expiry/Date d'expiration (9)\n08 FEB /FÉV 32"
    )
    born, ends = date(1992, 9, 23), date(2032, 2, 8)
    assert cards.passport_extras(page, born, ends) == [("Date of issue", "2022-02-08"), ("Place of birth", "LEEDS")]
    # The label was lost: of three dates, two are known.
    assert cards.passport_extras("23 SEP 1992\n08 FEB 2022\n08 FEB 2032", born, ends) == [("Date of issue", "2022-02-08")]
    assert cards.passport_extras("23 SEP 1992\n08 FEB 2022\n01 MAR 2023", born, ends) == []


def test_german_and_damaged_passport_lines() -> None:
    german = mrz.parse("₽<D<<KESSELRING<<LUKAS<<<<<<<<<<<<<<<<<<<<<<\nC4F2K81N76D<<8307141M3001215<<<<<<<<<<<<<<04")
    assert german and german.given_names == "LUKAS" and german.expiry_date == date(2030, 1, 21)
    # The letter for the sex was not read.
    lost = mrz.parse("P<JPNKUROSAWA<<HARUTO<<<<<<<<<<<<<<<<<<<<<<<\nTR48209162JPN93112843408010<<<<<<<<<<<<<<08")
    assert lost and lost.expiry_date == date(2034, 8, 1) and lost.sex is None


def test_only_a_provable_misreading_is_corrected() -> None:
    # The well-known example of a VIN whose check digit holds.
    assert cards.correct_scan("VIN: 1M8GDM9AXKP042788") == "VIN: 1M8GDM9AXKP042788"
    assert cards.correct_scan("VIN: 1MBGDM9AXKP042788") == "VIN: 1M8GDM9AXKP042788"
    # A European one has no check digit, so nothing proves it was misread.
    assert cards.correct_scan("VIN: WVWZZZ1JZ3W386752") == "VIN: WVWZZZ1JZ3W386752"
    assert cards.correct_scan("10E9017724618") == "IOE9017724618"
    assert cards._british("WHITL803094CJ1AB") == "WHITL803094CJ1AB"
