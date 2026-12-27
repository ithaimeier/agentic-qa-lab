"""Renders benchmark results as one Markdown table: fault by detector."""

from __future__ import annotations

from qa_lab.bench.agent_bench import AgentBenchResult
from qa_lab.bench.catalog import Fault
from qa_lab.bench.deterministic import SuiteRun
from qa_lab.bench.scoring import score


def render(
    faults: list[Fault],
    agent: AgentBenchResult | None,
    suite: tuple[SuiteRun, list[SuiteRun]] | None,
) -> str:
    suite_by_fault = {run.fault: run for run in suite[1]} if suite else {}
    header = (
        "| fault | severity | charter | persona |"
        + (" scripted suite |" if suite else "")
        + (" agent |" if agent else "")
    )
    lines = [header, "|" + "---|" * (header.count("|") - 1)]
    for fault in faults:
        personas = {r.persona for r in agent.fault_runs if r.fault == fault.id} if agent else set()
        row = f"| {fault.id} | {fault.severity} | {fault.charter} | {', '.join(sorted(personas)) or fault.persona} |"
        if suite:
            run = suite_by_fault[fault.id]
            row += f" {'caught' if run.caught else 'missed'} |"
        if agent:
            runs = agent.completed(fault.id)
            errors = agent.errors(fault.id)
            row += (
                f" {sum(r.detected for r in runs)}/{len(runs)}"
                + (f" ({errors} errored)" if errors else "")
                + " |"
            )
        lines.append(row)
    lines.append("")
    if suite:
        caught = sum(run.caught for run in suite[1])
        clean = "passes" if not suite[0].caught else f"FAILS on the clean build: {suite[0].failed_tests}"
        lines.append(f"Scripted suite: caught {caught}/{len(suite[1])} faults; clean build {clean}.")
    if agent:
        detected = sum(agent.detection_rate(fault.id) > 0 for fault in faults)
        clean_confirmed = [f.title for run in agent.clean_runs for f in run.findings if f.confirmed]
        clean_errors = sum(run.error is not None for run in agent.clean_runs)
        lines.append(
            f"Agent: detected {detected}/{len(faults)} faults at least once; "
            f"{len(clean_confirmed)} confirmed findings on clean builds"
            + (f" (to triage: {'; '.join(clean_confirmed)})" if clean_confirmed else "")
            + (f"; {clean_errors} clean runs errored" if clean_errors else "")
            + f"; total cost ${agent.total_cost}."
        )
        scores = score(faults, agent)
        if scores.recall is not None and scores.weighted_recall is not None:
            lines += [
                "",
                "| score | value |",
                "|---|---|",
                f"| Recall ({scores.faults_run} faults run) | {scores.recall:.0%} |",
                f"| Recall weighted by severity | {scores.weighted_recall:.0%} |",
                f"| Precision of what the agent reported | {scores.reported.describe()} |",
                f"| Precision after the replay check | {scores.confirmed.describe()} |",
            ]
        review = [
            f"- {f.title} (`{run.run_dir}`, {f.finding_id}, {'confirmed' if f.confirmed else 'not confirmed'})"
            for run in agent.runs
            for f in run.findings
            if f.label == "unreviewed"
        ]
        if review:
            lines += ["", "To review by hand, neither a planted bug nor a known false claim:", "", *review]
        if agent.stopped:
            lines.append(
                f"Stopped early ({agent.stopped}): faults without runs show 0/0. "
                "Run the same command again to resume."
            )
    return "\n".join(lines)
