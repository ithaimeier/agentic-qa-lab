# Heal run on drift-remove-label

Model `gemini-3.5-flash-lite`, 2 model calls. 1 failing test in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:70` | 1 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:70`

**test_drift**: The remove button is now labelled 'Delete Smart Watch' instead of 'Remove Smart Watch', while the page has no errors and functions correctly otherwise.

> button "Delete Smart Watch": Delete

- tests/e2e/test_cart.py::test_remove_removes_exactly_that_line[chromium]

Note: The remove button for items in the cart is now labelled 'Delete [Product]' instead of 'Remove [Product]', so the `remove` method in `CartPage` was updated to look for the "Delete" action role name.

## Result

Proposed patch (`git apply` it to keep it):

```diff
--- a/tests/pages/shop.py
+++ b/tests/pages/shop.py
@@ -67,7 +67,7 @@
         self.page.get_by_role("button", name=f"Decrease quantity of {product}").click()
 
     def remove(self, product: str) -> None:
-        self.page.get_by_role("button", name=f"Remove {product}").click()
+        self.page.get_by_role("button", name=f"Delete {product}").click()
 
     def amount(self, test_id: str) -> float:
         return money(self.page.get_by_test_id(test_id).inner_text())
```

After healing: all regression tests pass.
