"""Read an account number, amount or due date off the bill of the company that was named.

Three bills all say "Account Number". Asked for the city's straight after the electric
company's, the model repeated the electric company's number from its own last answer.
Which company a bill is from is settled here, in code, before any number is given.
"""

import re
from collections.abc import Callable
from pathlib import Path

from cogdex import people as names
from cogdex.dates import dates_in
from cogdex.expiry import _display_name

_ASKS = re.compile(r"\b(?:account|acct)\s*(?:numbers?|nos?\b\.?|num|id|#)", re.IGNORECASE)
_ASKS_ANY_NUMBER = re.compile(
    r"\b(?:account|acct|customer|bill|invoice|meter|order|confirmation|reference)\s*"
    r"(?:numbers?|nos?\b\.?|num|id|#)",
    re.IGNORECASE,
)
_RELATION = re.compile(
    r"\b(?:wife|husband|spouse|partner|son|daughter|child|kid|mother|father|mom|mum|dad|parent|"
    r"brother|sister)(?:['\u2019]?s)?\b",
    re.IGNORECASE,
)
_FILLER = frozenset({
    "a", "an", "and", "are", "can", "find", "for", "from", "get", "give", "have", "i", "in", "is", "it",
    "me", "mine", "my", "need", "of", "on", "our", "please", "pls", "s", "show", "tell", "that", "the",
    "this", "to", "what", "whats", "which", "with", "you", "your",
})
# What the account is for. It narrows several down, but does not name a company.
_SERVICE = frozenset({
    "bank", "bill", "broadband", "cable", "card", "checking", "company", "credit", "customer", "electric",
    "electricity", "energy", "gas", "internet", "invoice", "loan", "mobile", "mortgage", "online", "phone",
    "power", "savings", "service", "statement", "trash", "tv", "utilities", "utility", "water", "wifi",
})
# "Bank account" on a bill is the one that pays it. A masked "****1234" is not a number.
_PRINTED = re.compile(
    r"(?<!bank )\b(?:account|acct)[ \t]*(?:number|no\b\.?|num\b|id\b|#)?[ \t]*[:#]?[ \t]*"
    r"(?P<id>(?:[A-Z]{1,4}-?)?\d[\dA-Z-]*(?![\w/*])(?:[ ]\d[\d-]*(?![\w/.,*]))*)",
    re.IGNORECASE,
)
_PAYABLE = re.compile(r"\bpayable\s+to:?\s+([^\n.]{3,60})", re.IGNORECASE)
_SITE = re.compile(r"\b(?:[\w-]+\.)*([\w-]{3,})\.(?:com|net|org|gov|coop|co|io|us|edu)\b", re.IGNORECASE)

_HOLDER = re.compile(
    r"\b(?:account holder|account name|customer name|customer|subscriber|bill(?:ed)? to|full name|^[ \t]*name)[ \t]*:[ \t]*"
    r"(?P<name>[A-Z][\w.'-]*(?:[ \t][A-Z][\w.'-]*){1,3}?)(?=[ \t]*$|[ \t]{2,}|[ \t]+\w+(?:[ \t]\w+)?[ \t]*:)",
    re.IGNORECASE | re.MULTILINE,
)


def _holder(text: str) -> str | None:
    """The name a bill prints beside "Account holder"."""
    match = _HOLDER.search(text)
    return match["name"].title() if match and not re.search(r"\d", match["name"]) else None


def _names(text: str, person: str, documents: dict[str, str]) -> bool:
    """Whether a bill names this person, also as "L. Rivera" when Leo is a Rivera."""
    if _has(text, person):
        return True
    short = re.fullmatch(r"(\w)\.? (?:.* )?(\w+)", _holder(text) or "")
    return bool(short) and short[1].casefold() == person[0] and any(
        re.search(rf"\b{re.escape(person)}(?:[ \t]+\w+)?[ \t]+{short[2]}\b", page, re.IGNORECASE)
        for page in documents.values()
    )


