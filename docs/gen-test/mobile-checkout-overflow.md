# Regression tests from docs/agent-runs/20261223-223905-ux-ux

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Checkout page has horizontal overflow on mobile viewport | `tests/regression/test_checkout_page_has_horizontal_overflow_on_mobile_vi.py` | ✅ kept | 1 |

```python
from __future__ import annotations

from playwright.sync_api import Page, expect

from qa_lab.browser import UI_AUDIT_JS
from tests.pages.shop import CartPage, HomePage


def test_checkout_page_has_no_horizontal_overflow_on_mobile(page: Page) -> None:
    """Checkout page should fit a phone-sized viewport without horizontal overflow."""
    page.set_viewport_size({"width": 390, "height": 844})

    home = HomePage(page).open()
    home.add_to_cart("Wireless Headphones")
    home.add_to_cart("Smart Watch")

    cart = CartPage(page).open()
    cart.checkout()

    expect(page.get_by_role("heading", name="Checkout", exact=True)).to_be_visible()

    audit_result = page.evaluate(UI_AUDIT_JS)
    assert audit_result == "No layout, naming or contrast problems found on this page."
```
