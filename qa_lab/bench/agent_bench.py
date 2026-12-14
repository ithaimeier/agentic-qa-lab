"""Benchmarks the exploring agent on the seeded-fault catalog.

For each fault the agent explores the charter that covers it, with only that fault
switched on, `repeats` times. A fault counts as detected in a run when a *confirmed*
finding (one that reproduced on replay) matches it. Clean-build runs of each charter
measure how often the agent confirms findings where no fault was seeded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from qa_lab.agent.models import RunReport
from qa_lab.agent.session import explore_and_verify
from qa_lab.bench.catalog import Fault
from qa_lab.bench.matcher import match_fault
from qa_lab.config import Settings
from qa_lab.llm import ChatModel


class FaultRun(BaseModel):
    fault: str
    repeat: int
    detected: bool
    matched: list[str]
    match_reason: str
    reported: int
    confirmed: int
    steps: int
    cost_usd: float | None
    run_dir: str


class CleanRun(BaseModel):
    charter: str
    repeat: int
    confirmed_titles: list[str]
    reported: int
    cost_usd: float | None
    run_dir: str


@dataclass
class AgentBenchResult:
    fault_runs: list[FaultRun] = field(default_factory=list)
    clean_runs: list[CleanRun] = field(default_factory=list)

    def detection_rate(self, fault_id: str) -> float:
        runs = [r for r in self.fault_runs if r.fault == fault_id]
        return sum(r.detected for r in runs) / len(runs) if runs else 0.0

    @property
    def total_cost(self) -> float:
        costs = [r.cost_usd for r in self.fault_runs if r.cost_usd is not None]
        costs += [r.cost_usd for r in self.clean_runs if r.cost_usd is not None]
        return round(sum(costs), 2)


def _fault_run(report: RunReport, fault: Fault, matcher: ChatModel, repeat: int, out: Path) -> FaultRun:
    match = match_fault(matcher, fault, report.confirmed)
    return FaultRun(
        fault=fault.id,
        repeat=repeat,
        detected=bool(match.matching_finding_ids),
        matched=match.matching_finding_ids,
        match_reason=match.reason,
        reported=len(report.findings),
        confirmed=len(report.confirmed),
        steps=report.stats.steps,
        cost_usd=report.stats.cost_usd,
        run_dir=str(out),
    )


def run_agent_bench(
    settings: Settings,
    agent: ChatModel,
    judge: ChatModel,
    faults: list[Fault],
    repeats: int = 1,
    clean_baseline: bool = True,
) -> AgentBenchResult:
    result = AgentBenchResult()
    root = settings.runs_dir / "bench"
    for fault in faults:
        for repeat in range(repeats):
            out = root / f"{fault.id}-{repeat}"
            report = explore_and_verify(settings, agent, judge, fault.charter, (fault.id,), out)
            result.fault_runs.append(_fault_run(report, fault, judge, repeat, out))
    if clean_baseline:
        for charter in sorted({fault.charter for fault in faults}):
            for repeat in range(repeats):
                out = root / f"clean-{charter}-{repeat}"
                report = explore_and_verify(settings, agent, judge, charter, (), out)
                result.clean_runs.append(
                    CleanRun(
                        charter=charter,
                        repeat=repeat,
                        confirmed_titles=[f.title for f in report.confirmed],
                        reported=len(report.findings),
                        cost_usd=report.stats.cost_usd,
                        run_dir=str(out),
                    )
                )
    return result
