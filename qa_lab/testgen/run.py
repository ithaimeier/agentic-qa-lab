"""Generates regression tests for the confirmed findings of one agent run, and reports on them."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from qa_lab.agent.models import Finding, RunReport
from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.verify import replay
from qa_lab.browser import BrowserSession
from qa_lab.heal.evidence import TEST_IDS_JS
from qa_lab.heal.workspace import Workspace
from qa_lab.llm import ChatModel
from qa_lab.targets import DEFAULT_TARGET
from qa_lab.testgen.generator import (
    GENERATED_DIR,
    GeneratedTest,
    RegressionGenerator,
    regression_path,
    write_accepted,
)


def load_run(run: Path) -> RunReport:
    return RunReport.model_validate_json((run / "report.json").read_text())


def page_view(base_url: str, report: RunReport, finding: Finding) -> str:
    """Replays the finding's steps on the build without the bug and describes the page they end on."""
    viewport = PERSONAS[report.persona].viewport
    with BrowserSession(base_url, (), viewport=viewport) as session:
        replay(session, report.actions[: finding.after_action], finding.page)
        page = session.page
        snapshot = page.locator("body").aria_snapshot()
        test_ids = "\n".join(f"- {test_id}" for test_id in page.evaluate(TEST_IDS_JS)) or "(none)"
        return f"URL {page.url}\nAccessibility snapshot:\n{snapshot[:6000]}\nTest ids (test-id: text):\n{test_ids}"


def generate_for_run(
    model: ChatModel, repo: Path, run: Path, base_url: str, only: list[str] | None = None
) -> tuple[list[GeneratedTest], list[str]]:
    """Accepted tests are written to tests/regression/. Returns the results and what was skipped, with why."""
    report = load_run(run)
    findings = [f for f in report.confirmed if not only or f.id in only]
    skipped = [
        f"{f.id}: not confirmed by replay"
        for f in report.findings
        if f not in findings and (not only or f.id in only)
    ]
    if report.target != DEFAULT_TARGET:
        return [], skipped + [
            f"{f.id}: found on target {report.target}; generated tests join this repo's suite, "
            f"which tests {DEFAULT_TARGET}"
            for f in findings
        ]
    if not report.faults:
        # With no build that lacks the bug, half of the check cannot run. Such a test belongs in
        # the suite as xfail(strict=True) until the fix lands, written by a person.
        return [], skipped + [
            f"{f.id}: found on the build as it is, so there is no build without the bug to check against"
            for f in findings
        ]
    faults = ",".join(report.faults)
    taken = {str(path.relative_to(repo)) for path in (repo / GENERATED_DIR).glob("test_*.py")}
    results = []
    with tempfile.TemporaryDirectory(prefix="qa-gentest-") as tmp:
        workspace = Workspace(repo, Path(tmp) / "workspace", base_url)
        for finding in findings:
            path = regression_path(finding.title, taken)
            taken.add(path)
            view = page_view(base_url, report, finding)
            result = RegressionGenerator(model, workspace).generate(
                finding, report.actions, faults, path, view
            )
            print(
                f"[gen-test] {finding.id}: {'accepted' if result.accepted else 'rejected'}", file=sys.stderr
            )
            if result.accepted:
                write_accepted(repo, result, str(run), model.model)
            results.append(result)
    return results, skipped


def render(run: Path, model: str, results: list[GeneratedTest], skipped: list[str]) -> str:
    lines = [
        f"# Regression tests from {run}",
        "",
        f"Model `{model}`. A test is kept only if it passes twice without the bug and fails on a check with it.",
        "",
        "| finding | test | result | attempts |",
        "|---|---|---|---|",
    ]
    for result in results:
        verdict = "✅ kept" if result.accepted else "❌ rejected"
        if result.suspect:
            verdict = "⚠️ no candidate failed with the bug: the finding or the tests missed"
        lines.append(
            f"| {result.finding}: {result.title} | `{result.path}` | {verdict} | {result.attempts} |"
        )
    for result in results:
        if result.notes:
            lines += ["", f"## {result.finding}", "", *[f"- {note}" for note in result.notes]]
        if result.accepted:
            lines += ["", f"```python\n{result.code.rstrip()}\n```"]
    if skipped:
        lines += ["", "Skipped:", *[f"- {reason}" for reason in skipped]]
    return "\n".join(lines) + "\n"


def write_report(out: Path, run: Path, model: str, results: list[GeneratedTest], skipped: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(render(run, model, results, skipped))
    data = {"run": str(run), "model": model, "results": [r.to_dict() for r in results], "skipped": skipped}
    (out / "report.json").write_text(json.dumps(data, indent=2))
