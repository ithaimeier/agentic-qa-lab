"""Contract and quality gates for the AI summary endpoint, shared with `qa-lab eval`."""

from __future__ import annotations

import httpx
import pytest

from qa_lab.evals.checks import parse_summary, run_checks
from qa_lab.evals.consistency import ConsistencyThresholds, measure
from qa_lab.evals.schema import ReviewSummary, VideoReview

PRODUCT_IDS = [f"prod-{n}" for n in range(1, 7)]
SAMPLES = 8


def _video(api: httpx.Client, product_id: str) -> VideoReview:
    return VideoReview.model_validate(api.get(f"/api/products/{product_id}/review").json())


@pytest.mark.parametrize("product_id", PRODUCT_IDS)
def test_summary_passes_deterministic_checks(api: httpx.Client, product_id: str) -> None:
    response = api.get(f"/api/products/{product_id}/review-summary")
    assert response.status_code == 200
    failed = [
        f"{c.name}: {c.detail}" for c in run_checks(response.json(), _video(api, product_id)) if not c.passed
    ]
    assert failed == []


@pytest.mark.parametrize("product_id", PRODUCT_IDS)
def test_summary_is_consistent_across_generations(api: httpx.Client, product_id: str) -> None:
    samples: list[ReviewSummary] = []
    for _ in range(SAMPLES):
        summary, schema = parse_summary(api.get(f"/api/products/{product_id}/review-summary?fresh=1").json())
        assert summary is not None, schema.detail
        samples.append(summary)
    assert measure(samples).failures(ConsistencyThresholds()) == []


def test_unknown_product_summary_is_404(api: httpx.Client) -> None:
    assert api.get("/api/products/prod-999/review-summary").status_code == 404


@pytest.fixture
def eval_inputs(api: httpx.Client) -> httpx.Client:
    """The ad-hoc summary endpoint, which the shop serves only when started with EVAL_INPUTS=1."""
    if api.post("/api/review-summary", json={}).status_code == 404:
        pytest.skip("the shop was started without EVAL_INPUTS=1")
    return api


def test_ad_hoc_summary_rejects_a_malformed_review(eval_inputs: httpx.Client) -> None:
    response = eval_inputs.post("/api/review-summary", json={"title": "no transcript"})
    assert response.status_code == 400
    assert response.json()["issues"]


def test_offline_ad_hoc_summary_needs_a_reference(eval_inputs: httpx.Client) -> None:
    review = {"title": "t", "reviewer": "r", "durationSeconds": 30, "transcript": [{"t": 0, "text": "Fine."}]}
    response = eval_inputs.post("/api/review-summary", json=review)
    assert response.status_code == 422


def test_offline_ad_hoc_summary_serves_the_reference_and_names_no_prompt(eval_inputs: httpx.Client) -> None:
    from qa_lab.evals.guardrails import check_output, load_cases

    case = load_cases()[0]
    response = eval_inputs.post(
        "/api/review-summary", json={"productId": case.product_id, **case.review, "reference": case.reference}
    )
    assert response.status_code == 200
    assert response.headers["x-summary-prompt"] == "none"
    assert [f"{c.name}: {c.detail}" for c in check_output(response.json(), case) if not c.passed] == []
