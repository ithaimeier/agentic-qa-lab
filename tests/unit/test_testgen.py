"""The regression-test generator offline: a scripted model and a fake runner that plays each candidate."""

from __future__ import annotations

from pathlib import Path

import pytest

from qa_lab.agent.models import Action, Finding, RunReport, RunStats
from qa_lab.heal.evidence import Failure
from qa_lab.heal.workspace import SuiteResult
from qa_lab.llm import ScriptedModel
from qa_lab.testgen.generator import (
    PAGE_OBJECTS,
    STYLE_EXAMPLE,
    GeneratedTest,
    RegressionGenerator,
    Rejected,
    extract_code,
    regression_path,
    ruff_tidy,
    static_problems,
    write_accepted,
)
from qa_lab.testgen.run import generate_for_run

FAULT = "cart-subtotal-qty3"
PATH = "tests/regression/test_line_total.py"

FINDING = Finding(
    id="F1",
    title="Line total ignores the third unit",
    severity="major",
    category="calculation",
    steps_to_reproduce=["Add Wireless Headphones to the cart", "Raise its quantity to 3"],
    expected="Line total $299.97",
    actual="Line total $199.98",
    after_action=3,
    verification="confirmed",
    verification_note="The replay showed $199.98 for 3 units.",
)
ACTIONS = [
    Action(index=1, tool="navigate", input={"path": "/cart"}, ok=True, result="Cart page"),
    Action(index=2, tool="snapshot", input={}, ok=True, result="- heading 'Cart'"),
    Action(index=3, tool="click", input={"role": "button", "name": "Increase"}, ok=True, result="qty 3"),
    Action(
        index=4, tool="click", input={"role": "button", "name": "Remove"}, ok=True, result="after the report"
    ),
]


def _candidate(
    marker: str = "", body: str = 'expect(page.get_by_test_id("line-total")).to_have_text("$299.97")'
) -> str:
    return f'''```python
from playwright.sync_api import Page, expect


def test_line_total_is_price_times_quantity(page: Page) -> None:
    """The line total is the price times the quantity."""
    page.goto("/cart")  # {marker}
    {body}
```'''


def _failure(error_type: str) -> SuiteResult:
    failure = Failure(PATH, error_type, f"{error_type}: boom", [], url="http://shop/cart")
    failure.page_snapshot, failure.page_test_ids = '- button "Increase quantity"', ["line-total: $299.97"]
    return SuiteResult(failed=[PATH], failures=[failure])


class FakeRunner:
    """Plays a candidate by the marker in its source: how it behaves with and without the bug."""

    def __init__(self) -> None:
        self.files = {PAGE_OBJECTS: "class CartPage: ...\n", STYLE_EXAMPLE: "def test_purchase(page): ...\n"}
        self.runs: list[str] = []
        self.clean_runs = 0

    def read(self, path: str) -> str:
        return self.files[path]

    def write(self, path: str, text: str) -> None:
        self.files[path] = text

    def run(self, nodeids: list[str] | None = None, faults: str | None = None) -> SuiteResult:
        code = self.files[(nodeids or [PATH])[0]]
        self.runs.append(faults or "clean")
        if "collect-error" in code:
            raise RuntimeError("pytest could not run (exit 2): ImportError: cannot import name 'CartLine'")
        if not faults:
            self.clean_runs += 1
            if "asserts-the-bug" in code or ("flaky" in code and self.clean_runs > 1):
                return _failure("AssertionError")
            if "wrong-locator" in code:
                return _failure("TimeoutError")
            return SuiteResult(failed=[])
        if "ignores-the-bug" in code:
            return SuiteResult(failed=[])
        return _failure("TimeoutError" if "times-out" in code else "AssertionError")


def _no_tidy(code: str, path: str) -> tuple[str, list[str]]:
    return code, []


def _generate(
    *answers: str, runner: FakeRunner | None = None
) -> tuple[GeneratedTest, ScriptedModel, FakeRunner]:
    queue = list(answers)
    model = ScriptedModel(text_reply=lambda prompt: queue.pop(0))
    runner = runner or FakeRunner()
    result = RegressionGenerator(model, runner, tidy=_no_tidy).generate(
        FINDING, ACTIONS, FAULT, PATH, "PAGE-VIEW"
    )
    return result, model, runner


def test_a_test_that_passes_without_the_bug_and_fails_on_a_check_with_it_is_kept() -> None:
    result, _, runner = _generate(_candidate())

    assert result.accepted and result.attempts == 1
    assert runner.runs == ["clean", FAULT, "clean"]  # without, with, and without again for flakiness
    assert "def test_line_total_is_price_times_quantity" in runner.files[PATH]


@pytest.mark.parametrize(
    ("marker", "told"),
    [
        ("asserts-the-bug", "fails a check on the build without the bug"),
        ("wrong-locator", "errors on the build without the bug"),
        ("ignores-the-bug", "passes with the bug present"),
        ("times-out", "fails on an error, not on a check"),
        ("flaky", "flaky"),
        ("collect-error", "pytest could not run the file"),
    ],
)
def test_a_bad_test_is_rejected_and_the_model_is_told_why(marker: str, told: str) -> None:
    result, model, _ = _generate(_candidate(marker), _candidate())

    assert result.accepted and result.attempts == 2
    assert told in model.prompts[1]
    assert told in result.notes[0]
    if marker in ("asserts-the-bug", "wrong-locator", "times-out"):  # the page is shown, to locate from
        assert 'The page at the failure, http://shop/cart:\n- button "Increase quantity"' in model.prompts[1]
        assert "- line-total: $299.97" in model.prompts[1]


