"""Keep an amount with the label it is printed beside.

A lease prints a rent of 890 and a deposit of 2,670, and the model gave 890 as the
deposit. Both are printed, so only their labels show that the answer is wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from cogdex.grounded import _is_row, _numbers

_NUMBER = r"\d[\d.,]*\d|\d"
_AMOUNT = re.compile(
    rf"[$€£₹]\s?(?:{_NUMBER})|(?:{_NUMBER})\s?(?:€|(?:euros?|eur|usd|dollars?|pounds?|gbp|rupees?|inr)\b)|"
    r"(?<![\d/.,-])(?:\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2})(?![\d/%-])",
    re.IGNORECASE,
)
# What an amount can be for, with the German and Spanish a lease or a bill uses.
_KINDS = {
    "rent": r"rent|\w*miete|alquiler|renta",
    "deposit": r"deposit|\w*kaution|dep[oó]sito|fianza",
    "deductible": r"deductibles?|(?:inn|oon) ded|selbstbeteiligung|deducible",
    "copay": r"co-?pay(?:ment)?s?",
    "premium": r"premiums?|versicherungsbeitrag|prima",
    "coverage": r"coverage|liability|dwelling|cobertura|deckungssumme",
    "refund": r"refund(?:ed)?|erstattung|reembolso",
    "tip": r"tips?|gratuity",
    "tax": r"(?:sales |property )?tax(?:es)?|vat|mwst|iva",
    "fee": r"fees?|charges?|geb[uü]hr\w*",
    "wages": r"wages?|salary|gehalt|salario",
    "price": r"price|kaufpreis|precio",
    "loan": r"loan amount|principal",
    "limit": r"limit",
    "net": r"net pay|take-home(?: pay)?",
    "gross": r"gross pay|gross earnings",
    "opening balance": r"(?:opening|beginning|starting|previous) balance",
    "ending balance": r"(?:ending|closing|new) balance",
}
_PATTERNS = {kind: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for kind, words in _KINDS.items()}
# "Total due" may well be what was meant by "the rent".
_ANYTHING = re.compile(r"\b(?:total|sum|amount|due|owed?|balance due|gesamt\w*|importe)\b", re.IGNORECASE)


def _kinds(text: str) -> set[str]:
    return {kind for kind, pattern in _PATTERNS.items() if pattern.search(text)}


def _labelled(text: str) -> list[tuple[str, str]]:
    """Each amount as printed, with the words beside it."""
    found: list[tuple[str, str]] = []
    above = ""
    for line in text.splitlines():
        amounts = list(_AMOUNT.finditer(line))
        for at, amount in enumerate(amounts):
            start = amounts[at - 1].end() if at else 0
            end = amounts[at + 1].start() if at + 1 < len(amounts) else len(line)
            label = line[start : amount.start()]
            if not _kinds(label):
                # "$50 specialist copay", or a label on the line above.
                after = line[amount.end() : end]
                label = f"{label} {after}" if _kinds(after) or re.search(r"[^\W\d_]{3}", label) else label
                if not re.search(r"[^\W\d_]{3}", label) and len(amounts) == 1:
                    label = above
            found.append((amount[0].strip(), label))
        if line.strip():
            above = "" if amounts else line
    return found


def _value(amount: str) -> str:
    return next(iter(_numbers(amount)), "")


def _is_mislabelled(
    value: str, kinds: set[str], printed: list[tuple[str, str]]
) -> str | None:
    """The kind this value was wrongly given as, if the page shows it is another's."""
    labels = [label for amount, label in printed if _value(amount) == value]
    if not labels or any(_ANYTHING.search(label) for label in labels):
        return None
    for kind in sorted(kinds):
        others = any(_value(a) != value and kind in _kinds(label) for a, label in printed)
        # Its own label has to name something else. No label leaves it open.
        if others and all(_kinds(label) and kind not in _kinds(label) for label in labels):
            return kind
    return None


def corrected(question: str, answer: str, pages: Iterable[str]) -> str | None:
    """``answer``, or one with the right amount, or None when that is not clear."""
    asked = _kinds(question)
    if not asked:
        return answer
    printed = [pair for page in pages for pair in _labelled(page)]
    kept: list[str] = []
    wrong: set[str] = set()
    for line in answer.split("\n"):
        sentences = [line] if _is_row(line) else re.split(r"(?<=[.!?])\s+(?=[A-Z*])", line)
        fine = []
        for sentence in sentences:
            bad = None
            for amount, label in _labelled(sentence):
                # A bare "$890" answers whatever was asked.
                kinds = _kinds(label) & asked or (asked if len(asked) == 1 and not _kinds(label) else set())
                bad = bad or _is_mislabelled(_value(amount), kinds, printed)
            if bad:
                wrong.add(bad)
            else:
                fine.append(sentence)
        kept.append(" ".join(fine))
    if not wrong:
        return answer
    if len(asked) == 1:
        kind = next(iter(asked))
        right = {_value(amount): amount for amount, label in printed if kind in _kinds(label)}
        if len(right) == 1:
            word = _PATTERNS[kind].search(question)
            return f"The {word[0].lower() if word else kind} is **{next(iter(right.values()))}**."
    rest = "\n".join(kept).strip()
    # Something true has to be left for every amount that was asked about.
    left = {kind for _, label in _labelled(rest) for kind in _kinds(label)}
    return rest if wrong <= left else None


_CURRENCIES = {
    "$": r"\$|\busd\b|\bdollars?\b",
    "€": r"€|\beuros?\b|\beur\b",
    "£": r"£|\bgbp\b|\bpounds sterling\b",
    "₹": r"₹|\binr\b|\brupees?\b|\brs\.?(?=\s?\d)",
}


def in_printed_currency(question: str, answer: str, pages: Iterable[str]) -> str:
    """The model writes "$2,670" for a page that says "2.670 Euro"."""
    text = "\n".join([*pages, question])
    printed = {sign for sign, words in _CURRENCIES.items() if re.search(words, text, re.IGNORECASE)}
    for sign in _CURRENCIES.keys() - printed:
        # One other currency on the page is the right one. With none, say none.
        right = next(iter(printed)) if len(printed) == 1 else ""
        answer = re.sub(rf"{re.escape(sign)}\s?(?=\d)", right, answer)
    return answer


def is_a_plain_number(answer: str, pages: Iterable[str]) -> bool:
    """Whether "$9,999" was made out of a code: "RxPCN 9999" has no dollar sign or comma."""
    text = "\n".join(pages)
    printed = {_value(amount[0]) for amount in _AMOUNT.finditer(text)}
    for amount in re.findall(r"[$€£₹]\s?(\d[\d,]*)(?!\.?\d)", answer):
        digits = amount.replace(",", "")
        if len(digits) >= 4 and _value(amount) not in printed and re.search(rf"(?<!\d){digits}(?!\d)", text):
            return True
    return False


_CODE = re.compile(
    r"\b(garage|gate|pool|alarm|safe|locker|lockbox|building|elevator|mailbox|bike|shed)\s+"
    r"(?:\w+\s+)?(?:code|pin|password|combination)\b",
    re.IGNORECASE,
)


def is_another_code(question: str, pages: Iterable[str]) -> bool:
    """Whether the garage code was asked for and no page mentions a garage."""
    asked = _CODE.search(question)
    return bool(asked) and not re.search(rf"\b{asked[1]}", "\n".join(pages), re.IGNORECASE)
