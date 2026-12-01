"""The verbatim guarantee, enforced deterministically."""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass

_TRANSLATIONS = {
    " ": " ",
    " ": " ",
    " ": " ",
    " ": " ",
    "‘": "'",
    "’": "'",
    "‚": "'",
    "“": '"',
    "”": '"',
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
    "−": "-",
    "ﬁ": "fi",
    "ﬂ": "fl",
}

_DIGITS = re.compile(r"\d+(?:[.,\s]\d+)*")

@dataclass(frozen=True, slots=True)
class Located:
    """Where a quote was found in the source text."""

    offset: int
    length: int
    exact: bool


def normalise(text: str) -> tuple[str, list[int]]:
    """
    Returns the normalised text and, for each of its characters, the index of
    the character in `text` it came from.
    """
    out: list[str] = []
    offsets: list[int] = []
    previous_space = True

    for index, raw in enumerate(text):
        replaced = _TRANSLATIONS.get(raw)
        if replaced is None:
            replaced = unicodedata.normalize("NFKC", raw)

        for expanded in replaced.lower():
            if expanded.isspace():
                if previous_space:
                    continue
                out.append(" ")
                offsets.append(index)
                previous_space = True
                continue
            out.append(expanded)
            offsets.append(index)
            previous_space = False

    while out and out[-1] == " ":
        out.pop()
        offsets.pop()
    return "".join(out), offsets

def locate(quote: str, source: str) -> Located | None:
    """Find `quote` inside `source`, tolerating formatting differences only."""
    needle, _ = normalise(quote)
    if len(needle) < 12:
        # Too short to be a citation. A three-word "quote" matches half the document and proves nothing.
        return None

    haystack, offsets = normalise(source)
    position = haystack.find(needle)
    if position == -1:
        # PDFs hyphenate across line breaks, and a model quoting such a sentence
        # reassembles the word. Retry with hyphens removed on both sides — and
        # on the source side, with the space the line break left behind.
        needle_dehyphenated = needle.replace("-", "")
        stripped: list[str] = []
        stripped_offsets: list[int] = []
        drop_next_space = False
        for char, origin in zip(haystack, offsets, strict=True):
            if char == "-":
                drop_next_space = True
                continue
            if drop_next_space:
                drop_next_space = False
                if char == " ":
                    continue
            stripped.append(char)
            stripped_offsets.append(origin)
        position = "".join(stripped).find(needle_dehyphenated)
        if position == -1:
            return None
        start = stripped_offsets[position]
        end_index = min(position + len(needle_dehyphenated), len(stripped_offsets)) - 1
        return Located(offset=start, length=stripped_offsets[end_index] - start + 1, exact=False)

    start = offsets[position]
    end_index = min(position + len(needle), len(offsets)) - 1
    return Located(offset=start, length=offsets[end_index] - start + 1, exact=True)


def digits_of(text: str) -> str:
    """Digits only, for comparing figures across thousands separators.

    "103,000", "103.000" and "103 000" are the same disclosure printed under
    three locale conventions; the separator is not the datapoint.
    """
    return re.sub(r"\D", "", text)

_FIGURE_SHAPE = re.compile(r"[(+\-−]?\s*\d[\d.,\s]*\)?\s*(?:%|[A-Za-z][A-Za-z0-9/]{0,7})?")

_MAX_FIGURE_CHARS = 32


def figure_within(value: str, quote: str) -> str | None:
    """Recover the figure from a value the model padded with words."""
    candidates = {
        found.strip()
        for found in _DIGITS.findall(value)
        if not _looks_like_a_year(found) and value_supported_by(found.strip(), quote)
    }
    if len(candidates) != 1:
        return None

    only = candidates.pop()
    return only if looks_like_a_figure(only) else None


def _looks_like_a_year(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) == 4 and stripped.isdigit() and 1900 <= int(stripped) <= 2100


def looks_like_a_figure(value: str) -> bool:
    """Whether a claimed value is a figure rather than a sentence about one."""
    candidate = value.strip()
    if not candidate or len(candidate) > _MAX_FIGURE_CHARS:
        return False
    return _FIGURE_SHAPE.fullmatch(candidate) is not None


def value_supported_by(value: str, quote: str) -> bool:
    """Whether a claimed figure actually appears in the sentence quoted."""
    if not value.strip():
        return False

    needle, _ = normalise(value)
    haystack, _ = normalise(quote)
    if needle in haystack:
        return True

    wanted = digits_of(value)
    if not wanted:
        return False
    return any(digits_of(found) == wanted for found in _DIGITS.findall(haystack))
