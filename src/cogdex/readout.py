"""Read facts a page prints in its own layout, where the model picks the wrong line.

An insurance card numbers the people it covers and never says "covered". A bank
statement has one "Deposits" line among a hundred payments. Each reader here wants one
clear value in one place, and otherwise leaves the question to the model.
"""

from __future__ import annotations

import re
from pathlib import Path

from cogdex.dates import date_order, plausible_dates
from cogdex.expiry import _first_date

Found = tuple[str, list[str]]

_FILLER = frozenset({
    "a", "an", "and", "are", "by", "do", "does", "for", "health", "in", "insurance", "insured", "is",
    "list", "me", "my", "of", "on", "our", "please", "plan", "policy", "card", "show", "tell", "the",
    "this", "under", "us", "was", "were", "what", "whats", "which", "who", "whos", "name", "names",
    "called", "type", "covered", "covers", "cover", "members", "member", "people", "person", "dependents",
    "dependent", "family", "everyone", "all", "have", "i", "we", "it", "s", "medical",
})
_ASKS_COVERED = re.compile(
    r"\bwho(?:'s|\s+is|\s+are|\s+all)?\b.*\b(?:covered|on)\b.*\b(?:insurance|plan|policy|card)\b"
    r"|\bwho\b.*\b(?:insurance|plan|policy|card)\b.*\bcovers?\b",
    re.IGNORECASE,
)
_NUMBERED = re.compile(r"^\s*0?(\d)\s+([A-Z][A-Z'.-]+(?: [A-Z][A-Z'.-]*){1,4})\s*$", re.MULTILINE)


def _about(question: str, documents: dict[str, str], page: re.Pattern[str]) -> list[str]:
    """Documents of one sort that print every telling word of the question."""
    asked = question.casefold().replace("\u2019", "'")
    words = {re.sub(r"'s?$", "", word) for word in re.findall(r"[^\W\d_][\w'-]*", asked)} - _FILLER
    return [
        path
        for path, text in documents.items()
        if page.search(text)
        and not Path(path).stem.upper().endswith("INDEX")
        and all(
            re.search(rf"\b{re.escape(word)}\b", f"{re.sub(r'[_-]+', ' ', Path(path).stem)}\n{text}", re.IGNORECASE)
            for word in words
        )
    ]


_A_CARD = re.compile(r"\b(?:member id|rx\s?bin|payer number|subscriber|grp|group (?:no|number))\b", re.IGNORECASE)


def covered_people(question: str, documents: dict[str, str]) -> Found | None:
    """The numbered names on a health card: "01 NIA COLE", "02 OMAR COLE"."""
    if not _ASKS_COVERED.search(question):
        return None
    cards = _about(question, documents, _A_CARD)
    if len(cards) != 1:
        return None
    rows = list(dict.fromkeys(_NUMBERED.findall(documents[cards[0]])))
    # Numbered from one with none missing, or a name was not read and the list is short.
    if len(rows) < 2 or [int(number) for number, _ in rows] != list(range(1, len(rows) + 1)):
        return None
    lines = [f"- {name.title()}" for _, name in rows]
    return "\n".join(["The card lists these people:", "", *lines]), cards


_ASKS_PLAN = re.compile(r"\bplan\s+(?:name|type)\b|\bname of\b.*\bplan\b|\bwh(?:at|ich)\b.*\bplan (?:is|do|am)\b", re.IGNORECASE)
_PLAN = re.compile(
    r"^[ \t]*((?:[A-Z][\w+&-]*[ \t]+){0,4}(?:PPO|HMO|EPO|POS|HDHP)(?:[ \t]+(?:[IVX]{1,3}|\d{2,4}|[A-Z][a-z]+)){0,3})[ \t]*$",
    re.MULTILINE,
)


def plan_name(question: str, documents: dict[str, str]) -> Found | None:
    """"Choice POS II", and not the network printed further down the card."""
    if not _ASKS_PLAN.search(question):
        return None
    cards = _about(question, documents, _A_CARD)
    if len(cards) != 1 or re.search(r"\bplan(?: name)?\s*:", documents[cards[0]], re.IGNORECASE):
        return None
    plans = {" ".join(name.split()) for name in _PLAN.findall(documents[cards[0]])}
    return (f"The plan is **{next(iter(plans))}**.", cards) if len(plans) == 1 else None


