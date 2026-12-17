from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from qa_lab.agent.models import Finding, RunReport, RunStats
from qa_lab.bench.catalog import load_faults
from qa_lab.bench.matcher import MatchResult, match_fault
from qa_lab.config import Settings
from qa_lab.llm import ModelError, QuotaExhausted, ScriptedModel

SUT_FAULTS = Path(__file__).parents[2] / "sut" / "src" / "lib" / "faults.ts"


def test_catalog_matches_the_faults_the_app_implements() -> None:
    block = SUT_FAULTS.read_text().split("FAULT_IDS = [", 1)[1].split("]", 1)[0]
    in_app = re.findall(r"['\"]([a-z0-9-]+)['\"]", block)
    assert [fault.id for fault in load_faults()] == in_app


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


def _report(charter: str, faults: tuple[str, ...], confirmed: bool) -> RunReport:
    finding = _finding("F1")
    finding.verification = "confirmed" if confirmed else "not-reproduced"
    return RunReport(
        charter=charter,
        faults=list(faults),
        model="scripted",
        findings=[finding],
        actions=[],
        signals=[],
        summary="",
        stats=RunStats(steps=3),
    )


def test_bench_records_a_failed_run_as_an_error_and_resumes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import qa_lab.bench.agent_bench as bench

    calls: list[tuple[str, ...]] = []

    def explore(
        settings: Settings,
        agent: object,
        judge: object,
        charter: str,
        faults: tuple[str, ...],
        out: Path,
        persona: str = "tester",
    ) -> RunReport:
        calls.append(faults)
        if faults == ("quantity-zero-kept",) and len(calls) <= 3:
            raise ModelError("503 UNAVAILABLE")
        return _report(charter, faults, confirmed=bool(faults))

    def match(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return MatchResult(matching_finding_ids=["F1"], reason="same bug")

    monkeypatch.setattr(bench, "explore_and_verify", explore)
    settings = Settings(runs_dir=tmp_path)
    faults = load_faults(only=["cart-subtotal-qty3", "quantity-zero-kept"])
    judge = ScriptedModel(structured_reply=match)

    first = bench.run_agent_bench(settings, ScriptedModel(), judge, faults)
    assert first.detection_rate("cart-subtotal-qty3") == 1.0
    assert first.errors("quantity-zero-kept") == 1 and first.completed("quantity-zero-kept") == []
    assert len(calls) == 3  # two faults and one clean run of the shared charter

    second = bench.run_agent_bench(settings, ScriptedModel(), judge, faults)
    assert calls[3:] == [("quantity-zero-kept",)]  # only the failed run is repeated
    assert second.detection_rate("quantity-zero-kept") == 1.0
    assert second.errors("quantity-zero-kept") == 0


def test_a_used_up_quota_stops_the_bench_and_a_rerun_resumes_where_it_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import qa_lab.bench.agent_bench as bench
    from qa_lab.bench.report import render

    calls: list[tuple[str, ...]] = []
    quota_left = [1]

    def explore(
        settings: Settings,
        agent: object,
        judge: object,
        charter: str,
        faults: tuple[str, ...],
        out: Path,
        persona: str = "tester",
    ) -> RunReport:
        calls.append(faults)
        if not quota_left[0]:
            raise QuotaExhausted("gemini-test: daily quota used up")
        quota_left[0] -= 1
        return _report(charter, faults, confirmed=bool(faults))

    def match(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return MatchResult(matching_finding_ids=["F1"], reason="same bug")

    monkeypatch.setattr(bench, "explore_and_verify", explore)
    settings = Settings(runs_dir=tmp_path)
    faults = load_faults(only=["cart-subtotal-qty3", "quantity-zero-kept"])
    judge = ScriptedModel(structured_reply=match)

    first = bench.run_agent_bench(settings, ScriptedModel(), judge, faults)
    assert first.stopped == "gemini-test: daily quota used up"
    assert len(calls) == 2  # the second run hit the quota and nothing after it was tried
    assert first.detection_rate("cart-subtotal-qty3") == 1.0
    assert first.errors("quantity-zero-kept") == 0  # not run, rather than counted as an error
    assert "Stopped early (gemini-test: daily quota used up)" in render(faults, first, None)

    quota_left[0] = 5
    second = bench.run_agent_bench(settings, ScriptedModel(), judge, faults)
    assert calls[2:] == [("quantity-zero-kept",), ()]  # resumes at the stopped fault, then the clean run
    assert second.stopped is None
    assert second.detection_rate("quantity-zero-kept") == 1.0
