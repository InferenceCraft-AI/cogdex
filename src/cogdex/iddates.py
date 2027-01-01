"""Keep one identity document's dates from answering for another.

A visa, an approval notice and a passport belong to the same person and each has an
expiry date. The model, and a saved detail labelled only "date of expiry", will give
any of them when asked about the passport. Travel depends on it, so it is checked here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from cogdex import mrz, people
from cogdex.dates import plausible_dates
from cogdex.expiry import _compact_dates, _kind, expiry_date
from cogdex.memory.semantic import is_relation_question, person_tokens

_KINDS = {
    "passport": re.compile(r"\bpassports?\b", re.IGNORECASE),
    "visa": re.compile(r"\bvisas?\b", re.IGNORECASE),
    "licence": re.compile(r"\blicen[cs]es?\b", re.IGNORECASE),
}
_NOUNS = {"passport": "passport", "visa": "visa", "licence": "driver's licence"}
_KIND_OF = {"Passport": "passport", "Visa": "visa", "Driver's licence": "licence"}
_ASKS_EXPIRY = re.compile(r"\b(?:expir\w*|valid|renew\w*|run(?:s|ning)? out|until)\b", re.IGNORECASE)
_ADMISSION = re.compile(r"\bi-?94\b|\badmit until\b", re.IGNORECASE)
_DATE_WORD = re.compile(r"\b(?:exp\w*|valid|until|issu\w*|renew\w*)\b", re.IGNORECASE)
_NOT_ITS_DATE = re.compile(r"\badmi(?:t|ssion)\b|[.;]\s", re.IGNORECASE)

APPROVAL_NOTE = (
    "This date is from an approval notice (I-797), not a visa. The visa in the passport "
    "can have a different date, so check it before travelling."
)


# Visa the bank card.
_CARD_PAYMENT = re.compile(
    r"\b(?:bank|credit|debit|balance|payment|minimum|statement|owe|charged?|spend|spent)\b", re.IGNORECASE
)


def asked_kind(question: str) -> str | None:
    """The one identity document a question is about, or None if none or several."""
    if _CARD_PAYMENT.search(question):
        return None
    kinds = [kind for kind, pattern in _KINDS.items() if pattern.search(question)]
    return kinds[0] if len(kinds) == 1 else None


def _dates(text: str) -> set[date]:
    return {*plausible_dates(text), *(when for _, when in _compact_dates(text))}


def _is(kind: str, path: str, text: str) -> bool:
    """Whether a document is, or may well be, a ``kind``. Doubt counts as yes."""
    name = re.sub(r"[_\W]+", " ", Path(path).stem)
    if _KINDS[kind].search(name) or (kind == "passport" and mrz.parse(text)):
        return True
    if any(pattern.search(name) for pattern in _KINDS.values()) or _ADMISSION.search(text):
        return False
    label = _kind(Path(path).name, text)
    if label == "Document":
        return bool(_KINDS[kind].search(text))
    return _KIND_OF.get(label) == kind


def _dates_beside(kind: str, text: str) -> set[date]:
    """Dates another document gives for a ``kind``: a visa's "Passport expires 9 Mar 2032"."""
    found: set[date] = set()
    for word in _KINDS[kind].finditer(text):
        after = text[word.end() : word.end() + 80].split("\n\n")[0]
        # A visa prints "Passport Number" and, three fields on, its own "Issue Date".
        after = "\n".join(after.split("\n")[:4])
        when = _DATE_WORD.search(after)
        if when and not _NOT_ITS_DATE.search(after[: when.start()]):
            found |= set(sorted(_dates(after[when.end() : when.end() + 30]))[:2])
    if kind == "passport":
        for word in re.finditer(r"\bPP\s+EXP\b", text):
            found |= _dates(text[word.end() : word.end() + 16])
    return found


def _owned(question: str, documents: dict[str, str]) -> dict[str, str]:
    """The documents of the one person a question names."""
    asked = {name.casefold() for name in person_tokens(question)}
    if not asked or is_relation_question(question):
        return {}
    return {
        path: text
        for path, text in documents.items()
        if (people._document_holder(path, text) or "").casefold() in asked
    }


_ASKS_ISSUE = re.compile(r"\bissu\w*\b", re.IGNORECASE)


def _issue_date(text: str) -> date | None:
    """The printed date that starts a passport's five or ten years, whatever its label.

    OCR of the Indian page gives "Data of lasue" and the date two lines away.
    """
    ends = expiry_date(text)
    if not ends:
        return None
    starts = {
        when
        for when in _dates(text)
        if ends.year - when.year in (5, 10)
        and (when.month, when.day) != (2, 29)
        and 0 <= (when.replace(year=ends.year) - ends).days <= 1
    }
    return starts.pop() if len(starts) == 1 else None


def check(
    question: str,
    answer: str,
    documents: dict[str, str],
    facts: Iterable[dict],
    citations: Iterable[str] = (),
) -> tuple[str, list[str], str | None] | None:
    """Put right an answer that gives another document's date.

    None when the answer may stand. Otherwise the reply, the files it is from, and a
    note. An empty reply means no document gives the date.
    """
    kind = asked_kind(question)
    if not kind:
        return None
    given = _dates(answer) - _dates(question)
    asks_expiry = bool(_ASKS_EXPIRY.search(question))
    if not given and not asks_expiry:
        return None

    right = {path: text for path, text in documents.items() if _is(kind, path, text)}
    # With this person's own passport at hand, nobody else's will do.
    own = _owned(question, right)
    supported = {when for text in (own or right).values() for when in _dates(text)}
    others = {path: text for path, text in documents.items() if path not in right}
    for text in others.values():
        supported |= _dates_beside(kind, text)
    unlabelled: set[date] = set()
    for fact in facts:
        label = str(fact.get("predicate") or "")
        when = _dates(str(fact.get("object") or ""))
        if _KINDS[kind].search(label):
            supported |= when
        else:
            unlabelled |= when
    if given & supported:
        return None
    if not given:
        # "Yes, it is still valid", from an approval notice alone.
        names = set(citations)
        cited = {path: text for path, text in documents.items() if Path(path).name in names}
        if not cited or any(path in right or _dates_beside(kind, t) for path, t in cited.items()):
            return None
    # A date no document prints was worked out, not borrowed: "six months before…".
    borrowed = [
        path
        for path, text in documents.items()
        if path not in (own or right) and given & _dates(text)
    ]
    if given and not borrowed and not given & unlabelled:
        return None

    if asks_expiry:
        ends = {path: when for path, text in own.items() if (when := expiry_date(text))}
        if len(set(ends.values())) == 1:
            when = next(iter(ends.values()))
            holder = people._document_holder(*next(iter(own.items())))
            return (
                f"{holder}'s {_NOUNS[kind]} expires on **{when:%-d %B %Y}**.",
                [Path(path).name for path in ends],
                None,
            )
    if kind == "passport" and _ASKS_ISSUE.search(question) and not asks_expiry:
        starts = {path: when for path, text in own.items() if (when := _issue_date(text))}
        if len(set(starts.values())) == 1:
            holder = people._document_holder(*next(iter(own.items())))
            return (
                f"{holder}'s passport was issued on **{next(iter(starts.values())):%-d %B %Y}**.",
                [Path(path).name for path in starts],
                None,
            )
    approvals = [
        path
        for path in borrowed
        if _kind(Path(path).name, documents[path]).startswith("Approval")
    ]
    if given and kind == "visa" and approvals:
        return answer, [Path(path).name for path in approvals], APPROVAL_NOTE
    return "", [], None