_DEDUCTIBLE = re.compile(r"\b(?P<out>out[- ]of[- ]network|oon)\b|\b(?P<in>in[- ]network|inn)\b", re.IGNORECASE)


def deductible(question: str, documents: dict[str, str]) -> Found | None:
    """"INN DED $4150 $4150": in-network, the same for one person and the family."""
    side = _DEDUCTIBLE.search(question)
    if not side or not re.search(r"\bdeductible\b", question, re.IGNORECASE):
        return None
    rest = re.sub(r"\bdeductible\b|\bwith\b|\bcard'?s?\b|\bfamily\b|\bindividual\b", " ", _DEDUCTIBLE.sub(" ", question), flags=re.IGNORECASE)
    row = re.compile(rf"^[ \t]*{'OON' if side['out'] else 'INN'} DED[ \t]+\$[ \t]?(\d[\d,]*)[ \t]+\$[ \t]?(\d[\d,]*)[ \t]*$", re.MULTILINE)
    cards = [path for path in _about(rest, documents, _A_CARD) if row.search(documents[path])]
    if len(cards) != 1:
        return None
    rows = set(row.findall(documents[cards[0]]))
    # Two different amounts sit under headings, and which is which is not for a pattern to say.
    if len(rows) != 1 or len(set(next(iter(rows)))) != 1:
        return None
    where = "out-of-network" if side["out"] else "in-network"
    return f"The {where} deductible is **${next(iter(rows))[0]}**.", cards


_PHONE = r"(?:\+?1[ .-]?)?(?:\(\d{3}\)[ ]?|\d{3}[ .-])\d{3}[ .-]\d{4}"
_ASKS_PHONE = re.compile(
    r"^\W*(?:what(?:'s|s| is)\s+)?(?P<name>[^\W\d_]+)(?:\s+[^\W\d_]+)?['\u2019]s?\s+(?:cell\s+|mobile\s+)?"
    r"(?:phone|cell|mobile|telephone)(?:\s+(?:number|no\.?))?\W*$",
    re.IGNORECASE,
)


def phone(question: str, documents: dict[str, str]) -> Found | None:
    """"Parent 2: Omar Cole (512) 555-0103". A clinic's phone is on a line of its own."""
    asked = _ASKS_PHONE.match(question)
    if not asked:
        return None
    beside = re.compile(rf"(?:^|[:|]\s*){re.escape(asked['name'])}(?: [A-Z][\w'-]*){{0,3}}[ ,:-]+({_PHONE})(?!\d)", re.IGNORECASE | re.MULTILINE)
    found: dict[str, tuple[str, list[str]]] = {}
    for path, text in documents.items():
        for number in beside.findall(text):
            digits = re.sub(r"\D", "", number)[-10:]
            found.setdefault(digits, (number, []))[1].append(path)
    if len(found) != 1:
        return None
    number, paths = next(iter(found.values()))
    return f"{asked['name'].capitalize()}'s phone number is **{number}**.", list(dict.fromkeys(paths))


_AMOUNT = r"\$[ \t]?(\d[\d,]*(?:\.\d{2})?)(?![\d,.]*\d)"
_ASKS_COVERAGE = re.compile(
    r"^\W*(?:how much|what(?:['\u2019]?s| is| are)?)\s+(?:is\s+)?(?:the\s+)?(?:(?P<whose>[^\W\d_]+)['\u2019]s\s+)?"
    r"(?P<what>[^\W\d_]+(?:\s+[^\W\d_]+){0,3}?)\s+(?:coverage|limit)\b(?P<rest>[^?]*)\W*$",
    re.IGNORECASE,
)


def _the_amount(label: str, about: str, documents: dict[str, str]) -> tuple[str, str] | None:
    """The first amount after a printed label, when one document has it and it is the same throughout."""
    row = re.compile(rf"^[^\n$\d]*\b{label}\b[ \t]*:?[ \t]*{_AMOUNT}", re.IGNORECASE | re.MULTILINE)
    pages = _about(about, documents, row)
    if len(pages) != 1:
        return None
    amounts = set(row.findall(documents[pages[0]]))
    return (next(iter(amounts)), pages[0]) if len(amounts) == 1 else None


