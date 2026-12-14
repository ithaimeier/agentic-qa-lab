from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from qa_lab.agent.models import Finding
from qa_lab.bench.catalog import load_faults
from qa_lab.bench.matcher import MatchResult, match_fault
from qa_lab.llm import ScriptedModel

SUT_FAULTS = Path(__file__).parents[2] / "sut" / "src" / "lib" / "faults.ts"


def test_catalog_matches_the_faults_the_app_implements() -> None:
    block = SUT_FAULTS.read_text().split("FAULT_IDS = [", 1)[1].split("]", 1)[0]
    in_app = re.findall(r"['\"]([a-z0-9-]+)['\"]", block)
    assert [fault.id for fault in load_faults()] == in_app


def test_every_fault_names_a_known_charter() -> None:
    from qa_lab.agent.prompts import CHARTERS

    assert {fault.charter for fault in load_faults()} <= set(CHARTERS)


def _finding(fid: str) -> Finding:
    return Finding(
        id=fid,
        title="t",
        severity="minor",
        category="ui",
        steps_to_reproduce=[],
        expected="e",
        actual="a",
        after_action=0,
    )


def test_matcher_drops_ids_it_was_not_given() -> None:
    def reply(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return MatchResult(matching_finding_ids=["F1", "F9"], reason="r")

    fault = load_faults(only=["cart-not-cleared"])[0]
    result = match_fault(ScriptedModel(structured_reply=reply), fault, [_finding("F1")])
    assert result.matching_finding_ids == ["F1"]


def test_no_findings_means_no_model_call() -> None:
    fault = load_faults(only=["cart-not-cleared"])[0]
    assert match_fault(ScriptedModel(), fault, []).matching_finding_ids == []
