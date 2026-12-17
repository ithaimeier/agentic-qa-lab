"""One complete exploration: browse, report, verify by replay, write artifacts."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from qa_lab.agent.explorer import Explorer
from qa_lab.agent.models import RunReport
from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.report import write_report
from qa_lab.agent.verify import verify_findings
from qa_lab.browser import BrowserSession
from qa_lab.config import Settings
from qa_lab.llm import ChatModel


def run_dir(settings: Settings, label: str) -> Path:
    return settings.runs_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{label}"


def explore_and_verify(
    settings: Settings,
    agent: ChatModel,
    verifier: ChatModel,
    charter: str,
    faults: tuple[str, ...],
    out_dir: Path,
    persona: str = "tester",
) -> RunReport:
    profile = PERSONAS[persona]
    with BrowserSession(
        settings.base_url, faults, settings.headless, out_dir / "trace.zip", viewport=profile.viewport
    ) as browser:
        report = Explorer(agent, settings.max_steps, profile).run(browser, charter, faults, out_dir)

    def fresh_session() -> BrowserSession:
        return BrowserSession(settings.base_url, faults, headless=True, viewport=profile.viewport)

    verify_findings(report, verifier, fresh_session)
    write_report(report, out_dir)
    return report