def coverage(question: str, documents: dict[str, str]) -> Found | None:
    """"C. Personal Property $18,000 61.40" is the limit and then its price. The model gave the price of the policy."""
    asks = _ASKS_COVERAGE.search(question)
    if not asks or re.search(r"\b(?:cost|premium|price|pay|deductible)\b", question, re.IGNORECASE):
        return None
    label = r"[ \t]+".join(map(re.escape, asks["what"].split()))
    found = _the_amount(label, f"{asks['whose'] or ''} {asks['rest']}", documents)
    if not found:
        return None
    return f"The {asks['what'].casefold()} coverage is **${found[0]}**.", [found[1]]


_ASKS_PREVIOUS = re.compile(r"\bprevious\s+(?P<what>amount due|balance|amount)\b", re.IGNORECASE)


def previous_amount(question: str, documents: dict[str, str]) -> Found | None:
    """"Previous Amount Due $90" is printed near the amount due now, and the two get mixed up."""
    asks = _ASKS_PREVIOUS.search(question)
    if not asks:
        return None
    label = r"[ \t]+".join(["previous", *asks["what"].split()])
    found = _the_amount(label, _ASKS_PREVIOUS.sub(" ", question), documents)
    if not found:
        return None
    return f"The previous {asks['what'].casefold()} was **${found[0]}**.", [found[1]]


_ASKS_SSN = re.compile(
    r"^\W*(?:(?:what|whats|what['\u2019]s|tell me|give me|show me)\s+(?:is\s+)?)?(?P<name>[^\W\d_]+)(?:\s+(?P<last>[^\W\d_]+))?['\u2019]?s\s+"
    r"(?:ssn|social(?: security)?(?: number| no\.?)?)\W*$",
    re.IGNORECASE,
)
_NAME_THEN_SSN = re.compile(r"^[ \t]*(?P<who>[^\W\d_]{2,}(?:[ \t]+[^\W\d_]+){1,4})[ \t]+(?P<ssn>\d{3}-\d{2}-\d{4})[ \t\r]*$", re.MULTILINE)


def ssn_beside_a_name(question: str, documents: dict[str, str]) -> Found | None:
    """"OMAR COLE 900-12-3456" on a tax return, where the label is nowhere near.

    A line with two names is skipped: whose number it is, it does not say.
    """
    asks = _ASKS_SSN.match(question)
    if not asks:
        return None
    wanted = {part.casefold() for part in (asks["name"], asks["last"]) if part}
    found: dict[str, list[str]] = {}
    who = ""
    for path, text in documents.items():
        for line in _NAME_THEN_SSN.finditer(text):
            names = line["who"].casefold().split()
            # First name first, so a child surnamed after a parent is not the parent.
            if names[0] == asks["name"].casefold() and wanted <= set(names):
                found.setdefault(line["ssn"], [])
                if path not in found[line["ssn"]]:
                    found[line["ssn"]].append(path)
                who = line["who"]
    if len(found) != 1:
        return None
    number, paths = next(iter(found.items()))
    return f"{who.title()}'s Social Security number is **{number}**.", paths


_SHOUTED = re.compile(r"^(?P<who>[A-Z][A-Z .-]+)'S (?P<what>[A-Z ]+) IS (?P<value>[^a-z]+)$")


def not_shouted(answer: str) -> str:
    """"OMAR COLE'S SOCIAL SECURITY NUMBER IS …", copied from a card printed in capitals."""
    said = _SHOUTED.match(answer.strip())
    if not said:
        return answer
    what = said["what"].lower().replace("social security", "Social Security")
    return f"{said['who'].title()}'s {what} is {said['value']}"


_ASKS_PASSWORD = re.compile(r"\bpass(?:word|code)\b", re.IGNORECASE)
_WHERE_KEPT = re.compile(r"^[ \t]*((?:[\w-]+ ){0,2}pass(?:word|code) (?:location|hint))[ \t]*:[ \t]*(\S[^\n]{2,80})$", re.IGNORECASE | re.MULTILINE)


def password(question: str, documents: dict[str, str]) -> Found | None:
    """"Password location: on the back of the router" is not a password, nor is the SSID above it."""
    if not _ASKS_PASSWORD.search(question):
        return None
    rest = re.sub(r"\bwi-?fi\b|\bnetwork\b|\bhome\b|\binternet\b", " ", _ASKS_PASSWORD.sub(" ", question), flags=re.IGNORECASE)
    pages = _about(rest, documents, _WHERE_KEPT)
    if len(pages) != 1 or re.search(r"^[ \t]*(?:[\w-]+ ){0,2}pass(?:word|code)[ \t]*:", documents[pages[0]], re.IGNORECASE | re.MULTILINE):
        return None
    label, value = _WHERE_KEPT.findall(documents[pages[0]])[0]
    return f"The password itself isn't written there. It says: {label.strip()}: **{value.strip()}**.", pages


