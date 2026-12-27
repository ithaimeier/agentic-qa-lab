"""One complete exploration: browse, report, verify by replay, write artifacts."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from qa_lab.agent.explorer import Explorer
from qa_lab.agent.models import RunReport
from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.report import write_report
from qa_lab.agent.verify import verify_findings
from qa_lab.browser import FAULT_COOKIE, BrowserSession
from qa_lab.config import Settings
from qa_lab.llm import ChatModel
from qa_lab.targets import ConfigError, Target, load_target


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
    target: Target | None = None,
    tried: frozenset[str] = frozenset(),
) -> RunReport:
    app = target or load_target()
    if faults and app.fault_cookie is None:
        raise ConfigError(f"target {app.name} has no seeded faults to switch on")
    profile = PERSONAS[persona]

    def session(headless: bool, trace_path: Path | None = None) -> BrowserSession:
        return BrowserSession(
            settings.url_for(app),
            faults,
            headless,
            trace_path,
            viewport=profile.viewport,
            api_prefix=app.api_prefix,
            fault_cookie=app.fault_cookie or FAULT_COOKIE,
        )

    with session(settings.headless, out_dir / "trace.zip") as browser:
        report = Explorer(agent, settings.max_steps, profile, app).run(
            browser, charter, faults, out_dir, tried
        )

    def fresh_session() -> BrowserSession:
        return session(headless=True)

    verify_findings(report, verifier, fresh_session, app.spec)
    write_report(report, out_dir)
    return report
