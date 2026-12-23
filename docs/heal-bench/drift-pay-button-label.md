# Heal run on drift-pay-button-label

Model `gemini-3.5-flash-lite`, 3 model calls. 13 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:103` | 13 | test_drift | healed after 2 attempts |

## `TimeoutError at tests/pages/shop.py:103`

**test_drift**: The test failed because the pay button's accessible name changed from starting with 'Pay $' to 'Place order · $'. The page state shows the correct equivalent button and has no errors.

> Place order · $274.99

- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Address-12-Address is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[CVC-12-Invalid CVC]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Card Number-4242-Invalid card number]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[City-X-City is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Email-dana.example-Invalid email address]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Expiry Date-1229-Invalid expiry (MM/YY)]
- and 7 more

Note: attempt 1 rejected: old_text '    @property\n    def pay_button(self) -> Locator:\n        return self.page.get_by_role("button", name=re.compile(r"^Pay' appears 0 times; it must appear exactly once
Note: Updated the pay button regex from starting with 'Pay $' to 'Place order · $' to match the new accessible name of the place order button.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -97,7 +97,7 @@
 
     @property
     def pay_button(self) -> Locator:
-        return self.page.get_by_role("button", name=re.compile(r"^Pay \$"))
+        return self.page.get_by_role("button", name=re.compile(r"^Place order · \$"))
 
     def place_order(self) -> None:
         self.pay_button.click()
```

After healing: all regression tests pass.
