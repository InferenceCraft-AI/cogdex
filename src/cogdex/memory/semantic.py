import hashlib
import logging
import math
import os
import re
import sqlite3
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from sqlite_vec import serialize_float32

from cogdex import office, pdfform, scan, taxform
from cogdex.config import Settings, get_settings
from cogdex.inference.ollama import OllamaError
from cogdex.cards import correct_scan
from cogdex.mrz import prepend_summary

logger = logging.getLogger(__name__)

# iPhone photos are HEIC. macOS `sips` converts them before OCR.
HEIC_SUFFIXES = {".heic", ".heif"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"} | HEIC_SUFFIXES

# Word, RTF, and OpenDocument are read through the macOS `textutil` binary.
# .doc in particular is a binary OLE2 format with no usable pure-Python reader,
# and textutil ships with the OS, so this costs no dependency.
TEXTUTIL_SUFFIXES = {".doc", ".docx", ".rtf", ".odt"}

SUPPORTED_SUFFIXES = {
    ".txt",
    ".md",
    ".markdown",
    ".pdf",
} | IMAGE_SUFFIXES | TEXTUTIL_SUFFIXES | office.SUFFIXES

EXCLUDED_DIR_NAMES = {".git", "node_modules", "__pycache__", ".cogdex"}

TEXTUTIL = "/usr/bin/textutil"
TEXTUTIL_TIMEOUT = 60
SIPS = "/usr/bin/sips"


def _prepare_image(path: Path) -> tuple[Path, Path | None]:
    """Return a file OCR can open, and a temp file to delete afterwards.

    iPhone photos are HEIC. Pillow cannot read them, so macOS converts a copy
    to JPEG first. The original photo is left where it is.
    """
    if path.suffix.lower() not in HEIC_SUFFIXES:
        return path, None
    fd, name = tempfile.mkstemp(prefix="cogdex-", suffix=".jpg")
    os.close(fd)
    dest = Path(name)
    try:
        subprocess.run(
            [SIPS, "-s", "format", "jpeg", str(path), "--out", str(dest)],
            capture_output=True,
            timeout=TEXTUTIL_TIMEOUT,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        dest.unlink(missing_ok=True)
        raise ValueError(
            f"Could not read {path.name}. iPhone photos need to stay readable on this Mac."
        ) from exc
    return dest, dest


# Dropped from FTS so a question full of glue words does not OR-match every chunk
# that happens to contain "for" / "to" / "an". Keep identifiers and content words.
_FTS_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "at",
    "by", "for", "with", "about", "against", "between", "into", "through",
    "during", "before", "after", "above", "below", "to", "from", "up", "down",
    "in", "out", "on", "off", "over", "under", "again", "further", "once",
    "here", "there", "all", "any", "both", "each", "few", "more", "most",
    "other", "some", "such", "no", "nor", "not", "only", "own", "same", "so",
    "than", "too", "very", "can", "will", "just", "should", "now", "is", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "of", "my", "your", "his", "her", "its", "our", "their", "what",
    "which", "who", "whom", "this", "that", "these", "those", "am", "i", "me",
    "we", "you", "he", "she", "it", "they", "how", "where", "why", "as", "also",
})


