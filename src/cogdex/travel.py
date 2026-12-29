"""Turn a US I-94 travel history into a list of trips the model can read off.

The CBP page is a table that PDF extraction flattens to one cell per line, and
the chunker cuts through rows. Worse, "Arrival" and "Departure" are from the US
point of view, which a small model reads backwards: asked "when did I visit
India", it answered with the arrival date back into the US as the visit. Pairing
each departure with the next arrival, in code, removes all of that.
"""

import re
from dataclasses import dataclass
from datetime import date

_MARKERS = re.compile(r"i94\.cbp\.dhs\.gov|Travel History Results|View Travel History", re.IGNORECASE)
_ROW = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\s+(Arrival|Departure)\s+([^\n]+)", re.IGNORECASE)
_DOCUMENT = re.compile(r"Document Number:\s*([A-Z0-9]+)", re.IGNORECASE)
_ISSUER = re.compile(r"Document Country of Issuance:\s*([^\n]+)", re.IGNORECASE)


@dataclass(frozen=True)
class Crossing:
    when: date
    kind: str  # "arrival" | "departure", relative to the United States
    port: str


@dataclass(frozen=True)
class Trip:
    left: Crossing | None
    returned: Crossing | None


def is_travel_history(text: str) -> bool:
    return bool(_MARKERS.search(text)) and bool(_ROW.search(text))


def _printed_port(value: str) -> str:
    """The port, or "Unavailable" where the row was cut off before it."""
    if re.match(r"\d|row\b|unava", value, re.IGNORECASE):
        return "Unavailable"
    return value


def _certainty(port: str) -> int:
    if port == "Unavailable":
        return 0
    return 2 if re.fullmatch(r"[A-Z]{3}", port) else 1


def crossings(text: str) -> list[Crossing]:
    """Every row, oldest first. Overlapping chunks repeat rows; they count once."""
    seen: dict[tuple[date, str], Crossing] = {}
    for m in _ROW.finditer(text):
        try:
            when = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            continue
        kind = m[4].lower()
        port = _printed_port(m[5].strip())
        kept = seen.get((when, kind))
        # A passage can end mid-row, so a later copy may have the port this one lost.
        if kept is None or _certainty(port) > _certainty(kept.port):
            seen[(when, kind)] = Crossing(when, kind, port)
    return sorted(seen.values(), key=lambda c: (c.when, c.kind == "arrival"))


def trips(rows: list[Crossing]) -> list[Trip]:
    """Pair each departure with the arrival that follows it, most recent first."""
    found: list[Trip] = []
    pending: Crossing | None = None
    for row in rows:
        if row.kind == "departure":
            if pending:
                found.append(Trip(pending, None))
            pending = row
        else:
            found.append(Trip(pending, row))
            pending = None
    if pending:
        found.append(Trip(pending, None))
    return list(reversed(found))


# CBP port codes on I-94 records name a city, not an airport: "HOU" covers both
# Houston airports. Asked for ports of entry, the model expanded AUS into "Dallas
# Love Field", so codes are spelled out here and nowhere else.
PORT_CITIES = {
    "ATL": "Atlanta",
    "AUS": "Austin",
    "BOS": "Boston",
    "CHI": "Chicago",
    "DAL": "Dallas",
    "DET": "Detroit",
    "GAL": "Galveston",
    "HOU": "Houston",
    "LOS": "Los Angeles",
    "MIA": "Miami",
    "NEW": "Newark",
    "NYC": "New York",
    "PHI": "Philadelphia",
    "SEA": "Seattle",
    "SFR": "San Francisco",
    "WAS": "Washington",
}


def _port(value: str) -> str:
    return "an unrecorded port" if value.lower() == "unavailable" else value


def port_label(value: str) -> str:
    if value.lower() == "unavailable":
        return "Not recorded"
    city = PORT_CITIES.get(value.upper())
    return f"{value} ({city})" if city else value


def _describe(trip: Trip) -> str:
    left, back = trip.left, trip.returned
    if left and back:
        days = (back.when - left.when).days
        return (
            f"- Outside the US from {left.when:%-d %B %Y} to {back.when:%-d %B %Y} "
            f"({days} days): left from {_port(left.port)}, returned through {_port(back.port)}"
        )
    if left:
        return f"- Left the US on {left.when:%-d %B %Y} from {_port(left.port)}; no return recorded"
    assert back is not None
    return f"- Entered the US on {back.when:%-d %B %Y} through {_port(back.port)}; no earlier departure recorded"


_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_LATEST = re.compile(r"\b(?:last|latest|most\s+recent|recent|previous)\b", re.IGNORECASE)
_ASKS_ABOUT_TRAVEL = re.compile(
    r"\b(?:travel\w*|trips?|visit\w*|abroad|vacation|holiday|went|flew|flight|"
    r"outside\s+(?:the\s+)?(?:us|usa|united\s+states|country)|arriv\w*|depart\w*|i-?94|"
    r"ports?|entry|entries|re-?entr\w*|re-?enter\w*|customs|border)\b",
    re.IGNORECASE,
)

