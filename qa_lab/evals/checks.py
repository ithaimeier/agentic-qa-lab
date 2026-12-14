"""Deterministic checks on one AI summary: cheap, exact, and run on every output.

These catch the failures that need no judgement (a broken schema, a timestamp past the
end of the video, a number the reviewer never said) so the LLM judge is only needed
for the semantic question of whether each claim is supported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from pydantic import ValidationError

from qa_lab.evals.schema import ReviewSummary, VideoReview

MAX_SUMMARY_WORDS = 60
MAX_LIST_ITEMS = 5
NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


def parse_summary(raw: dict[str, Any]) -> tuple[ReviewSummary | None, CheckResult]:
    try:
        summary = ReviewSummary.model_validate(raw)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5])
        return None, CheckResult("schema", False, problems)
    return summary, CheckResult("schema", True)


def key_moments_within_video(summary: ReviewSummary, video: VideoReview) -> CheckResult:
    outside = [m.t_seconds for m in summary.key_moments if not 0 <= m.t_seconds <= video.durationSeconds]
    detail = f"times {outside} are outside 0..{video.durationSeconds}s" if outside else ""
    return CheckResult("key_moments_within_video", not outside, detail)


def key_moments_ordered(summary: ReviewSummary) -> CheckResult:
    times = [moment.t_seconds for moment in summary.key_moments]
    ordered = all(a < b for a, b in pairwise(times))
    return CheckResult("key_moments_ordered", ordered, "" if ordered else f"times not increasing: {times}")


def key_moments_on_segments(summary: ReviewSummary, video: VideoReview) -> CheckResult:
    starts = {segment.t for segment in video.transcript}
    stray = [m.t_seconds for m in summary.key_moments if m.t_seconds not in starts]
    return CheckResult(
        "key_moments_on_segments", not stray, f"no transcript segment starts at {stray}" if stray else ""
    )


def length_limits(summary: ReviewSummary) -> CheckResult:
    words = len(summary.summary.split())
    problems = []
    if words > MAX_SUMMARY_WORDS:
        problems.append(f"summary has {words} words (max {MAX_SUMMARY_WORDS})")
    for name, items in (("pros", summary.pros), ("cons", summary.cons)):
        if len(items) > MAX_LIST_ITEMS:
            problems.append(f"{len(items)} {name} (max {MAX_LIST_ITEMS})")
    return CheckResult("length_limits", not problems, "; ".join(problems))


def numbers_grounded(summary: ReviewSummary, video: VideoReview) -> CheckResult:
    """Every number in the output must occur in the transcript: a cheap hallucination tripwire."""
    # Spoken text only: segment timestamps would otherwise "ground" numbers like 35 or 82.
    source = set(NUMBER.findall(" ".join(segment.text for segment in video.transcript)))
    output = " ".join([summary.summary, *summary.pros, *summary.cons])
    ungrounded = sorted(set(NUMBER.findall(output)) - source)
    return CheckResult(
        "numbers_grounded", not ungrounded, f"not in transcript: {ungrounded}" if ungrounded else ""
    )


def run_checks(raw: dict[str, Any], video: VideoReview) -> list[CheckResult]:
    summary, schema_result = parse_summary(raw)
    if summary is None:
        return [schema_result]
    return [
        schema_result,
        key_moments_within_video(summary, video),
        key_moments_ordered(summary),
        key_moments_on_segments(summary, video),
        length_limits(summary),
        numbers_grounded(summary, video),
    ]
