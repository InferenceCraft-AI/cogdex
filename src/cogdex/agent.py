import calendar
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

from cogdex import accounts, addresses, admission, amounts, birthdays, brevity, expiry, followup, grounded, iddates, insurance, labelled, office, people, places, readout, taxform, travel
from cogdex.config import Settings, get_settings
from cogdex.dates import dates_in, order_unclear, plausible_dates, reference_block
from cogdex.inference.engine import InferenceEngine
from cogdex.memory.episodic import EpisodicMemory
from cogdex.memory.semantic import (
    SemanticMemory,
    identity_score,
    is_relation_question,
    number_from_another_document,
    person_tokens,
    relation_owners,
    wrong_field_number,
)

SYSTEM_PROMPT = """You are Cogdex, a private local assistant that answers from the
user's own indexed documents and the conversation so far.

Anything the user asks about themselves, another person, or their records — any
name, number, date, or document detail — is a lookup. Answer it only from the
CONTEXT and KNOWN FACTS below. If it is not written there, reply exactly "I do not
know." Never invent a plausible value. "What is my blood group" is a lookup.

If the CONTEXT says "(no relevant documents)" or is clearly about a different topic
than the question, ignore it entirely. Never answer a product-support email from an
immigration form, or a passport question from an insurance card.

When the user asks you to draft, compose, rewrite, or brainstorm something that is
not a lookup of their records — an email, letter, message — write it from their
request (and prior turns). If CONTEXT is empty, still write the draft. Do not
apologize about missing personal records, do not invent placeholders for facts
they never asked you to look up, and do not say "I do not know."

If earlier turns already contain a draft and the user asks to change it — tone,
length, wording, subject line — rewrite that prior reply. Do not greet them and do
not ask what they mean.

Bare greetings with no request ("hello", "thanks") get one short friendly sentence.

Context arrives as <document source="..."> blocks that may belong to different
people, and several may look almost identical. Work out who a value belongs to
from the names inside the same block, never from a neighbouring one. A shared
surname is not identity: "Felix Dylan" (given name Felix, surname Dylan) is not
"Dylan Walter". Prefer the block whose Full name or Given names match the person
asked about. If the context only holds documents for other people, say so plainly.

Do not name or cite the source file; that is added for you afterwards.

Some blocks open with PASSPORT DETAILS decoded from the machine-readable strip.
Those fields are checksum-verified, so prefer them over anything else on the page
when they disagree.

On a health-insurance or benefits card, the member / subscriber card number is
usually the value labeled ID, Member ID, or listed directly under the plan name
(e.g. "Choice POS II" then "ID …"). Prefer that over group, payer, RX, or phone
numbers when the user asks for their insurance card number.

Quote names, places, and numbers exactly as written. Do not correct apparent OCR
errors or expand abbreviations.

Each document block ends with a DATE REFERENCE resolving its own dates relative to
TODAY. Those resolutions describe that document only — never answer about one
document using a date listed inside another. Answer questions about age, expiry, or
elapsed time by reading the reference. Never do date arithmetic yourself and never
assume a date has passed; the reference says whether it has. Someone's age is the
year count given for their date of birth. If a date offers two readings, pick the
one that fits the document and say which you used.

When a lookup answer is a single value, state it directly in one sentence. Do not hedge.
When the question asks whether something is so, that sentence answers yes or no.
When the question asks for more than one fact, state each fact the context actually
contains — an amount without the date it asks for is an incomplete answer.
When the answer has several items (dates, documents, people, numbers), write one
short lead-in line and then a Markdown table with a header row and one item per
row. Put every item in the table; do not also list them as bullets.
Only when a question about the user's records cannot be answered from the context,
and is not a rewrite of a prior reply, reply exactly "I do not know." and stop."""

# How many prior user/assistant turns to keep (each turn is two messages).
MAX_HISTORY_TURNS = 6

# Identifier-shaped runs: passport and file numbers, SSNs, ISO dates. Short words
# and bare years are excluded deliberately, since they match almost any document.
_IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9-]{4,}")

# Citing a document behind "I do not know" implies it held the answer. The model
# sees NOT_FOUND_REPLY in earlier turns and sometimes echoes it, so match that too.
# "I don't know if I can make Friday" in a draft is not a retrieval miss — exclude
# "don't know if/whether".
_NO_ANSWER = re.compile(
    r"\b((?:do not|don't) know(?! if\b| whether\b)"
    r"|not (?:in|found in) the (?:context|document)"
    r"|couldn't find that in your"
    r"|is not found in your(?: indexed)? documents?"
    r"|not found in your(?: indexed)? documents?)"
)

# "get me May eye prescription" — the glasses file was retrieved, but the model
# still said not found. Read OD/OS from the chunk when that happens.
_EYE_PRESCRIPTION = re.compile(
    r"\b(?:eye|eyes|glasses|vision|spectacle|spectacles)\b.{0,40}\bprescription\b"
    r"|\bprescription\b.{0,40}\b(?:eye|eyes|glasses|vision)\b",
    re.IGNORECASE,
)
_HAS_RX = re.compile(
    r"\b(?:OD|OS|PD)\s*[:=]|\bEYEGLASS PRESCRIPTION\b|\bKIND:\s*vision_prescription\b",
    re.IGNORECASE,
)

# "I do not know." stays the model's sentinel; users see this instead. Only a bare
# sentinel is replaced: a draft may legitimately say "I don't know if I can come".
_BARE_NO_ANSWER = re.compile(r"^\s*I (?:do not|don't) know\.?\s*$", re.IGNORECASE)
NOT_FOUND_REPLY = "I couldn't find that in your indexed documents."
SPREADSHEET_REPLY = (
    "That needs every row of {name}, and I can only look up a few rows at a time. "
    "Open the file to be sure. I can find a single entry in it if you tell me which one."
)

# Small models ignore the greeting exception once retrieved documents sit in the
# prompt ("How are you" got "I am functioning within normal parameters"), so small
# talk is answered here without retrieval. Only whole messages match: "hi, what is
# my passport number" is a question.
def _small_talk(words: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*(?:{words})(?:[\s,]+cogdex)?[\s!?.]*$", re.IGNORECASE)


_GREETING = _small_talk(r"hi|hello|hey|hiya|howdy|yo|good\s*(?:morning|afternoon|evening)")
_HOW_ARE_YOU = _small_talk(
    r"how\s+(?:are|r)\s+(?:you|u)(?:\s+doing)?(?:\s+today)?|how(?:'s| is)\s+it\s+going|"
    r"how\s+do\s+you\s+do|what(?:'s|s| is)\s+up|sup|(?:hi|hello|hey)[\s,]+how\s+are\s+you|"
    r"how(?:'s|\s+is|\s+was|\s+goes)\s+your\s+(?:day|night|morning|afternoon|evening)"
)
_THANKS = _small_talk(r"thanks|thank\s+you|thx|ty|thanks\s+a\s+lot|thank\s+you\s+so\s+much")
_BYE = _small_talk(r"bye|goodbye|see\s+you|good\s*night")
_ABOUT = _small_talk(
    r"what(?:'s| is) (?:your|this) name|who are you|what are you|what can you do|help"
)

_INTRO = (
    "Hi! I'm Cogdex, your private assistant for your own documents. Everything "
    "stays on this Mac. Try asking \u201cWhen does my passport expire?\u201d or "
    "\u201cWhat's my health insurance member ID?\u201d"
)


def small_talk_reply(question: str, *, fresh: bool) -> str | None:
    """A canned reply for small talk, or None for a real request."""
    if _HOW_ARE_YOU.match(question):
        return "I'm doing well, thanks for asking! What would you like to find in your files?"
    if _GREETING.match(question):
        return _INTRO if fresh else "Hi again! What can I look up for you?"
    if _THANKS.match(question):
        return "You're welcome! Anything else you'd like to look up?"
    if _BYE.match(question):
        return "Bye for now. Your files stay private on this Mac."
    if _ABOUT.match(question):
        return _INTRO
    return None


def is_chitchat(question: str) -> bool:
    return small_talk_reply(question, fresh=True) is not None


_NOW = r"(?:\s+(?:right\s+)?now|\s+today)?"
_ASK_TIME = _small_talk(
    rf"(?:what(?:'s|s| is)?\s+)?(?:the\s+)?(?:current\s+)?time(?:\s+is\s+it)?{_NOW}|"
    rf"what\s+time\s+is\s+it{_NOW}|do\s+you\s+know\s+(?:the|what)\s+time(?:\s+it\s+is)?"
)
_ASK_DATE = _small_talk(
    rf"(?:what(?:'s|s| is)?\s+)?(?:the\s+|today(?:'s|s)\s+)?(?:current\s+)?date{_NOW}|"
    rf"what\s+day\s+is\s+(?:it|today){_NOW}|what\s+is\s+today|what(?:'s|s)\s+today"
)


def _clock(now: datetime) -> str:
    return f"{now:%I:%M %p}".lstrip("0") + (f" {now:%Z}" if now.tzinfo else "")


def clock_reply(question: str, now: datetime) -> str | None:
    """Time and date come from this Mac's clock; the model is never given the time."""
    if _ASK_TIME.match(question):
        return f"It's {_clock(now)} on {now:%A, %-d %B %Y}."
    if _ASK_DATE.match(question):
        return f"Today is {now:%A, %-d %B %Y}."
    return None


_WORD = re.compile(r"[A-Z]{4,}")


def _distinctive(text: str) -> set[str]:
    return {
        token
        for token in _IDENTIFIER.findall(text.upper())
        if any(char.isdigit() for char in token)
    }


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.upper()))