_ASKS_DEPOSITS = re.compile(r"\b(?:total\s+)?deposits\b", re.IGNORECASE)
_DEPOSITS = re.compile(r"^[ \t]*(?:total )?deposits\b[^\d$\n]{0,40}\$?(\d[\d,]*\.\d{2})[ \t]*$", re.IGNORECASE | re.MULTILINE)
_STATEMENT = re.compile(r"\b(?:beginning|opening|ending|closing) balance\b", re.IGNORECASE)
_STATEMENT_WORDS = re.compile(
    r"\b(?:how much|total|deposits|statement|bank|account|checking|savings|there|money|came|add|up|to|from|latest|amount)\b",
    re.IGNORECASE,
)


def deposits(question: str, documents: dict[str, str]) -> Found | None:
    """The statement's own deposits line, not one of the payments under it."""
    if not _ASKS_DEPOSITS.search(question) or re.search(r"\d|\blist\b|\beach\b", question, re.IGNORECASE):
        return None
    pages = _about(_STATEMENT_WORDS.sub(" ", question), documents, _STATEMENT)
    values = {path: set(_DEPOSITS.findall("\n".join(documents[path].splitlines()))) for path in pages}
    values = {path: found for path, found in values.items() if found}
    if len(values) != 1:
        return None
    path, found = next(iter(values.items()))
    if len(found) != 1:
        return None
    return f"Deposits came to **${next(iter(found))}**.", [path]


_DAY = r"\d{1,2}/\d{1,2}/\d{4}"
_DATE_LIST = re.compile(rf"^(?P<name>[^\n:]{{3,60}})\n[^\n:]{{0,30}}:\s*(?P<days>{_DAY}(?:,\s*{_DAY})+)", re.MULTILINE)


def every_date(question: str, answer: str, citations: list[str], documents: dict[str, str]) -> str | None:
    """All the dates given for one vaccine, when the answer stopped at the first."""
    if not re.match(r"\W*(?:when|what dates?|which dates?)\b", question, re.IGNORECASE):
        return None
    if re.search(r"\b(?:first|last|latest|next|most recent)\b", question, re.IGNORECASE):
        return None
    given = set(plausible_dates(answer))
    asked = " ".join(re.findall(r"\w+", question.casefold()))
    for path, text in documents.items():
        if Path(path).name not in citations:
            continue
        for match in _DATE_LIST.finditer(text):
            name = " ".join(re.findall(r"\w+", match["name"].casefold()))
            if not name or f" {name} " not in f" {asked} ":
                continue
            order = date_order(text)
            days = sorted({day for part in re.findall(_DAY, match["days"]) if (day := _first_date(part, order))})
            if given and given < set(days):
                return f"The dates on file for {match['name'].strip()} are " + " and ".join(
                    f"**{day:%-d %B %Y}**" for day in days
                ) + "."
    return None


_LAST_FOUR = re.compile(r"\b(?:the\s+)?last\s+(?:four|4)(?:\s+(?:digits?|numbers?))?\s+(?:of|on|in)\s+", re.IGNORECASE)


def without_last_four(question: str) -> str | None:
    """"What are the last four digits of Nia's SSN?" as "What is Nia's SSN?"."""
    if not _LAST_FOUR.search(question):
        return None
    whole = re.sub(r"\bwhat are\b", "what is", _LAST_FOUR.sub("", question), flags=re.IGNORECASE)
    return re.sub(r"\bsocial\b(?!\s+security)", "Social Security number", whole, flags=re.IGNORECASE)


def last_four(answer: str) -> str | None:
    """The end of the one number in ``answer``."""
    plain = answer.replace("\\", "")
    ends = {
        found[-4:]
        for found in re.findall(r"[\d*\u2022xX][\d*\u2022xX -]*\d{4}(?!\d)", plain)
        if len(re.findall(r"[\d*\u2022xX]", found)) >= 4
    }
    return f"The last four digits are **{next(iter(ends))}**." if len(ends) == 1 else None
