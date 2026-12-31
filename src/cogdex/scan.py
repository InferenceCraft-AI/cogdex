"""Read the text in a picture, keeping a label and its value on one line.

Apple Vision returns a receipt or a form column by column: every label, then every
amount. "TOTAL" ends up far from "478.45", and nothing says which amount is which.
On the paper the two share a line, so values are moved back beside their labels.
All other text keeps the order Vision gave it.
"""

from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class Line:
    """Text and the middle of its left and right ends, in pixels, y downwards."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    height: float


# "478.45", "$1,275", "Rp. 111,000", "-60.000", "2 x", "17%". Dates and ID numbers
# are not amounts: cards print those under a label more often than beside it.
_AMOUNT = re.compile(
    r"[-+(]?\s*(?:[$€£₹¥]|(?:Rp|Rs|USD|EUR|GBP|IDR)\b\.?)?\s*[-+]?"
    r"(?:\d{1,3}(?:[ ,.]\s?\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}|\d{1,4})\s*(?:[)%xX]|EUR|€|"
    # A lab result, a meter reading, days off: "24 ng/mL", "1,142 kWh", "62.5 hours".
    r"[a-zµ]{1,5}/[a-z]{1,4}|kWh|mg|mcg|ml|hours?|hrs?|days?|gallons|therms|miles|lbs?|kg|mmHg|bpm)?",
    re.IGNORECASE,
)
# The normal range printed after a lab result: "<100 (High)", "30-100".
_RANGE = re.compile(
    r"(?:[<>≤≥]\s*\d{1,4}(?:\.\d+)?|\d{1,4}(?:\.\d+)?\s*[-–]\s*\d{1,4}(?:\.\d+)?)"
    r"\s*(?:\((?:high|low|normal|h|l)\))?",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\W\d_]{2,}")
# Longer than this is a sentence that happens to end in a colon, or a paragraph.
_LONGEST_LABEL = 45
_LONGEST_VALUE = 70


def _is_amount(text: str) -> bool:
    return bool(_AMOUNT.fullmatch(text.strip()))


def _is_label(text: str) -> bool:
    text = text.strip()
    return text.endswith(":") and len(text) <= _LONGEST_LABEL and bool(_WORD.search(text))


def _followers(lines: list[Line], tilt: float) -> dict[int, int]:
    """Which line each value belongs beside, on a page turned by ``tilt``."""
    cos, sin = math.cos(-tilt), math.sin(-tilt)

    def turned(x: float, y: float) -> tuple[float, float]:
        return x * cos - y * sin, x * sin + y * cos

    places = []
    for line in lines:
        (left, top), (right, bottom) = turned(line.x0, line.y0), turned(line.x1, line.y1)
        places.append((left, right, (top + bottom) / 2, line.height))

    def left_neighbour(index: int) -> int | None:
        left, _, middle, height = places[index]
        beside = [
            other
            for other, (_, right, other_middle, other_height) in enumerate(places)
            if other != index
            and right <= left + 0.5 * height
            and abs(other_middle - middle) <= 0.45 * min(height, other_height)
        ]
        return max(beside, key=lambda other: places[other][1]) if beside else None

    follows: dict[int, int] = {}
    for index, line in enumerate(lines):
        neighbour = left_neighbour(index)
        if neighbour is None or neighbour in follows.values():
            continue
        before = lines[neighbour].text
        if _RANGE.fullmatch(line.text.strip()) and _is_amount(before):
            joins = True
        elif _is_amount(line.text):
            joins = _is_amount(before) or bool(_WORD.search(before))
        else:
            joins = (
                _is_label(before) and not line.text.strip().endswith(":")
                and len(line.text) <= _LONGEST_VALUE
            )
        if joins:
            follows[index] = neighbour
    return follows


def join_rows(lines: list[Line]) -> list[str]:
    """The text of each line, with values moved up beside the label on their row."""
    plain = [line.text for line in lines]
    long_enough = [line for line in lines if len(line.text) >= 4]
    if len(lines) < 2 or not long_enough:
        return plain
    # A photo is rarely straight. Turn every position so that text runs level.
    angles = [math.atan2(line.y1 - line.y0, line.x1 - line.x0) for line in long_enough]
    follows = _followers(lines, median(angles))
    # On a page turned by a degree or two, Vision calls many of the lines level. The
    # others then show the real tilt, if more values find their label that way.
    turned = [angle for angle in angles if angle]
    if len(turned) >= 3 and len(turned) < len(angles):
        again = _followers(lines, median(turned))
        if len(again) > len(follows):
            follows = again
    after = {neighbour: index for index, neighbour in follows.items()}

    rows = []
    for index in range(len(lines)):
        # A row starts at its first cell; the others are added there.
        if index in follows:
            continue
        cells, current = [plain[index]], index
        while current in after:
            current = after[current]
            # Print this small often scans as "55, 000".
            cells.append(re.sub(r"(?<=\d)([.,]) (?=\d{3}\b)", r"\1", plain[current]))
        rows.append("  ".join(cells))
    return rows


# Cyrillic and Greek capitals and letters drawn exactly like Latin ones.
_LOOKALIKES = str.maketrans(
    "АВЕКМНОРСТУХІЈЅаеорсухіјѕ" + "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧο",
    "ABEKMHOPCTYXIJSaeopcyxijs" + "ABEZHIKMNOPTYXo",
)
_OTHER_ALPHABET = re.compile(r"[\u0370-\u03ff\u0400-\u04ff]")


def latin_lookalikes(text: str) -> str:
    """Turn "НА-5521", read with Cyrillic letters, into the "HA-5521" on the card.

    The two look the same, but a search for one never finds the other. A page
    really written in Russian or Greek is left as it is.
    """
    other = len(_OTHER_ALPHABET.findall(text))
    if not other or other > 0.1 * sum(map(str.isalpha, text)):
        return text

    def fixed(word: re.Match[str]) -> str:
        latin = word[0].translate(_LOOKALIKES)
        return word[0] if _OTHER_ALPHABET.search(latin) else latin

    return re.sub(r"\S+", fixed, text)


def recognize(image) -> list[Line]:
    """Every line of text Apple Vision finds in a PIL image."""
    import objc
    import Vision

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    width, height = image.size
    lines = []
    with objc.autorelease_pool():
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(0)  # accurate
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
            buffer.getvalue(), None
        )
        done = handler.performRequests_error_([request], None)
        ok, error = done if isinstance(done, tuple) else (bool(done), None)
        if not ok or error is not None:
            return []
        for found in request.results():
            corners = [
                (point.x * width, (1 - point.y) * height)
                for point in (
                    found.topLeft(), found.topRight(), found.bottomRight(), found.bottomLeft()
                )
            ]
            top_left, top_right, bottom_right, bottom_left = corners
            lines.append(
                Line(
                    found.text(),
                    (top_left[0] + bottom_left[0]) / 2,
                    (top_left[1] + bottom_left[1]) / 2,
                    (top_right[0] + bottom_right[0]) / 2,
                    (top_right[1] + bottom_right[1]) / 2,
                    math.dist(top_left, bottom_left),
                )
            )
    return lines


def read(image) -> str:
    return latin_lookalikes("\n".join(join_rows(recognize(image))).strip())
