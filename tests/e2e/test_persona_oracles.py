"""The oracles the personas depend on, against the real app: each must stay silent on the
clean build and flag exactly its seeded fault. No LLM is involved."""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Browser

from qa_lab.agent.personas import PHONE
from qa_lab.browser import XSS_CANARY, BrowserSession

CLEAN_AUDIT = "No layout, naming or contrast problems found on this page."
PAYLOAD = f"<img src=x onerror=\"console.log('{XSS_CANARY}')\">"
CUSTOMER = {
    "email": "a@example.com",
    "fullName": "Dana Levi",
    "address": "1 Main St",
    "city": "Haifa",
    "zipCode": "31000",
}


def _audit(browser: Browser, sut: str, faults: tuple[str, ...], path: str) -> str:
    with BrowserSession(sut, faults, browser=browser, viewport=PHONE) as session:
        session.navigate("/")
        session.click("button", "Add Wireless Headphones to cart")
        session.click("button", "Add Laptop Backpack to cart")
        session.navigate(path)
        return session.ui_audit()


@pytest.mark.parametrize("path", ["/", "/products/prod-1", "/cart", "/checkout"])
def test_clean_pages_pass_the_ui_audit_on_a_phone(browser: Browser, sut: str, path: str) -> None:
    assert _audit(browser, sut, (), path) == CLEAN_AUDIT


@pytest.mark.parametrize(
    ("fault", "path", "expected"),
    [
        ("mobile-checkout-overflow", "/checkout", "Horizontal overflow: the page is"),
        ("cart-buttons-unlabelled", "/cart", "4 controls have no accessible name"),
        ("low-contrast-total", "/cart", '<span "total">'),
    ],
)
def test_ui_audit_flags_each_ux_fault(
    browser: Browser, sut: str, fault: str, path: str, expected: str
) -> None:
    report = _audit(browser, sut, (fault,), path)
    assert expected in report
    assert len(report.splitlines()) == 1  # only this fault's problem


@pytest.mark.parametrize(("faults", "injected"), [((), False), (("xss-confirmation-name",), True)])
def test_injection_canary_raises_a_signal_only_when_markup_runs(
    browser: Browser, sut: str, faults: tuple[str, ...], injected: bool
) -> None:
    with BrowserSession(sut, faults, browser=browser) as session:
        session.navigate(f"/success?order=X&total=1.00&name={PAYLOAD}")
        session.page.wait_for_timeout(300)
        kinds = {signal.kind for signal in session.new_signals()}
    assert ("script-injection" in kinds) is injected


@pytest.mark.parametrize(
    ("fault", "items", "clean_status", "faulty_total"),
    [
        ("orders-trust-client-price", [{"productId": "prod-1", "quantity": 1, "price": 0.01}], 201, 0.01),
        (
            "orders-negative-quantity",
            [{"productId": "prod-1", "quantity": 2}, {"productId": "prod-2", "quantity": -1}],
            400,
            None,
        ),
    ],
)
def test_order_api_security_faults(
    browser: Browser, sut: str, fault: str, items: list[dict], clean_status: int, faulty_total: float | None
) -> None:
    body = json.dumps({"items": items, "customer": CUSTOMER})
    with BrowserSession(sut, (), browser=browser) as session:
        clean_status_seen, clean_body = session.api_request("POST", "/api/orders", body)
    with BrowserSession(sut, (fault,), browser=browser) as session:
        status, faulty_body = session.api_request("POST", "/api/orders", body)
    assert clean_status_seen == clean_status
    if clean_status == 201:
        assert json.loads(clean_body)["total"] > 1  # the catalog price, not the client's
    assert status == 201
    total = json.loads(faulty_body)["total"]
    assert total == faulty_total if faulty_total is not None else total < 0
