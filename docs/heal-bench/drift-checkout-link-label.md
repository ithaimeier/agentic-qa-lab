# Heal run on drift-checkout-link-label

Model `gemini-3.5-flash-lite`, 2 model calls. 13 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:76` | 13 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:76`

**test_drift**: The test looks for a link named "Proceed to Checkout", but the page correctly renders an equivalent element under the name "Go to checkout" with no page errors.

> link "Go to checkout"

- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Address-12-Address is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[CVC-12-Invalid CVC]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Card Number-4242-Invalid card number]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[City-X-City is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Email-dana.example-Invalid email address]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Expiry Date-1229-Invalid expiry (MM/YY)]
- and 7 more

Note: The checkout link's accessible name changed from "Proceed to Checkout" to "Go to checkout", so the locator in `CartPage.checkout` was updated to match the new name.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -73,7 +73,7 @@
         return money(self.page.get_by_test_id(test_id).inner_text())
 
     def checkout(self) -> None:
-        self.page.get_by_role("link", name="Proceed to Checkout").click()
+        self.page.get_by_role("link", name="Go to checkout").click()
 
 
 class CheckoutPage:
```

After healing: all regression tests pass.
