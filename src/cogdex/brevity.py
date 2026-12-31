"""One fact asked for, one fact given.

The model likes to go on after the answer: a table repeating it, a sum, a "therefore".
That is where it goes wrong. It said a passport valid until March "has already expired"
in December, right under the correct date.
"""

from __future__ import annotations

import re

from cogdex.grounded import is_lookup

# These want more than one fact, or an explanation.
_WANTS_MORE = re.compile(
    r"\b(?:and|or|all|every|each|both|list|which|summari[sz]e|summary|explain|describe|why|how (?:do|does|can|should|to)|"
    r"compare|difference|between|details?|about|everything|break ?down|steps?|instructions?|recipe|ingredients?|"
    r"show|tell me|what (?:are|were|do|does|did|happens|happened|should|can)|who (?:are|were))\b",
    re.IGNORECASE,
)
_YES_NO = re.compile(r"^\W*(?:yes|no)\b", re.IGNORECASE)
# The sentence after the answer can finish it, or limit it.
_BELONGS = re.compile(
    r"\b(?:also|additional(?:ly)?|another|second|however|but|except|unless|only if|although|note that|"
    r"provided that|must|do not|don't|cannot|other(?:wise)?)\b",
    re.IGNORECASE,
)
_CONCLUDES = re.compile(r"^\W*(?:therefore|thus|so|hence|this means|in summary|in conclusion)\b", re.IGNORECASE)
_ABBREVIATED = re.compile(
    r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|St|Jr|Sr|No|vs|Inc|Ltd|Co|Apt|Ave|Rd|[ap]\.m|e\.g|i\.e|approx)|\b[A-Z]|"
    # "4d. DL:" is how a licence numbers its fields.
    r"(?<![\w.])\**\d{1,2}[a-z])\.$"
)
_FACT_LABEL = re.compile(r"^\W*(?:fact|answer|note)\W*:\W*", re.IGNORECASE)


def _sentences(paragraph: str) -> list[str]:
    found: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+|(?<=[.!?]\*\*)\s+", paragraph.strip()):
        # An open "**" also means the sentence has not ended.
        if found and (_ABBREVIATED.search(found[-1]) or found[-1].count("**") % 2):
            found[-1] = f"{found[-1]} {part}"
        else:
            found.append(part)
    return found


def _adds_something(sentence: str, question: str) -> bool:
    """Whether it holds a number, code or name the question did not."""
    asked = {word.casefold() for word in re.findall(r"\w+", question)}
    said = re.findall(r"\w*\d\w*|(?<!^)\b[^\W\d_a-z]\w+", sentence)
    return any(word.casefold() not in asked for word in said)


def shortened(question: str, answer: str) -> str:
    """The answer without what the model added after it."""
    if not is_lookup(question) or _WANTS_MORE.search(question):
        return answer
    blocks = [line for line in answer.split("\n") if line.strip()]
    if len(blocks) < 2 and len(_sentences(answer)) < 2:
        return answer
    prose: list[str] = []
    for line in blocks:
        # The first table or list is the answer itself unless a sentence gave it.
        if re.match(r"\s*(?:\||[-*•]\s|\d+[.)]\s|#)", line):
            break
        prose += _sentences(line)

    # "Esteban became a citizen in 2018. His former nationality was Peru.": the words of
    # the question say which sentence answers it.
    asked = {word for word in re.findall(r"[^\W\d_]{5,}", question.casefold())}

    def about(sentence: str) -> int:
        return sum(word in sentence.casefold() for word in asked)

    kept: list[str] = []
    answered = False
    yes_no = bool(prose and _YES_NO.match(prose[0]))
    for sentence in prose:
        adds = _adds_something(sentence, question)
        if not kept:
            kept.append(sentence)
            answered = adds or yes_no
        elif not answered:
            kept.append(sentence)
            answered = adds
        elif _CONCLUDES.match(sentence):
            continue
        elif adds and about(sentence) > max(map(about, kept)):
            kept.append(sentence)
        elif yes_no and adds and len(kept) == 1 or _BELONGS.search(sentence):
            kept.append(_FACT_LABEL.sub("", sentence))
    # "Here are the details:" or no fact at all: the answer is further down.
    if not answered or kept[-1].rstrip("* ").endswith(":"):
        return answer
    return " ".join(kept)