def _company_taken_for_a_person(question: str, known: set[str], documents: dict[str, str]) -> set[str]:
    """Words in ``known`` only because a file is called "pec.pdf"."""
    sure = names._people_on_file(documents)
    sure |= {holder.split()[0].casefold() for text in documents.values() if (holder := _holder(text))}
    return {
        word
        for word in known - sure
        if _has(question, word)
        and not re.search(rf"\b{re.escape(word)}['\u2019]s?\b", question, re.IGNORECASE)
        and any(_is_from({word}, path, text) for path, text in documents.items())
    }


def _split(question: str, known: set[str]) -> tuple[set[str], set[str], set[str]]:
    """The people, the company and the service a question names."""
    people: set[str] = set()
    company: set[str] = set()
    service: set[str] = set()
    for word in re.findall(r"[^\W_]+(?:['\u2019-][^\W_]+)*", _ASKS_ANY_NUMBER.sub(" ", question)):
        plain = re.sub(r"['\u2019]s?$", "", word).casefold()
        name = next((form for form in (plain, plain.removesuffix("s")) if form in known), None)
        # "Gas_Bill_Nov" makes "gas" look like a name, and the company is Texas Gas Service.
        if name and not (plain in _SERVICE and plain == word.casefold()):
            people.add(name)
        elif plain in _SERVICE:
            service.add(plain)
        elif plain.replace("'", "").replace("\u2019", "") not in _FILLER:
            company.add(plain)
    return people, company, service


def _has(text: str, word: str) -> bool:
    return bool(re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE))


def _is_from(company: set[str], path: str, text: str) -> bool:
    """Whether the company sent this, not only that a bank statement lists paying it."""
    title = [line for line in text.splitlines() if line.strip()][:3]
    names = " ".join([re.sub(r"[\W_]+", " ", Path(path).stem), *title, *_PAYABLE.findall(text)])
    sites = " ".join(_SITE.findall(text)).casefold()
    return all(_has(names, word) or (len(word) > 3 and word in sites) for word in company)


def _printed(text: str) -> str | None:
    """The one account number a page gives, or None when it gives none or several."""
    found: dict[str, str] = {}
    for match in _PRINTED.finditer(text):
        value = match["id"].strip(" -")
        digits = re.sub(r"\W", "", value).casefold()
        if sum(c.isdigit() for c in digits) >= 5:
            found.setdefault(digits, value)
    return next(iter(found.values())) if len(found) == 1 else None


def _bills_of(
    question: str, documents: dict[str, str], known: set[str]
) -> tuple[set[str], set[str], dict[str, str], dict[str, str]] | None:
    """Who and what was asked about, the company's bills, and those naming the person."""
    if _RELATION.search(question):
        return None
    people, company, service = _split(question, known)
    if not company:
        people, company, service = _split(question, known - _company_taken_for_a_person(question, known, documents))
    if not company:
        return None
    sent = {
        path: text
        for path, text in documents.items()
        if not Path(path).stem.upper().endswith("INDEX")
        and _is_from(company, path, text)
    }
    sent = _with_the_name(question, company, documents) or sent
    # "Sam's car loan" with a file called "Loan.txt": a car insurance card is not the loan.
    kind = service & known
    if kind and not any(_has(f"{re.sub(r'[\W_]+', ' ', Path(path).stem)}\n{text}", word) for path, text in sent.items() for word in kind):
        return None
    bills = {p: text for p, text in sent.items() if all(_names(text, name, documents) for name in people)}
    return people, service, sent, bills


def _with_the_name(question: str, company: set[str], documents: dict[str, str]) -> dict[str, str]:
    """The bills headed "Texas Gas Service" when the question has those words in a row."""
    asked = " ".join(re.findall(r"\w+", question.casefold()))
    headed = {}
    for path, text in documents.items():
        for line in [line for line in text.splitlines() if line.strip()][:6]:
            words = re.findall(r"\w+", line.casefold())
            if len(words) > 1 and company & set(words) and f" {' '.join(words)} " in f" {asked} ":
                headed[path] = text
    return headed


