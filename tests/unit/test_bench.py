from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from qa_lab.agent.models import Finding, RunReport, RunStats
from qa_lab.bench.agent_bench import AgentBenchResult, CleanRun, FaultRun
from qa_lab.bench.catalog import load_faults, load_known_false
from qa_lab.bench.matcher import Label, LabelledFinding, MatchResult, ReportMatch, label_findings
from qa_lab.bench.report import render
from qa_lab.bench.scoring import score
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


def _matches(**entries: str | None) -> MatchResult:
    return MatchResult(
        matches=[ReportMatch(finding_id=f, entry_id=entry, reason="r") for f, entry in entries.items()]
    )


def test_findings_are_labelled_from_the_known_entries_only() -> None:
    def reply(prompt: str, schema: type[BaseModel]) -> BaseModel:
        assert "[cart-not-cleared] Planted bug:" in prompt
        assert "[short-name-refused] Rejected claim:" in prompt
        return _matches(F1="cart-not-cleared", F2="short-name-refused", F3="made-up-entry", F9=None)

    fault = load_faults(only=["cart-not-cleared"])[0]
    findings = [_finding(fid) for fid in ("F1", "F2", "F3", "F4")]
    labelled = label_findings(ScriptedModel(structured_reply=reply), fault, load_known_false(), findings)
    assert [(f.finding_id, f.label) for f in labelled] == [
        ("F1", "seeded"),
        ("F2", "known-false"),
        ("F3", "unreviewed"),  # an entry nobody gave it
        ("F4", "unreviewed"),  # left out of the answer
    ]


def test_no_findings_means_no_model_call() -> None:
    fault = load_faults(only=["cart-not-cleared"])[0]
    assert label_findings(ScriptedModel(), fault, load_known_false(), []) == []


def test_every_known_false_claim_names_the_run_it_came_from() -> None:
    root = Path(__file__).parents[2]
    claims = load_known_false()
    assert len({claim.id for claim in claims}) == len(claims)
    for claim in claims:
        assert (root / claim.seen_in / "report.json").is_file()


def _labelled(label: Label, confirmed: bool = True) -> LabelledFinding:
    return LabelledFinding(finding_id="F1", title=f"a {label} finding", confirmed=confirmed, label=label)


def _fault_run(fault: str, detected: bool, *findings: LabelledFinding) -> FaultRun:
    return FaultRun(
        fault=fault,
        repeat=0,
        detected=detected,
        findings=list(findings),
        steps=1,
        cost_usd=0,
        run_dir=f"runs/{fault}",
    )


def test_scores_weigh_severity_and_keep_unreviewed_findings_out_of_precision() -> None:
    faults = load_faults(only=["cart-subtotal-qty3", "quantity-zero-kept", "remove-removes-first"])
    assert [fault.severity for fault in faults] == ["critical", "major", "minor"]
    result = AgentBenchResult(
        fault_runs=[
            _fault_run("cart-subtotal-qty3", True, _labelled("seeded"), _labelled("unreviewed")),
            # Seen but rejected by the replay: not detected, and right before verification only.
            _fault_run("quantity-zero-kept", False, _labelled("seeded", confirmed=False)),
        ],
        clean_runs=[
            CleanRun(
                charter="cart",
                repeat=0,
                findings=[_labelled("known-false", confirmed=False), _labelled("known-false")],
                cost_usd=0,
                run_dir="runs/clean",
            )
        ],
    )
    scores = score(faults, result)
    assert scores.faults_run == 2  # the third was never run, so it is not a miss
    assert scores.recall == 0.5
    assert scores.weighted_recall == pytest.approx(5 / 6)
    assert (scores.reported.true, scores.reported.false, scores.reported.unreviewed) == (2, 2, 1)
    assert (scores.confirmed.true, scores.confirmed.false, scores.confirmed.unreviewed) == (1, 1, 1)

    report = render(faults, result, None)
    assert "| Recall weighted by severity | 83% |" in report
    assert "| Precision after the replay check | 50% (1 right, 1 known false, 1 to review) |" in report
    assert "- a unreviewed finding (`runs/cart-subtotal-qty3`, F1, confirmed)" in report


def test_precision_is_not_claimed_without_judged_findings() -> None:
    faults = load_faults(only=["cart-subtotal-qty3"])
    result = AgentBenchResult(fault_runs=[_fault_run("cart-subtotal-qty3", False)])
    assert score(faults, result).confirmed.value is None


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
        planted = re.search(r"\[([a-z0-9-]+)\] Planted bug", prompt)
        return _matches(F1=planted.group(1) if planted else None)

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
        planted = re.search(r"\[([a-z0-9-]+)\] Planted bug", prompt)
        return _matches(F1=planted.group(1) if planted else None)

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
