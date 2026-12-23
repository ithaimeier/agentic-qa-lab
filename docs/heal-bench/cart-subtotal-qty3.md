# Heal run on cart-subtotal-qty3

Model `gemini-3.5-flash-lite`, 2 model calls. 3 failing tests in 2 groups.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/e2e/test_cart.py:19` | 2 | app_bug | bug |
| `AssertionError at tests/e2e/test_checkout.py:40` | 1 | app_bug | bug |

## `AssertionError at tests/e2e/test_cart.py:19`

**app_bug**: The application calculated the line total as $199.98 for 3 items priced at $99.99 instead of the correct product spec amount of $299.97 ($99.99 x 3).

> 199.98 == 299.97

- tests/e2e/test_cart.py::test_line_total_and_summary_follow_quantity[chromium-3]
- tests/e2e/test_cart.py::test_line_total_and_summary_follow_quantity[chromium-5]

## `AssertionError at tests/e2e/test_checkout.py:40`

**app_bug**: The spec states that the amount charged must equal the checkout total. The page charged $186.96 instead of the expected $142.97.

> AssertionError: assert 186.96 == 142.97

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

## Result

No test was changed: 3 tests fail.
