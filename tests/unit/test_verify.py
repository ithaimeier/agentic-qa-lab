from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import BaseModel

from qa_lab.agent.models import Action, Finding, RunReport, RunStats
from qa_lab.agent.verify import Verdict, replay, verify_findings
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
        return Verdict(reproduced=reproduced, reason="seen" if reproduced else "not seen")

    report = verify_findings(_report(), ScriptedModel(structured_reply=reply), new_driver)
    return report.findings[0]


def test_reproduced_finding_is_confirmed() -> None:
    finding = _verify(True)
    assert (finding.verification, finding.verification_note) == ("confirmed", "seen")


def test_unreproduced_finding_is_marked() -> None:
    assert _verify(False).verification == "not-reproduced"
