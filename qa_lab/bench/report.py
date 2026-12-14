"""Renders benchmark results as one Markdown table: fault by detector."""

from __future__ import annotations

from qa_lab.bench.agent_bench import AgentBenchResult
from qa_lab.bench.catalog import Fault
from qa_lab.bench.deterministic import SuiteRun


def render(
    faults: list[Fault],
    agent: AgentBenchResult | None,
    suite: tuple[SuiteRun, list[SuiteRun]] | None,
) -> str:
    suite_by_fault = {run.fault: run for run in suite[1]} if suite else {}
    header = "| fault | charter |" + (" scripted suite |" if suite else "") + (" agent |" if agent else "")
    lines = [header, "|" + "---|" * (header.count("|") - 1)]
    for fault in faults:
        row = f"| {fault.id} | {fault.charter} |"
        if suite:
            run = suite_by_fault[fault.id]
            row += f" {'caught' if run.caught else 'missed'} |"
        if agent:
            runs = [r for r in agent.fault_runs if r.fault == fault.id]
            row += f" {sum(r.detected for r in runs)}/{len(runs)} |"
        lines.append(row)
    lines.append("")
    if suite:
        caught = sum(run.caught for run in suite[1])
        clean = "passes" if not suite[0].caught else f"FAILS on the clean build: {suite[0].failed_tests}"
        lines.append(f"Scripted suite: caught {caught}/{len(suite[1])} faults; clean build {clean}.")
    if agent:
        detected = sum(agent.detection_rate(fault.id) > 0 for fault in faults)
        clean_confirmed = [title for run in agent.clean_runs for title in run.confirmed_titles]
        lines.append(
            f"Agent: detected {detected}/{len(faults)} faults at least once; "
            f"{len(clean_confirmed)} confirmed findings on clean builds"
            + (f" (to triage: {'; '.join(clean_confirmed)})" if clean_confirmed else "")
            + f"; total cost ${agent.total_cost}."
        )
    return "\n".join(lines)