# Travel questions are answered in code, except requests to write something that
# merely mentions a trip ("draft an email about my trip in March").
_WANTS_WRITING = re.compile(
    r"\b(?:draft|compose|write|rewrite|email|letter|message|note|summari[sz]e|explain)\b",
    re.IGNORECASE,
)


_NAMES_DESTINATION = re.compile(
    r"\b(?:visit\w*|(?:trip|travel\w*|go|going|went|fly|flew|flight)\s+to)\s+(?!the\s+us\b)\w+",
    re.IGNORECASE,
)

DESTINATION_NOTE = (
    "Your US travel record shows when you left and re-entered the United States, "
    "not which country you went to."
)


def asks_about_travel(question: str) -> bool:
    return bool(_ASKS_ABOUT_TRAVEL.search(question))


def answers_in_code(question: str) -> bool:
    return asks_about_travel(question) and not _WANTS_WRITING.search(question)


def narrows_selection(question: str) -> bool:
    """Whether the question itself picks trips (a year, or "last trip")."""
    return bool(_YEAR.search(question) or _LATEST.search(question))


def names_destination(question: str) -> bool:
    """ "When did I visit India" — a destination the I-94 record cannot confirm."""
    return bool(_NAMES_DESTINATION.search(question))


def _in_years(trip: Trip, years: set[int]) -> bool:
    return any(c and c.when.year in years for c in (trip.left, trip.returned))


def _select(all_trips: list[Trip], question: str) -> tuple[str, list[Trip]]:
    """Hand the model only the trips the question is about.

    Given all twelve, a 3B model answered "when did I visit India in 2024" with a
    2018 trip and miscounted 2019. Filtering by year here leaves it nothing to pick.
    """
    years = {int(y) for y in _YEAR.findall(question)}
    if years:
        label = " and ".join(str(y) for y in sorted(years))
        chosen = [trip for trip in all_trips if _in_years(trip, years)]
        if not chosen:
            return f"No trips outside the United States are recorded in {label}.", []
        count = "1 trip" if len(chosen) == 1 else f"{len(chosen)} trips"
        return f"Trips outside the United States in {label} ({count} in total):", chosen
    if _LATEST.search(question):
        return "Most recent trip outside the United States:", all_trips[:1]
    return (
        f"Trips outside the United States, most recent first ({len(all_trips)} in total):",
        all_trips,
    )


def _date(crossing: Crossing | None) -> str:
    return f"{crossing.when:%-d %b %Y}" if crossing else "Not recorded"


def _table(chosen: list[Trip]) -> str:
    lines = [
        "| Left the US | Departure port | Returned to the US | Port of entry | Days away |",
        "|---|---|---|---|---|",
    ]
    for trip in chosen:
        left, back = trip.left, trip.returned
        days = str((back.when - left.when).days) if left and back else "—"
        lines.append(
            f"| {_date(left)} | {port_label(left.port) if left else '—'} "
            f"| {_date(back)} | {port_label(back.port) if back else '—'} | {days} |"
        )
    return "\n".join(lines)


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def answer(text: str, question: str) -> str:
    """The whole reply to a travel lookup, as a sentence and a table of trips."""
    all_trips = trips(crossings(text))
    if not all_trips:
        return ""
    years = sorted({int(y) for y in _YEAR.findall(question)})
    if years:
        label = " and ".join(str(y) for y in years)
        chosen = [trip for trip in all_trips if _in_years(trip, set(years))]
        if not chosen:
            return f"Your US travel record shows no trips outside the United States in {label}."
        lead = f"You were outside the United States {_times(len(chosen))} in {label}:"
    elif _LATEST.search(question):
        chosen = all_trips[:1]
        lead = "Your most recent trip outside the United States:"
    else:
        chosen = all_trips
        lead = (
            f"Your US travel record shows {len(chosen)} trips outside the United States, "
            "most recent first:"
        )
    parts = [lead, _table(chosen)]
    if names_destination(question):
        parts.append(DESTINATION_NOTE)
    return "\n\n".join(parts)


def summarize(text: str, question: str = "") -> str:
    rows = crossings(text)
    if not rows:
        return ""
    header = [
        "US TRAVEL HISTORY (I-94 record from US Customs and Border Protection).",
        "\"Departure\" means leaving the United States and \"Arrival\" means entering it.",
        "The record does not say which country was visited, only when the person was",
        "outside the United States. Answer with those dates and do not name a destination.",
    ]
    document = _DOCUMENT.search(text)
    if document:
        issuer = _ISSUER.search(text)
        suffix = f" issued by {issuer[1].strip()}" if issuer else ""
        header.append(f"Travel document: {document[1]}{suffix}.")
    title, chosen = _select(trips(rows), question)
    return "\n".join([*header, title, *(_describe(trip) for trip in chosen)])