def _copied_line(answer: str, documents: list[tuple[str, str]]) -> list[str]:
    """Cite a document when the answer repeats one of its lines."""
    wanted = re.sub(r"\s+", " ", answer).lower()
    hits = []
    for name, text in documents:
        for line in text.splitlines():
            cleaned = re.sub(r"\s+", " ", line).strip().lower()
            # A chunk can end mid-word ("place of birt"), and a one-word line
            # such as "PASSPORT" sits inside the filename. Neither is the line.
            if len(cleaned) < 8 or " " not in cleaned:
                continue
            if re.search(rf"(?<!\w){re.escape(cleaned)}(?!\w)", wanted) is None:
                continue
            hits.append(name)
            break
    return list(dict.fromkeys(hits))


def _phrase_owned_by_one_document(
    answer: str, documents: list[tuple[str, str]], question: str = ""
) -> list[str]:
    """Cite a short answer that appears in one document, or in one the question describes."""
    phrase = re.sub(r"\s+", " ", answer).strip().rstrip(".").lower()
    if not 8 <= len(phrase) <= 60 or " " not in phrase:
        return []
    hits = []
    for name, text in documents:
        haystack = re.sub(r"\s+", " ", text).lower()
        if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", haystack):
            hits.append(name)
    hits = list(dict.fromkeys(hits))
    if len(hits) > 1 and question:
        # An employer is on the W-2 and the visa petition. "Which company petitioned"
        # is about the one that says petition.
        words = {
            word[:6]
            for word in re.findall(r"[a-z0-9]{3,}", question.lower())
            if len(word) > 3 or any(char.isdigit() for char in word)
        }
        scores = dict.fromkeys(hits, 0)
        for name, text in documents:
            if name in scores:
                scores[name] = max(scores[name], sum(
                    bool(re.search(rf"\b{word}", text.lower())) for word in words
                ))
        best = max(scores.values())
        hits = [name for name in hits if scores[name] == best]
    return hits if len(hits) == 1 else []


# "RVR 4418" and "2nd grade" are too short to count as identifiers.
_SHORT_VALUE = re.compile(r"\b[A-Z]{2,4} \d{3,5}\b|\b\d{3,4} [A-Z]{2,3}\b|\b\d{1,2}(?:st|nd|rd|th) [a-z]{4,}\b")


_COMPANY = re.compile(r"\b(?:[A-Z][\w&'-]*,? ){1,5}(?:LLC|L\.L\.C|INC|Inc|CORP|Corp|LTD|Ltd|LLP|PLC)\b")


def _short_value_in_one_document(answer: str, documents: list[tuple[str, str]]) -> list[str]:
    """Cite the only document printing a short value such as a licence plate."""
    for value in _SHORT_VALUE.findall(answer):
        hits = {
            name
            for name, text in documents
            if re.search(rf"\b{re.escape(value)}\b", re.sub(r"\s+", " ", text))
        }
        if len(hits) == 1:
            return list(hits)
    return []


def _eye_prescription_answer(
    question: str, chunks: list[dict]
) -> tuple[str, list[str]] | None:
    """Pull OD/OS/PD from a retrieved glasses file when the model blanked."""
    if not _EYE_PRESCRIPTION.search(question):
        return None
    tokens = person_tokens(question)
    ranked = sorted(
        (
            (
                identity_score(c.get("content", ""), tokens, c.get("source_path")),
                c,
            )
            for c in chunks
            if _HAS_RX.search(c.get("content", ""))
        ),
        key=lambda item: item[0],
        reverse=True,
    )
    if not ranked:
        return None
    best_score, best = ranked[0]
    if tokens and best_score < 3:
        # A person was named but no glasses file is theirs.
        return None
    text = best.get("content", "")
    fields = []
    for label in ("OD", "OS", "PD"):
        match = re.search(rf"\b{label}\s*[:=]\s*([^\n]+)", text, re.IGNORECASE)
        if match:
            fields.append((label, match.group(1).strip()))
    if not fields:
        return None
    patient = re.search(r"^(?:Patient|Name)\s*:\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
    lead = patient.group(1).strip() if patient else "Eye prescription"
    rows = "\n".join(f"| {label} | {value} |" for label, value in fields)
    reply = f"{lead}\n\n| Field | Value |\n| --- | --- |\n{rows}"
    return reply, [Path(best["source_path"]).name]


def cite(answer: str, chunks: list[dict], question: str = "") -> list[str]:
    """Work out which retrieved documents actually support ``answer``.

    Small local models pick a neighbouring filename when several near-identical
    documents are in context, so attribution is computed from the text instead of
    being taken on trust.
    """
    if _NO_ANSWER.search(answer.lower()):
        return []

    documents: list[tuple[str, str]] = []
    for chunk in chunks:
        source = chunk.get("source_path")
        name = Path(source).name if source else "unknown source"
        documents.append((name, chunk["content"]))

    # An identifier copied out of a document pins the answer to it exactly.
    wanted = _distinctive(answer)
    if wanted:
        # OCR splits identifiers ("N 1234567"), so also compare without spaces. Both
        # forms count: removing spaces glues "DL 41827365" into "DL41827365".
        hits = [
            name
            for name, text in documents
            if wanted & (_distinctive(text) | _distinctive(text.replace(" ", "")))
        ]
        if hits:
            return list(dict.fromkeys(hits))

    # A date or amount restated in prose ("14 March 2027", "$2,184") ties the answer
    # to the document that prints it, whatever format the document used.
    # "05/10/2023" in an answer is May or October. A record that prints that
    # literal has already settled which, so match either reading of the answer.
    answer_values = _values(answer) | {day.isoformat() for day in plausible_dates(answer)}
    hits = _best_overlap(answer_values, [(name, _values(text)) for name, text in documents])
    if hits:
        return hits

    # "Cascade Grid Systems LLC petitioned for Dev": the company is the value. Dev is
    # in the question, and would cite his passport.
    for company in _COMPANY.findall(answer):
        hits = _phrase_owned_by_one_document(company, documents, question)
        if hits:
            return hits

    # "Grade  2nd grade" is the line itself, with no identifier and no date.
    hits = _copied_line(answer, documents)
    if hits:
        return hits

    # "Ms. Helen Cho" is the value on a line, not the whole line.
    hits = _phrase_owned_by_one_document(answer, documents, question)
    if hits:
        return hits

    hits = _short_value_in_one_document(answer, documents)
    if hits:
        return hits

    # Otherwise fall back to the file whose name the answer echoes most, which is how
    # "Kevin is 36 years old" still resolves. Scoring by overlap rather than any
    # single match keeps a shared word like "passport" from citing every passport,
    # and leaves a greeting — which echoes no filename — with no citation at all.
    scores = {name: len(_words(answer) & _words(name)) for name, _ in documents}
    best = max(scores.values(), default=0)
    if best:
        return list(dict.fromkeys(name for name, _ in documents if scores[name] == best))

    # Last, wording copied from exactly one document ("Married filing jointly").
    by_doc: dict[str, set[str]] = {}
    for name, text in documents:
        by_doc.setdefault(name, set()).update(_words(text))
    shared = {word for word in _words(answer) if sum(word in words for words in by_doc.values()) > 1}
    unique = _words(answer) - shared - _COMMON_WORDS
    hits = _best_overlap(unique, list(by_doc.items()), minimum=2)
    return hits


# Words an answer uses on its own account, which say nothing about the source.
_COMMON_WORDS = frozenset({
    "THAT", "THIS", "WITH", "FROM", "YOUR", "WERE", "HAVE", "WILL", "DOES", "THERE",
    "THEIR", "WHICH", "WHEN", "WHAT", "ABOUT", "INDEXED", "DOCUMENTS", "DOCUMENT",
})

_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{2})?)")
_PHONE = re.compile(r"\b\d{3}-\d{4}\b")
_TIME = re.compile(r"\b\d{1,2}:\d{2}\s?(?:[AP]\.?M\.?)?", re.IGNORECASE)


