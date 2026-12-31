"""Read an account number off the bill of the company that was named.

Three bills all say "Account Number". Asked for the city's straight after the electric
company's, the model repeated the electric company's number from its own last answer.
Which company a bill is from is settled here, in code, before any number is given.
"""

import re
from pathlib import Path

from cogdex import people as names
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
        if name:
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


def answer(question: str, documents: dict[str, str], known: set[str]) -> tuple[str, list[str]] | None:
    """The account number and the files it is in, or None to leave it to the model."""
    if not _ASKS.search(question) or _RELATION.search(question):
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
    bills = {p: text for p, text in sent.items() if all(_names(text, name, documents) for name in people)}
    if not bills:
        return _not_in_their_name(people, sent)
    numbers = {path: value for path, text in bills.items() if (value := _printed(text))}
    if len(_distinct(numbers)) > 1:
        narrowed = {p: v for p, v in numbers.items() if all(_has(f"{p}\n{bills[p]}", word) for word in service)}
        numbers = narrowed or numbers
    if not numbers:
        return None
    if len(_distinct(numbers)) == 1:
        return f"The account number is **{next(iter(numbers.values()))}**.", list(numbers)
    lines = [
        f"- {_display_name(path)}{f' ({holder})' if (holder := _holder(bills[path])) else ''}: {value}"
        for path, value in numbers.items()
    ]
    return "\n".join(["More than one document shows an account number:", "", *lines]), list(numbers)


def _not_in_their_name(people: set[str], sent: dict[str, str]) -> tuple[str, list[str]] | None:
    """The company's bills when none names the person asked about, saying so."""
    numbers = {path: value for path, text in sent.items() if (value := _printed(text))}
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
        lines.append(f"- {_display_name(path)} {whose} account number {value}")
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