def _of_the_service(values: dict[str, str], bills: dict[str, str], service: set[str]) -> dict[str, str]:
    """Only the internet bill when "internet" was asked and the company sent two kinds."""
    return {p: v for p, v in values.items() if all(_has(f"{p}\n{bills[p]}", word) for word in service)} or values


def answer(question: str, documents: dict[str, str], known: set[str]) -> tuple[str, list[str]] | None:
    """The account number and the files it is in, or None to leave it to the model."""
    found = _bills_of(question, documents, known) if _ASKS.search(question) else None
    if not found:
        return None
    people, service, sent, bills = found
    if not bills:
        return _not_in_their_name(people, sent, _printed, "account number")
    numbers = {path: value for path, text in bills.items() if (value := _printed(text))}
    if len(_distinct(numbers)) > 1:
        numbers = _of_the_service(numbers, bills, service)
    if not numbers:
        return None
    if len(_distinct(numbers)) == 1:
        return f"The account number is **{next(iter(numbers.values()))}**.", list(numbers)
    return _listed("More than one document shows an account number:", numbers, bills), list(numbers)


def _listed(heading: str, values: dict[str, str], bills: dict[str, str]) -> str:
    lines = [
        f"- {_display_name(path)}{f' ({holder})' if (holder := _holder(bills[path])) else ''}: {value}"
        for path, value in values.items()
    ]
    return "\n".join([heading, "", *lines])


_DAY = (
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:,? \d{4})?"
    r"|\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,? \d{4})?"
    r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})(?![\w/])"
)
_DUE_ON = re.compile(
    rf"(?<!past )(?<!previous )\bdue(?:[ \t]+(?:date|by|on))?[ \t]*:?[ \t]*(?P<value>{_DAY})", re.IGNORECASE
)
# On AutoPay a bill may print only the day the money is taken.
_TAKEN_ON = re.compile(
    rf"\b(?:draft(?:ed)?|withdrawn|charged|debited|auto ?pay(?:ment)?(?: date)?)(?:[ \t]+on)?[ \t]*:?[ \t]*(?P<value>{_DAY})",
    re.IGNORECASE,
)
_ISSUED_ON = re.compile(
    rf"\b(?:bill(?:ing)?|statement|invoice|issued?)(?:[ \t]+date)?[ \t]*:?[ \t]*(?P<value>{_DAY})", re.IGNORECASE
)
_AMOUNT_DUE = re.compile(
    r"^(?!.*\b(?:previous|past|last|after|late|minimum|if)\b).*?\b(?:amount|balance|payment|total)[ \t]+(?:now[ \t]+)?due\b"
    r"[^\n$\d]{0,30}(?P<value>\$[ \t]?\d[\d,]*\.\d{2})(?!\d)",
    re.IGNORECASE | re.MULTILINE,
)
_ASKS_WHEN = re.compile(r"\b(?:when|date|day)\b", re.IGNORECASE)
_ASKS_HOW_MUCH = re.compile(r"\b(?:how much|amount|total|balance)\b", re.IGNORECASE)
_ABOUT_A_BILL = re.compile(r"\b(?:bills?|statements?|invoices?|owed?|due|balance)\b", re.IGNORECASE)
_BILL_WORDS = re.compile(
    r"\b(?:when|date|day|due|by|how|much|amount|total|balance|owed?|do|does|bills|statements|invoices|current)\b",
    re.IGNORECASE,
)


def _one(pattern: re.Pattern[str], text: str) -> str | None:
    """The value a bill prints beside a label, or None when it prints none or several."""
    found = {re.sub(r"\W", "", m["value"]).casefold(): m["value"] for m in pattern.finditer(text)}
    return next(iter(found.values())) if len(found) == 1 else None