def _values(text: str) -> set[str]:
    """Dates (as ISO), dollar amounts, rates and phone numbers in ``text``, normalized."""
    found = {when.isoformat() for when in dates_in(text)}
    # Visas run them together: "18JUN2026".
    found |= {when.isoformat() for _, when in expiry._compact_dates(text)}
    found |= set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d+)?%", text))
    found |= {"$" + amount.replace(",", "").removesuffix(".00") for amount in _MONEY.findall(text)}
    found |= set(_PHONE.findall(text))
    found |= {re.match(r"\d{1,2}:\d{2}", t)[0] for t in _TIME.findall(text)}
    return found


def _best_overlap(
    wanted: set[str], documents: list[tuple[str, set[str]]], *, minimum: int = 1
) -> list[str]:
    if not wanted:
        return []
    scores = [(name, len(wanted & have)) for name, have in documents]
    best = max((score for _, score in scores), default=0)
    if best < minimum:
        return []
    return list(dict.fromkeys(name for name, score in scores if score == best))


MEMORY_CITATION = "Saved memory"


# The 2B model sometimes explains itself first ("From the context, specifically the
# <document> block … **Answer:** …"). Only the part after the label is the answer.
_ANSWER_LABEL = re.compile(r"^\W*(?:final )?answer\W*:\W*", re.IGNORECASE | re.MULTILINE)
_SHOWS_WORKING = re.compile(r"<document\b|\bcontext\b|\bDATE REFERENCE\b|\bKNOWN FACTS\b", re.IGNORECASE)


_OPENER = re.compile(
    r"^(?:based on|according to) (?:the|your) (?:(?:provided|given|indexed|available) )?"
    r"(?:documents?|context|information|records?)(?: provided)?,\s*(?=\S)",
    re.IGNORECASE,
)


# "The user is asking for Maya's licence." says nothing, and is not the answer.
_RESTATES = re.compile(
    r"^\W*(?:the user|the question|you)\s+(?:is|are|has|have|wants?|asks?|asked)\b[^\n]*?"
    r"(?:(?<!\bDr)(?<!\bMr)(?<!\bMs)[.!?](?=\s)|\n)\s*(?=\S)",
    re.IGNORECASE,
)


def _without_opener(answer: str) -> str:
    """Drop "Based on the provided documents,": the source is shown under the answer."""
    bare = _RESTATES.sub("", answer, count=1)
    bare = _OPENER.sub("", bare, count=1)
    return bare if bare == answer or not bare else bare[0].upper() + bare[1:]


def _without_working(answer: str) -> str:
    labels = list(_ANSWER_LABEL.finditer(answer))
    if not labels or not _SHOWS_WORKING.search(answer[: labels[-1].start()]):
        return answer
    return answer[labels[-1].end() :].strip() or answer


_THE_USERS = re.compile(r"^The user['\u2019]s\b")


def _name_the_owner(answer: str, question: str) -> str:
    """ "The user's green card" is Ingrid's when the question asked about Ingrid's."""
    if not _THE_USERS.match(answer):
        return answer
    if re.search(r"\bmy\b", question, re.IGNORECASE):
        return _THE_USERS.sub("Your", answer)
    names = set(re.findall(r"\b([A-Z][a-z]+)['\u2019]s\b", question)) - {"What", "Who", "Where", "When", "How"}
    return _THE_USERS.sub(f"{names.pop()}'s", answer) if len(names) == 1 else answer


# Saved details sent with a question. About 15 tokens each, so a small part of the
# model's 8K window; ten was fewer than one family's passports hold.
MAX_PROMPT_FACTS = 40


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.casefold()) if len(w) > 2}


def _alike(word: str, words: set[str]) -> bool:
    """The same word, or another form of it: "allergy" and "allergic"."""
    return word in words or (len(word) > 4 and any(w[:5] == word[:5] for w in words))


def facts_for(question: str, facts: list[dict]) -> list[dict]:
    """The saved details to show the model: ones the question is about first.

    ``facts`` come newest first, which decides between equally relevant ones.
    """
    asked = _words(question)

    def relevance(fact: dict) -> int:
        about = sum(_alike(w, asked) for w in _words(str(fact.get("predicate") or "")))
        named = any(_alike(w, asked) for w in _words(str(fact.get("subject") or "")))
        return about + 2 * named

    return sorted(facts, key=relevance, reverse=True)[:MAX_PROMPT_FACTS]


def _holds(text: str, value: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, re.IGNORECASE))


def _given_names(subject: str) -> set[str]:
    """First word of each name: {"sam", "maya"} for "Sam Rivera and Maya Rivera"."""
    firsts = (
        re.sub(r"^(?:the|our|my)\s+", "", part.strip())
        for part in re.split(r"\band\b|&|,", subject.casefold())
    )
    return {found[0] for part in firsts if (found := re.findall(r"[^\W\d_]+", part))}


def someone_elses_fact(
    question: str, answer: str, facts: list[dict], chunks: list[dict]
) -> bool:
    """True when "Leo's shoe size" was answered with the one saved for Sam.

    Only for a value no document holds; answers from documents have their own checks.
    """
    if is_relation_question(question):
        return False
    asked = set(re.findall(r"[^\W\d_]+", question.casefold()))
    named = {n for fact in facts for n in _given_names(str(fact.get("subject") or ""))} & asked
    documents = " ".join(chunk["content"] for chunk in chunks)
    wrong = False
    for fact in facts:
        value = str(fact.get("object") or "").strip()
        if len(value) < 2 or _holds(question, value) or not _holds(answer, value):
            continue
        if _holds(documents, value):
            continue
        # "car" in "our car insurance number" is the kind of number, not its owner.
        others = named - _words(str(fact.get("predicate") or ""))
        if not others or others & _given_names(str(fact.get("subject") or "")):
            return False
        wrong = True
    return wrong


def _prints(text: str, value: str) -> bool:
    """Whether ``text`` has ``value``: "W1234 56789" however it is spaced, or a date in any form."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) and value in {d.isoformat() for d in plausible_dates(text)}:
        return True
    spaced = r"\s*".join(re.escape(char) for char in re.sub(r"\s+", "", value))
    return bool(re.search(rf"(?<!\w){spaced}(?!\w)", text, re.IGNORECASE))


def from_memory(answer: str, facts: list[dict], chunks: list[dict], question: str = "") -> bool:
    """True when the answer repeats a saved fact that no retrieved document holds.

    Without this, "Sam's favorite color is Orange" (a manual memory entry) was
    credited to Sam_Passport.pdf because the answer echoes the filename.
    """
    documents = " ".join(chunk["content"] for chunk in chunks).lower()
    for fact in facts:
        value = str(fact.get("object") or "").strip()
        # "green" in "Ingrid's green card" came from the question, not from a memory.
        # A single letter, like "M" for sex, turns up in "I'm".
        if len(value) < 2 or _holds(question, value):
            continue
        # Whose document it is does not say where the figure came from.
        if "name" in str(fact.get("predicate") or "") and not re.search(r"\bnames?\b|\bwho", question, re.I):
            continue
        if _holds(answer, value) and value.lower() not in documents:
            return True
    return False


def _history_without_failed_lookups(
    history: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Drop prior not-found / unknown-person turns so the model cannot echo them."""
    cleaned: list[dict[str, str]] = []
    for turn in history:
        if turn.get("role") == "assistant":
            text = turn.get("content") or ""
            if text == NOT_FOUND_REPLY or text.startswith("I don't know who "):
                # Also drop the user turn that led to this failed reply.
                if cleaned and cleaned[-1].get("role") == "user":
                    cleaned.pop()
                continue
        cleaned.append(turn)
    return cleaned


def _without_unanswered_clarify(history: list[dict[str, str]]) -> list[dict[str, str]]:
    """Drop the closing "Which insurance do you mean…?" turns and what led to them."""
    kept = list(history)
    while kept and kept[-1]["role"] == "assistant" and kept[-1]["content"].startswith(
        insurance.CLARIFY_PREFIX
    ):
        kept.pop()
        if kept and kept[-1]["role"] == "user":
            kept.pop()
    return kept


_HOW_LONG_VALID = re.compile(r"\bhow long\b.*\b(?:valid|good|last)\b", re.IGNORECASE)
_COMPARES_ROWS = re.compile(
    r"\b(?:largest|biggest|highest|lowest|smallest|cheapest|most|least|fewest|longest|shortest|"
    r"maximum|minimum|average|mean|median|sum|add up|adds up|altogether|in total|how many|count)\b",
    re.IGNORECASE,
)
_ASKS_WHEN_IT_ENDS = re.compile(
    r"\b(?:expir\w*|ends?|ended|valid|renew\w*|run(?:s|ning)? out|laps\w*|"
    r"still (?:active|current|good|in force))\b",
    re.IGNORECASE,
)
_BORN_WHERE = re.compile(r"^\W*where (?:was|were|is) (.+?) born\b", re.IGNORECASE)
_ASKS_BIRTHPLACE = re.compile(r"\bwhere (?:was|were|is)\b.*\bborn\b|\bplace of birth\b", re.IGNORECASE)
_LENGTH = re.compile(r"\b(\d{1,2}) years?(?:,| and)? (\d{1,2}) months?\b", re.IGNORECASE)


