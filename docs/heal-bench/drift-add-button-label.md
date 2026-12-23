# Heal run on drift-add-button-label

Model `gemini-3.5-flash-lite`, 2 model calls. 25 failing tests in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:42` | 25 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:42`

**test_drift**: The page displays the correct product and an equivalent add-to-cart button under the name 'Add to cart: Smart Watch' instead of 'Add Smart Watch to cart'.

> button "Add to cart: Smart Watch"

- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Address-12-Address is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[CVC-12-Invalid CVC]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Card Number-4242-Invalid card number]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[City-X-City is required]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Email-dana.example-Invalid email address]
- tests/bdd/test_checkout_validation.py::test_an_invalid_field_is_rejected_with_a_message[Expiry Date-1229-Invalid expiry (MM/YY)]
- and 19 more

Note: The add-to-cart button's accessible name changed from 'Add [product] to cart' to 'Add to cart: [product]', so `add_to_cart` in `HomePage` was updated to locate the button using the new name format.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -39,7 +39,7 @@
 
     def add_to_cart(self, product: str, times: int = 1) -> None:
         for _ in range(times):
-            self.page.get_by_role("button", name=f"Add {product} to cart").click()
+            self.page.get_by_role("button", name=f"Add to cart: {product}").click()
 
     @property
     def cart_badge(self) -> Locator:
```

After healing: all regression tests pass.