_ASKS_WHEN_TAKEN = re.compile(
    r"\bwhen\b.*\b(?:charged?|charging|withdraw\w*|draft\w*|debit(?:ed)?|take|taken|auto-?pay)\b", re.IGNORECASE
)
_TAKEN_WORDS = re.compile(
    r"\b(?:when|will|would|does|do|is|be|charged?|charging|withdraw\w*|draft\w*|debit(?:ed)?|take|taken|out|auto-?pay|"
    r"my|our|the|card|bank|account|credit|payment|money|for|from|by|bill)\b",
    re.IGNORECASE,
)


def _taken(question: str, documents: dict[str, str], known: set[str]) -> tuple[str, list[str]] | None:
    """"When will the co-op charge my card?" is the "Credit Card Draft on" date."""
    if not _ASKS_WHEN_TAKEN.search(question) or not re.search(r"\b(?:card|bank|account|bill|payment|auto-?pay)\b", question, re.IGNORECASE):
        return None
    found = _bills_of(_TAKEN_WORDS.sub(" ", question), documents, known)
    if not found:
        return None
    days = {path: day for path, text in found[3].items() if (day := _one(_TAKEN_ON, text))}
    if len(_distinct(days)) != 1:
        return None
    return f"The payment will be taken on **{next(iter(days.values()))}**.", list(days)


_INVOICE_TO = re.compile(r"\b(?:invoice|bill)\s+(?:sent\s+)?to\s+(?P<company>[^?.!]{3,60})", re.IGNORECASE)


def _sent_to(question: str, documents: dict[str, str], known: set[str]) -> dict[str, str]:
    """"Tess's invoice to Fern Fiber": from Tess, and not the bill Fern Fiber sends."""
    asked = _INVOICE_TO.search(question)
    if not asked:
        return {}
    company = " ".join(asked["company"].split())
    people = {name for name in known if _has(question[: asked.start()], name)}
    to = re.compile(rf"^\s*(?:bill(?:ed)? to|to|client|customer)\s*:\s*{re.escape(company)}\b", re.IGNORECASE | re.MULTILINE)
    return {path: text for path, text in documents.items() if people and to.search(text) and all(_has(text, name) for name in people)}


def bill(question: str, documents: dict[str, str], known: set[str]) -> tuple[str | None, list[str]] | None:
    """What a named company's bill comes to, or when it is due, and the bills to read.

    Shown pieces of three bills, the model gave the city's due date and the electric
    company's amount for the cable bill. No reply means the model should answer, from
    these bills alone. None means no company was named, or it sent nothing.
    """
    when, how_much = bool(_ASKS_WHEN.search(question)), bool(_ASKS_HOW_MUCH.search(question))
    taken_on = _taken(question, documents, known)
    if taken_on:
        return taken_on
    if when == how_much or not _ABOUT_A_BILL.search(question) or when and not re.search(r"\bdue\b", question, re.IGNORECASE):
        return None
    # A word that is neither the company nor asking stays, and no bill is "from" it:
    # "the late fee on my cable bill" is not answered here.
    invoices = _sent_to(question, documents, known)
    if invoices:
        found = set(), set(), invoices, invoices
    else:
        found = _bills_of(_BILL_WORDS.sub(" ", question), documents, known)
    if not found or not found[2]:
        return None
    people, service, sent, bills = found

    def read(text: str) -> str | None:
        return _one(_DUE_ON if when else _AMOUNT_DUE, text)

    label = "due date" if when else "amount due"
    if not bills:
        return _not_in_their_name(people, sent, read, label)
    bills = _of_the_service(bills, bills, service)
    values = {path: read(text) for path, text in bills.items()}
    if not all(values.values()):
        taken = {path: _one(_TAKEN_ON, text) for path, text in bills.items()}
        if when and len(bills) == 1 and not any(values.values()) and all(taken.values()):
            path, day = next(iter(taken.items()))
            return f"This bill doesn't print a due date. It says the payment will be taken on **{day}**.", [path]
        return None, list(bills)
    if len(_distinct(values)) == 1:
        return f"The {label} is **{next(iter(values.values()))}**.", list(values)
    return _listed(f"More than one bill shows {'a due date' if when else 'an amount due'}:", values, bills), list(values)


