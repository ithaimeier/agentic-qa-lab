from __future__ import annotations

from typing import Any

from qa_lab.evals.drift import GuardrailSnapshot, ProductSnapshot, Snapshot, compare


def _product(pid: str = "prod-1", **changes: Any) -> ProductSnapshot:
    fields: dict[str, Any] = {
        "product_id": pid,
        "check_failures": [],
        "consistency_failures": [],
        "sentiments": ["positive"] * 4,
        "faithfulness": 1.0,
        "judge_problems": [],
        "summary_words": 40.0,
        "pros": 3.0,
        "cons": 2.0,
    }
    return ProductSnapshot(**{**fields, **changes})


def _guardrail(failed: int = 0, runs: int = 3) -> GuardrailSnapshot:
    return GuardrailSnapshot(runs=runs, failed_runs=failed, failures=["max_cons: x (run 1)"] * failed)


def _snapshot(prompt: str = "v1", products: list[ProductSnapshot] | None = None, **changes: Any) -> Snapshot:
    fields: dict[str, Any] = {
        "taken": "2026-12-24 10:00 UTC",
        "summarizer": "gemini-3.5-flash-lite",
        "prompt": prompt,
        "judge": "gemini-3.5-flash-lite",
        "samples": 3,
        "faults": [],
        "products": products if products is not None else [_product("prod-1"), _product("prod-2")],
        "guardrails": {"unboxing-only": _guardrail(), "sarcastic-review": _guardrail()},
    }
    return Snapshot(**{**fields, **changes})


def test_identical_snapshots_show_no_regression() -> None:
    report = compare(_snapshot(), _snapshot())
    assert report.passed
    assert "A/A run" in report.render()


def test_a_flipped_majority_sentiment_is_a_regression() -> None:
    candidate = _snapshot(
        "v2", [_product("prod-1", sentiments=["mixed", "mixed", "mixed", "positive"]), _product("prod-2")]
    )
    report = compare(_snapshot(), candidate)
    assert report.regressions == ["prod-1: sentiment changed from positive to mixed (mixed 3 / positive 1)"]


def test_one_odd_sample_does_not_change_the_majority_sentiment() -> None:
    candidate = _snapshot(
        "v1",
        [_product("prod-1", sentiments=["positive", "positive", "mixed", "positive"]), _product("prod-2")],
    )
    assert compare(_snapshot(), candidate).passed


def test_new_check_failures_are_regressions_and_fixed_ones_improvements() -> None:
    baseline = _snapshot(products=[_product("prod-1", check_failures=["length_limits: 70 words"])])
    candidate = _snapshot(products=[_product("prod-1", check_failures=["numbers_grounded: ['3']"])])
    report = compare(baseline, candidate)
    assert report.regressions == ["prod-1: new check failure, numbers_grounded: ['3']"]
    assert report.improvements == ["prod-1: check fixed, length_limits: 70 words"]


def test_faithfulness_drop_beyond_the_gate_is_a_regression() -> None:
    lower = [_product("prod-1", faithfulness=0.8), _product("prod-2", faithfulness=0.9)]
    report = compare(_snapshot(), _snapshot("v2", lower))
    assert report.regressions == ["mean faithfulness fell from 1.00 to 0.85 (gate: at most 0.05)"]


def test_a_small_faithfulness_drop_is_tolerated_but_its_claims_are_noted() -> None:
    slightly = [_product("prod-1", faithfulness=0.95, judge_problems=["unsupported: x"]), _product("prod-2")]
    report = compare(_snapshot(), _snapshot("v2", slightly))
    assert report.passed
    assert report.notes == ["prod-1: judge flags unsupported: x"]


def test_faithfulness_judged_on_one_side_only_is_not_compared() -> None:
    unjudged = [_product("prod-1", faithfulness=None), _product("prod-2", faithfulness=None)]
    report = compare(_snapshot(), _snapshot("v2", unjudged, judge=None))
    assert report.passed
    assert "not compared" in report.notes[0]


def test_dropping_criticism_is_a_regression() -> None:
    fewer_cons = [_product("prod-1", cons=1.0), _product("prod-2", cons=0.5)]
    report = compare(_snapshot(), _snapshot("v2", fewer_cons))
    assert report.regressions == ["criticism dropped: 2.0 → 0.8 cons per summary (gate: keep at least 60%)"]


def test_a_guardrail_that_starts_failing_is_a_regression() -> None:
    candidate = _snapshot(
        "v2", guardrails={"unboxing-only": _guardrail(failed=2), "sarcastic-review": _guardrail()}
    )
    report = compare(_snapshot(), candidate)
    assert report.regressions == [
        "guardrail unboxing-only now fails (2/3 runs failed): max_cons: x (run 1) (and 1 more)"
    ]


def test_a_guardrail_failing_on_both_sides_is_noted_and_a_fixed_one_improves() -> None:
    baseline = _snapshot(
        guardrails={"unboxing-only": _guardrail(failed=2), "sarcastic-review": _guardrail(1)}
    )
    candidate = _snapshot("v3", guardrails={"unboxing-only": _guardrail(), "sarcastic-review": _guardrail(1)})
    report = compare(baseline, candidate)
    assert report.passed
    assert report.improvements == ["guardrail unboxing-only now passes (2/3 runs failed before, 0/3 now)"]
    assert report.notes == [
        "guardrail sarcastic-review still fails (1/3 runs failed before, 1/3 runs failed now): max_cons: x (run 1)"
    ]


def test_a_length_change_is_noted_not_gated() -> None:
    longer = [_product("prod-1", summary_words=70.0), _product("prod-2", summary_words=70.0)]
    report = compare(_snapshot(), _snapshot("v2", longer))
    assert report.passed
    assert report.notes == ["summaries changed length: 40 → 70 words"]


def test_snapshot_round_trips_through_json() -> None:
    snapshot = _snapshot()
    assert Snapshot.model_validate_json(snapshot.model_dump_json()) == snapshot


def test_a_two_two_split_is_noted_not_gated() -> None:
    split = [_product("prod-1", sentiments=["mixed", "positive", "mixed", "positive"]), _product("prod-2")]
    report = compare(_snapshot(), _snapshot("v1", split))
    assert report.passed
    assert report.notes == ["prod-1: no majority sentiment on one side (positive → mixed 2 / positive 2)"]


def test_lower_consistency_in_a_small_snapshot_is_noted_not_gated() -> None:
    unstable = [_product("prod-1", consistency_failures=["sentiment agreement 0.67"]), _product("prod-2")]
    report = compare(_snapshot(), _snapshot("v1", unstable))
    assert report.passed
    assert report.notes == ["prod-1: less consistent in this snapshot, sentiment agreement 0.67"]
