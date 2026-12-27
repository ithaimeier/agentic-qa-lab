"""Writes a run report as JSON (for tooling) and Markdown (for people)."""

from __future__ import annotations

from pathlib import Path

from qa_lab.agent.models import RunReport
from qa_lab.htsm import render_coverage

ICON = {"confirmed": "✅ confirmed", "not-reproduced": "❌ not reproduced", "unverified": "❔ unverified"}


def render_markdown(report: RunReport) -> str:
    stats = report.stats
    cost = f"${stats.cost_usd:.2f}" if stats.cost_usd is not None else "n/a"
    lines = [
        f"# Exploration run: {report.charter}"
        + (f" ({report.persona} persona)" if report.persona != "tester" else ""),
        "",
        f"- Model: `{report.model}`  ",
        f"- Seeded faults: {', '.join(report.faults) or 'none (clean build)'}  ",
        f"- Steps: {stats.steps}, stopped: {stats.stopped_because}  ",
        f"- Tokens: {stats.input_tokens:,} in, {stats.output_tokens:,} out, "
        f"{stats.cache_read_tokens:,} cache reads; cost {cost}; {stats.duration_s}s",
        "",
        f"## Findings ({len(report.confirmed)} confirmed of {len(report.findings)} reported)",
        "",
    ]
    for finding in report.findings:
        lines += [
            f"### {finding.id}: {finding.title}",
            "",
            f"{ICON[finding.verification]} · {finding.severity} · {finding.category}",
            "",
            "Steps:",
            *[f"{n}. {step}" for n, step in enumerate(finding.steps_to_reproduce, 1)],
            "",
            f"- Expected: {finding.expected}",
            f"- Actual: {finding.actual}",
            f"- Verifier: {finding.verification_note or '-'}",
            *([f"- Signals: {'; '.join(finding.signals)}"] if finding.signals else []),
            "",
        ]
    lines += render_coverage(report.coverage)
    lines += ["## Agent summary", "", report.summary or "(none)", ""]
    return "\n".join(lines)


def write_report(report: RunReport, artifacts_dir: Path) -> Path:
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    (artifacts_dir / "report.json").write_text(report.model_dump_json(indent=2))
    path = artifacts_dir / "report.md"
    path.write_text(render_markdown(report))
    return path
