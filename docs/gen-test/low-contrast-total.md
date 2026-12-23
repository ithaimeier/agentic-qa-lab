# Regression tests from docs/agent-runs/20261223-223947-ux-ux

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Low contrast text for Total amount in Order Summary | `tests/regression/test_low_contrast_text_for_total_amount_in_order_summar.py` | ✅ kept | 2 |

## F1

- attempt 1 rejected: lint problems the suite's ruff settings reject: tests/regression/test_low_contrast_text_for_total_amount_in_order_summar.py:15:5: F841 Local variable `cart` is assigned to but never used

```python
from __future__ import annotations

from playwright.sync_api import Page

from qa_lab.browser import UI_AUDIT_JS
from tests.pages.shop import CartPage, HomePage


def test_total_amount_text_meets_wcag_aa_contrast(page: Page) -> None:
    """The Total amount text in the Order Summary on the cart page must meet WCAG AA contrast."""
    home = HomePage(page).open()
    home.add_to_cart("Wireless Headphones")
    home.add_to_cart("Smart Watch")
    CartPage(page).open()

    result = page.evaluate(UI_AUDIT_JS)
    assert result == "No layout, naming or contrast problems found on this page.", result
```
