"""Number verification: every figure must be in a passage cited for it."""
from __future__ import annotations

from decimal import Decimal

from app.rag.verifier import interpretations, verify_numbers

HEADCOUNT = "At year-end the Group employed 21,804 FTEs (2024: 21,450)."
CAPITAL = "The CET1 ratio was 14.5% at 31 December 2025. Net profit EUR 2.371 million."


def _values(answer: str, passages: list[str]) -> dict[str, str]:
    return {u.value: u.reason for u in verify_numbers(answer, passages)}


def test_figure_in_the_cited_passage_is_verified():
    assert _values("Headcount was 21,804 FTEs [^c1].", [HEADCOUNT]) == {}


def test_figure_missing_from_the_cited_passage_is_flagged():
    assert _values("Headcount was 22,000 FTEs [^c1].", [HEADCOUNT]) == {
        "22,000": "not_in_cited_chunk"
    }


def test_figure_must_be_in_the_passage_cited_for_it_not_any_passage():
    # 14.5% is real, but it is in c2, not the c1 this sentence cites.
    assert _values("The CET1 ratio was 14.5% [^c1].", [HEADCOUNT, CAPITAL]) == {
        "14.5%": "not_in_cited_chunk"
    }


def test_each_claim_is_checked_against_its_own_marker():
    answer = "Headcount was 21,804 [^c1] and the CET1 ratio 14.5% [^c2]."
    assert _values(answer, [HEADCOUNT, CAPITAL]) == {}


def test_uncited_figure_is_flagged_as_no_citation():
    assert _values("Headcount was 21,804.", [HEADCOUNT]) == {"21,804": "no_citation"}


def test_paragraph_level_citation_covers_its_sentences():
    answer = "Headcount was 21,804. That is up from 21,450 a year earlier [^c1]."
    assert _values(answer, [HEADCOUNT]) == {}


def test_marker_outside_the_passage_list_counts_as_no_citation():
    assert _values("Headcount was 21,804 [^c7].", [HEADCOUNT]) == {"21,804": "no_citation"}


def test_table_rows_are_checked_row_by_row():
    answer = (
        "| Year | FTE |\n"
        "|---|---|\n"
        "| 2025 | 21,804 [^c1] |\n"
        "| 2024 | 21,500 [^c1] |\n"
    )
    assert _values(answer, [HEADCOUNT]) == {"21,500": "not_in_cited_chunk"}


def test_european_and_english_formats_match_each_other():
    dutch = "Het aantal medewerkers bedroeg 21.804 en de ratio 14,5%."
    assert _values("Headcount was 21,804 and the ratio 14.5% [^c1].", [dutch]) == {}


def test_thin_space_grouping_matches():
    assert _values("Headcount was 21,804 [^c1].", ["Effectif : 21 804"]) == {}


def test_accounting_parentheses_match_a_negative():
    assert _values("Impairments were -1,234 [^c1].", ["Impairments (1,234)"]) == {}


def test_years_and_single_digits_are_not_checked():
    answer = "In 2025, the 3 segments reported growth [^c1]."
    assert _values(answer, [HEADCOUNT]) == {}


def test_identifiers_are_not_read_as_figures():
    answer = "Scope3 and CO2 emissions for FY2025 are in note H1 [^c1]."
    assert _values(answer, [HEADCOUNT]) == {}


def test_a_figure_is_reported_once():
    answer = "It was 99,999 [^c1]. Again, 99,999 [^c1]."
    assert len(verify_numbers(answer, [HEADCOUNT])) == 1


def test_answer_without_figures_has_nothing_to_verify():
    assert verify_numbers("The passages do not disclose this.", []) == []


def test_ambiguous_token_keeps_both_readings():
    assert interpretations("1,234") == {Decimal("1234"), Decimal("1.234")}
    assert interpretations("1.234,5") == {Decimal("1234.5")}
    assert interpretations("2,5") == {Decimal("2.5")}