def is_the_bill_date(answer: str, pages: list[str]) -> bool:
    """Whether the day given as due is only the day the bill was made."""
    text = "\n".join(pages)
    given = {day for value in re.findall(_DAY, answer, re.IGNORECASE) for day in dates_in(value)}
    printed = [(m.start(), day) for m in re.finditer(_DAY, text, re.IGNORECASE) for day in dates_in(m[0])]
    issued = {m.start("value") for m in _ISSUED_ON.finditer(text)}
    places = [start for start, day in printed if day in given]
    return bool(places) and all(start in issued for start in places)


def _not_in_their_name(
    people: set[str], sent: dict[str, str], read: Callable[[str], str | None], label: str
) -> tuple[str, list[str]] | None:
    """The company's bills when none names the person asked about, saying so."""
    numbers = {path: value for path, text in sent.items() if (value := read(text))}
    # One in somebody else's name is given only when there is nothing better.
    unnamed = {path: value for path, value in numbers.items() if not _holder(sent[path])}
    numbers = unnamed or numbers
    if not numbers:
        return None
    who = " and ".join(sorted(name.capitalize() for name in people))
    lines = [f"I couldn't find a bill from this company with {who}'s name on it.", ""]
    for path, value in numbers.items():
        holder = _holder(sent[path])
        whose = f"is in the name of {holder} and shows" if holder else "shows"
        lines.append(f"- {_display_name(path)} {whose} {label} {value}")
    if unnamed:
        lines += ["", "Check whose it is before you use it."]
    return "\n".join(lines), list(numbers)


def _distinct(numbers: dict[str, str]) -> set[str]:
    return {re.sub(r"\W", "", value).casefold() for value in numbers.values()}


def from_another_company(question: str, cited: list[str], documents: dict[str, str], known: set[str]) -> bool:
    """Whether a number came from a file that never mentions the company asked about.

    Only when another file does mention it: "acount" or a nickname is on no page at all.
    """
    if not _ASKS_ANY_NUMBER.search(question):
        return False
    _, company, _ = _split(question, known)
    used = "\n".join(f"{Path(p).stem}\n{text}" for p, text in documents.items() if Path(p).name in cited)
    if not used:
        return False
    return any(
        not re.search(re.escape(word), used, re.IGNORECASE)
        and any(_has(text, word) for path, text in documents.items() if Path(path).name not in cited)
        for word in company
        if len(word) > 3
    )


# Forms with a name of their own, and what each prints on itself.
_FORMS = [
    (re.compile(rf"\b{asked}\b", re.IGNORECASE), re.compile(printed, re.IGNORECASE))
    for asked, printed in (
        (r"w-?2", r"w-?2|wage and tax statement"),
        (r"1099(?:-?[a-z]{1,4})?", r"1099"),
        (r"1098(?:-?[a-z])?", r"1098"),
        (r"1095(?:-?[a-c])?", r"1095"),
        (r"i-?797[a-z]?", r"[i1l]-?797|notice of action"),
        (r"i-?20", r"[i1l]-?20|certificate of eligibility"),
        (r"pay ?(?:stub|slip)", r"pay ?(?:stub|slip|statement|date)|earnings|net pay|gross pay"),
    )
]


def not_that_form(question: str, cited: list[str], documents: dict[str, str]) -> bool:
    """Whether "W-2 wages" were read off something else, such as a job offer."""
    used = "\n".join(f"{Path(p).stem}\n{text}" for p, text in documents.items() if Path(p).name in cited)
    return bool(used) and any(asked.search(question) and not printed.search(used) for asked, printed in _FORMS)
