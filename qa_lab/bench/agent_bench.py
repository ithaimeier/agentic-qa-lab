"""Benchmarks the exploring agent on the seeded-fault catalog.

For each fault the agent explores the charter that covers it, with only that fault
switched on, `repeats` times. A fault counts as detected in a run when a *confirmed*
finding (one that reproduced on replay) matches it. Clean-build runs of each charter
measure how often the agent confirms findings where no fault was seeded.

Each finished run is saved next to its artifacts, so an interrupted benchmark resumes
where it stopped: on a rate-limited free tier a full run can take hours. A run that
fails (a model or browser error) is recorded as an error, not as a miss, and is retried
on the next invocation.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ValidationError

from qa_lab.agent.models import RunReport
from qa_lab.agent.session import explore_and_verify
from qa_lab.bench.catalog import Fault
from qa_lab.bench.matcher import match_fault
from qa_lab.config import Settings
from qa_lab.llm import ChatModel, QuotaExhausted


class FaultRun(BaseModel):
    fault: str
    persona: str = "tester"
    repeat: int
    detected: bool
    matched: list[str]
    match_reason: str
    reported: int
    confirmed: int
    steps: int
    cost_usd: float | None
    run_dir: str
    error: str | None = None


class CleanRun(BaseModel):
    charter: str
    persona: str = "tester"
    repeat: int
    confirmed_titles: list[str]
    reported: int
    cost_usd: float | None
    run_dir: str
    error: str | None = None


RESULT_FILE = "bench-result.json"


@dataclass
class AgentBenchResult:
    fault_runs: list[FaultRun] = field(default_factory=list)
    clean_runs: list[CleanRun] = field(default_factory=list)
    # Why the benchmark stopped before its last run, such as a used-up daily quota.
    stopped: str | None = None

    def completed(self, fault_id: str) -> list[FaultRun]:
        return [r for r in self.fault_runs if r.fault == fault_id and r.error is None]

    def errors(self, fault_id: str) -> int:
        return sum(1 for r in self.fault_runs if r.fault == fault_id and r.error is not None)

    def detection_rate(self, fault_id: str) -> float:
        runs = self.completed(fault_id)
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
        persona=report.persona,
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


def _cached[Run: (FaultRun, CleanRun)](out: Path, kind: type[Run]) -> Run | None:
    path = out / RESULT_FILE
    if not path.exists():
        return None
    try:
        return kind.model_validate_json(path.read_text())
    except ValidationError:
        return None


def _record[Run: (FaultRun, CleanRun)](out: Path, run: Run) -> Run:
    if run.error is None:
        out.mkdir(parents=True, exist_ok=True)
        (out / RESULT_FILE).write_text(run.model_dump_json(indent=1))
    outcome = run.error or ("detected" if isinstance(run, FaultRun) and run.detected else "done")
    print(f"[bench] {out.name}: {outcome}", file=sys.stderr, flush=True)
    return run


def _attempt[Run: (FaultRun, CleanRun)](
    out: Path, kind: type[Run], resume: bool, run: Callable[[], Run], failed: Callable[[str], Run]
) -> Run:
    if resume and (cached := _cached(out, kind)) is not None:
        return cached
    try:
        return _record(out, run())
    except QuotaExhausted:
        raise  # every later run would fail the same way: stop the benchmark instead
    except Exception as error:  # one failed run must not cost the results of the others
        return _record(out, failed(f"{type(error).__name__}: {str(error)[:200]}"))


def _fault_attempt(
    settings: Settings,
    agent: ChatModel,
    judge: ChatModel,
    fault: Fault,
    who: str,
    repeat: int,
    out: Path,
    resume: bool,
) -> FaultRun:
    def run() -> FaultRun:
        report = explore_and_verify(settings, agent, judge, fault.charter, (fault.id,), out, who)
        return _fault_run(report, fault, judge, repeat, out)

    def failed(error: str) -> FaultRun:
        return FaultRun(
            fault=fault.id,
            persona=who,
            repeat=repeat,
            detected=False,
            matched=[],
            match_reason="",
            reported=0,
            confirmed=0,
            steps=0,
            cost_usd=None,
            run_dir=str(out),
            error=error,
        )

    return _attempt(out, FaultRun, resume, run, failed)


def _clean_attempt(
    settings: Settings,
    agent: ChatModel,
    judge: ChatModel,
    charter: str,
    who: str,
    repeat: int,
    out: Path,
    resume: bool,
) -> CleanRun:
    def run() -> CleanRun:
        report = explore_and_verify(settings, agent, judge, charter, (), out, who)
        return CleanRun(
            charter=charter,
            persona=who,
            repeat=repeat,
            confirmed_titles=[f.title for f in report.confirmed],
            reported=len(report.findings),
            cost_usd=report.stats.cost_usd,
            run_dir=str(out),
        )

    def failed(error: str) -> CleanRun:
        return CleanRun(
            charter=charter,
            persona=who,
            repeat=repeat,
            confirmed_titles=[],
            reported=0,
            cost_usd=None,
            run_dir=str(out),
            error=error,
        )

    return _attempt(out, CleanRun, resume, run, failed)


def run_agent_bench(
    settings: Settings,
    agent: ChatModel,
    judge: ChatModel,
    faults: list[Fault],
    repeats: int = 1,
    clean_baseline: bool = True,
    resume: bool = True,
    persona: str | None = None,
) -> AgentBenchResult:
    """`persona` overrides each fault's own persona, to compare personas on the same faults.

    A used-up quota ends the benchmark early with the runs so far; running it again resumes.
    """
    result = AgentBenchResult()
    try:
        _run_all(settings, agent, judge, faults, repeats, clean_baseline, resume, persona, result)
    except QuotaExhausted as error:
        result.stopped = str(error)
    return result


def _run_all(
    settings: Settings,
    agent: ChatModel,
    judge: ChatModel,
    faults: list[Fault],
    repeats: int,
    clean_baseline: bool,
    resume: bool,
    persona: str | None,
    result: AgentBenchResult,
) -> None:
    root = settings.runs_dir / "bench"
    for fault in faults:
        who = persona or fault.persona
        label = fault.id if who == fault.persona else f"{fault.id}-as-{who}"
        for repeat in range(repeats):
            out = root / f"{label}-{repeat}"
            result.fault_runs.append(_fault_attempt(settings, agent, judge, fault, who, repeat, out, resume))
    if clean_baseline:
        own = {fault.charter: fault.persona for fault in faults}
        for charter in sorted(own):
            who = persona or own[charter]
            label = f"clean-{charter}" if who == own[charter] else f"clean-{charter}-as-{who}"
            for repeat in range(repeats):
                out = root / f"{label}-{repeat}"
                result.clean_runs.append(
                    _clean_attempt(settings, agent, judge, charter, who, repeat, out, resume)
                )