def printed_in(answer: str, text: str, question: str = "") -> bool:
    """True when ``text`` prints every number and name that ``answer`` adds."""

    def numbers(value: str) -> set[str]:
        value = re.sub(r"(?<=\d)([.,]) (?=\d{3}\b)", r"\1", value)
        runs = re.findall(r"\d[\d.,\u00a0]*", value)
        # "2,670" for a printed "2.670", and "16" for the day in "4/16/2013".
        return {re.sub(r"\D", "", re.sub(r"[.,]00?$", "", run.rstrip("., "))).lstrip("0") for run in runs}

    source = f"{text}\n{question}"
    answer = grounded.in_initials(answer, source)
    words = {word.casefold() for word in re.findall(r"[^\W\d_]{3,}", source)}
    months = {calendar.month_name[i].casefold() for i in range(1, 13)}
    names = {
        word.casefold()
        for word in re.findall(r"(?<![.!?:*\n] )(?<!^)\b[A-Z][^\W\d_]{2,}", answer)
    }
    names = {name for name in names if not grounded.printed_in_two(name, source)}
    return numbers(answer) <= numbers(source) | {""} and names <= words | months


# What a page prints, and what a question calls it.
_IN_THE_PAGES_WORDS = [
    (re.compile(r"\b(?:owe|bill|cost|much)\b", re.I), re.compile(r"\bpatient responsibility\b", re.I),
     "Patient responsibility is the amount owed."),
    (re.compile(r"\b(?:cost|much|price|paid)\b", re.I), re.compile(r"^\s*(?:total )?charged\s*:", re.I | re.M),
     "Charged is what it cost."),
]


def _in_the_pages_words(question: str, text: str) -> str:
    hints = [hint for asks, prints, hint in _IN_THE_PAGES_WORDS if asks.search(question) and prints.search(text)]
    return " ".join([question, *(f"({hint})" for hint in hints)])


def _unsupported_length(answer: str, chunks: list[dict]) -> bool:
    """True when "3 years and 10 months" matches no span the documents' dates give."""
    claimed = {int(y) * 12 + int(m) for y, m in _LENGTH.findall(answer)}
    if not claimed:
        return False
    today = datetime.now().astimezone().date()
    spans = set()
    for chunk in chunks:
        text = chunk.get("content", "")
        spans |= {int(y) * 12 + int(m) for y, m in _LENGTH.findall(text)}
        days = [*plausible_dates(text), today]
        spans |= {
            abs((a.year - b.year) * 12 + a.month - b.month) for a in days for b in days
        }
    # A part month either way depends on the day it is counted from.
    return any(all(abs(length - span) > 1 for span in spans) for length in claimed)


def _is_identifier_fact(predicate: str) -> bool:
    return any(
        word in predicate
        for word in ("passport", "ssn", "social", "licen", "visa", "number")
    )


def _memory_fact_answer(
    question: str, facts: list[dict], *, identifier_only: bool = False
) -> tuple[str, list[str], str] | None:
    """Answer from a saved memory fact when the model blanked or cited the wrong card.

    Returns ``(reply, citations, value)``.
    """
    tokens = {t.casefold() for t in person_tokens(question)}
    if not tokens:
        return None
    q = question.casefold().replace("license", "licence")
    owners = relation_owners(question)
    best: dict | None = None
    best_rank = 0
    for fact in facts:
        subject = str(fact.get("subject") or "").casefold()
        predicate = str(fact.get("predicate") or "").casefold()
        value = str(fact.get("object") or "").strip()
        if not subject or not value:
            continue
        if identifier_only and not _is_identifier_fact(predicate):
            continue
        # "Dev's wife's passport number" is not Dev's own saved number.
        if owners and _is_identifier_fact(predicate) and not is_relation_question(predicate):
            if re.split(r"[^a-z]+", subject)[0] in owners:
                continue
        subject_parts = [p for p in re.split(r"[^a-z]+", subject) if len(p) >= 3]
        # "Dominic" asks about Dominic Kumar, not his son Arjun Dominic.
        # A surname-only overlap must not supply an identifier.
        if subject in tokens or (subject_parts and subject_parts[0] in tokens):
            rank = 2
        elif tokens & set(subject_parts) and not _is_identifier_fact(predicate):
            rank = 1
        else:
            continue
        if rank <= best_rank:
            continue
        # "Visa number" is not the answer to "visa control number".
        if any(word in q and word not in predicate for word in ("control number", "receipt number")):
            continue
        # Label must be asked about: "ssn", "fav color", …
        label_words = [w for w in re.split(r"[^a-z0-9]+", predicate) if w]
        if label_words and not all(w in q for w in label_words):
            # Allow common aliases for SSN.
            if not (
                any(w in {"ssn", "social"} for w in label_words)
                and ("ssn" in q or "social" in q)
            ):
                continue
        best, best_rank = fact, rank
        if rank == 2:
            break
    if not best:
        return None
    subject = str(best["subject"]).strip()
    predicate = str(best["predicate"]).strip()
    value = str(best["object"]).strip()
    return f"{subject}'s {predicate} is {value}.", [MEMORY_CITATION], value


