# Heal run on cart-subtotal-qty3

Model `gemini-3.5-flash-lite`, 2 model calls. 3 failing tests in 2 groups.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/e2e/test_cart.py:19` | 2 | app_bug | bug |
| `AssertionError at tests/e2e/test_checkout.py:40` | 1 | app_bug | bug |

## `AssertionError at tests/e2e/test_cart.py:19`

**app_bug**: The app calculated the item total as 199.98 for a quantity of 3 when the unit price is 99.99 (expected 299.97). This arithmetic error on the cart page violates the product spec.

> assert 199.98 == 299.97

- tests/e2e/test_cart.py::test_line_total_and_summary_follow_quantity[chromium-3]
- tests/e2e/test_cart.py::test_line_total_and_summary_follow_quantity[chromium-5]

## `AssertionError at tests/e2e/test_checkout.py:40`

**app_bug**: The spec states that the amount charged on the confirmation page must equal the checkout total. The page charged $186.96 whereas the cart total was $142.97, indicating a server-side pricing or total mismatch bug during order placement.

> AssertionError: assert 186.96 == 142.97

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

## Result

No test was changed: 3 tests fail.
