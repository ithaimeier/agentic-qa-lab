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
You verify bug reports for a web app. You get the product spec, a bug report, the actions that
were replayed in a fresh browser session together with their fresh results, and the final page
state and signals. Answer reproduced=true only when both hold:
1. The fresh evidence shows the behaviour the report describes.
2. That behaviour is a defect: it breaks the spec, or it is an error no user should meet, such
   as a crash or an uncaught exception. The report's own "expected" can be wrong. When the app
   does what the spec says, answer reproduced=false and name the spec line.
Injected markup that the page shows as text was escaped, which is correct. It ran as script only
if a [script-injection] signal says so.
Base the decision only on the evidence given. If the evidence is insufficient to tell, answer
reproduced=false and say what is missing. Order ids and timestamps differ between sessions; ignore that."""


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reproduced: bool
    reason: str


def replay(driver: Driver, actions: list[Action], end_page: str | None = None) -> list[str]:
    """Re-runs the replayable actions; returns a log line per action with its fresh result.

    A live agent takes seconds to think between actions, and an app can use that time: a page
    that navigates after a timer gets there before the agent's next action, but not before a
    replay's. So each action first waits for the page it was recorded on, and the replay ends on
    `end_page`. When a page is not reached the build behaves differently, so later waits are
    skipped and the log shows what happened.
    """
    log: list[str] = []
    in_step = True

    def reach(page: str | None) -> None:
        nonlocal in_step
        if in_step and page is not None and driver.path() != page:
            in_step = driver.wait_for_path(page)

    for action in actions:
        if not action.replayable:
            continue
        if log:  # the first action starts from a blank page
            reach(action.page)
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
    if log:
        reach(end_page)
    return log


def _evidence(finding: Finding, spec: str, replay_log: list[str], snapshot: str, signals: list[str]) -> str:
    return "\n\n".join(
        [
            f"Product spec:\n{spec}",
            f"Bug report: {finding.title}\nExpected: {finding.expected}\nActual: {finding.actual}\n"
            f"Steps given: {'; '.join(finding.steps_to_reproduce)}",
            "Replayed actions and fresh results:\n" + "\n".join(replay_log or ["(none)"]),
            f"Final page:\n{snapshot}",
            "Signals during replay:\n" + ("\n".join(signals) or "(none)"),
        ]
    )


def verify_findings(report: RunReport, model: ChatModel, new_driver: DriverFactory, spec: str) -> RunReport:
    for finding in report.findings:
        with new_driver() as driver:
            log = replay(driver, report.actions[: finding.after_action], finding.page)
            snapshot = driver.snapshot()
            signals = [signal.describe() for signal in driver.new_signals()]
        try:
            verdict, _ = model.structured(
                system=VERIFIER_SYSTEM,
                prompt=_evidence(finding, spec, log, snapshot, signals),
                schema=Verdict,
            )
        except ModelError as error:
            finding.verification, finding.verification_note = "unverified", str(error)
            continue
        finding.verification = "confirmed" if verdict.reproduced else "not-reproduced"
        finding.verification_note = verdict.reason
    return report
