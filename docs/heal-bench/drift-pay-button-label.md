# Heal run on drift-pay-button-label

Model `gemini-3.5-flash-lite`, 2 model calls. 13 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:103` | 13 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:103`

**test_drift**: The button's accessible name changed from starting with 'Pay $' to 'Place order · $274.99', while the page has no errors and the checkout functionality is intact.

> button "Place order · $274.99"

- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Address-12-Address is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[CVC-12-Invalid CVC]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Card Number-4242-Invalid card number]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[City-X-City is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Email-dana.example-Invalid email address]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Expiry Date-1229-Invalid expiry (MM/YY)]
- and 7 more

Note: The button's accessible name changed from starting with 'Pay $' to 'Place order · $274.99'. The locator in `CheckoutPage.pay_button` is updated to match buttons starting with 'Place order' instead of 'Pay $'.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -97,7 +97,7 @@
 
     @property
     def pay_button(self) -> Locator:
-        return self.page.get_by_role("button", name=re.compile(r"^Pay \$"))
+        return self.page.get_by_role("button", name=re.compile(r"^Place order"))
 
     def place_order(self) -> None:
         self.pay_button.click()
```

After healing: all regression tests pass.
