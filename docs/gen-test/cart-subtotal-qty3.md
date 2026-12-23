# Regression tests from docs/sample-run

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Cart quantity increase calculation bug | `tests/regression/test_cart_quantity_increase_calculation_bug.py` | ✅ kept | 1 |

```python
from __future__ import annotations

from playwright.sync_api import Page, expect

from tests.pages.shop import CartPage, HomePage


def test_cart_quantity_increase_calculates_correct_totals(page: Page) -> None:
    """Increasing quantity of an item in the cart updates the line total and summary correctly."""
    home = HomePage(page).open()
    home.add_to_cart("Wireless Headphones", times=1)
    home.add_to_cart("Smart Watch", times=1)
    home.add_to_cart("Laptop Backpack", times=1)

    cart = CartPage(page).open()
    cart.increase("Wireless Headphones")
    cart.increase("Wireless Headphones")

    expect(cart.page.get_by_test_id("cart-item-prod-1")).to_contain_text("$299.97")
    assert cart.amount("subtotal") == 599.95
    assert cart.amount("tax") == 60.00
    assert cart.amount("total") == 659.95
```
