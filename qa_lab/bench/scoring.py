"""Scores of an agent benchmark: how much it finds, weighted by harm, and how often it is right.

Precision counts only findings whose truth is known: a planted bug, or a claim on the list of
known false ones. Findings that match neither are reported next to it, never hidden in it. It
is computed twice, before and after verification, because the difference is what replaying each
finding is worth.
"""

from __future__ import annotations

from dataclasses import dataclass

from qa_lab.bench.agent_bench import AgentBenchResult
from qa_lab.bench.catalog import SEVERITY_WEIGHT, Fault
from qa_lab.bench.matcher import LabelledFinding


@dataclass(frozen=True)
class Precision:
    true: int
    false: int
    unreviewed: int

    @property
    def value(self) -> float | None:
        judged = self.true + self.false
        return self.true / judged if judged else None

    def describe(self) -> str:
        shown = "n/a" if self.value is None else f"{self.value:.0%}"
        return f"{shown} ({self.true} right, {self.false} known false, {self.unreviewed} to review)"


def precision(findings: list[LabelledFinding]) -> Precision:
    labels = [finding.label for finding in findings]
    return Precision(labels.count("seeded"), labels.count("known-false"), labels.count("unreviewed"))


@dataclass(frozen=True)
class Scores:
    recall: float | None  # mean detection rate over the faults that were run
    weighted_recall: float | None  # the same, weighted by severity
    faults_run: int
    reported: Precision  # what the agent claimed
    confirmed: Precision  # what survived the replay


def score(faults: list[Fault], result: AgentBenchResult) -> Scores:
    run = [fault for fault in faults if result.completed(fault.id)]
    rates = {fault.id: result.detection_rate(fault.id) for fault in run}
    weights = {fault.id: SEVERITY_WEIGHT[fault.severity] for fault in run}
    findings = [f for r in result.runs for f in r.findings]
    return Scores(
        recall=sum(rates.values()) / len(run) if run else None,
        weighted_recall=sum(rates[i] * weights[i] for i in rates) / sum(weights.values()) if run else None,
        faults_run=len(run),
        reported=precision(findings),
        confirmed=precision([finding for finding in findings if finding.confirmed]),
    )
