"""The deterministic evaluation checks."""
from __future__ import annotations

import json

from app.evaluation import checks
from app.evaluation.run import DEFAULT_DATASET, Case, load_cases


def test_figure_recall_accepts_any_listed_spelling():
    expected = [["2,252", "2.3"]]
    assert checks.figure_recall("Net profit was EUR 2.3 billion [^c1].", expected) == 1.0
    assert checks.figure_recall("Net profit was EUR 2,252 million [^c1].", expected) == 1.0
    assert checks.figure_recall("Net profit was EUR 2.4 billion [^c1].", expected) == 0.0


def test_figure_recall_is_partial_across_several_figures():
    expected = [["64.4"], ["61.7"]]
    assert checks.figure_recall("It was 64.4% in 2025 [^c1].", expected) == 0.5


def test_figure_recall_is_undefined_without_expected_figures():
    assert checks.figure_recall("anything", []) is None


def test_citation_must_point_at_a_retrieved_passage():
    assert checks.has_citation("Fact [^c2].", passage_count=3)
    assert not checks.has_citation("Fact [^c9].", passage_count=3)
    assert not checks.has_citation("Fact.", passage_count=3)


def test_refusal_detection():
    assert checks.is_refusal("The reports do not disclose ABN AMRO's 2012 net profit.")
    assert checks.is_refusal("I could not find anything relevant in the ingested reports.")
    assert not checks.is_refusal("Net profit was EUR 2,252 million [^c1].")


def test_golden_set_is_well_formed():
    cases = load_cases(DEFAULT_DATASET, None)
    assert len(cases) >= 10
    assert len({c.id for c in cases}) == len(cases)
    for case in cases:
        assert isinstance(case, Case) and case.question and case.reference
        assert case.expect_refusal or case.figures, case.id
    # Every line must be valid JSON on its own.
    for line in DEFAULT_DATASET.read_text().splitlines():
        json.loads(line)
