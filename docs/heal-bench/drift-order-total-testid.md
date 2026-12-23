# Heal run on drift-order-total-testid

Model `gemini-3.5-flash-lite`, 2 model calls. 3 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:106` | 3 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:106`

**test_drift**: The test looks for get_by_test_id("order-total"), but the page uses the test id "checkout-total" for the equivalent total element, with no page errors or app bugs present.

> checkout-total

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-several]
- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-single]
- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

Note: Updated the order total locator in CheckoutPage from test id order-total to checkout-total to match the UI change.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -103,7 +103,7 @@
         self.pay_button.click()
 
     def total(self) -> float:
-        return money(self.page.get_by_test_id("order-total").inner_text())
+        return money(self.page.get_by_test_id("checkout-total").inner_text())
 
     def tax(self) -> float:
         return money(self.page.get_by_test_id("order-tax").inner_text())
```

After healing: all regression tests pass.