def _name_words(path: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", Path(path).stem)
    return re.findall(r"[^\W\d_]{3,}", spaced.lower())


def _same_word(asked: str, named: str) -> bool:
    """ "receipts" and "receipt", but not "car" and "care"."""
    return asked.removesuffix("s") == named.removesuffix("s")


def _fts_query(query: str) -> str:
    """Rewrite a natural question as an FTS5 MATCH expression.

    Every token is quoted as a phrase so that punctuation a user types is searched
    for rather than parsed as FTS5 operators, and they are OR-ed so a question
    still matches a chunk holding only part of it. BM25 does the rest: a chunk
    carrying the rare words of the question outranks one carrying only the common
    ones. Stopwords and one/two-letter tokens are dropped — without that, a
    question full of "for"/"to"/"an" matches the whole index.
    """
    tokens = [
        token
        for token in re.findall(r"[\w/-]+", query)
        if len(token) > 2 and token.lower() not in _FTS_STOPWORDS
    ]
    if not tokens:
        return ""
    return " OR ".join(f'"{token}"' for token in tokens)


# Query words that name a topic, not a person.
_PERSON_TOPIC = frozenset({
    "birthday", "birth", "date", "number", "passport", "expire", "expiry",
    "expired", "old", "age", "ssn", "visa", "license", "licence", "driver",
    "insurance", "address", "phone", "email", "tell", "show", "give", "find",
    "whats", "where's", "wheres", "when", "whose",
    "eye", "eyes", "glasses", "vision", "prescription", "spectacle", "spectacles",
})

# Verbs a question uses that are neither a person's name nor the subject.
_FILLER = frozenset({"got", "get"})

# A subject word shared by more files than this is a common field ("date",
# "birth"), not a distinct document, so it must not override the name filter.
_SUBJECT_FILE_CAP = 4

# Relation questions often need someone else's document ("Dylan's wife" → her passport).
_RELATION_WORDS = frozenset({
    "wife", "husband", "spouse", "mother", "father", "son", "daughter",
    "child", "children", "kid", "kids", "family", "parent", "parents",
})

# Primary-identity threshold: given-name / full-name-first hits score 4.
_IDENTITY_PRIMARY = 3

_ID_DOCUMENT = re.compile(
    r"passport|driver'?s?[\s_-]*licen[cs]e|\bvisa\b|birth[\s_-]*certificate|certificate of birth",
    re.IGNORECASE,
)


_CARD_STATEMENT = re.compile(r"\bcard ending\b|\bminimum payment\b|\bpayment due\b", re.IGNORECASE)


# "Insured: MAYA E RIVERA, SAM RIVERA", or the names on the line below the label.
_POLICY_HOLDERS = re.compile(
    r"^[ \t]*(?:(?:named )?insured(?:\(s\)|s)?|policy[ -]?holders?|insured drivers?|covered drivers?)"
    r"(?: names?)?[ \t]*(?::[ \t]*\n?|\n)(?P<names>[^\n]+)",
    re.IGNORECASE | re.MULTILINE,
)


def _is_policy_holder(text: str, tokens: list[str]) -> bool:
    """Whether an insurance card or policy names this person as one it insures."""
    first_names = {
        words[0].casefold()
        for match in _POLICY_HOLDERS.finditer(text)
        for name in re.split(r",|&|\band\b", match["names"], flags=re.IGNORECASE)
        if (words := re.findall(r"[^\W\d_]+", name))
    }
    return any(token.casefold() in first_names for token in tokens)


def is_relation_question(query: str) -> bool:
    """"Dylan's wife's passport" is about someone other than the named person."""
    return bool(_RELATION_WORDS & {word.lower() for word in re.findall(r"[A-Za-z]+", query)})


_RELATION = "|".join(sorted(_RELATION_WORDS, key=len, reverse=True))
_RELATION_OWNER = re.compile(
    rf"\b([a-z]{{3,}})(?:['\u2019]s|s)\s+(?:{_RELATION})\b|\b(?:{_RELATION})\s+of\s+([a-z]{{3,}})\b",
    re.IGNORECASE,
)


def relation_owners(query: str) -> set[str]:
    """People a question only goes through: "Dylan's wife's passport" gives dylan."""
    return {(a or b).casefold() for a, b in _RELATION_OWNER.findall(query)}


def person_tokens(query: str) -> list[str]:
    """Name-like tokens from a question, with simple possessive stripping."""
    found: list[str] = []
    for token in re.findall(r"[A-Za-z]{3,}", query):
        lower = token.lower()
        if lower in _FTS_STOPWORDS or lower in _PERSON_TOPIC or lower in _FILLER:
            continue
        variants = [lower]
        if lower.endswith("'s") and len(lower) > 5:
            variants.append(lower[:-2])
        elif lower.endswith("s") and len(lower) > 4 and not lower.endswith("ss"):
            variants.append(lower[:-1])
        for variant in variants:
            if (
                variant not in _FTS_STOPWORDS
                and variant not in _PERSON_TOPIC
                and variant not in _FILLER
                and variant not in found
            ):
                found.append(variant)
    return found


def _labeled_field(content: str, label: str) -> str | None:
    # Parenthesize so callers can pass alternations like "(?:Legal )?Name|Patient"
    # without the "|" splitting away from the capture group.
    match = re.search(rf"(?:{label})\s*:\s*([^\n]+)", content, flags=re.IGNORECASE)
    if not match:
        # Scans come out of OCR without colons: "Name  Ava Grace Rivera".
        match = re.search(
            rf"^[^\S\n]*(?:{label})(?:[^\S\n]{{2,}}|\t)[^\S\n]*([^\n]+)",
            content,
            flags=re.IGNORECASE | re.MULTILINE,
        )
    if not match:
        return None
    value = match.group(1)
    return value.strip() if value else None


def _like_escape(value: str) -> str:
    return value.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# Filename words that name a document, not the person. The first remaining
# token is the given name: Arjun_Dominic_Passport is Arjun, not Dominic.
_FILENAME_KIND = frozenset({
    "pay", "stub", "passport", "visa", "licence", "license", "driver", "drivers",
    "insurance", "card", "statement", "receipt", "bill", "lease", "deed", "tax",
    "travel", "history", "immunization", "immunizations", "prescription", "glasses",
    "report", "registration", "vehicle", "mortgage", "checking", "utilities",
    "electric", "water", "health", "dental", "vision", "ssn", "wages", "notice",
    "approval", "petition", "details", "record", "records", "scan", "photo",
})


def filename_first_name(source: str | None) -> str | None:
    """First given name a file is named for, uppercased.

    ``Arjun_Dominic_Passport`` is Arjun. ``LeoJames_Rivera_DriversLicence`` is Leo.
    Later name tokens are a different person or a surname, so they do not count.
    """
    if not source:
        return None
    for part in re.split(r"[^A-Za-z]+", Path(source).stem):
        pieces = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", part) or [part]
        token = pieces[0]
        if len(token) >= 3 and token.casefold() not in _FILENAME_KIND:
            return token.upper()
    return None


# What only the person's own ID settles. A wedding record's date is not a birthday.
_ASKS_FOR_ID = re.compile(
    r"\bpassport|\bdriver'?s?\b|\blicen[cs]e|\bvisa\b|\bbirthday|\bdate of birth|\bdob\b|\bborn\b|\bhow old\b|\bage\b",
    re.IGNORECASE,
)


def identity_score(content: str, tokens: list[str], source: str | None = None) -> int:
    """How strongly chunk text treats ``tokens`` as the person's primary name.

    Vectors alone cannot tell "DYLAN WALTER HAYES" from a child passport whose
    surname is DYLAN — both contain the token. Primary signals are Given names /
    Full name starting with the token; surname-only matches score nothing. A file
    named after the person counts too: a licence scan may carry no labels at all.

    Short typos (May → Maya) are not scored here — ``people.clarify_or_unknown``
    asks before answering.
    """
    if not content or not tokens:
        return 0

    score = 0
    first_on_file = filename_first_name(source)
    for token in tokens:
        needle = token.upper()

        # Only the first name on the file. "Dominic" is not Arjun Dominic's file.
        if first_on_file and needle == first_on_file:
            score += 3

        given = _labeled_field(content, r"Given names?")
        if given:
            parts = given.upper().split()
            if parts and parts[0] == needle:
                score += 4

        full = _labeled_field(content, r"Full name")
        if full:
            parts = full.upper().split()
            if parts and parts[0] == needle:
                score += 4

        # Medical forms: "Name: Felix Dylan" / "Patient: Maya Elena Rivera".
        name = _labeled_field(content, r"(?:Legal )?Name|Patient")
        if name:
            parts = [part for part in re.split(r"[^A-Za-z]+", name) if part]
            upper = [part.upper() for part in parts]
            if upper and upper[0] == needle:
                score += 3
            elif needle in upper[1:]:
                score -= 1

    return score


def _chunk_key(chunk: dict) -> tuple:
    return (chunk.get("source_path"), chunk.get("chunk_index"), chunk.get("rowid"))


# How a document says it. Only for picking one more document to read.
_NEAR_WORDS = {
    "married": ("marriage",), "marry": ("marriage",), "wedding": ("marriage",),
    "parents": ("mother", "father"), "ssn": ("social", "security"), "social": ("ssn",),
    "born": ("birth",), "doctor": ("pcp", "physician"), "medicine": ("pharmacy", "prescription"),
    "medication": ("pharmacy", "prescription"), "prescribed": ("pharmacy", "prescription"),
    "pediatrician": ("pediatrics", "pediatric"), "emergency": ("er",), "er": ("emergency",),
}


def _given_names(texts: dict[str, str]) -> set[str]:
    from cogdex.people import known_given_names

    return known_given_names(texts)


def _word_in_text(word: str, text: str) -> bool:
    """True when ``text`` contains ``word``, or the stem a 6-letter word searches by."""
    if re.search(rf"\b{re.escape(word)}\b", text):
        return True
    # "issued" is searched as issu*, which is how "Date of issue" is indexed.
    return len(word) >= 6 and re.search(rf"\b{re.escape(word[:5])}", text) is not None


# An insurance card prints "GRP: 868580", or "Grp#".
_SHORTENED = {"group": r"gr(?:ou)?ps?"}


def wrong_field_number(query: str, answer: str, chunks: list[dict]) -> bool:
    """True when an answer quotes some other field's number under the name asked for.

    "Maya's Social Security number" has no such number on file, and the model
    read her passport number out under that name. A number printed next to a
    different label ("Passport No.") is not the one the question asked for.
    """
    labels = _labels_before_number(query, chunks)
    if not labels:
        return False
    identifiers = {
        token
        for token in re.findall(r"[A-Z0-9][A-Z0-9-]{4,}", answer.upper())
        if any(char.isdigit() for char in token)
    }
    if not identifiers:
        return False

    competing = False
    for chunk in chunks:
        lines = chunk.get("content", "").splitlines()
        for index, line in enumerate(lines):
            window = " ".join(lines[index : index + 2])
            found = identifiers & (
                _window_identifiers(window) | _window_identifiers(window.replace(" ", ""))
            )
            if not found:
                continue
            lower = window.lower()
            if all(re.search(rf"\b{_SHORTENED.get(label, re.escape(label))}\b", lower) for label in labels):
                return False
            if re.search(r"\b(number|no)\b|\bno\.", lower):
                competing = True
    return competing


LICENCE = re.compile(r"driver'?s?[\s_-]*licen[cs]e", re.IGNORECASE)


_PASSPORT_NUMBER = re.compile(r"\bpassport\b.*\b(?:number|no|num)\b|\bnumber\b.*\bpassport\b", re.I)
_PASSPORT_PAGE = re.compile(r"passport details|^\s*passport\s*$|\bP<[A-Z]{3}", re.I | re.M)


def _passport_number_unsupported(answer: str, chunks: list[dict]) -> bool:
    """True when the number is printed, but never on a passport or beside that label.

    With no passport on file, the model read a visa's control number out as one.
    A visa that does print "Passport Number" is still a fair source.
    """
    wanted = _window_identifiers(answer)
    elsewhere = False
    for chunk in chunks:
        text = chunk.get("content", "")
        name = Path(chunk.get("source_path") or "").name
        is_passport = "passport" in name.lower() or bool(_PASSPORT_PAGE.search(text))
        lines = [line for line in text.splitlines() if line.strip()]
        for index, line in enumerate(lines):
            printed = _window_identifiers(line) | _window_identifiers(line.replace(" ", ""))
            if not wanted & printed:
                continue
            label = line
            # OCR often puts the label on its own line above the value.
            if index and not _window_identifiers(lines[index - 1]):
                label = f"{lines[index - 1]} {line}"
            if is_passport or "passport" in label.lower():
                return False
            elsewhere = True
    return elsewhere


def number_from_another_document(query: str, answer: str, chunks: list[dict]) -> bool:
    """True when a driver's licence answer quotes a number only other documents print.

    Asked for a licence number, the model read the passport number off a visa
    instead. The visa labels it "Passport Number", so the label check above
    cannot see that it was the wrong document.
    """
    if _PASSPORT_NUMBER.search(query):
        return _passport_number_unsupported(answer, chunks)
    if not LICENCE.search(query):
        return False
    wanted = _window_identifiers(answer)
    if not wanted:
        return False
    elsewhere = False
    for chunk in chunks:
        text = chunk.get("content", "")
        printed = _window_identifiers(text) | _window_identifiers(text.replace(" ", ""))
        if not wanted & printed:
            continue
        if LICENCE.search(f"{Path(chunk.get('source_path') or '').name}\n{text}"):
            return False
        elsewhere = True
    return elsewhere


def _window_identifiers(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[A-Z0-9][A-Z0-9-]{4,}", text.upper())
        if any(char.isdigit() for char in token)
    }


def _labels_before_number(query: str, chunks: list[dict]) -> list[str]:
    """Content words that name the number being asked for, names left out."""
    tokens = re.findall(r"[a-z0-9]+", query.lower())
    if "number" not in tokens:
        return []
    labels = []
    for token in tokens[: tokens.index("number")]:
        if len(token) < 4 or token in _FTS_STOPWORDS or token in _FILLER or token in _PERSON_TOPIC:
            continue
        if any(
            identity_score(chunk.get("content", ""), [token], chunk.get("source_path"))
            >= _IDENTITY_PRIMARY
            for chunk in chunks
        ):
            continue
        labels.append(token)
    # The field name is the word next to "number" ("account number",
    # "security number"). Earlier words name which document, and they often
    # sit a few lines above the value.
    return labels[-1:]


def format_for_embedding(
    text: str,
    model: str,
    *,
    role: str,
    title: str | None = None,
) -> str:
    """Apply the task prefix the embedding model was trained with.

    Without these, both nomic-embed-text and EmbeddingGemma score lower on
    retrieval. The two families use different templates.
    """
    name = model.casefold()
    if "nomic-embed" in name:
        prefix = "search_query: " if role == "query" else "search_document: "
        if text.startswith(("search_query:", "search_document:")):
            return text
        return prefix + text
    if "embeddinggemma" in name:
        if role == "query":
            return f"task: search result | query: {text}"
        label = title.strip() if title and title.strip() else "none"
        return f"title: {label} | text: {text}"
    return text


def is_supported(path: Path) -> bool:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        return False
    return not any(part in EXCLUDED_DIR_NAMES for part in path.parts)


class PasswordRequired(ValueError):
    """The document is locked, so its text cannot be read."""


class NoReadableText(ValueError):
    """The document opened but holds no text, not even by OCR."""


class EngineRejectedText(ValueError):
    """The engine is running, but fails on this document's text every time."""


# Pieces of a document sent for embedding at once. All of a long lease in a single
# request could outlast the time limit, and would then fail on every attempt.
EMBED_BATCH = 16


class SemanticMemory:
    """Chunk, embed, and search documents via sqlite-vec."""

    def __init__(self, conn: sqlite3.Connection, settings: Settings | None = None) -> None:
        self.conn = conn
        self.settings = settings or get_settings()
        self._ollama = None

    @property
    def ollama(self):
        if self._ollama is None:
            from cogdex.inference.ollama import OllamaClient

            self._ollama = OllamaClient(self.settings)
        return self._ollama

    def chunk_text(self, text: str) -> list[str]:
        size = self.settings.chunk_size
        overlap = self.settings.chunk_overlap
        if not text:
            return []

        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = start + size
            chunks.append(text[start:end])
            if end >= len(text):
                break
            start = end - overlap
        return chunks

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.ollama.embed(texts)

    def _embed_documents(self, texts: list[str], *, title: str | None = None) -> list[list[float]]:
        model = self.settings.embedding_model
        prompts = [
            format_for_embedding(text, model, role="document", title=title) for text in texts
        ]
        embeddings: list[list[float]] = []
        for start in range(0, len(prompts), EMBED_BATCH):
            embeddings += self._embed_or_reject(prompts[start : start + EMBED_BATCH])
        return embeddings

    def _embed_or_reject(self, prompts: list[str]) -> list[list[float]]:
        """Embed, telling "the engine is down" from "it cannot take this text".

        The first is worth waiting for (OllamaError). Waiting on the second would
        hold up every document behind it for good (EngineRejectedText).
        """
        try:
            return self.embed(prompts)
        except OllamaError as exc:
            logger.info("Embedding failed; checking the engine: %s", exc)
        # Raises OllamaError itself when the engine is the problem.
        self.embed(["Is the engine running?"])
        try:
            return self.embed(prompts)
        except OllamaError as exc:
            raise EngineRejectedText("The assistant can’t process the text in this file.") from exc

    def _embed_query(self, query: str) -> list[float]:
        model = self.settings.embedding_model
        return self.embed([format_for_embedding(query, model, role="query")])[0]

    def read_text(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            text = self._read_pdf(path)
        elif suffix in IMAGE_SUFFIXES:
            text = self._ocr_image(path)
        elif suffix in TEXTUTIL_SUFFIXES:
            text = self._read_via_textutil(path)
        elif suffix in office.SUFFIXES:
            text = office.read(path)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")

        # Passport labels interleave badly under OCR; the MRZ is checksummed and
        # reliable, so its fields are surfaced above the raw text.
        return prepend_summary(text)

    def _read_via_textutil(self, path: Path) -> str:
        """Extract the text layer of a Word, RTF, or ODT file."""
        if not path.is_file():
            raise FileNotFoundError(f"Path not found: {path}")

        try:
            result = subprocess.run(
                [TEXTUTIL, "-convert", "txt", "-stdout", str(path)],
                capture_output=True,
                timeout=TEXTUTIL_TIMEOUT,
                check=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"Reading {path.suffix} files needs the macOS textutil binary, "
                f"which was not found at {TEXTUTIL}."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"Timed out converting {path.name} after {TEXTUTIL_TIMEOUT}s.") from exc
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.decode("utf-8", errors="replace").strip().splitlines()
            reason = detail[-1] if detail else f"exit code {exc.returncode}"
            raise ValueError(f"Could not read {path.name}: {reason}") from exc

        text = result.stdout.decode("utf-8", errors="replace").strip()

        # textutil reports failures on stdout and still exits 0, so without this
        # its complaint would be embedded and searched as document content.
        if text.startswith(f"Error reading {path.name}"):
            raise ValueError(text)
        return text

    # Scanned cards often ship a junk text layer ("Feedback", form-field crumbs)
    # while the real content is only in page images. Treat short layers as empty
    # so Apple Vision OCR still runs.
    _PDF_TEXT_LAYER_MIN_CHARS = 40

    def _open_pdf(self, path: Path):
        import pypdfium2 as pdfium

        try:
            doc = pdfium.PdfDocument(path)
            # Has to come before any page is opened, to see what was typed into a form.
            doc.init_forms()
            return doc
        except pdfium.PdfiumError as exc:
            if "password" in str(exc).lower():
                raise PasswordRequired(
                    f"{path.name} needs a password. Add an unlocked copy instead."
                ) from exc
            raise ValueError(f"{path.name} is damaged or is not really a PDF.") from exc

    def _pdf_page_text(self, page) -> str:
        textpage = page.get_textpage()
        try:
            return (textpage.get_text_bounded() or "").strip()
        finally:
            close = getattr(textpage, "close", None)
            if close is not None:
                close()

    def _pdf_page_has_images(self, page) -> bool:
        import pypdfium2.raw as pdfium_c

        return any(page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]))

    def _read_pdf(self, path: Path) -> str:
        doc = self._open_pdf(path)
        pages: list[str] = []
        return_pages: list[list[str]] = []
        try:
            for page in doc:
                text = self._pdf_page_text(page)
                if taxform.is_return_page(text):
                    return_pages.append(self._pdf_page_rows(page))
                has_images = self._pdf_page_has_images(page)
                if self._pdf_text_layer_is_sparse(text, has_images=has_images):
                    text = self._ocr_page(page)
                form = getattr(doc, "formenv", None)
                if form:
                    text = "\n".join([*pdfform.filled_in(form, page), text]).strip()
                if text:
                    pages.append(text)
        finally:
            close = getattr(doc, "close", None)
            if close is not None:
                close()
        # First, so the labelled totals land whole in the opening chunk.
        return "\n\n".join(filter(None, [taxform.summary(return_pages), *pages])).strip()

    def _pdf_page_rows(self, page) -> list[str]:
        textpage = page.get_textpage()
        try:
            return taxform.rows(taxform.page_chars(textpage))
        finally:
            textpage.close()

    def _pdf_text_layer_is_sparse(self, text: str, *, has_images: bool) -> bool:
        if not text:
            return True
        if len(text) < self._PDF_TEXT_LAYER_MIN_CHARS and has_images:
            return True
        return False

    def _ocr_image(self, path: Path) -> str:
        from PIL import Image, ImageSequence

        image_path, cleanup = _prepare_image(path)
        try:
            with Image.open(image_path) as image:
                # A scanner saves several pages in one TIFF. The extra pictures inside
                # an iPhone photo are not pages.
                frames = ImageSequence.Iterator(image) if image.format == "TIFF" else [image]
                pages = [self._ocr(frame.convert("RGB")) for frame in frames]
        finally:
            if cleanup is not None:
                cleanup.unlink(missing_ok=True)
        return "\n\n".join(filter(None, pages))

    def _ocr_page(self, page) -> str:
        """Fallback for scanned PDFs via Apple Vision (macOS)."""
        # PDF canvas units are 1/72 inch, so 300 DPI is a scale of 300/72.
        return self._ocr(page.render(scale=300 / 72).to_pil().convert("RGB"))

    def _ocr(self, image) -> str:
        try:
            return self._clean_ocr_text(scan.read(image))
        except ImportError as exc:
            raise RuntimeError(
                "Reading scans needs Apple Vision (macOS). Run `uv sync`."
            ) from exc

    def _clean_ocr_text(self, text: str) -> str:
        """Fix high-confidence OCR misreads without inventing new facts."""
        replacements = {
            "JAMILNADU": "TAMIL NADU",
            "JAMILNAD": "TAMIL NADU",
            "JAMIL NADU": "TAMIL NADU",
            "TAMILNADU": "TAMIL NADU",
            "vaetna": "Aetna",
            "Vaetna": "Aetna",
            "Place of Jeste": "Place of Issue",            "Place of lasue": "Place of Issue",
            "Date of lasue": "Date of Issue",
            "CHENNAL": "CHENNAI",
        }
        for bad, good in replacements.items():
            text = text.replace(bad, good)
        return correct_scan(text)

    def ingest_file(self, path: Path, *, reread: bool = False) -> int:
        """Index one file. ``reread`` indexes it again even if its text is unchanged.

        Nothing is written until the file has been read and embedded, so a failure
        leaves any earlier version in place.
        """
        # When reading began, not ended: an edit made meanwhile is newer than this.
        started = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        text = self.read_text(path)
        if not text.strip():
            raise NoReadableText(
                f"No extractable text in {path.name}. Scans and photos need text legible "
                "enough for OCR; Word, RTF, and ODT files must carry a real text layer."
            )

        content_hash = hashlib.sha256(text.encode()).hexdigest()

        existing = self.conn.execute(
            "SELECT 1 FROM documents WHERE path = ? AND content_hash = ?",
            (str(path), content_hash),
        ).fetchone()
        if existing and not reread:
            self.conn.execute("DELETE FROM skipped_files WHERE path = ?", (str(path),))
            self.conn.execute(
                "UPDATE documents SET indexed_at = ? WHERE path = ?", (started, str(path))
            )
            return 0

        chunks = self.chunk_text(text)
        if not chunks:
            return 0

        # Embed before the first write: the folder watcher ingests while the app is
        # in use, and an open write transaction during this slow call would block
        # every other writer past SQLite's busy timeout.
        embeddings = self._embed_documents(chunks, title=path.stem)

        # Re-index: drop prior chunks for this path, from both halves of the index.
        self._drop_chunks([str(path)])

        for idx, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            chunk_hash = hashlib.sha256(chunk.encode()).hexdigest()
            cursor = self.conn.execute(
                """
                INSERT INTO chunks (embedding, content, source_path, chunk_index, content_hash)
                VALUES (?, ?, ?, ?, ?)
                """,
                (serialize_float32(embedding), chunk, str(path), idx, chunk_hash),
            )
            self.conn.execute(
                "INSERT INTO chunks_fts (rowid, content) VALUES (?, ?)",
                (cursor.lastrowid, chunk),
            )

        self.conn.execute("DELETE FROM skipped_files WHERE path = ?", (str(path),))
        self.conn.execute(
            """
            INSERT INTO documents (path, content_hash, indexed_at)
            VALUES (?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                content_hash = excluded.content_hash,
                indexed_at = excluded.indexed_at
            """,
            (str(path), content_hash, started),
        )
        from cogdex.review import upsert_from_text

        upsert_from_text(self.conn, str(path), text)
        return len(chunks)

    def _drop_chunks(self, paths: list[str]) -> None:
        for path in paths:
            stale = self.conn.execute(
                "SELECT rowid FROM chunks WHERE source_path = ?", (path,)
            ).fetchall()
            self.conn.executemany(
                "DELETE FROM chunks_fts WHERE rowid = ?", [(row[0],) for row in stale]
            )
            self.conn.execute("DELETE FROM chunks WHERE source_path = ?", (path,))

    def indexed_under(self, path: Path) -> dict[str, str]:
        """Indexed document paths at or below ``path``, mapped to their indexed_at (UTC)."""
        root = str(path)
        # A prefix match on root + "/" so removing /a/Tax does not take /a/Taxes too.
        prefix = root.rstrip("/") + "/"
        rows = self.conn.execute(
            "SELECT path, indexed_at FROM documents WHERE path = ? OR substr(path, 1, ?) = ?",
            (root, len(prefix), prefix),
        ).fetchall()
        return {row["path"]: row["indexed_at"] for row in rows}

    def same_document(self, path: str) -> str | None:
        """Another indexed file on disk with the same text: a new name, or a copy."""
        rows = self.conn.execute(
            "SELECT other.path FROM documents gone JOIN documents other"
            " ON other.content_hash = gone.content_hash AND other.path != gone.path"
            " WHERE gone.path = ? ORDER BY other.id DESC",
            (path,),
        ).fetchall()
        return next((row[0] for row in rows if os.path.isfile(row[0])), None)

    def move_details(self, old: str, new: str) -> None:
        """Hand everything saved from ``old`` to ``new``, the same document elsewhere."""
        from cogdex.memory.episodic import EpisodicMemory

        EpisodicMemory(self.conn).move_document(old, new)
        # Already checked or declined under the old name: do not ask again.
        answered = self.conn.execute(
            "SELECT 1 FROM reviews WHERE path = ? AND status != 'pending'", (old,)
        ).fetchone()
        if answered:
            self.conn.execute(
                "DELETE FROM reviews WHERE path = ? AND status = 'pending'", (new,)
            )
            self.conn.execute("UPDATE OR IGNORE reviews SET path = ? WHERE path = ?", (new, old))
        self.conn.execute(
            "UPDATE OR IGNORE expiry_notices SET path = ? WHERE path = ?", (new, old)
        )

    def remove_path(self, path: Path) -> int:
        """Forget a file, or every document under a folder. Returns documents removed."""
        paths = list(self.indexed_under(path))
        if not paths:
            return 0
        from cogdex.memory.episodic import EpisodicMemory

        # Before the reviews go: older facts are linked through them.
        EpisodicMemory(self.conn).forget_from_documents(paths)
        self._drop_chunks(paths)
        for table in ("documents", "reviews", "expiry_notices"):
            self.conn.executemany(f"DELETE FROM {table} WHERE path = ?", [(p,) for p in paths])
        return len(paths)

    def clear_index(self) -> int:
        """Drop every indexed chunk and document. Episodic facts are left alone.

        Returns the number of documents removed.
        """
        removed = self.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        self.conn.execute("DELETE FROM chunks")
        self.conn.execute("DELETE FROM chunks_fts")
        self.conn.execute("DELETE FROM documents")
        self.conn.execute("DELETE FROM reviews")
        return removed

    def ingest_path(self, path: Path, skipped: list[Path] | None = None) -> int:
        """Ingest a file, or every supported file under a directory.

        In a directory, a file that cannot be read is added to ``skipped``.
        """
        if path.is_file():
            return self.ingest_file(path)
        if not path.is_dir():
            raise FileNotFoundError(f"Path not found: {path}")

        total = 0
        for file in sorted(path.rglob("*")):
            if not file.is_file() or not is_supported(file):
                continue
            try:
                total += self.ingest_file(file)
            except (OllamaError, sqlite3.Error):
                raise
            except Exception as exc:  # noqa: BLE001 — one bad file must not stop the rest
                logger.info("Skipped %s: %s", file.name, type(exc).__name__)
                if skipped is not None:
                    skipped.append(file)
        return total

    def search(self, query: str, k: int | None = None) -> list[dict]:
        """Retrieve the chunks most likely to answer ``query``.

        Fuses vector, keyword, and identity rankings from chunk text. Identity
        ranking exists because embeddings cannot separate people who share a name
        token: a child passport with Surname DYLAN outranks the father for
        "Dylan's birthday" unless Given names / Full name are consulted.
        """
        k = k or self.settings.retrieval_k
        pool = max(k * 4, 20)
        by_identity = self._by_identity(query, pool)
        fused = self._fuse(
            [self._by_vector(query, pool), self._by_keyword(query, pool), by_identity],
            max(k * 3, 30),
        )
        fused = self._prefer_topic_matches(query, fused)

        tokens = person_tokens(query)
        if not tokens:
            return fused[:k]

        primary = [
            chunk
            for chunk in fused
            if identity_score(chunk["content"], tokens, chunk.get("source_path"))
            >= _IDENTITY_PRIMARY
        ]
        if not primary:
            return fused[:k]

        if is_relation_question(query):
            others = [chunk for chunk in fused if chunk not in primary]
            return (primary + others)[:k]

        # The name filter keeps each person's own passport and drops every other
        # file. That is wrong when the question is about something those files
        # don't hold: a marriage certificate, a lease, an invoice. Such a file
        # is named after the subject, so the words of the question that are not
        # anyone's name pull it back in. The words decide, not a list of
        # document types.
        # A pay stub or a phone bill prints the name too, without being an ID. Left
        # out, "Maya's vacation days" was looked up in Maya's passport.
        primary = self._with_papers_naming(query, tokens, primary, k)
        subject = self._subject_chunks(query, k, covered=primary)
        if subject:
            seen = {_chunk_key(chunk) for chunk in subject}
            rest = [chunk for chunk in primary if _chunk_key(chunk) not in seen]
            return (subject + rest)[:k]
        return primary[:k]

    def _with_papers_naming(
        self, query: str, tokens: list[str], primary: list[dict], k: int
    ) -> list[dict]:
        """``primary``, and the best passages of other papers that print the person's name."""
        if _ASKS_FOR_ID.search(query):
            return primary
        names = [
            token for token in tokens
            if any(identity_score(c["content"], [token], c.get("source_path")) >= _IDENTITY_PRIMARY for c in primary)
        ]
        own = {chunk.get("source_path") for chunk in primary}
        naming: dict[str, str] = {}
        for token in names:
            for row in self._rows_for_word(token):
                path = row["source_path"]
                # Somebody else's passport names a parent or a spouse. It is not theirs.
                if path and path not in own and path not in naming:
                    first = self.chunks_for([path], limit=1)
                    naming[path] = f"{Path(path).name}\n{first[0]['content'] if first else ''}"
        papers = {path for path, head in naming.items() if not _ID_DOCUMENT.search(head)}
        if not papers:
            return primary
        ranked = self._fuse([self._by_vector(query, 60), self._by_keyword(query, 60)], 60)
        others = [chunk for chunk in ranked if chunk.get("source_path") in papers][: k // 2]
        wanted = {_chunk_key(chunk) for chunk in others}
        # In the order the question matches them, so an ID still leads for its own fields.
        rank = {_chunk_key(chunk): at for at, chunk in enumerate(ranked)}
        keep = [c for c in primary if _chunk_key(c) not in wanted][: k - len(others)]
        return sorted([*keep, *others], key=lambda c: rank.get(_chunk_key(c), len(ranked)))

    def likeliest_documents(self, query: str, hits: list[dict], limit: int = 3) -> list[str]:
        """Files to read on their own when the usual passages held no answer.

        A photo called "Cafe lunch receipt" does not say any of those words itself,
        so a file whose name answers to the question comes before the best passages.
        """
        words = {
            word for word in re.findall(r"[^\W\d_]{3,}", query.lower()) if word not in _FTS_STOPWORDS
        }
        paths = [
            row["source_path"]
            for row in self.conn.execute("SELECT DISTINCT source_path FROM chunks")
            if row["source_path"]
        ]
        named: dict[str, set[str]] = {}
        for path in paths:
            for word in words:
                if any(_same_word(word, part) for part in _name_words(path)):
                    named.setdefault(word, set()).add(path)
        scores: dict[str, float] = {}
        for files in named.values():
            for path in files:
                scores[path] = scores.get(path, 0) + 1 / len(files)
        # Half a point: one word that at most two files share.
        by_name = sorted((p for p in scores if scores[p] >= 0.5), key=lambda p: (-scores[p], p))
        by_text = [hit["source_path"] for hit in hits if hit.get("source_path")]
        first = by_name[:1] + by_text[:1] + by_name[1:2] + by_text
        chosen = list(dict.fromkeys(first))[:limit]
        # One more: vectors passed over the receipt that prints "Lisinopril 10mg".
        # "ER" is too short for the words above.
        words |= {word.lower() for word in re.findall(r"\b[A-Z]{2}\b", query)} - _FTS_STOPWORDS
        return list(dict.fromkeys([*chosen, *self._by_rare_words(words)]))

    def _by_rare_words(self, words: set[str]) -> list[str]:
        """The one document that prints most of the question's uncommon words, if any does."""
        texts = self.document_texts()
        holding: dict[str, set[str]] = {}
        titled: dict[str, set[str]] = {}
        for path, text in texts.items():
            title = set(re.findall(r"[^\W\d_]{2,}", " ".join([re.sub(r"[\W_]+", " ", Path(path).stem), text[:300]]).lower()))
            printed = title | set(re.findall(r"[^\W\d_]{2,}", text.lower()))
            for word in words:
                said = {word, *_NEAR_WORDS.get(word, ())}
                if said & printed:
                    holding.setdefault(word, set()).add(path)
                if said & title:
                    titled.setdefault(word, set()).add(path)
        # A paper with everyone who was named comes before one with more of the other words.
        names = [paths for word, paths in holding.items() if word in _given_names(texts)]
        everyone = set.intersection(*names) if names else set()
        scores: dict[str, float] = {}
        for word, paths in holding.items():
            for path in paths & everyone if everyone else paths:
                rare = math.log(1 + len(texts) / len(paths))
                # A tax return prints "marriage" somewhere. A marriage certificate starts with it.
                scores[path] = scores.get(path, 0) + rare * (2 if path in titled.get(word, ()) else 1)
        ranked = sorted(scores, key=lambda path: (-scores[path], path))
        best = [path for path in ranked if scores[path] == scores[ranked[0]]]
        # Level with many others says the words do not settle which document it is.
        return best if len(best) <= 2 else []

    def best_passages(self, query: str, source: str, limit: int = 8) -> list[dict]:
        """One document's passages for ``query``, in reading order; all of a short one."""
        whole = self.chunks_for([source], limit=limit + 1)
        if len(whole) <= limit:
            return whole
        rankings = [
            [hit for hit in ranking if hit.get("source_path") == source]
            for ranking in (self._by_vector(query, 200), self._by_keyword(query, 200))
        ]
        best = self._fuse(rankings, limit) or whole[:limit]
        return sorted(best, key=lambda hit: hit.get("chunk_index") or 0)

    def someone_elses_id(self, query: str, cited: list[str], chunks: list[dict]) -> bool:
        """True when an ID document behind an answer belongs to someone not asked about.

        Asked for Leo's passport with none on file, the model read Ava's passport
        number out instead. A person the index knows, plus a cited passport, licence,
        visa, or birth certificate that is not theirs, means the answer is someone
        else's identifier.
        """
        tokens = person_tokens(query)
        if not tokens or is_relation_question(query) or not self._by_identity(query, 1):
            return False
        by_file: dict[str, list[dict]] = {}
        for chunk in chunks:
            source = chunk.get("source_path")
            if source and Path(source).name in cited:
                by_file.setdefault(source, []).append(chunk)
        for source, parts in by_file.items():
            text = "\n".join(part["content"] for part in parts)
            if not _ID_DOCUMENT.search(f"{Path(source).name}\n{text}"):
                continue
            # A Visa card's statement is not a visa.
            if _CARD_STATEMENT.search(text) and not _ID_DOCUMENT.search(re.sub(r"\bvisa\b", "", f"{Path(source).name}\n{text}", flags=re.IGNORECASE)):
                continue
            # A car insurance card says to swap driver's license details after a crash.
            if not _ASKS_FOR_ID.search(query) and _is_policy_holder(text, tokens):
                continue
            if all(identity_score(part["content"], tokens, source) < _IDENTITY_PRIMARY for part in parts):
                return True
        return False

    def documents_matching(self, fts_match: str) -> dict[str, str]:
        """Text of every indexed document with a chunk matching ``fts_match``, by path."""
        rows = self.conn.execute(
            """
            SELECT c.source_path, c.content
            FROM chunks_fts
            JOIN chunks AS c ON c.rowid = chunks_fts.rowid
            WHERE chunks_fts MATCH ?
            """,
            (fts_match,),
        ).fetchall()
        documents: dict[str, list[str]] = {}
        for row in rows:
            documents.setdefault(row["source_path"], []).append(row["content"])
        return {source: "\n".join(parts) for source, parts in documents.items()}

    def document_texts(self) -> dict[str, str]:
        """Full text of every indexed document, by path."""
        rows = self.conn.execute(
            "SELECT source_path, chunk_index, content FROM chunks"
        ).fetchall()
        documents: dict[str, list[tuple[int, str]]] = {}
        for row in rows:
            documents.setdefault(row["source_path"], []).append((row["chunk_index"], row["content"]))
        return {
            source: "\n".join(text for _, text in sorted(parts))
            for source, parts in documents.items()
        }

    def chunks_for(self, sources: list[str], limit: int = 12) -> list[dict]:
        """All chunks of the given documents, in reading order."""
        chunks: list[dict] = []
        for source in sources:
            rows = self.conn.execute(
                """
                SELECT rowid, content, source_path, chunk_index
                FROM chunks
                WHERE source_path = ?
                """,
                (source,),
            ).fetchall()
            chunks.extend(sorted((dict(row) for row in rows), key=lambda c: c["chunk_index"]))
        return chunks[:limit]

    def shown_with(self, sources: list[str]) -> list[dict]:
        """Passages to send with an answer, some from every document it names.

        Twelve documents were listed as expiring, and the long ones used up the limit.
        Clicking the others said "Cogdex no longer has this document".
        """
        chunks = self.chunks_for(sources)
        sent = {chunk["source_path"] for chunk in chunks}
        for source in dict.fromkeys(sources):
            if source not in sent:
                chunks += self.chunks_for([source], limit=2)
        return chunks

    def _prefer_topic_matches(self, query: str, chunks: list[dict]) -> list[dict]:
        """When the question names a document topic, float matching chunks up.

        "Insurance card number" otherwise loses to any card that says CARD/NUMBER
        (e.g. a Social Security stub) even after the right PDF is in the pool.
        """
        q = query.lower()
        topic_markers: tuple[str, ...] | None = None
        if "insurance" in q or "aetna" in q:
            topic_markers = ("insurance", "aetna", "member id", "payer number", "grp:")
        elif "passport" in q:
            topic_markers = ("passport", "passport details", "machine-readable")
        elif LICENCE.search(q):
            topic_markers = ("driver licen", "drivers licen", "driver's licen", "driverslicen")
        elif "visa" in q or "h1b" in q or "h-1b" in q:
            topic_markers = ("visa", "h1b", "h4", "nonimmigrant")
        if not topic_markers or not chunks:
            return chunks

        def score(chunk: dict) -> int:
            text = chunk.get("content", "").lower()
            path = (chunk.get("source_path") or "").lower()
            return sum(1 for marker in topic_markers if marker in text or marker in path)

        ranked = sorted(
            enumerate(chunks),
            key=lambda item: (-score(item[1]), item[0]),
        )
        return [chunk for _, chunk in ranked]

    def _rows_for_word(self, word: str) -> list:
        """Chunks containing ``word``, or a longer word it starts (married → marriage)."""
        match = f'"{word}"'
        if len(word) >= 6:
            match = f'{match} OR {word[:5]}*'
        return self.conn.execute(
            """
            SELECT c.rowid AS rowid, c.content, c.source_path, c.chunk_index
            FROM chunks_fts
            JOIN chunks AS c ON c.rowid = chunks_fts.rowid
            WHERE chunks_fts MATCH ?
            """,
            (match,),
        ).fetchall()

    def _is_name_word(self, word: str) -> bool:
        """True when some indexed document treats ``word`` as a person's name."""
        for row in self._rows_for_word(word):
            chunk = dict(row)
            if identity_score(chunk["content"], [word], chunk.get("source_path")) >= _IDENTITY_PRIMARY:
                return True
        rows = self.conn.execute(
            """
            SELECT content, source_path FROM chunks
            WHERE lower(source_path) LIKE ? ESCAPE '\\'
            """,
            (f"%/{_like_escape(word)}%",),
        ).fetchall()
        return any(
            identity_score(content, [word], source) >= _IDENTITY_PRIMARY
            for content, source in rows
        )

    def _subject_chunks(
        self, query: str, limit: int, covered: list[dict] | None = None
    ) -> list[dict]:
        """Chunks about what the question asks, when that is not a person.

        A word the named person's own files already contain ("issued" on their
        passport) is not a reason to pull in everyone else's copy of it.
        """
        words = [
            word
            for word in re.findall(r"[a-z]{4,}", query.lower())
            if word not in _FTS_STOPWORDS and word not in _FILLER and word not in _PERSON_TOPIC
        ]
        def stem(word: str) -> str:
            return word[:-1] if word.endswith("s") and not word.endswith("ss") else word

        names = {stem(word) for word in words}
        names = {word for word in names if self._is_name_word(word)}
        # "dylans" is the name "dylan", not a subject of its own.
        words = [word for word in words if stem(word) not in names and word not in names]
        held = "\n".join(chunk.get("content", "") for chunk in (covered or [])).lower()
        found: list[dict] = []
        seen: set[tuple] = set()
        for word in words:
            if held and _word_in_text(word, held):
                continue
            rows = [dict(row) for row in self._rows_for_word(word)]
            files = {row.get("source_path") for row in rows}
            if not files or len(files) > _SUBJECT_FILE_CAP:
                continue
            for chunk in rows:
                key = _chunk_key(chunk)
                if key in seen:
                    continue
                seen.add(key)
                found.append(chunk)
                if len(found) >= limit:
                    return found
        return found

    def _by_identity(self, query: str, limit: int) -> list[dict]:
        """Chunks from the index where a queried name is the primary identity."""
        tokens = person_tokens(query)
        if not tokens:
            return []

        scored: dict[int, tuple[int, dict]] = {}
        for token in tokens:
            rows = self.conn.execute(
                """
                SELECT c.rowid AS rowid, c.content, c.source_path, c.chunk_index
                FROM chunks_fts
                JOIN chunks AS c ON c.rowid = chunks_fts.rowid
                WHERE chunks_fts MATCH ?
                """,
                (f'"{token}"',),
            ).fetchall()
            # A licence scan may never print the first name its file is named for.
            rows += self.conn.execute(
                """
                SELECT rowid, content, source_path, chunk_index
                FROM chunks
                WHERE lower(source_path) LIKE ? ESCAPE '\\'
                """,
                (f"%/{_like_escape(token)}%",),
            ).fetchall()
            for row in rows:
                chunk = dict(row)
                score = identity_score(chunk["content"], tokens, chunk.get("source_path"))
                if score < _IDENTITY_PRIMARY:
                    continue
                rowid = chunk["rowid"]
                prior = scored.get(rowid)
                if prior is None or score > prior[0]:
                    scored[rowid] = (score, chunk)

        ranked = sorted(scored.values(), key=lambda item: (-item[0], item[1].get("chunk_index") or 0))
        return [chunk for _, chunk in ranked[:limit]]

    def _by_vector(self, query: str, limit: int) -> list[dict]:
        query_embedding = self._embed_query(query)
        rows = self.conn.execute(
            """
            SELECT rowid, content, source_path, chunk_index, distance
            FROM chunks
            WHERE embedding MATCH ?
            ORDER BY distance
            LIMIT ?
            """,
            (serialize_float32(query_embedding), limit),
        ).fetchall()
        # Drop weak neighbours. Without this, an off-topic question still gets a full
        # context of unrelated documents and the model answers from them.
        ceiling = self.settings.retrieval_max_distance
        return [dict(row) for row in rows if row["distance"] <= ceiling]

    def _by_keyword(self, query: str, limit: int) -> list[dict]:
        match = _fts_query(query)
        if not match:
            return []

        rows = self.conn.execute(
            """
            SELECT c.rowid AS rowid, c.content, c.source_path, c.chunk_index
            FROM (
                SELECT rowid, bm25(chunks_fts) AS rank
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            ) AS hit
            JOIN chunks AS c ON c.rowid = hit.rowid
            ORDER BY hit.rank
            """,
            (match, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def _fuse(self, rankings: list[list[dict]], k: int) -> list[dict]:
        """Combine rankings by reciprocal rank fusion.

        Distances and BM25 scores are on unrelated scales, so position is compared
        rather than score. The constant damps the pull of any single first place,
        letting a chunk both lists rank moderately well outrank a lone favourite.
        """
        damping = 60
        scores: dict[int, float] = {}
        found: dict[int, dict] = {}

        for ranking in rankings:
            for rank, chunk in enumerate(ranking):
                rowid = chunk["rowid"]
                scores[rowid] = scores.get(rowid, 0.0) + 1.0 / (damping + rank + 1)
                found.setdefault(rowid, chunk)

        best = sorted(scores, key=lambda rowid: scores[rowid], reverse=True)[:k]
        return [{**found[rowid], "score": scores[rowid]} for rowid in best]
