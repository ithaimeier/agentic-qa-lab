# Heal run on drift-remove-label

Model `gemini-3.5-flash-lite`, 2 model calls. 1 failing test in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `TimeoutError at tests/pages/shop.py:70` | 1 | test_drift | healed after 1 attempt |

## `TimeoutError at tests/pages/shop.py:70`

**test_drift**: The app still does what the spec says, but the remove button was renamed from 'Remove Smart Watch' to 'Delete Smart Watch'.

> button "Delete Smart Watch"

- tests/e2e/test_cart.py::test_remove_removes_exactly_that_line[chromium]

Note: The remove button name was changed from 'Remove {product}' to 'Delete {product}', so we updated the remove method in the CartPage page object to locate it by role with the new name.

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
