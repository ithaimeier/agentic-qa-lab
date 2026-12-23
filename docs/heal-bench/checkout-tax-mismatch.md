# Heal run on checkout-tax-mismatch

Model `gemini-3.5-flash-lite`, 1 model call. 3 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/e2e/test_checkout.py:33` | 3 | app_bug | bug |

## `AssertionError at tests/e2e/test_checkout.py:33`

**app_bug**: The product spec states that tax must be 10% of the subtotal. With a subtotal of $559.97, the tax should be $56.00, but the app incorrectly calculated $44.80.

> Sub $559.97 Tax $44.80 Total $604.77

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-several]
- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-single]
- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

## Result

No test was changed: 3 tests fail.
