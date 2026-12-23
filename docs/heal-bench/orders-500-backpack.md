# Heal run on orders-500-backpack

Model `gemini-3.5-flash-lite`, 2 model calls. 2 failing tests in 2 groups.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/api/test_orders_api.py:35` | 1 | app_bug | bug |
| `AssertionError at tests/pages/shop.py:120` | 1 | app_bug | bug |

## `AssertionError at tests/api/test_orders_api.py:35`

**app_bug**: The API returned an unexpected 500 Internal Server Error when placing a valid order, violating the specification that valid requests should not result in 5xx responses.

> 500 == 201

- tests/api/test_orders_api.py::test_valid_order_is_created_with_a_server_side_total

## `AssertionError at tests/pages/shop.py:120`

**app_bug**: The backend returned a 500 Internal Server Error when placing the order via POST /api/orders, violating the product spec that the API should never answer 5xx to a valid request.

> 500 POST http://localhost:3457/api/orders

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

## Result

No test was changed: 2 tests fail.
