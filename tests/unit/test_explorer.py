from __future__ import annotations

from pathlib import Path

from qa_lab.agent.explorer import MAX_LATE_REPORTS, Explorer
from qa_lab.agent.prompts import BUDGET_EXHAUSTED
from qa_lab.browser import Signal
from qa_lab.llm import ScriptedModel, ToolCall
from tests.unit.fakes import FakeDriver

FINDING = {
    "title": "Cart total ignores the third unit",
    "severity": "major",
    "category": "calculation",
    "steps_to_reproduce": ["Add headphones 3 times", "Open the cart"],
    "expected": "$299.97",
    "actual": "$199.98",
}


def _tool_results(model: ScriptedModel, request: int) -> list[dict]:
    return model.requests[request][-1]["content"]


def test_runs_tools_records_actions_and_findings(tmp_path: Path) -> None:
    driver = FakeDriver(pages={"/": "home", "/cart": "cart"})
    model = ScriptedModel(
        [
            [ToolCall("1", "snapshot", {})],
            [ToolCall("2", "navigate", {"path": "/cart"}), ToolCall("3", "report_finding", FINDING)],
            [ToolCall("4", "finish", {"summary": "covered the cart"})],
        ]
    )

    report = Explorer(model, max_steps=10).run(driver, "cart", ("cart-subtotal-qty3",), tmp_path)

    assert report.stats.stopped_because == "finished"
    assert report.summary == "covered the cart"
    assert [a.tool for a in report.actions] == ["navigate"]
    assert len(report.findings) == 1
    finding = report.findings[0]
    assert finding.id == "F1" and finding.after_action == 1 and finding.verification == "unverified"
    assert driver.screenshots == [tmp_path / "screenshots" / "F1.png"]
    assert (tmp_path / "transcript.json").exists()
    # Both calls of one turn are answered in a single user message, in order.
    results = _tool_results(model, 2)
    assert [r["tool_use_id"] for r in results] == ["2", "3"]


def test_history_is_append_only(tmp_path: Path) -> None:
    model = ScriptedModel([[ToolCall("1", "snapshot", {})], [ToolCall("2", "snapshot", {})]])
    Explorer(model, max_steps=5).run(FakeDriver(), "cart", (), tmp_path)
    first, second = model.requests[1], model.requests[2]
    assert second[: len(first)] == first


def test_failed_action_is_returned_as_an_error_result(tmp_path: Path) -> None:
    model = ScriptedModel([[ToolCall("1", "navigate", {"path": "/missing"})]])
    report = Explorer(model, max_steps=5).run(FakeDriver(), "cart", (), tmp_path)
    result = _tool_results(model, 1)[0]
    assert result["is_error"] is True
    assert "no page /missing" in result["content"]
    assert report.actions[0].ok is False


def test_invalid_finding_input_is_rejected_not_crashing(tmp_path: Path) -> None:
    bad = {**FINDING, "severity": "catastrophic"}
    model = ScriptedModel([[ToolCall("1", "report_finding", bad)]])
    report = Explorer(model, max_steps=5).run(FakeDriver(), "cart", (), tmp_path)
    assert report.findings == []
    assert _tool_results(model, 1)[0]["is_error"] is True


def test_signals_are_attached_to_the_next_tool_result(tmp_path: Path) -> None:
    driver = FakeDriver()
    driver.emit(Signal("page-error", "TypeError: boom", "/products/prod-5"))
    model = ScriptedModel([[ToolCall("1", "snapshot", {})]])
    report = Explorer(model, max_steps=5).run(driver, "product-pages", (), tmp_path)
    assert "TypeError: boom" in _tool_results(model, 1)[0]["content"]
    assert report.signals == ["[page-error] TypeError: boom (at /products/prod-5)"]


def test_step_budget_stops_the_run(tmp_path: Path) -> None:
    turns = [[ToolCall(str(n), "snapshot", {})] for n in range(10)]
    model = ScriptedModel(turns)
    report = Explorer(model, max_steps=2).run(FakeDriver(), "cart", (), tmp_path)
    assert report.stats.steps == 2
    assert report.stats.stopped_because == "step budget exhausted"
    # Turn 3 is told the budget is spent; turn 4 ignores that and the run stops.
    assert _tool_results(model, 3)[0]["content"] == BUDGET_EXHAUSTED
    assert len(model.requests) == 4


def test_finish_is_allowed_after_the_budget(tmp_path: Path) -> None:
    model = ScriptedModel([[ToolCall("1", "snapshot", {})], [ToolCall("2", "finish", {"summary": "done"})]])
    report = Explorer(model, max_steps=1).run(FakeDriver(), "cart", (), tmp_path)
    assert report.stats.stopped_because == "finished"


def test_reporting_does_not_use_the_step_budget(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            [ToolCall("1", "snapshot", {})],
            [ToolCall("2", "report_finding", FINDING)],
            [ToolCall("3", "snapshot", {})],
            [ToolCall("4", "finish", {"summary": "done"})],
        ]
    )
    report = Explorer(model, max_steps=2).run(FakeDriver(), "cart", (), tmp_path)
    assert _tool_results(model, 3)[0]["is_error"] is False  # the second snapshot still fits the budget
    assert report.stats.steps == 2
    assert len(report.findings) == 1
    assert report.stats.stopped_because == "finished"


def test_a_bug_seen_on_the_last_step_can_still_be_reported(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            [ToolCall("1", "snapshot", {})],
            [ToolCall("2", "report_finding", FINDING)],
            [ToolCall("3", "finish", {"summary": "done"})],
        ]
    )
    report = Explorer(model, max_steps=1).run(FakeDriver(), "cart", (), tmp_path)
    assert len(report.findings) == 1
    assert report.stats.stopped_because == "finished"


def test_late_reports_are_capped(tmp_path: Path) -> None:
    reports = [[ToolCall(str(n), "report_finding", {**FINDING, "title": f"Bug {n}"})] for n in range(8)]
    model = ScriptedModel([[ToolCall("s", "snapshot", {})], *reports])
    report = Explorer(model, max_steps=1).run(FakeDriver(), "cart", (), tmp_path)
    assert len(report.findings) == MAX_LATE_REPORTS
    assert report.stats.stopped_because == "step budget exhausted"


def test_results_warn_when_few_steps_are_left(tmp_path: Path) -> None:
    turns = [[ToolCall(str(n), "snapshot", {})] for n in range(3)]
    model = ScriptedModel([*turns, [ToolCall("f", "finish", {"summary": "done"})]])
    Explorer(model, max_steps=7).run(FakeDriver(), "cart", (), tmp_path)
    contents = [_tool_results(model, n)[0]["content"] for n in (1, 2, 3)]
    assert "exploration steps left" not in contents[0]  # 6 left
    assert "[5 exploration steps left" in contents[1]
    assert "[4 exploration steps left" in contents[2]
