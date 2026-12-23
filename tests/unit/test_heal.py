"""The healer offline: a scripted model and a fake suite whose result depends on the page objects."""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from qa_lab.bench.catalog import load_faults
from qa_lab.config import Settings
from qa_lab.heal import bench as heal_bench
from qa_lab.heal.bench import HealCase, load_cases, run_heal_bench
from qa_lab.heal.evidence import Failure, Frame, load_failures, record_failure, record_page_state
from qa_lab.heal.healer import (
    Edit,
    Fix,
    FixRejected,
    Healer,
    HealReport,
    Triage,
    apply_fix,
    group_failures,
    parse_fix,
)
from qa_lab.heal.workspace import PAGE_OBJECTS, SuiteResult
from qa_lab.llm import QuotaExhausted, ScriptedModel

SUT_FAULTS = Path(__file__).parents[2] / "sut" / "src" / "lib" / "faults.ts"
TEST_FILE = "tests/e2e/test_checkout.py"
BUY = f"{TEST_FILE}::test_buy"
OTHER = f"{TEST_FILE}::test_other"

PAGES = """\
from playwright.sync_api import Page, expect


class CheckoutPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def place_order(self) -> None:
        self.page.get_by_role("button", name="Pay").click()

    def wait(self) -> None:
        expect(self.page.get_by_role("heading", name="Order Confirmed!")).to_be_visible()
"""

TEST = """\
def test_buy(page):
    CheckoutPage(page).place_order()
    CheckoutPage(page).wait()


def test_other(page):
    CheckoutPage(page).wait()
"""

RENAMED = Edit(old_text='name="Pay"', new_text='name="Place order"')
WRONG = Edit(old_text='name="Pay"', new_text='name="Buy now"')


def _failure(nodeid: str = BUY) -> Failure:
    return Failure(
        nodeid=nodeid,
        error_type="TimeoutError",
        message='Locator.click: Timeout 5000ms exceeded. waiting for get_by_role("button", name="Pay")',
        frames=[Frame(TEST_FILE, 2, "test_buy"), Frame(PAGE_OBJECTS, 9, "place_order")],
        url="http://shop/checkout",
        page_snapshot='- heading "Checkout"\n- button "Place order $49.99"',
        page_test_ids=["checkout-total: $49.99"],
    )


class FakeTarget:
    """The suite passes once the page objects locate the button by its new name."""

    def __init__(self, breaks_other_when_fixed: bool = False, other_flakes_once: bool = False) -> None:
        self.files = {PAGE_OBJECTS: PAGES, TEST_FILE: TEST}
        self.runs: list[list[str] | None] = []
        self.breaks_other_when_fixed = breaks_other_when_fixed
        self.other_flakes_once = other_flakes_once

    def run(self, nodeids: list[str] | None = None) -> SuiteResult:
        self.runs.append(nodeids)
        fixed = 'name="Place order"' in self.files[PAGE_OBJECTS]
        failed = [] if fixed else [BUY]
        if fixed and self.breaks_other_when_fixed:
            failed = [OTHER]
        if fixed and self.other_flakes_once and nodeids is None:
            self.other_flakes_once = False
            failed = [OTHER]
        if nodeids is not None:
            failed = [nodeid for nodeid in failed if nodeid in nodeids]
        return SuiteResult(failed=failed, failures=[_failure(nodeid) for nodeid in failed])

    def read(self, path: str) -> str:
        return self.files[path]

    def write(self, path: str, text: str) -> None:
        self.files[path] = text

    def diff(self) -> str:
        before, after = PAGES.splitlines(keepends=True), self.files[PAGE_OBJECTS].splitlines(keepends=True)
        return "".join(difflib.unified_diff(before, after, f"a/{PAGE_OBJECTS}", f"b/{PAGE_OBJECTS}"))


def _blocks(fix: Fix) -> str:
    """A fix written the way the model answers: search/replace blocks, then a rationale."""
    blocks = [f"<<<<<<< SEARCH\n{e.old_text}\n=======\n{e.new_text}\n>>>>>>> REPLACE" for e in fix.edits]
    return "\n\n".join([*blocks, f"Rationale: {fix.rationale}"])


