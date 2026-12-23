# Heal run on orders-500-backpack

Model `gemini-3.5-flash-lite`, 2 model calls. 2 failing tests in 2 groups.

| failure group | tests | verdict | outcome |
|---|---|---|---|
| `AssertionError at tests/api/test_orders_api.py:35` | 1 | app_bug | bug |
| `AssertionError at tests/pages/shop.py:120` | 1 | app_bug | bug |

## `AssertionError at tests/api/test_orders_api.py:35`

**app_bug**: The server returned an unexpected 500 Internal Server Error instead of 201 when posting a valid order, violating the specification that the API should never answer 5xx to a valid request.

> AssertionError: assert 500 == 201

- tests/api/test_orders_api.py::test_valid_order_is_created_with_a_server_side_total

## `AssertionError at tests/pages/shop.py:120`

**app_bug**: The backend returned a 500 Internal Server Error when attempting to place the order via POST /api/orders, violating the API specification that states the server should never answer 5xx to a valid request.

> 500 POST http://localhost:3457/api/orders

- tests/e2e/test_checkout.py::test_purchase_charges_the_cart_total_and_empties_the_cart[chromium-with-backpack]

## Result

No test was changed: 2 tests fail.
