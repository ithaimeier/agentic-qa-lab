from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from qa_lab.agent.models import Action, RunReport
from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.prompts import kickoff_message, system_prompt
from qa_lab.agent.report import render_markdown
from qa_lab.htsm import TestIdea, exercised_at, line, measure
from qa_lab.targets import load_target, target_names

DOCS = Path(__file__).parents[2] / "docs" / "agent-runs"


def _action(tool: str, index: int = 0, ok: bool = True, result: str = "", **args: Any) -> Action:
    page = args.pop("page", None)
    return Action(index=index, tool=tool, input=args, ok=ok, result=result, page=page)


def _idea(*evidence: str) -> TestIdea:
    return TestIdea(
        id="an-idea",
        idea="Try it.",
        factor="data",
        criterion="reliability",
        technique="domain",
        evidence=list(evidence),
    )


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (_action("navigate", path="/cart", page="/"), "navigate /cart"),
        (
            _action("click", role="button", name="Remove item", nth=1, page="/cart"),
            'click button "Remove item" #1 on /cart',
        ),
        (_action("click", role="link", name="Cart 2", nth=0), 'click link "Cart 2"'),
        (_action("fill", label="ZIP Code", value="12", page="/checkout"), 'fill "ZIP Code" = "12" on /checkout'),
        (_action("ui_audit", page="/cart"), "ui_audit on /cart"),
        (
            _action("api_request", method="POST", path="/api/orders", body_text='{ "items": [] }', result="HTTP 400\n{}"),
            'POST /api/orders {"items":[]} -> 400',
        ),
        (
            _action("api_request", method="POST", path="/api/orders", body_text='{"items":', result="HTTP 400\n{}"),
            'POST /api/orders <not JSON> {"items": -> 400',
        ),
        (
            _action("api_request", method="GET", path="/api/products", body_text=None, result="HTTP 200\n[]"),
            "GET /api/products -> 200",
        ),
    ],
)  # fmt: skip
def test_an_action_reads_as_one_line(action: Action, expected: str) -> None:
    assert line(action) == expected


def test_evidence_must_match_different_actions_in_order() -> None:
    idea = _idea("navigate /cart", "navigate /cart", "navigate /$")
    cart, home = _action("navigate", 0, path="/cart"), _action("navigate", 1, path="/")
    assert exercised_at(idea, [cart, home]) is None  # /cart was opened once
    assert exercised_at(idea, [home, cart, cart]) is None  # wrong order
    last = _action("navigate", 7, path="/")
    assert exercised_at(idea, [cart, home, cart, last]) == 7


def test_a_failed_action_is_no_evidence() -> None:
    assert exercised_at(_idea("navigate /cart"), [_action("navigate", ok=False, path="/cart")]) is None


def test_an_invalid_pattern_is_rejected_when_the_target_loads() -> None:
    with pytest.raises(ValidationError, match="not a valid pattern"):
        _idea("click (")


def test_every_shipped_charter_has_ideas_and_a_known_persona() -> None:
    for name in target_names():
        for charter in load_target(name).charters.values():
            assert charter.ideas
            assert charter.persona in PERSONAS


def test_the_agent_sees_the_ideas_but_not_how_they_are_checked() -> None:
    target = load_target("qa-shop")
    for name, charter in target.charters.items():
        seen = system_prompt(target, PERSONAS[charter.persona]) + kickoff_message(target, name, 40)
        for idea in charter.ideas:
            assert idea.idea in seen
        assert "evidence" not in seen


def test_ideas_tried_in_an_earlier_run_come_last() -> None:
    target = load_target("qa-shop")
    first, second, *_ = target.charter("cart").ideas
    message = kickoff_message(target, "cart", 40, frozenset({first.id}))
    assert message.index(second.idea) < message.index(first.idea)
    assert f"{first.idea} (tried in an earlier run)" in message


def test_coverage_of_a_real_run_shows_what_it_left_out() -> None:
    """The live cart run removed the first of three lines, never another one."""
    run = DOCS / "20261226-205329-ts-demo-shop-cart" / "report.json"
    report = RunReport.model_validate_json(run.read_text())
    assert report.coverage == []  # it predates coverage, and still loads
    report.coverage = measure(load_target(report.target).charter(report.charter).ideas, report.actions)
    assert [item.id for item in report.coverage if not item.exercised] == ["remove-one-of-several"]

    text = render_markdown(report)
    assert "## Coverage (5 of 6 test ideas tried)" in text
    assert "(`remove-one-of-several`)" in text
    assert "| Product factors | function 1/2, data 2/2, operations 1/1, time 1/1 | structure, interfaces, platform |" in text  # fmt: skip