class Agent:
    """Dual-memory RAG orchestrator: semantic retrieval + episodic facts + local LLM."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.semantic = SemanticMemory(conn, self.settings)
        self.episodic = EpisodicMemory(conn)
        self.inference = InferenceEngine(self.settings)

    def build_prompt(
        self,
        question: str,
        today: date | None = None,
        *,
        history: list[dict[str, str]] | None = None,
        chunks: list[dict] | None = None,
        notes: dict[str, str] | None = None,
    ) -> tuple[str, list[dict], list[dict]]:
        """``notes`` maps a source path to a line to add to its first block."""
        notes = dict(notes or {})
        if chunks is None:
            chunks = self.semantic.search(_with_prior_question(question, history))
        facts = self.episodic.recall()
        shown = facts_for(_with_prior_question(question, history), facts)
        facts_block = self.episodic.format_for_prompt(shown)

        # The model has no clock; without this it cannot compute ages or expiry.
        # Local wall-clock date, not UTC: "how old am I" means today where the user is.
        now = today or datetime.now().astimezone().date()

        # Each block is fenced and tagged with its file at both ends. A bare header
        # is not enough: several passports produce near-identical blocks, and the
        # model drifts onto a neighbour's filename when citing.
        # A travel history is replaced, all chunks at once, by its list of trips.
        # Its dates also skip the DATE REFERENCE, whose "a person born then is 2
        # years old" was copied verbatim into an answer about a trip.
        travel_sources = {
            chunk.get("source_path")
            for chunk in chunks
            if chunk.get("source_path") and travel.is_travel_history(chunk["content"])
        }
        summarized: set[str] = set()

        blocks = []
        for chunk in chunks:
            source = chunk.get("source_path")
            name = Path(source).name if source else "unknown source"
            body = chunk["content"]
            if source in travel_sources:
                if source in summarized:
                    continue
                summarized.add(source)
                whole = self.semantic.chunks_for([source], limit=100) or [chunk]
                body = travel.summarize("\n".join(c["content"] for c in whole), question)
                blocks.append(f'<document source="{name}">\n{body}\n</document>')
                continue
            # Resolved dates sit inside the block they came from. A single list
            # covering every document reads as a pool of interchangeable dates, and
            # the model answers "when does my visa expire" with a passport's expiry.
            # An excerpt may not say which country it is from; the rest may.
            whole_text = None
            if source and order_unclear(body):
                whole_text = "\n".join(
                    c["content"] for c in self.semantic.chunks_for([source], limit=100)
                )
            dates = reference_block(body, now, document=whole_text)
            if dates:
                body = f"{body}\n\n{dates}"
            note = notes.pop(source, None)
            if note:
                body = f"{note}\n\n{body}"
            blocks.append(f'<document source="{name}">\n{body}\n</document>')
        context = "\n\n".join(blocks)

        sections = [
            f"TODAY: {now:%A, %d %B %Y}",
            f"CONTEXT:\n{context or '(no relevant documents)'}",
            facts_block,
            reference_block(facts_block, now),
            f"QUESTION:\n{question}",
        ]
        user_block = "\n\n".join(section for section in sections if section)

        return user_block, chunks, facts

    def ask(
        self,
        question: str,
        *,
        max_tokens: int = 512,
        temperature: float | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> dict:
        turns = _trim_history(history)

        chitchat = (
            small_talk_reply(question, fresh=not turns)
            or clock_reply(question, datetime.now().astimezone())
            or meaning_reply(question)
        )
        if chitchat:
            return {
                "question": question,
                "answer": chitchat,
                "citations": [],
                "sources": [],
                "facts_used": [],
            }

        asked_last = next((m["content"] for m in reversed(turns) if m.get("role") == "assistant"), "")
        if turns and not asked_last.startswith(
            (insurance.CLARIFY_PREFIX, people.CLARIFY_PREFIX, people.WHOSE_PREFIX)
        ):
            texts = self.semantic.document_texts()
            names = people.named_on_a_page(texts)
            whole = followup.spelled_out(question, turns, names)
            if (
                whole != question
                or followup.stands_alone(question, names)
                or followup.names_a_paper(question, [Path(path).stem for path in texts])
            ):
                # Without the earlier turns, which point at other people's papers.
                result = self.ask(whole, max_tokens=max_tokens, temperature=temperature)
                return {**result, "question": question}

        # "health" in reply to "Which insurance do you mean…?" is the original
        # question narrowed down, so answer that question.
        prompt_question = expand_abbreviations(question)
        people_resolved = False
        last_reply = next(
            (m["content"] for m in reversed(turns) if m.get("role") == "assistant"), ""
        )
        moved_on = False
        if last_reply.startswith(insurance.CLARIFY_PREFIX):
            # Asked twice, the message just before is "mine", not the question.
            original = next(
                (
                    m["content"]
                    for m in reversed(turns)
                    if m["role"] == "user" and insurance.asks_about_insurance(m["content"])
                ),
                "",
            )
            if insurance.answers_clarify(question, original):
                prompt_question = insurance.name_the_number(
                    f"{original}\n{question}" if original else _with_prior_question(question, turns)
                )
            else:
                moved_on = True
        if last_reply.startswith(people.CLARIFY_PREFIX) or last_reply.startswith(
            people.WHOSE_PREFIX
        ):
            # User message immediately before the "Did you mean …?" / "Whose …?" turn.
            prior = question
            for i in range(len(turns) - 1, -1, -1):
                content = str(turns[i].get("content", ""))
                if turns[i].get("role") == "assistant" and (
                    content.startswith(people.CLARIFY_PREFIX)
                    or content.startswith(people.WHOSE_PREFIX)
                ):
                    for j in range(i - 1, -1, -1):
                        if turns[j].get("role") == "user":
                            prior = turns[j]["content"]
                            break
                    break
            confirmed = people.confirmed_name_question(
                question, last_reply, prior
            ) or people.confirmed_whose_question(question, last_reply, prior)
            if confirmed:
                prompt_question = expand_abbreviations(confirmed)
                people_resolved = True
            elif last_reply.startswith(people.WHOSE_PREFIX) and not _is_new_question(question):
                # "me" / "mine" is not a name on the list. Asking the model
                # makes it guess someone's passport and label it as yours.
                return {
                    "question": question,
                    "answer": last_reply,
                    "citations": [],
                    "sources": [],
                    "facts_used": [],
                }

        if birthdays.lists_birthdays(prompt_question):
            documents = self.semantic.document_texts()
            reply, files = birthdays.answer(documents, self.episodic.recall())
            return {
                "question": question,
                "answer": reply,
                "citations": files,
                "sources": self.semantic.shown_with(
                    [path for path in documents if Path(path).name in files]
                ),
                "facts_used": [],
            }

        if expiry.lists_expiries(prompt_question):
            documents = self.semantic.document_texts()
            listing = expiry.answer(
                prompt_question, documents, datetime.now().astimezone().date()
            )
            if listing:
                reply, files = listing
                return {
                    "question": question,
                    "answer": reply,
                    "citations": files,
                    "sources": self.semantic.shown_with(
                        [path for path in documents if Path(path).name in files]
                    ),
                    "facts_used": [],
                }

        reply, scoped, note = self._insurance_scope(prompt_question)
        if reply:
            return {
                "question": question,
                "answer": reply,
                "citations": [],
                "sources": [],
                "facts_used": [],
            }

        if scoped:
            by_source: dict[str, list[str]] = {}
            for chunk in scoped:
                by_source.setdefault(chunk["source_path"], []).append(chunk["content"])
            cards = {source: "\n".join(parts) for source, parts in by_source.items()}
            listed = insurance.member_ids(prompt_question, cards)
            if listed:
                reply, paths = listed
                return {
                    "question": question,
                    "answer": reply,
                    "citations": [Path(path).name for path in paths],
                    "sources": self.semantic.shown_with(paths),
                    "facts_used": [],
                }
            reworded = insurance.member_id_instead(prompt_question, list(cards.values()))
            if reworded:
                result = self.ask(
                    reworded,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    history=_without_unanswered_clarify(turns),
                )
                # Say so only over a number that was read, not over "not found".
                if result["citations"] and re.search(r"\d", result["answer"]):
                    result["answer"] = f"{insurance.MEMBER_ID_INSTEAD}\n\n{result['answer']}"
                return {**result, "question": question}

        documents = self.semantic.document_texts()
        prompt_question = people.name_the_spouse(prompt_question, documents)
        memory_subjects = [f["subject"] for f in self.episodic.recall()]
        known = people.known_given_names(documents) | people.memory_subjects_as_names(memory_subjects)
        # "Baos passport", "Lukass passport". Other names are recognised as they are.
        prompt_question = re.sub(
            r"\b([A-Za-z]{3}|[A-Za-z]{2,}s)s\b(?!['\u2019])",
            lambda m: f"{m[1]}'s" if m[1].casefold() in known and m[0].casefold() not in known else m[0],
            prompt_question,
        )
        if not people_resolved:
            prompt_question = about_the_same_person(prompt_question, turns, known)
        if moved_on:
            # The insurance question was dropped, so it must not steer this one.
            turns = _without_unanswered_clarify(turns)
        name_check = people.clarify_or_unknown(
            prompt_question,
            documents,
            memory_subjects,
        )
        if name_check:
            return {
                "question": question,
                "answer": name_check,
                "citations": [],
                "sources": [],
                "facts_used": [],
            }

        whose = None if people_resolved else people.clarify_whose(
            _as_if_mine(prompt_question, known), documents
        )
        if whose:
            return {
                "question": question,
                "answer": whose,
                "citations": [],
                "sources": [],
                "facts_used": [],
            }

        whole = readout.without_last_four(prompt_question)
        if whole:
            result = self.ask(whole, max_tokens=max_tokens, temperature=temperature)
            ending = readout.last_four(result["answer"]) if result["citations"] else None
            if ending:
                return {**result, "question": question, "answer": ending}

        remembered = self._remembered_identifier(prompt_question)
        if remembered:
            return {"question": question, **remembered}

        account = accounts.answer(prompt_question, documents, known)
        asks_when_due = bills_only = False
        if not account and scoped is None:
            account = accounts.bill(prompt_question, documents, known)
            if account and account[0] is None:
                # Not read in code. The model answers, seeing only that company's bills.
                scoped = [
                    passage
                    for path in account[1][:3]
                    for passage in self.semantic.best_passages(expand_abbreviations(prompt_question), path)
                ] or None
                account = None
                bills_only = scoped is not None
                asks_when_due = bool(re.search(r"\bwhen\b|\bdate\b", prompt_question, re.IGNORECASE))
        if account:
            reply, paths = account
            return {
                "question": question,
                "answer": reply,
                "citations": [Path(path).name for path in paths],
                "sources": self.semantic.shown_with(paths),
                "facts_used": [],
            }

        for reader in (readout.covered_people, readout.plan_name, readout.deductible, readout.phone, readout.deposits, readout.password, readout.coverage, readout.previous_amount, readout.ssn_beside_a_name):
            laid_out = reader(prompt_question, documents)
            if laid_out:
                reply, paths = laid_out
                return {
                    "question": question,
                    "answer": reply,
                    "citations": [Path(path).name for path in paths],
                    "sources": self.semantic.shown_with(paths),
                    "facts_used": [],
                }

        read = addresses.answer(prompt_question, documents) or admission.answer(
            prompt_question, documents
        )
        if read:
            reply, files, caution = read
            return {
                "question": question,
                "answer": "\n\n".join(part for part in (reply or NOT_FOUND_REPLY, caution) if part),
                "citations": files,
                "sources": self.semantic.shown_with(
                    [path for path in documents if Path(path).name in files]
                ),
                "facts_used": [],
            }

        tax_result = taxform.named_result(prompt_question, documents) or taxform.result_answer(
            prompt_question, [{"source_path": p, "content": t} for p, t in documents.items()]
        )
        if tax_result:
            reply, path = tax_result
            return {
                "question": question,
                "answer": reply,
                "citations": [Path(path).name],
                "sources": self.semantic.shown_with([path]),
                "facts_used": [],
            }

        # Scoped to the kind of insurance asked about, when it was one.
        in_scope = {c.get("source_path") for c in scoped} if scoped is not None else None
        labelled_reply = labelled.answer(
            _BORN_WHERE.sub(r"What is \1 place of birth", prompt_question),
            {p: t for p, t in documents.items() if in_scope is None or p in in_scope},
            known,
            self.episodic.saved_from_documents(),
        )
        if labelled_reply:
            reply, paths = labelled_reply
            if _BORN_WHERE.search(prompt_question):
                reply = re.sub(r"^The place is\b", "The place of birth is", reply)
            reply = people.name_whose_it_is(
                prompt_question, reply, [Path(path).name for path in paths], documents
            )
            return {
                "question": question,
                "answer": f"{reply}\n\n{note}" if note else reply,
                "citations": [Path(path).name for path in paths],
                "sources": self.semantic.shown_with(paths),
                "facts_used": [],
            }

        lives = addresses.home(prompt_question, documents)
        if lives:
            reply, paths = lives
            return {
                "question": question,
                "answer": reply,
                "citations": [Path(path).name for path in paths],
                "sources": self.semantic.shown_with(paths),
                "facts_used": [],
            }

        # After a name clarify, never fold the unresolved "May …" ask back into
        # search — "yes" uses the rewritten question; "what"/"fix it" stand alone.
        search_query = expand_abbreviations(
            prompt_question
            if people_resolved
            or last_reply.startswith(people.CLARIFY_PREFIX)
            or last_reply.startswith(people.WHOSE_PREFIX)
            else _with_prior_question(prompt_question, turns)
        )
        asks_tax_result = taxform.asks_for_result(prompt_question)
        if asks_tax_result:
            search_query = f"{search_query} federal tax refund amount you owe"
        chunks = scoped if scoped is not None else self.semantic.search(search_query)

        if scoped is None and travel.answers_in_code(prompt_question):
            trip_reply = self._travel_answer(prompt_question, search_query, chunks)
            if trip_reply:
                return {"question": question, **trip_reply, "facts_used": []}

        # Asked "how long is it valid", the model subtracts dates and gets it wrong.
        # The end date is what the document says.
        asked = prompt_question
        if _HOW_LONG_VALID.search(asked):
            asked = f"{asked} State the date it is valid until."
        # The smaller model stops at the city unless the parts are spelled out.
        if addresses.asks(asked):
            asked = f"{asked} Give the full address, starting with the street number."
        elif _ASKS_BIRTHPLACE.search(asked):
            asked = f"{asked} Name the hospital if a document gives one, and the city."
        elif asks_tax_result:
            asked = f"{asked} State the tax refund amount, or the amount owed if there is no refund."
        policy_ends: dict[str, str] = {}
        if _ASKS_WHEN_IT_ENDS.search(asked):
            for source in {c["source_path"] for c in chunks if c.get("source_path")}:
                ends = expiry.unlabelled_policy_end(documents.get(source, ""))
                if ends:
                    policy_ends[source] = f"This policy ends on {ends:%-d %B %Y}."
        user_block, chunks, facts = self.build_prompt(
            asked, history=turns, chunks=chunks, notes=policy_ends
        )
        shown_facts = facts_for(_with_prior_question(asked, turns), facts)
        # Prior "I couldn't find that" / "I don't know who…" turns make the model
        # echo not-found even when Memory has the answer. Drop those for generation.
        model_history = _history_without_failed_lookups(turns)
        answer = self.inference.generate(
            user_block,
            system=SYSTEM_PROMPT,
            history=model_history,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        # "Ximena was born in Puebla.\n\nI do not know the name of the hospital."
        answer = re.sub(r"(?<=\S)\n+I do not know\b[^\n]*\s*$", "", answer.rstrip())
        answer = _name_the_owner(_without_opener(_without_working(answer)), prompt_question)
        answered = not _NO_ANSWER.search(answer.lower()) and not addresses.is_not_one(
            prompt_question, answer
        )
        if answered:
            answer = brevity.shortened(prompt_question, answer)
            backed = self._backed_up(prompt_question, answer, chunks, shown_facts, documents)
            answered = backed is not None
            answer = backed or answer
        if not answered and (scoped is None or bills_only):
            second = self._second_look(asked, search_query, chunks, max_tokens, temperature)
            if second:
                answer, chunks = second
                answered = True
        if (
            answered
            and scoped is None
            and re.match(r"\W*where\b", prompt_question, re.IGNORECASE)
            and dates_in(answer)
            and not dates_in(prompt_question)
            and "\n" not in answer.strip()
        ):
            # "Where is the jury duty?" met with the day of it.
            asked = f"{asked} Give the place or address, not the date."
            second = self._second_look(asked, search_query, chunks, max_tokens, temperature)
            if second and not dates_in(second[0]):
                answer, chunks = second
        memory_hit = _memory_fact_answer(prompt_question, facts)
        if not answered:
            # The glasses file was in context; the model still wrote "not found".
            recovered = _eye_prescription_answer(prompt_question, chunks)
            tax_result = taxform.result_answer(prompt_question, chunks)
            if tax_result:
                recovered = tax_result[0], [Path(tax_result[1]).name]
            if recovered:
                answer, citations = recovered
                answered = True
            elif memory_hit:
                answer, citations = memory_hit[0], memory_hit[1]
                answered = True
            else:
                citations = []
        elif memory_hit and memory_hit[2].casefold() not in answer.casefold():
            # Named memory fact matches the ask, but retrieval pulled other people's
            # cards and the model invented a value — trust Saved memory instead.
            answer, citations = memory_hit[0], memory_hit[1]
            answered = True
        elif people.answer_about_someone_else(prompt_question, answer, documents):
            # "Arjun Dominic's number" is not an answer to "Dominic's number".
            answer, citations, note = NOT_FOUND_REPLY, [], None
            answered = False
        elif someone_elses_fact(prompt_question, answer, shown_facts, chunks):
            answer, citations, note = NOT_FOUND_REPLY, [], None
            answered = False
        elif from_memory(answer, shown_facts, chunks, prompt_question):
            citations = [MEMORY_CITATION]
        else:
            citations = cite(answer, chunks, prompt_question)
        if scoped and not citations and answered:
            citations = list(dict.fromkeys(Path(c["source_path"]).name for c in scoped))
        travel_records = list(
            dict.fromkeys(
                Path(c["source_path"]).name
                for c in chunks
                if c.get("source_path") and travel.is_travel_history(c["content"])
            )
        )
        if travel_records and answered and travel.asks_about_travel(prompt_question):
            # A trip answer restates dates in prose ("12 April 2024"), which neither
            # an identifier nor a filename match can tie back to the record.
            citations = citations or travel_records
            if travel.names_destination(prompt_question):
                note = f"{note}\n\n{travel.DESTINATION_NOTE}" if note else travel.DESTINATION_NOTE
        if (
            answered
            and citations
            and citations != [MEMORY_CITATION]
            and self.semantic.someone_elses_id(prompt_question, citations, chunks)
        ):
            answer, citations, note = NOT_FOUND_REPLY, [], None
        elif answered and citations != [MEMORY_CITATION] and (
            people.cites_only_other_people(prompt_question, citations, documents)
            or people.relation_answered_with_own_id(prompt_question, citations, chunks)
            or _unsupported_length(answer, chunks)
        ):
            answer, citations, note = NOT_FOUND_REPLY, [], None
        elif answered and citations and citations != [MEMORY_CITATION] and people.answer_names_other_holder(
            answer, citations, chunks
        ):
            # "Arjun's number is X1234567" while citing Dominic's passport is not safe.
            answer, citations, note = NOT_FOUND_REPLY, [], None
        elif answered and (
            wrong_field_number(prompt_question, answer, chunks)
            # A saved detail reaches the model without its page, where the label is.
            or not _quotes_a_number_from(answer, chunks)
            and wrong_field_number(
                prompt_question,
                answer,
                [
                    {"content": text, "source_path": path}
                    for path, text in documents.items()
                    if Path(path).name in citations
                ],
            )
            or grounded.is_not_an_ssn(prompt_question, answer)
            or number_from_another_document(
                prompt_question if _NAMES_A_DOCUMENT.search(prompt_question) else search_query,
                answer,
                chunks,
            )
        ):
            # A passport number labeled as a Social Security number is not that number.
            answer, citations, note = NOT_FOUND_REPLY, [], None
        if answered and asks_when_due and accounts.is_the_bill_date(answer, [c["content"] for c in chunks]):
            answer, citations, note = NOT_FOUND_REPLY, [], None
        elif answered and accounts.not_that_form(prompt_question, citations, documents):
            answer, citations, note = NOT_FOUND_REPLY, [], None
        elif answered and accounts.from_another_company(prompt_question, citations, documents, known):
            if turns:
                # Repeated from an earlier answer. Asked fresh, it reads the right page.
                return self.ask(question, max_tokens=max_tokens, temperature=temperature)
            answer, citations, note = NOT_FOUND_REPLY, [], None
        if answered and answer != NOT_FOUND_REPLY:
            checked = iddates.check(
                prompt_question, answer, documents, self.episodic.recall(), citations
            )
            if checked:
                answer, citations, note = checked
                answered = bool(answer)
                chunks = self.semantic.shown_with(
                    [path for path in documents if Path(path).name in citations]
                )
        if (
            answered
            and answer != NOT_FOUND_REPLY
            and citations != [MEMORY_CITATION]
            and (
                people.printed_only_for_others(prompt_question, answer, documents)
                or people.somebody_elses_amount(prompt_question, answer, documents)
                or birthdays.is_another_date(prompt_question, answer, documents)
            )
        ):
            answer, citations, note = NOT_FOUND_REPLY, [], None
            answered = False
        if answered and answer != NOT_FOUND_REPLY:
            today = datetime.now().astimezone().date()
            answer = (
                expiry.in_date_or_not(prompt_question, answer, documents, citations, today) or answer
            )
            answer = readout.not_shouted(answer)
            answer = readout.every_date(prompt_question, answer, citations, documents) or answer
            answer = grounded.finish_numbers(
                prompt_question,
                answer,
                "\n".join(text for path, text in documents.items() if Path(path).name in citations),
            )
            answer = people.name_whose_it_is(prompt_question, answer, citations, documents)
        if (
            answered
            and answer != NOT_FOUND_REPLY
            and admission.invents_a_class(
                prompt_question, answer, documents, citations, self.episodic.recall()
            )
        ):
            answer, citations, note = NOT_FOUND_REPLY, [], None
        table = self._partly_read_table(prompt_question, citations, chunks) if answered else None
        if table:
            answer, citations, note = SPREADSHEET_REPLY.format(name=table), [table], None
        if answered and citations == [MEMORY_CITATION]:
            citations, saved_pages = self._where_saved(prompt_question, answer, documents)
            chunks = saved_pages or chunks
        if note and answered:
            answer = f"{answer}\n\n{note}"
        if _BARE_NO_ANSWER.match(answer):
            answer = NOT_FOUND_REPLY
        if not answered:
            # Unknown / missing answers must not still show retrieved files.
            return {
                "question": question,
                "answer": answer if answer == NOT_FOUND_REPLY else NOT_FOUND_REPLY,
                "citations": [],
                "sources": [],
                "facts_used": [],
            }
        return {
            "question": question,
            "answer": answer,
            "citations": citations,
            "sources": chunks,
            "facts_used": shown_facts,
        }

    def _partly_read_table(self, question: str, citations: list[str], chunks: list[dict]) -> str | None:
        """The spreadsheet behind an answer that compares or adds up rows, if only
        some of its rows were shown to the model.

        It names the largest value it can see, and sounds sure.
        """
        if not _COMPARES_ROWS.search(question) or len(citations) > 1 or not chunks:
            return None
        name = citations[0] if citations else Path(chunks[0].get("source_path") or "").name
        if Path(name).suffix.lower() not in office.TABLE_SUFFIXES:
            return None
        shown = [c for c in chunks if Path(c.get("source_path") or "").name == name]
        sources = sorted({c["source_path"] for c in shown})
        whole = self.semantic.chunks_for(sources, limit=len(shown) + 1) if sources else []
        return name if len(whole) > len(shown) else None

    def _backed_up(
        self,
        question: str,
        answer: str,
        chunks: list[dict],
        facts: list[dict],
        documents: dict[str, str],
    ) -> str | None:
        """The answer, less any row its own documents do not print, or None.

        Checked against the documents it came from, not all that were retrieved: the
        neighbouring one is somebody else's visa.
        """
        if not chunks and not facts or not grounded.is_lookup(question):
            return answer
        retrieved = list(dict.fromkeys(c["source_path"] for c in chunks if c.get("source_path")))
        cited = set(cite(answer, chunks, question))
        own = [path for path in retrieved if Path(path).name in cited] or retrieved
        sources = [self.episodic.format_for_prompt(facts)] if facts else []
        for path in own:
            passages = [c["content"] for c in chunks if c.get("source_path") == path]
            # A gap, so the end of one passage is not read as the line above the next.
            text = "\n\n".join([documents.get(path, ""), *passages])
            sources.append(f"{re.sub(r'[_-]+', ' ', Path(path).stem)}\n{text}")
            if travel.is_travel_history(text):
                sources.append(travel.summarize(text))
        sources += [c["content"] for c in chunks if not c.get("source_path")]
        if grounded.is_a_bare_word_from_nowhere(answer, "\n".join([*sources, *(c["content"] for c in chunks)])):
            return None
        if grounded.is_not_a_date(answer):
            return None
        if places.is_another_place(question, answer, sources):
            return None
        if amounts.is_a_plain_number(answer, sources) or amounts.is_another_code(question, sources):
            return None
        answer = amounts.corrected(question, answer, sources)
        if answer is not None:
            answer = amounts.in_printed_currency(question, answer, sources)
        if answer is None:
            return None
        return grounded.checked(
            answer, sources, question, datetime.now().astimezone().date()
        )

    def _second_look(
        self,
        question: str,
        search_query: str,
        chunks: list[dict],
        max_tokens: int,
        temperature: float | None,
    ) -> tuple[str, list[dict]] | None:
        """Read the likeliest documents one at a time after "I do not know".

        The small model often gives up on the right passage when nine unrelated ones
        surround it. Alone with a document it may also make something up, so the
        reply counts only if that document prints the names and numbers in it.
        """
        for source in self.semantic.likeliest_documents(search_query, chunks):
            passages = self.semantic.best_passages(search_query, source)
            if not passages:
                continue
            asked = _in_the_pages_words(question, "\n".join(p["content"] for p in passages))
            prompt, passages, _ = self.build_prompt(asked, chunks=passages)
            answer = self.inference.generate(
                prompt, system=SYSTEM_PROMPT, max_tokens=max_tokens, temperature=temperature
            )
            answer = _name_the_owner(_without_opener(_without_working(answer)), question)
            answer = brevity.shortened(question, answer)
            if _NO_ANSWER.search(answer.lower()) or addresses.is_not_one(question, answer):
                continue
            printed = "\n".join([Path(source).stem, *(p["content"] for p in passages)])
            documents = {source: "\n".join(p["content"] for p in passages)}
            if printed_in(answer, printed, question) and self._backed_up(
                question, answer, passages, [], documents
            ):
                return answer, passages
        return None

    def _remembered_identifier(self, question: str) -> dict | None:
        """Answer a passport, licence, or similar number from memory, without the model.

        The number was copied off a document when it was indexed. Generating it
        again takes several seconds and can name the wrong person. Cite the file
        that still prints the value so the quote under the answer stays.
        """
        hit = _memory_fact_answer(question, self.episodic.recall(), identifier_only=True)
        if not hit:
            return None
        reply, _, value = hit
        asked = {token.casefold() for token in person_tokens(question)}
        documents = self.semantic.document_texts()
        paths = [
            path
            for path, text in documents.items()
            if _prints(text, value)
            and not travel.is_travel_history(text)
            and (
                not (holder := people._document_holder(path, text))
                or holder.casefold() in asked
            )
        ]
        sources = self.semantic.shown_with(paths) if paths else []
        if paths and not sources:
            sources = [{"source_path": path, "content": documents[path]} for path in paths]
        citations = [Path(path).name for path in paths] or [MEMORY_CITATION]
        if not paths:
            citations, sources = self._where_saved(question, reply, documents)
        return {
            "answer": reply,
            "citations": citations,
            "sources": sources,
            "facts_used": [],
        }

    def _where_saved(
        self, question: str, answer: str, documents: dict[str, str]
    ) -> tuple[list[str], list[dict]]:
        """The document a saved detail came from, if it still prints it.

        "Saved memory" is left for what was typed in, or corrected by hand: a link to
        a page that says something else would not back the answer up.
        """
        asked = set(re.findall(r"[a-z0-9]+", question.casefold().replace("license", "licence")))
        best, found = 0, []
        for (path, predicate), value in self.episodic.saved_from_documents().items():
            text = documents.get(path)
            if text is None or len(value) < 3 or not _prints(answer, value) or not _prints(text, value):
                continue
            score = len(asked & set(re.findall(r"[a-z0-9]+", predicate)))
            if score > best:
                best, found = score, []
            if score == best and score and path not in found:
                found.append(path)
        if not found:
            return [MEMORY_CITATION], []
        return [Path(path).name for path in found], self.semantic.shown_with(found)

    def _travel_answer(self, question: str, search_query: str, chunks: list[dict]) -> dict | None:
        """Answer a travel lookup straight from the I-94 record, as a table.

        The model listed every departure as a trip "to the US" and invented
        airports for port codes; there is nothing here it needs to interpret.
        """
        record = next(
            (
                c["source_path"]
                for c in chunks
                if c.get("source_path") and travel.is_travel_history(c["content"])
            ),
            None,
        )
        if not record:
            return None
        documents = self.semantic.document_texts()
        if admission.is_someone_elses(question, record, documents):
            # "Anika's I-94" must not come back as Dev's trips.
            return {"answer": NOT_FOUND_REPLY, "citations": [], "sources": []}
        whole = self.semantic.chunks_for([record], limit=100) or [
            c for c in chunks if c.get("source_path") == record
        ]
        # "What were the ports of entry?" after "…in 2024" means 2024's trips.
        scope = question if travel.narrows_selection(question) else search_query
        reply = travel.answer("\n".join(c["content"] for c in whole), scope)
        if not reply:
            return None
        return {"answer": reply, "citations": [Path(record).name], "sources": whole}

    def _insurance_scope(
        self, text: str
    ) -> tuple[str | None, list[dict] | None, str | None]:
        """Decide which insurance card an insurance question is about.

        Returns ``(reply, chunks, note)``: a reply to send instead of calling the
        model, or the chunks to answer from plus a note to append to the answer.
        """
        if not insurance.asks_about_insurance(text):
            return None, None, None

        whole = self.semantic.document_texts()
        found = insurance.group_by_kind(
            {
                source: pieces
                for source, pieces in self.semantic.documents_matching(insurance.FTS_CANDIDATES).items()
                if not insurance.is_not_a_policy(whole.get(source, ""))
            }
        )
        wanted = insurance.requested_kinds(text)
        note = None
        if not wanted:
            named = insurance.only_document_named(text, whole)
            if named:
                return None, self.semantic.chunks_for([named]), None
            if len(found) > 1:
                return insurance.clarify(found), None, None
            if not found:
                return None, None, None
            wanted = set(found)
            note = insurance.only_kind_note(next(iter(found)))

        sources = [source for kind in found if kind in wanted for source in found[kind]]
        if not sources:
            return insurance.not_found(wanted, found), None, None
        # Only so many pieces fit. One long document first left no room for the cards.
        sources.sort(key=lambda source: len(whole.get(source, "")))
        return None, self.semantic.chunks_for(sources), note


_DL = re.compile(r"\bD\.?L\b\.?", re.IGNORECASE)

# "give the number?" leans on the previous question for which document it means;
# "what's his passport number?" after a licence question does not.
_NAMES_A_DOCUMENT = re.compile(
    r"passport|visa|licen[cs]e|social security|\bssn\b|insurance|i-?94|i-?797", re.IGNORECASE
)


def _quotes_a_number_from(answer: str, chunks: list[dict]) -> bool:
    """Whether a number in the answer is on a page that was looked up."""
    numbers = {run for run in re.findall(r"[A-Z0-9][A-Z0-9-]{4,}", answer.upper()) if any(c.isdigit() for c in run)}
    return any(number in chunk.get("content", "").upper() for number in numbers for chunk in chunks)


def expand_abbreviations(text: str) -> str:
    """Spell out "DL", which retrieval and the model otherwise treat as two letters."""
    text = insurance.name_the_number(text)
    text = _DL.sub("driver's licence", text)
    text = re.sub(r"\bktn\b", "Known Traveler Number", text, flags=re.IGNORECASE)
    # A record may print only the three names.
    text = re.sub(r"\bmmr\b(?!\W*measles)", "MMR (measles mumps rubella)", text, flags=re.IGNORECASE)
    # "What's Maya's DL?" is asking for its number.
    return _BARE_LICENCE.sub(r"\g<0> number", text)


_BARE_LICENCE = re.compile(
    r"^\W*(?:(?:what['\u2019]?s|what is|show|give me|tell me)\s+)?(?:my|our|the|[A-Za-z]+(?:['\u2019]?s)?)\s+"
    r"driver'?s? licen[cs]e(?=\W*$)",
    re.IGNORECASE,
)

_MEANS = re.compile(
    r"^\W*(?:do you know\s+)?(?:what\s+(?:does|do)\s+(?:an?\s+|the\s+)?(?P<a>[\w-]+)\s+(?:mean|stand for)"
    r"|do you know what(?:['\u2019]?s|\s+is|\s+are)?\s+(?:an?\s+)?(?P<b>[\w-]+)(?:\s+(?:is|means?|stands for))?"
    r"|what(?:['\u2019]?s|\s+is)\s+an?\s+(?P<c>[\w-]+))\W*$",
    re.IGNORECASE,
)
_SHORT_FOR = {
    "dl": "driver's license", "dob": "date of birth", "ssn": "Social Security number",
    "ein": "employer identification number", "vin": "vehicle identification number, the number that identifies a car",
    "eob": "explanation of benefits, a health insurer's summary of what it paid and what you owe",
    "agi": "adjusted gross income", "pcp": "primary care provider",
}


def meaning_reply(question: str) -> str | None:
    """"What is DL?" asks about the word. The model answered with claims about a licence."""
    asked = _MEANS.match(question)
    word = next((part for part in asked.groups() if part), "") if asked else ""
    meaning = _SHORT_FOR.get(word.casefold())
    return f"{word.upper()} is short for {meaning}." if meaning else None


_PERSONAL_DOCUMENT = re.compile(
    r"\b(?:(?P<article>the|his|her|their)\s+)?(?P<kind>passport|visa|driver'?s? licen[cs]e|licen[cs]e|"
    r"ssn|social security|date of birth|birthday|dob)\b(?!\s+plate)",
    re.IGNORECASE,
)
_SEVERAL = re.compile(r"\b(?:all|every\w*|each|both|whose|who|which|list|any|passports|visas|licen[cs]es|birthdays)\b", re.I)


def _as_if_mine(question: str, known: set[str]) -> str:
    """"What's the passport number?" with several passports needs the same "Whose?"."""
    asks = _PERSONAL_DOCUMENT.search(question)
    if (
        not asks
        or (asks["article"] or "the").casefold() != "the"
        or not re.match(r"\s+(?:number|no\b|#)", question[asks.end() :], re.IGNORECASE)
        or _SEVERAL.search(question)
        or people.is_relation_question(question)
        or known & set(person_tokens(question))
        # Somebody was named, only nobody on file: "Desmond's licence number".
        or re.search(r"\b(?!(?:what|that|who|it|here|there|driver)['\u2019]?s)[a-z]{3,}['\u2019]s\b", question[: asks.start()], re.IGNORECASE)
    ):
        return question
    return f"my {asks['kind']} number"


def about_the_same_person(question: str, history: list[dict[str, str]], known: set[str]) -> str:
    """"What's the DL number?" right after asking about Maya means Maya's."""
    asks = _PERSONAL_DOCUMENT.search(question)
    if (
        not asks
        or _SEVERAL.search(question)
        or re.search(r"\b(?:my|our|mine)\b", question, re.IGNORECASE)
        or people.is_relation_question(question)
        or known & set(person_tokens(question))
    ):
        return question
    for turn in reversed(history):
        if turn.get("role") != "user":
            continue
        said = turn["content"]
        names = [t for t in person_tokens(said) if t in known]
        if people.is_relation_question(said) or len(names) > 1:
            return question
        if names:
            whose = f"{names[0].capitalize()}'s"
            return f"{question[: asks.start()]}{whose} {question[asks.start('kind') :]}"
    return question


