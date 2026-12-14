from __future__ import annotations

import json

from pydantic import BaseModel

from qa_lab.evals.calibrate import GOLDEN, CalibrationReport, CaseResult, calibrate
from qa_lab.evals.judge import ClaimVerdict, Judgement
from qa_lab.llm import ScriptedModel

CASES = json.loads(GOLDEN.read_text())["cases"]


def test_every_unfaithful_case_differs_from_its_reference() -> None:
    references = {c["product_id"]: c["output"] for c in CASES if c["id"].startswith("ref-")}
    for case in CASES:
        if case["label"] == "unfaithful":
            assert case["output"] != references[case["product_id"]], case["id"]


def test_metrics_treat_unfaithful_as_the_positive_class() -> None:
    report = CalibrationReport(
        [
            CaseResult("a", "unfaithful", "unfaithful", []),
            CaseResult("b", "unfaithful", "faithful", []),
            CaseResult("c", "faithful", "unfaithful", []),
            CaseResult("d", "faithful", "faithful", []),
        ]
    )
    assert (report.accuracy, report.precision, report.recall) == (0.5, 0.5, 0.5)


def test_a_judge_that_flags_nothing_has_zero_recall() -> None:
    def everything_supported(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return Judgement(claims=[ClaimVerdict(claim="x", verdict="supported", evidence="q")])

    report = calibrate(ScriptedModel(structured_reply=everything_supported))
    assert report.recall == 0.0
    assert report.accuracy == sum(c["label"] == "faithful" for c in CASES) / len(CASES)
