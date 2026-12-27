from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from pydantic import BaseModel

from qa_lab.agent.models import Action, Finding, RunReport, RunStats
from qa_lab.agent.verify import NO_SCRIPT_RAN, Verdict, replay, verify_findings
from qa_lab.browser import XSS_CANARY, Signal
from qa_lab.llm import ScriptedModel
from tests.unit.fakes import FakeDriver


def _report() -> RunReport:
    actions = [
        Action(index=0, tool="navigate", input={"path": "/cart"}, ok=True, result=""),
        Action(
            index=1,
            tool="click",
            input={"role": "button", "name": "Remove", "nth": None},
            ok=False,
            result="",
        ),
        Action(
            index=2,
            tool="api_request",
            input={"method": "GET", "path": "/api/x", "body_text": None},
            ok=True,
            result="",
        ),
        Action(index=3, tool="navigate", input={"path": "/"}, ok=True, result=""),
    ]
    finding = Finding(
        id="F1",
        title="t",
        severity="minor",
        category="api",
        steps_to_reproduce=["s"],
        expected="e",
        actual="a",
        after_action=3,
    )
    return RunReport(
        charter="api",
        faults=[],
        model="m",
        findings=[finding],
        actions=actions,
        signals=[],
        summary="",
        stats=RunStats(),
    )


def test_replay_skips_failed_actions_and_stops_at_the_finding() -> None:
    driver = FakeDriver(pages={"/": "", "/cart": ""}, api={"GET /api/x": (500, "boom")})
    log = replay(driver, _report().actions[:3])
    assert driver.calls == ["navigate /cart", "api GET /api/x"]
    assert log[-1].endswith("HTTP 500 boom")


def _verify(reproduced: bool) -> Finding:
    driver = FakeDriver(pages={"/": "", "/cart": ""})

    @contextmanager
    def new_driver() -> Iterator[FakeDriver]:
        yield driver

    def reply(prompt: str, schema: type[BaseModel]) -> BaseModel:
        assert "Replayed actions" in prompt
        assert "Product spec:\n- Names have 3 letters." in prompt
        return Verdict(reproduced=reproduced, reason="seen" if reproduced else "not seen")

    report = verify_findings(
        _report(), ScriptedModel(structured_reply=reply), new_driver, "- Names have 3 letters."
    )
    return report.findings[0]


def test_reproduced_finding_is_confirmed() -> None:
    finding = _verify(True)
    assert (finding.verification, finding.verification_note) == ("confirmed", "seen")


def test_unreproduced_finding_is_marked() -> None:
    assert _verify(False).verification == "not-reproduced"


def _on(page: str, tool: str, **args: str) -> Action:
    return Action(index=0, tool=tool, input=args, ok=True, result="", page=page)


PURCHASE = [
    _on("blank", "navigate", path="/checkout"),
    _on("/checkout", "click", role="button", name="Pay"),
    _on("/success", "ui_audit"),
]


def test_replay_waits_for_the_page_an_action_was_recorded_on() -> None:
    driver = FakeDriver(pages={"/checkout": "", "/success": ""})
    driver.delayed_url = "/success"
    replay(driver, PURCHASE)
    assert driver.calls == [
        "navigate /checkout",
        "click button Pay",
        "wait_for_path /success",
        "ui_audit /success",
    ]


def test_replay_ends_on_the_page_the_finding_was_reported_from() -> None:
    driver = FakeDriver(pages={"/checkout": "", "/success": ""})
    driver.delayed_url = "/success"
    replay(driver, PURCHASE[:2], end_page="/success")
    assert driver.url == "/success"


def test_replay_waits_once_for_a_page_that_never_comes() -> None:
    driver = FakeDriver(pages={"/checkout": "", "/success": ""})
    log = replay(driver, [*PURCHASE, PURCHASE[2]], end_page="/success")
    assert driver.calls.count("wait_for_path /success") == 1
    assert len(log) == 4


def _verify_claim(title: str, actual: str, *signals: Signal) -> tuple[Finding, int]:
    """Verifies one claim with a model that believes everything; returns it and the model calls made."""
    driver = FakeDriver(pages={"/": "", "/cart": ""})
    calls = 0

    @contextmanager
    def new_driver() -> Iterator[FakeDriver]:
        for signal in signals:
            driver.emit(signal)
        yield driver

    def reply(prompt: str, schema: type[BaseModel]) -> BaseModel:
        nonlocal calls
        calls += 1
        return Verdict(reproduced=True, reason="looks like it ran")

    report = _report()
    report.findings[0].title, report.findings[0].actual = title, actual
    verify_findings(report, ScriptedModel(structured_reply=reply), new_driver, "")
    return report.findings[0], calls


@pytest.mark.parametrize(
    ("title", "actual"),
    [
        ("Reflected XSS on the confirmation page", "The name is rendered."),
        ("Cross-Site Scripting via the name parameter", "The payload is on the page."),
        ("The name is not escaped", f"The page shows <img onerror=\"console.log('{XSS_CANARY}')\">"),
    ],
)
def test_a_script_claim_without_the_signal_is_rejected_without_a_model(title: str, actual: str) -> None:
    finding, calls = _verify_claim(title, actual, Signal("console-error", "404 for /x", "/success"))
    assert (finding.verification, finding.verification_note) == ("not-reproduced", NO_SCRIPT_RAN)
    assert calls == 0


def test_a_script_claim_with_the_signal_still_needs_the_verifier() -> None:
    signal = Signal("script-injection", "injected markup ran as script", "/success")
    finding, calls = _verify_claim("Reflected XSS", "The payload ran.", signal)
    assert (finding.verification, calls) == ("confirmed", 1)


def test_other_security_claims_do_not_need_the_signal() -> None:
    finding, calls = _verify_claim("Server trusts a client price", "The order total is $0.01.")
    assert (finding.verification, calls) == ("confirmed", 1)