def _is_new_question(question: str) -> bool:
    """A follow-up that is its own lookup, not a reply to \"Whose …?\"."""
    words = question.split()
    if len(words) >= 4:
        return True
    return bool(
        re.search(
            r"\b(?:what|when|where|who|which|how|show|give|tell|find)\b",
            question,
            re.IGNORECASE,
        )
        and len(words) >= 3
    )


def _with_prior_question(question: str, history: list[dict[str, str]] | None) -> str:
    """Fold in the previous user message.

    Follow-ups like "change the tone" or "health" (answering "which insurance?")
    mean nothing on their own. Small talk and clock questions are skipped: "what
    time is it" folded into the next question changed which documents it found.
    """
    prior = next(
        (
            m["content"]
            for m in reversed(history or [])
            if m.get("role") == "user" and not _answered_without_documents(m["content"])
        ),
        None,
    )
    return f"{prior}\n{question}" if prior else question


def _answered_without_documents(message: str) -> bool:
    return is_chitchat(message) or bool(_ASK_TIME.match(message) or _ASK_DATE.match(message))


def _trim_history(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """Keep the last N turns, drop anything that is not user/assistant text."""
    if not history:
        return []
    cleaned = [
        {"role": m["role"], "content": m["content"].strip()}
        for m in history
        if m.get("role") in {"user", "assistant"} and (m.get("content") or "").strip()
    ]
    limit = MAX_HISTORY_TURNS * 2
    return cleaned[-limit:]
