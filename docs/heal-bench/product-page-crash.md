# Heal run on product-page-crash

Model `gemini-3.5-flash-lite`, 1 model call. 1 failing test in 1 group.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/e2e/test_product_pages.py:25` | 1 | app_bug | bug |

## `AssertionError at tests/e2e/test_product_pages.py:25`

**app_bug**: The product page returned a 500 Internal Server Error and crashed with an uncaught exception instead of rendering correctly, violating the product spec.

> 500 GET http://localhost:3457/products/prod-5

- tests/e2e/test_product_pages.py::test_product_page_renders_review_and_summary_without_errors[chromium-prod-5]

## Result

No test was changed: 1 test fail.