def test_it_gives_up_after_three_attempts_and_keeps_nothing() -> None:
    result, model, _ = _generate(*[_candidate("ignores-the-bug")] * 3)

    assert not result.accepted and result.attempts == 3 and len(result.notes) == 3
    assert result.suspect  # no candidate ever failed on the build the finding came from
    assert result.code == "" and len(model.prompts) == 3


def test_a_finding_is_suspect_when_no_candidate_right_without_the_bug_failed_with_it() -> None:
    # The third candidate asserted something wrong on the clean build: it says nothing about the bug.
    result, _, _ = _generate(
        _candidate("ignores-the-bug"), _candidate("ignores-the-bug"), _candidate("asserts-the-bug")
    )
    assert not result.accepted and result.suspect

    # One candidate that was right without the bug failed with it, on an error: something is there.
    result, _, _ = _generate(
        _candidate("ignores-the-bug"), _candidate("times-out"), _candidate("ignores-the-bug")
    )
    assert not result.accepted and not result.suspect


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ("page.wait_for_timeout(500)\n    assert True", "no fixed waits"),
        ('page.context.add_cookies([{"name": "qa_faults", "value": "x"}])\n    assert True', "fault switch"),
        ("import subprocess\n    assert True", "imports outside the allowed list: subprocess"),
        ("page.get_by_role('button').click()", "no expect() or assert"),
        ("assert (", "does not parse"),
    ],
)
def test_static_checks_reject_a_test_before_it_runs(body: str, problem: str) -> None:
    code = extract_code(_candidate(body=body))
    assert any(problem in found for found in static_problems(code))

    result, _, runner = _generate(_candidate(body=body), _candidate())
    assert runner.runs == ["clean", FAULT, "clean"]  # only the second, valid candidate ran
    assert problem in result.notes[0]


def test_candidates_are_fixed_and_formatted_by_ruff_and_lint_left_over_is_sent_back() -> None:
    code, left = ruff_tidy("import os\nimport re\n\ndef test_x( ):\n    assert re.match('a','a')\n", PATH)
    assert code == 'import re\n\n\ndef test_x():\n    assert re.match("a", "a")\n'  # unused import gone
    assert left == []
    _, left = ruff_tidy("def test_x():\n    l = 1\n    assert l\n", PATH)
    assert left and "E741" in left[0]

    queue = [_candidate(), _candidate()]
    model = ScriptedModel(text_reply=lambda prompt: queue.pop(0))
    lint = iter([["E741 Ambiguous variable name: `l`"], []])
    result = RegressionGenerator(model, FakeRunner(), tidy=lambda code, path: (code, next(lint))).generate(
        FINDING, ACTIONS, FAULT, PATH
    )
    assert result.accepted and result.attempts == 2
    assert "lint problems the suite's ruff settings reject: E741" in model.prompts[1]


def test_a_file_without_a_test_function_is_rejected() -> None:
    assert "the file has no test_ function" in static_problems("def helper():\n    assert True\n")


def test_the_prompt_has_the_spec_the_finding_its_steps_and_the_page_objects() -> None:
    _, model, _ = _generate(_candidate())
    prompt = model.prompts[0]

    for expected in [
        "10% tax",
        "Line total $299.97",
        "Line total $199.98",
        "The replay showed",
        "class CartPage",
        "PAGE-VIEW",
    ]:
        assert expected in prompt
    assert "1. navigate {'path': '/cart'}" in prompt and "3. click" in prompt
    assert (
        "snapshot" not in prompt.split("# What the agent did")[1].split("# Page objects")[0]
    )  # not replayable
    assert "after the report" not in prompt  # actions after the finding are left out


def test_code_comes_from_the_python_block() -> None:
    assert extract_code("Here:\n```python\nx = 1\n```\nDone.") == "x = 1\n"
    with pytest.raises(Rejected, match="no ```python block"):
        extract_code("def test_x(): assert True")


def test_paths_are_named_after_the_finding_and_never_overwrite() -> None:
    assert (
        regression_path("Cart: line total ignores qty > 2!", set())
        == "tests/regression/test_cart_line_total_ignores_qty_2.py"
    )
    taken = {"tests/regression/test_x.py", "tests/regression/test_x_2.py"}
    assert regression_path("X", taken) == "tests/regression/test_x_3.py"


def test_a_kept_test_says_where_it_came_from(tmp_path: Path) -> None:
    result, _, _ = _generate(_candidate())
    (tmp_path / "tests" / "regression").mkdir(parents=True)
    written = write_accepted(tmp_path, result, "runs/20261215-cart", "gemini-x")

    text = written.read_text()
    assert text.startswith(
        "# Generated by `qa-lab gen-test` with gemini-x from finding F1 of runs/20261215-cart"
    )
    assert f"fails on a check with {FAULT} on" in text


def _run(tmp_path: Path, faults: list[str], findings: list[Finding]) -> Path:
    report = RunReport(
        charter="cart",
        faults=faults,
        model="m",
        findings=findings,
        actions=ACTIONS,
        signals=[],
        summary="",
        stats=RunStats(),
    )
    (tmp_path / "report.json").write_text(report.model_dump_json())
    return tmp_path


def test_findings_from_a_build_without_a_bug_switch_are_skipped_with_the_reason(tmp_path: Path) -> None:
    unconfirmed = FINDING.model_copy(update={"id": "F2", "verification": "not-reproduced"})
    run = _run(tmp_path, [], [FINDING, unconfirmed])

    results, skipped = generate_for_run(ScriptedModel(), Path("."), run, "http://shop")
    assert results == []
    assert skipped == [
        "F2: not confirmed by replay",
        "F1: found on the build as it is, so there is no build without the bug to check against",
    ]
