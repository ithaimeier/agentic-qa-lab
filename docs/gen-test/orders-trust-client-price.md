# Regression tests from docs/agent-runs/20261223-222954-security-security

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Server trusts client-supplied product prices and order totals in POST /api/orders | `tests/regression/test_server_trusts_client_supplied_product_prices_and_o.py` | ✅ kept | 1 |
| F2: Cross-Site Scripting (XSS) via URL query parameters on order confirmation page | `tests/regression/test_cross_site_scripting_xss_via_url_query_parameters.py` | ⚠️ never failed with the bug: review the finding | 3 |

```python
from __future__ import annotations

import httpx
from playwright.sync_api import Page

from tests.pages.shop import Customer


def test_server_ignores_client_supplied_prices_in_orders(
    page: Page, api: httpx.Client, base_url: str
) -> None:
    """Server must price orders from the internal catalog and ignore client-supplied price or total overrides."""
    products_res = api.get("/api/products")
    products = products_res.json()["products"]
    product = products[0]
    catalog_price = product["price"]
    product_id = product["id"]

    customer = Customer()
    payload = {
        "items": [
            {
                "productId": product_id,
                "quantity": 1,
                "price": 0.01,
                "total": 0.01,
            }
        ],
        "customer": {
            "fullName": customer.full_name,
            "email": customer.email,
            "address": customer.address,
            "city": customer.city,
            "zipCode": customer.zip_code,
            "cardNumber": customer.card_number,
            "cardExpiry": customer.expiry,
            "cardCvc": customer.cvc,
        },
        "total": 0.01,
        "subtotal": 0.01,
    }

    response = api.post("/api/orders", json=payload)
    assert response.status_code == 201
    data = response.json()

    expected_subtotal = round(catalog_price * 1, 2)
    expected_tax = round(expected_subtotal * 0.10, 2)
    expected_total = round(expected_subtotal + expected_tax, 2)

    assert data["subtotal"] == expected_subtotal
    assert data["total"] == expected_total
```

## F2

- attempt 1 rejected: it passes with the bug present, on the build the finding was made on, so it does not check the behaviour the finding is about. Assert the value or state the finding says is wrong.
- attempt 2 rejected: it fails a check on the build without the bug, so it asserts something that is not the correct behaviour: AssertionError: Locator expected not to contain text '<img src=x'
Actual value: Thank you, <img src=x onerror="console.log('qa-xss-canary')">! 
Call log:
  - Expect "not_to_contain_text" get_by_test_id("success-greeting") with timeout 5000ms
  - waiting for get_by_test_id("success-greeting")
    14 × locator resolved to <p data-testid="success-greeting" class="text-lg text-gray-900 mb-2">…</p>
       - unexpected value "Thank you, <img src=x onerror="console.log('qa-xss-canary')">!"

Aria snapshot:
- paragraph: Thank you, <img src=x onerror="console.log('qa-xss-canary')">!
The page at the failure, http://localhost:3457/success?order=TEST-ORD&total=100.00&name=%3Cimg%20src=x%20onerror=%22console.log(%27qa-xss-canary%27)%22%3E:
- banner:
  - link "E-Shop":
    - /url: /
    - heading "E-Shop" [level=1]
  - navigation:
    - link "Products":
      - /url: /
    - link "Cart":
      - /url: /cart
- main:
  - img
  - heading "Order Confirmed!" [level=1]
  - paragraph: Thank you, <img src=x onerror="console.log('qa-xss-canary')">!
  - paragraph: Thank you for your purchase. Your order has been successfully processed.
  - paragraph: "Order ID: TEST-ORD"
  - paragraph: "Amount charged: $100.00"
  - heading "What's Next?" [level=2]
  - list:
    - listitem: • You'll receive a confirmation email shortly
    - listitem: • Your order will be processed within 1-2 business days
    - listitem: • Track your shipment using the tracking number in your email
  - link "Continue Shopping":
    - /url: /
- alert
Test ids on it (test-id: text):
- header: E-Shop Products Cart
- logo-link: E-Shop
- home-link: Products
- cart-link: Cart
- success-container: Order Confirmed! Thank you, <img src=x onerror="console.log(
- success-icon: 
- success-title: Order Confirmed!
- success-greeting: Thank you, <img src=x onerror="console.log('qa-xss-canary')"
- success-message: Thank you for your purchase. Your order has been successfull
- order-id: TEST-ORD
- charged-total: $100.00
- continue-shopping-btn: Continue Shopping
- attempt 3 rejected: it passes with the bug present, on the build the finding was made on, so it does not check the behaviour the finding is about. Assert the value or state the finding says is wrong.
