# Regression tests from docs/agent-runs/20261223-223228-security-security

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Negative quantities accepted leading to negative order totals | `tests/regression/test_negative_quantities_accepted_leading_to_negative_o.py` | ✅ kept | 1 |

```python
from __future__ import annotations

from httpx import Client

from tests.pages.shop import Customer


def test_api_orders_rejects_negative_quantities(api: Client, base_url: str) -> None:
    """Placing an order with a negative item quantity must be rejected with HTTP 400."""
    customer = Customer()
    response = api.post(
        "/api/orders",
        json={
            "items": [
                {
                    "productId": "prod-1",
                    "quantity": -5,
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
        },
    )
    assert response.status_code == 400
    data = response.json()
    assert "error" in data
```
