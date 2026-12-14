from __future__ import annotations

import pytest

from qa_lab.evals.consistency import ConsistencyThresholds, measure
from qa_lab.evals.schema import ReviewSummary


def _summary(
    sentiment: str = "positive", pros: list[str] | None = None, text: str = "Great battery, warm ear cups."
) -> ReviewSummary:
    return ReviewSummary(
        product_id="prod-1",
        model="m",
        summary=text,
        pros=pros or ["Excellent noise cancellation", "Long battery"],
        cons=["Ear cups get warm"],
        sentiment=sentiment,
        key_moments=[],  # type: ignore[arg-type]
    )


def test_identical_samples_are_fully_consistent() -> None:
    result = measure([_summary()] * 4)
    assert (result.sentiment_agreement, result.pros_cons_overlap, result.summary_similarity) == (
        1.0,
        1.0,
        1.0,
    )
    assert result.failures(ConsistencyThresholds()) == []


def test_flipping_sentiment_fails_the_gate() -> None:
    samples = [_summary("positive"), _summary("negative"), _summary("mixed"), _summary("positive")]
    failures = measure(samples).failures(ConsistencyThresholds())
    assert any("sentiment agreement 0.50" in f for f in failures)


def test_different_pros_lower_the_overlap() -> None:
    samples = [
        _summary(pros=["Excellent noise cancellation"]),
        _summary(pros=["Cheap price", "Bright colours"]),
    ]
    assert measure(samples).pros_cons_overlap < 0.5


def test_needs_two_samples() -> None:
    with pytest.raises(ValueError):
        measure([_summary()])
