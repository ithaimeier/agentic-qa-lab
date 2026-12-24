from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from qa_lab.evals.calibrate import GOLDEN
from qa_lab.evals.checks import run_checks, spelled_numbers
from qa_lab.evals.schema import VideoReview

CASES = {case["id"]: case for case in json.loads(GOLDEN.read_text())["cases"]}


def _reference(n: int) -> tuple[dict[str, Any], VideoReview]:
    case = CASES[f"ref-{n}"]
    output = {"product_id": case["product_id"], "model": "offline-reference", **copy.deepcopy(case["output"])}
    return output, VideoReview.model_validate(case["video"])


def _failed(output: dict[str, Any], video: VideoReview) -> set[str]:
    return {check.name for check in run_checks(output, video) if not check.passed}


@pytest.mark.parametrize("n", range(1, 7))
def test_reference_summaries_pass_every_check(n: int) -> None:
    assert _failed(*_reference(n)) == set()


def test_invented_number_is_caught() -> None:
    output, video = _reference(1)
    output["pros"].append("3-year warranty included")
    assert _failed(output, video) == {"numbers_grounded"}


def test_timestamp_after_the_video_is_caught() -> None:
    output, video = _reference(2)
    output["key_moments"][-1]["t_seconds"] = video.durationSeconds + 95
    assert {"key_moments_within_video", "key_moments_on_segments"} <= _failed(output, video)


def test_unordered_moments_are_caught() -> None:
    output, video = _reference(3)
    output["key_moments"].reverse()
    assert "key_moments_ordered" in _failed(output, video)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda o: o.update(sentiment="Positive"),
        lambda o: o.update(key_moments=[{"time": "35s", "label": "x"}]),
        lambda o: o.pop("cons"),
        lambda o: o.update(extra_field=1),
    ],
    ids=["capitalised-sentiment", "renamed-field", "missing-field", "unexpected-field"],
)
def test_schema_drift_is_caught(mutate: Any) -> None:
    output, video = _reference(4)
    mutate(output)
    results = run_checks(output, video)
    assert [(r.name, r.passed) for r in results] == [("schema", False)]


def test_overlong_lists_are_caught() -> None:
    output, video = _reference(5)
    output["cons"] = [f"con {n}" for n in range(6)]
    assert "length_limits" in _failed(output, video)


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("At two hundred fifty dollars it's a good watch", {"250"}),
        ("For ninety-nine dollars, I'd recommend them", {"99"}),
        ("between four and five hours", {"4", "5"}),
        ("four or five", {"4", "5"}),
        ("twenty one days", {"21"}),
        ("one thousand two hundred reviews", {"1200"}),
        ("two hundred and fifty", {"250"}),
        ("fifty fifty", {"50"}),
        ("no numbers here", set()),
    ],
)
def test_spelled_numbers(text: str, numbers: set[str]) -> None:
    assert spelled_numbers(text) == numbers


def test_a_spelled_out_price_written_in_digits_is_grounded() -> None:
    output, video = _reference(2)
    output["pros"].append("Good watch at $250")
    assert _failed(output, video) == set()
