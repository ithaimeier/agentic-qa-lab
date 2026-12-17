"""Confirms findings by replaying them, so the report only claims bugs that reproduce.

An LLM agent can misread a page or report something it never saw. Each finding is
therefore replayed in a fresh browser session from the recorded action log, with no
model in the loop, and a separate verifier call compares the fresh observation with the
claim. Findings that do not reproduce stay in the report, marked as such.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager

from pydantic import BaseModel, ConfigDict

from qa_lab.agent.models import Action, Finding, RunReport
from qa_lab.agent.tools import Driver
from qa_lab.browser import ActionError
from qa_lab.llm import ChatModel, ModelError

DriverFactory = Callable[[], AbstractContextManager[Driver]]

VERIFIER_SYSTEM = """\
You verify bug reports for a web shop. You get a bug report, the actions that were replayed
in a fresh browser session together with their fresh results, and the final page state and
signals. Decide whether this fresh evidence shows the reported bug. Base the decision only
on the evidence given. If the evidence is insufficient to tell, answer reproduced=false and
say what is missing. Order ids and timestamps differ between sessions; ignore that."""


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reproduced: bool
    reason: str


def replay(driver: Driver, actions: list[Action]) -> list[str]:
    """Re-runs the replayable actions; returns a log line per action with its fresh result."""
    log = []
    for action in actions:
        if not action.replayable:
            continue
        args = action.input
        try:
            match action.tool:
                case "navigate":
                    driver.navigate(args["path"])
                    result = "ok"
                case "go_back":
                    driver.go_back()
                    result = "ok"
                case "click":
                    driver.click(args["role"], args["name"], nth=args.get("nth"))
                    result = "ok"
                case "fill":
                    driver.fill(args["label"], args["value"])
                    result = "ok"
                case "press":
                    driver.press(args["key"])
                    result = "ok"
                case "api_request":
                    status, body = driver.api_request(args["method"], args["path"], args.get("body_text"))
                    result = f"HTTP {status} {body[:600]}"
                case "ui_audit":
                    result = driver.ui_audit()
                case _:
                    result = "skipped"
        except ActionError as error:
            result = f"failed: {error}"
        log.append(f"{action.tool}({args}) -> {result}")
    return log


def _evidence(finding: Finding, replay_log: list[str], snapshot: str, signals: list[str]) -> str:
    return "\n\n".join(
        [
            f"Bug report: {finding.title}\nExpected: {finding.expected}\nActual: {finding.actual}\n"
            f"Steps given: {'; '.join(finding.steps_to_reproduce)}",
            "Replayed actions and fresh results:\n" + "\n".join(replay_log or ["(none)"]),
            f"Final page:\n{snapshot}",
            "Signals during replay:\n" + ("\n".join(signals) or "(none)"),
        ]
    )


def verify_findings(report: RunReport, model: ChatModel, new_driver: DriverFactory) -> RunReport:
    for finding in report.findings:
        with new_driver() as driver:
            log = replay(driver, report.actions[: finding.after_action])
            snapshot = driver.snapshot()
            signals = [signal.describe() for signal in driver.new_signals()]
        try:
            verdict, _ = model.structured(
                system=VERIFIER_SYSTEM, prompt=_evidence(finding, log, snapshot, signals), schema=Verdict
            )
        except ModelError as error:
            finding.verification, finding.verification_note = "unverified", str(error)
            continue
        finding.verification = "confirmed" if verdict.reproduced else "not-reproduced"
        finding.verification_note = verdict.reason
    return report
