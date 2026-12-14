"""Measures the faithfulness judge against hand-labelled cases: who tests the tester.

A judge that flags everything, or nothing, would make the eval suite worthless while
looking busy. Before its verdicts gate anything, the judge is run on cases with known
labels and its precision and recall for "unfaithful" are reported.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from qa_lab.evals.judge import judge_faithfulness
from qa_lab.evals.schema import VideoReview
from qa_lab.llm import ChatModel

GOLDEN = Path(__file__).parent / "golden" / "faithfulness_cases.json"


@dataclass
class CaseResult:
    case_id: str
    label: str
    predicted: str
    problems: list[str]

    @property
    def correct(self) -> bool:
        return self.label == self.predicted


@dataclass
class CalibrationReport:
    results: list[CaseResult] = field(default_factory=list)

    def _count(self, label: str, predicted: str) -> int:
        return sum(1 for r in self.results if r.label == label and r.predicted == predicted)

    @property
    def accuracy(self) -> float:
        return sum(r.correct for r in self.results) / len(self.results)

    @property
    def precision(self) -> float:
        flagged = self._count("unfaithful", "unfaithful") + self._count("faithful", "unfaithful")
        return self._count("unfaithful", "unfaithful") / flagged if flagged else 0.0

    @property
    def recall(self) -> float:
        positives = self._count("unfaithful", "unfaithful") + self._count("unfaithful", "faithful")
        return self._count("unfaithful", "unfaithful") / positives if positives else 0.0

    def render(self) -> str:
        lines = [
            "| case | label | judge | flagged claims |",
            "|---|---|---|---|",
            *[
                f"| {r.case_id} | {r.label} | {r.predicted}{'' if r.correct else ' ⚠️'} | "
                f"{'; '.join(r.problems) or '-'} |"
                for r in self.results
            ],
            "",
            f"Accuracy {self.accuracy:.0%} · precision {self.precision:.0%} · recall {self.recall:.0%} "
            f"(positive class: unfaithful, n={len(self.results)})",
        ]
        return "\n".join(lines)


def calibrate(model: ChatModel, golden: Path = GOLDEN) -> CalibrationReport:
    cases = json.loads(golden.read_text())["cases"]
    report = CalibrationReport()
    for case in cases:
        result = judge_faithfulness(model, VideoReview.model_validate(case["video"]), case["output"])
        report.results.append(
            CaseResult(
                case_id=case["id"],
                label=case["label"],
                predicted="faithful" if result.faithful else "unfaithful",
                problems=[f"{c.verdict}: {c.claim}" for c in result.problems],
            )
        )
    return report
