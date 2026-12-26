"""The agent's real browser tools, oracles and replay check, driven by a scripted model.

No LLM is called: this proves the harness itself (Playwright actions by role and name,
passive signals, finding capture, replay in a fresh session) works against the real app.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import Browser
from pydantic import BaseModel

from qa_lab.agent.explorer import Explorer
from qa_lab.agent.models import Action, RunReport
from qa_lab.agent.verify import Verdict, replay, verify_findings
from qa_lab.browser import BrowserSession
from qa_lab.llm import ScriptedModel, ToolCall

ORDER = {
    "items": [{"productId": "prod-3", "quantity": 1}],
    "customer": {
        "email": "a@example.com",
        "fullName": "Dana Levi",
        "address": "1 Main St",
        "city": "Haifa",
        "zipCode": "31000",
    },
}
FINDING = {
    "title": "Ordering the backpack returns 500",
    "severity": "critical",
    "category": "api",
    "steps_to_reproduce": ["POST /api/orders with one Laptop Backpack"],
    "expected": "201",
    "actual": "500",
}


def _explore(
    browser: Browser, sut: str, faults: tuple[str, ...], turns: list[list[ToolCall]], out: Path
) -> RunReport:
    with BrowserSession(sut, faults, trace_path=out / "trace.zip", browser=browser) as session:
        return Explorer(ScriptedModel(turns), max_steps=20).run(session, "checkout", faults, out)


def _verifier() -> ScriptedModel:
    def reply(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return Verdict(reproduced="HTTP 500" in prompt, reason="checked replayed status")

    return ScriptedModel(structured_reply=reply)


def test_finding_is_captured_and_confirmed_by_replay(browser: Browser, sut: str, tmp_path: Path) -> None:
    faults = ("orders-500-backpack",)
    turns = [
        [ToolCall("1", "navigate", {"path": "/"})],
        [ToolCall("2", "click", {"role": "button", "name": "Add Laptop Backpack to cart", "nth": None})],
        [
            ToolCall(
                "3", "api_request", {"method": "POST", "path": "/api/orders", "body_text": json.dumps(ORDER)}
            )
        ],
        [ToolCall("4", "report_finding", FINDING)],
        [ToolCall("5", "finish", {"summary": "done"})],
    ]
    report = _explore(browser, sut, faults, turns, tmp_path)
    assert [a.ok for a in report.actions] == [True, True, True]
    assert report.actions[2].result.startswith("HTTP 500")
    assert Path(report.findings[0].screenshot or "").exists()
    assert (tmp_path / "trace.zip").exists()

    verify_findings(report, _verifier(), lambda: BrowserSession(sut, faults, browser=browser), "The spec.")
    assert report.findings[0].verification == "confirmed"


def test_same_finding_does_not_reproduce_on_a_clean_build(browser: Browser, sut: str, tmp_path: Path) -> None:
    turns = [
        [
            ToolCall(
                "1", "api_request", {"method": "POST", "path": "/api/orders", "body_text": json.dumps(ORDER)}
            )
        ],
        [ToolCall("2", "report_finding", FINDING)],
    ]
    report = _explore(browser, sut, (), turns, tmp_path)
    verify_findings(report, _verifier(), lambda: BrowserSession(sut, (), browser=browser), "The spec.")
    assert report.findings[0].verification == "not-reproduced"


def test_page_crash_is_surfaced_as_a_signal(browser: Browser, sut: str, tmp_path: Path) -> None:
    turns = [[ToolCall("1", "navigate", {"path": "/products/prod-5"})], [ToolCall("2", "snapshot", {})]]
    report = _explore(browser, sut, ("product-page-crash",), turns, tmp_path)
    assert any(s.startswith("[page-error]") and "rating" in s for s in report.signals)


def test_missing_controls_and_foreign_urls_come_back_as_errors(
    browser: Browser, sut: str, tmp_path: Path
) -> None:
    turns = [
        [ToolCall("1", "navigate", {"path": "/"})],
        [ToolCall("2", "click", {"role": "button", "name": "Add to Cart", "nth": None})],
        [ToolCall("3", "click", {"role": "button", "name": "Buy now", "nth": None})],
        [ToolCall("4", "navigate", {"path": "https://example.com"})],
    ]
    report = _explore(browser, sut, (), turns, tmp_path)
    assert [a.ok for a in report.actions] == [True, False, False, False]
    assert "No button named" in report.actions[2].result
    assert "Only paths on the app" in report.actions[3].result


def test_replay_waits_for_the_next_page_after_client_side_navigation(browser: Browser, sut: str) -> None:
    # A replay has no snapshot between actions, so the click after "Cart" lands while
    # the cart page is still rendering. It must wait for the control, not fail.
    actions = [
        Action(index=0, tool="navigate", input={"path": "/"}, ok=True, result=""),
        Action(
            index=1,
            tool="click",
            input={"role": "button", "name": "Add Smart Watch to cart"},
            ok=True,
            result="",
        ),
        Action(index=2, tool="click", input={"role": "link", "name": "Cart 1"}, ok=True, result=""),
        Action(
            index=3,
            tool="click",
            input={"role": "button", "name": "Increase quantity of Smart Watch"},
            ok=True,
            result="",
        ),
    ]
    with BrowserSession(sut, (), browser=browser) as session:
        log = replay(session, actions)
        quantity = session.page.get_by_label("Quantity of Smart Watch", exact=True).inner_text()
    assert all(line.endswith("-> ok") for line in log), log
    assert quantity == "2"


CHECKOUT_FIELDS = {
    "Email": "a@example.com",
    "Full Name": "Dana Levi",
    "Address": "1 Main St",
    "City": "Haifa",
    "ZIP Code": "31000",
    "Card Number": "4242424242424242",
    "Expiry Date": "12/29",
    "CVC": "123",
}


@pytest.mark.parametrize(("faults", "outcome"), [((), "/success"), (("orders-500-backpack",), "http-5xx")])
def test_an_action_waits_for_the_requests_and_navigation_it_triggers(
    browser: Browser, sut: str, faults: tuple[str, ...], outcome: str
) -> None:
    # Placing an order is a click that starts a fetch and then a client-side navigation.
    # The observation right after the click must show their result, not "Processing...".
    with BrowserSession(sut, faults, browser=browser) as session:
        session.navigate("/")
        session.click("button", "Add Laptop Backpack to cart")
        session.click("link", "Cart 1")
        session.click("link", "Proceed to Checkout")
        for label, value in CHECKOUT_FIELDS.items():
            session.fill(label, value)
        pay = session.page.get_by_test_id("place-order-btn").inner_text()
        session.click("button", pay)
        snapshot = session.snapshot()
        kinds = {signal.kind for signal in session.new_signals()}
    assert "Processing" not in snapshot
    if outcome == "/success":
        assert "/success" in snapshot.splitlines()[0]
    else:
        assert outcome in kinds and "could not place your order" in snapshot


def test_replay_waits_out_a_navigation_behind_a_timer(browser: Browser, sut: str) -> None:
    # A simulated payment (setTimeout, then a redirect) sends no request to wait for. The live
    # agent's thinking time covers it; a replay has none. Found on ts-demo-shop, where it marked
    # a real finding on the success page as not reproduced.
    timer = "setTimeout(() => location.assign('/cart'), 1500)"
    actions = [
        Action(index=0, tool="navigate", input={"path": "/"}, ok=True, result="", page="blank"),
        Action(index=1, tool="ui_audit", input={}, ok=True, result="", page="/cart"),
    ]
    with BrowserSession(sut, (), browser=browser) as session:
        session.page.add_init_script(f"if (location.pathname === '/') {{ {timer} }}")
        replay(session, actions)
        assert session.path() == "/cart"