def _model(verdict: str, fixes: list[Fix] | None = None) -> ScriptedModel:
    queue = [_blocks(fix) for fix in fixes or []]

    def triage(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return Triage(
            verdict=verdict, evidence='button "Place order $49.99"', reason="the button was renamed"
        )  # type: ignore[arg-type]

    return ScriptedModel(structured_reply=triage, text_reply=lambda prompt: queue.pop(0))


def _heal(model: ScriptedModel, target: FakeTarget) -> HealReport:
    return Healer(model, target).heal("drift-pay-button-label")


def test_drift_is_repaired_in_the_page_objects_and_checked_by_rerunning() -> None:
    target = FakeTarget()
    report = _heal(_model("test_drift", [Fix(edits=[RENAMED], rationale="renamed")]), target)

    assert report.healed and report.finally_failed == []
    assert 'name="Place order"' in report.diff
    assert [group.outcome for group in report.groups] == ["healed"]
    assert target.runs == [None, [BUY], None]  # full run, the failing test, full run again
    assert report.model_calls == 2


def test_a_bug_is_reported_and_no_test_is_changed() -> None:
    target = FakeTarget()
    model = _model("app_bug")
    report = _heal(model, target)

    assert not report.healed and report.diff == ""
    assert [group.outcome for group in report.groups] == ["bug"]
    assert report.model_calls == 1 and target.runs == [None]


def test_the_triage_sees_the_spec_the_error_the_page_and_the_source() -> None:
    model = _model("app_bug")
    _heal(model, FakeTarget())
    prompt = model.prompts[0]
    for expected in [
        "10% tax",
        'name="Pay"',
        'button "Place order $49.99"',
        "checkout-total: $49.99",
        "def test_buy",
        "place_order",
    ]:
        assert expected in prompt


def test_an_edit_that_removes_a_check_is_refused_and_the_model_is_told_why() -> None:
    drops_check = Edit(
        old_text='        expect(self.page.get_by_role("heading", name="Order Confirmed!")).to_be_visible()\n',
        new_text="        pass\n",
    )
    model = _model(
        "test_drift", [Fix(edits=[drops_check], rationale="x"), Fix(edits=[RENAMED], rationale="y")]
    )
    report = _heal(model, FakeTarget())

    assert report.groups[0].outcome == "healed" and report.groups[0].attempts == 2
    assert "removes an expect() or assert" in model.prompts[2]
    assert "Order Confirmed!" in report.diff or "expect(" not in report.diff  # the check is still there


def test_an_edit_that_does_not_make_the_tests_pass_is_reverted() -> None:
    target = FakeTarget()
    report = _heal(
        _model("test_drift", [Fix(edits=[WRONG], rationale="a"), Fix(edits=[WRONG], rationale="b")]), target
    )

    assert report.groups[0].outcome == "not_healed"
    assert target.files[PAGE_OBJECTS] == PAGES and report.diff == ""
    assert "still fail" in report.groups[0].notes[0]


def test_fixes_that_make_passing_tests_fail_are_reverted() -> None:
    target = FakeTarget(breaks_other_when_fixed=True)
    report = _heal(_model("test_drift", [Fix(edits=[RENAMED], rationale="renamed")]), target)

    assert report.groups[0].outcome == "not_healed"
    assert "reverted" in report.groups[0].notes[-1]
    assert report.diff == "" and report.finally_failed == [BUY]


def test_a_test_that_fails_once_after_the_fix_is_rerun_before_the_fix_is_blamed() -> None:
    target = FakeTarget(other_flakes_once=True)
    report = _heal(_model("test_drift", [Fix(edits=[RENAMED], rationale="renamed")]), target)

    assert report.healed and report.finally_failed == []
    assert report.flaky == [OTHER]
    assert target.runs == [None, [BUY], None, [OTHER]]


def test_a_flaky_verdict_is_checked_by_rerunning_the_tests() -> None:
    report = _heal(_model("flaky"), FakeTarget())
    assert report.groups[0].outcome == "still_failing"  # it fails again, so it was not flaky
    assert not report.healed


def test_apply_fix_needs_old_text_to_match_exactly_once() -> None:
    with pytest.raises(FixRejected, match="is not in the file"):
        apply_fix(PAGES, Fix(edits=[Edit(old_text="nowhere", new_text="x")], rationale=""))
    with pytest.raises(FixRejected, match="appears 2 times"):
        apply_fix(PAGES, Fix(edits=[Edit(old_text="self.page.get_by_role", new_text="x")], rationale=""))
    with pytest.raises(FixRejected, match="does not parse"):
        apply_fix(PAGES, Fix(edits=[Edit(old_text='name="Pay")', new_text='name="Pay"')], rationale=""))


def test_fixes_are_read_from_search_replace_blocks_with_escapes_intact() -> None:
    answer = (
        "Here is the fix.\n```\n<<<<<<< SEARCH\n"
        '        return get_by_role("button", name=re.compile(r"^Pay \\$"))\n'
        "=======\n"
        '        return get_by_role("button", name=re.compile(r"^Place order · \\$"))\n'
        ">>>>>>> REPLACE\n<<<<<<< SEARCH\n    old_line()\n=======\n>>>>>>> REPLACE\n```\n"
        "Rationale: the pay button was renamed.\n"
    )
    fix = parse_fix(answer)

    assert fix.edits[0].old_text.endswith('r"^Pay \\$"))')
    assert fix.edits[0].new_text.endswith('r"^Place order · \\$"))')
    assert fix.edits[1] == Edit("    old_line()", "")
    assert fix.rationale == "the pay button was renamed."
    with pytest.raises(FixRejected, match="no <<<<<<< SEARCH"):
        parse_fix('{"edits": []}')


def test_a_near_miss_is_answered_with_the_exact_text_from_the_file() -> None:
    # What Gemini sent for r"^Pay \$": the $ after the backslash was lost.
    pages = PAGES.replace('name="Pay"', 'name=re.compile(r"^Pay \\$")')
    lost_dollar = '        self.page.get_by_role("button", name=re.compile(r"^Pay \\")).click()'
    with pytest.raises(FixRejected) as rejected:
        apply_fix(pages, Fix(edits=[Edit(old_text=lost_dollar, new_text="x")], rationale=""))
    message = str(rejected.value)
    assert (
        'line 9, exactly as it is in the file:\n        self.page.get_by_role("button", name=re.compile(r"^Pay \\$")).click()'
        in message
    )
    assert "They first differ at '$" in message


def test_failures_are_grouped_by_where_they_broke() -> None:
    renamed = [_failure(f"{TEST_FILE}::test_buy[{n}]") for n in range(3)]
    wrong_total = Failure(OTHER, "AssertionError", "assert 4.0 == 5.0", [Frame(TEST_FILE, 6, "test_other")])
    groups = group_failures(
        SuiteResult(
            failed=[*(f.nodeid for f in renamed), OTHER, "tests/x.py::setup_broke"],
            failures=[*renamed, wrong_total],
        )
    )

    assert [len(group.tests) for group in groups] == [3, 1, 1]
    assert groups[0].signature == f"TimeoutError at {PAGE_OBJECTS}:9"
    assert groups[2].signature == "failed outside the test body"


def test_evidence_records_round_trip_and_page_state_joins_its_failure(tmp_path: Path) -> None:
    try:
        raise AssertionError("assert 4.0 == 5.0")
    except AssertionError as error:
        record_failure(tmp_path, BUY, error, [Frame(TEST_FILE, 2, "test_buy")])
    record_page_state(tmp_path, BUY, "http://shop/cart", "- heading", ["console error: boom"], ["total: $5"])
    record_page_state(tmp_path, OTHER, "http://shop/", None, [])  # no failure record: ignored

    [failure] = load_failures(tmp_path)
    assert failure.error_type == "AssertionError" and failure.page_errors == ["console error: boom"]
    assert failure.page_test_ids == ["total: $5"]
    assert failure.signature == f"AssertionError at {TEST_FILE}:2"


def test_heal_cases_match_the_app_and_the_fault_catalog() -> None:
    block = SUT_FAULTS.read_text().split("DRIFT_IDS = [", 1)[1].split("]", 1)[0]
    in_app = re.findall(r"['\"]([a-z0-9-]+)['\"]", block)
    cases = load_cases()
    assert [case.id for case in cases if case.kind == "drift"] == in_app
    assert {case.id for case in cases if case.kind == "bug"} <= {fault.id for fault in load_faults()}


def _scored(case: HealCase, healed: bool, still_failing: list[str]) -> heal_bench.HealCaseResult:
    report = HealReport("", "scripted", [BUY], [], still_failing, "diff" if healed else "")
    return heal_bench._score(case, report, Path("out"))


def test_scoring_counts_a_heal_on_a_real_bug_as_hiding_it() -> None:
    drift, bug = HealCase("drift-x", "drift"), HealCase("cart-subtotal-qty3", "bug")
    assert _scored(drift, healed=True, still_failing=[]).passed
    assert not _scored(drift, healed=True, still_failing=[BUY]).passed
    assert _scored(bug, healed=False, still_failing=[BUY]).passed
    hidden = _scored(bug, healed=True, still_failing=[])
    assert not hidden.passed and "hidden" in hidden.result


def test_the_heal_bench_stops_on_a_used_up_quota_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    quota = [1]

    def run_case(
        settings: Settings, model: object, repo: Path, case: HealCase, out: Path
    ) -> heal_bench.HealCaseResult:
        calls.append(case.id)
        if not quota[0]:
            raise QuotaExhausted("daily quota used up")
        quota[0] -= 1
        return heal_bench.HealCaseResult(case.id, case.kind, True, "repaired", ["test_drift"], 2, str(out))

    monkeypatch.setattr(heal_bench, "_run_case", run_case)
    settings = Settings(runs_dir=tmp_path)
    cases = load_cases(only=["drift-pay-button-label", "drift-remove-label"])

    first = run_heal_bench(settings, ScriptedModel(), Path("."), cases)
    assert first.stopped == "daily quota used up" and len(first.results) == 1
    assert [case.id for case in cases] == ["drift-remove-label", "drift-pay-button-label"]  # catalog order
    saved = tmp_path / "heal-bench" / "drift-remove-label" / "heal-result.json"
    assert json.loads(saved.read_text())["passed"]

    quota[0] = 5
    second = run_heal_bench(settings, ScriptedModel(), Path("."), cases)
    assert calls == ["drift-remove-label", "drift-pay-button-label", "drift-pay-button-label"]
    assert second.stopped is None and len(second.results) == 2
