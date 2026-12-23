# Heal run on product-page-crash

Model `gemini-3.5-flash-lite`, 1 model call. 1 failing test in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/e2e/test_product_pages.py:25` | 1 | app_bug | bug |

## `AssertionError at tests/e2e/test_product_pages.py:25`

**app_bug**: The server responded with a 500 Internal Server Error and an uncaught exception, which caused the page to fail rendering and display an error state instead of the product page.

> 500 GET http://localhost:3457/products/prod-5

- tests/e2e/test_product_pages.py::test_product_page_renders_review_and_summary_without_errors[chromium-prod-5]

## Result

No test was changed: 1 test fail.
