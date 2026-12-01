"""Check every figure in an answer against the passages it cites.

The generator is told to quote figures exactly as printed. This module makes
that rule checkable after the fact: each number in the answer must appear in
one of the passages cited *for that claim*. A figure that does not is reported
to the UI as unverified — the model may have computed, converted, rounded or
invented it, and a reader of a financial answer needs to know.

How a figure is tied to its citations
-------------------------------------
The prompt asks for a marker right after each claim, so the answer is split
into claim units — table rows, list items, and sentences — and a figure is
checked against the markers in its own unit. A unit with no marker falls back
to the markers in its paragraph, because models often cite once at the end of
a short paragraph. Only when neither has a marker is a figure `no_citation`.

How two figures are compared
----------------------------
Reports print numbers in more than one convention: "1,234.5" in English
filings, "1.234,5" in Dutch ones, "1 234" with a thin space in French ones.
A token like "1,234" is genuinely ambiguous, so it is parsed into *every*
value it could mean and two figures match when those sets intersect. Signs
and accounting parentheses are ignored — "(1,234)" and "-1,234" are the same
printed figure, and whether the model said "loss of 1,234" is a wording
question, not a numeric one.

What is deliberately not checked
--------------------------------
* Calendar years (1900–2100 printed without separators): they appear in
  almost every sentence and come from the question as often as the source.
* Bare single digits with no decimals or percent sign: list numbering,
  "Scope 3", "3 segments" — noise that would bury real findings.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from app.schemas import UnverifiedNumber

#: A citation marker, with or without the caret (see generator._MARKER_RE).
MARKER_RE = re.compile(r"\[\^?c(\d+)\]")

#: Separators a report may use between digit groups. A plain space is not one
#: of them: "in 2024 21 000" would otherwise read as a single number.
_GROUP = "[,.   ']"

#: One printed number. Not preceded by a word character, so "CO2", "FY2025",
#: "H1" and "c3" never match; letters may follow, so "1.2bn" and "5m" do.
NUMBER_RE = re.compile(
    rf"(?<![\w.,])(\d{{1,3}}(?:{_GROUP}\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d)"
)

_THIN_SPACES = str.maketrans("", "", "   '")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?\]])\s+(?=\S)")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass(frozen=True, slots=True)
class Figure:
    raw: str  # as printed, with a trailing % when there is one
    values: frozenset[Decimal]


def interpretations(token: str) -> frozenset[Decimal]:
    """Every value a printed number could stand for."""
    text = token.translate(_THIN_SPACES)
    readings: set[str] = set()

    if "," in text and "." in text:
        # The later separator is the decimal point; the other groups digits.
        if text.rfind(",") > text.rfind("."):
            readings.add(text.replace(".", "").replace(",", "."))
        else:
            readings.add(text.replace(",", ""))
    elif "," in text or "." in text:
        sep = "," if "," in text else "."
        groups = text.split(sep)
        looks_grouped = len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])
        if looks_grouped:
            readings.add(text.replace(sep, ""))  # 1,234 -> 1234
        if len(groups) == 2:
            readings.add(text.replace(sep, "."))  # 1,234 -> 1.234
    else:
        readings.add(text)

    values: set[Decimal] = set()
    for reading in readings:
        try:
            values.add(Decimal(reading))
        except InvalidOperation:
            continue
    return frozenset(values)


def extract_figures(text: str, *, skip_trivial: bool) -> list[Figure]:
    figures: list[Figure] = []
    for match in NUMBER_RE.finditer(text):
        token = match.group(1)
        percent = text[match.end() : match.end() + 1] == "%"
        is_plain_integer = token.isdigit()

        if skip_trivial and is_plain_integer:
            number = int(token)
            if 1900 <= number <= 2100 and len(token) == 4:
                continue
            if number < 10 and not percent:
                continue

        figures.append(Figure(raw=token + ("%" if percent else ""), values=interpretations(token)))
    return figures


def claim_units(answer: str) -> list[tuple[str, str]]:
    """Split an answer into (unit, paragraph) pairs.

    Table rows and list items are units of their own; prose is split into
    sentences. A split is allowed after a closing marker bracket too, so
    "Revenue was 5,000 [^c1] and costs 3,000 [^c2]" keeps each figure with
    its own citation.
    """
    units: list[tuple[str, str]] = []
    for paragraph in re.split(r"\n\s*\n", answer):
        for line in paragraph.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("|") or _LIST_ITEM.match(stripped):
                units.append((stripped, paragraph))
                continue
            for sentence in _SENTENCE_SPLIT.split(stripped):
                units.append((sentence, paragraph))
    return units


def _markers(text: str) -> list[int]:
    return [int(m.group(1)) for m in MARKER_RE.finditer(text)]


def verify_numbers(answer: str, passages: Sequence[str]) -> list[UnverifiedNumber]:
    """Figures in `answer` not found in the passage(s) cited for them.

    `passages[0]` is the passage behind marker `[^c1]`, and so on.
    """
    pools: dict[int, set[Decimal]] = {}

    def pool(marker: int) -> set[Decimal]:
        if marker not in pools:
            values: set[Decimal] = set()
            if 1 <= marker <= len(passages):
                for figure in extract_figures(passages[marker - 1], skip_trivial=False):
                    values |= figure.values
            pools[marker] = values
        return pools[marker]

    unverified: list[UnverifiedNumber] = []
    reported: set[str] = set()

    for unit, paragraph in claim_units(answer):
        cited = _markers(unit) or _markers(paragraph)
        cited = [m for m in cited if 1 <= m <= len(passages)]

        for figure in extract_figures(MARKER_RE.sub(" ", unit), skip_trivial=True):
            if figure.raw in reported:
                continue

            if not figure.values:
                reason = "normalisation_failed"
            elif not cited:
                reason = "no_citation"
            elif any(figure.values & pool(m) for m in cited):
                continue
            else:
                reason = "not_in_cited_chunk"

            reported.add(figure.raw)
            unverified.append(UnverifiedNumber(value=figure.raw, reason=reason))

    return unverified
