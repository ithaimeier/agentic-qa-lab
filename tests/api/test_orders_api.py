from __future__ import annotations

import copy
import re
from typing import Any

import httpx
import pytest

VALID: dict[str, Any] = {
    "items": [{"productId": "prod-1", "quantity": 2}, {"productId": "prod-3", "quantity": 1}],
    "customer": {
        "email": "dana@example.com",
        "fullName": "Dana Levi",
        "address": "12 Herzl Street",
        "city": "Haifa",
        "zipCode": "31000",
    },
}


def _order(**changes: Any) -> dict[str, Any]:
    order = copy.deepcopy(VALID)
    for path, value in changes.items():
        target = order
        *parents, leaf = path.split("__")
        for key in parents:
            target = target[int(key)] if key.isdigit() else target[key]
        target[leaf] = value
    return order


def test_valid_order_is_created_with_a_server_side_total(api: httpx.Client) -> None:
    response = api.post("/api/orders", json=VALID)
    assert response.status_code == 201
    body = response.json()
    assert re.fullmatch(r"ORD-\d+-[A-Z0-9]+", body["orderId"])
    subtotal = round(99.99 * 2 + 49.99, 2)
    assert body["subtotal"] == subtotal
    assert body["total"] == round(subtotal + round(subtotal * 0.1, 2), 2)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"items": []}, "items"),
        ({"items__0__productId": "prod-999"}, "items[0].productId"),
        ({"items__0__quantity": 0}, "items[0].quantity"),
        ({"items__0__quantity": 1.5}, "items[0].quantity"),
        ({"items__0__quantity": 100}, "items[0].quantity"),
        ({"customer__email": "not-an-email"}, "email"),
        ({"customer__fullName": "Al"}, "fullName"),
        ({"customer__address": ""}, "address"),
        ({"customer__city": "X"}, "city"),
        ({"customer__zipCode": ""}, "zipCode"),
        ({"customer__zipCode": "1234"}, "zipCode"),
        ({"customer__zipCode": "ABCDE"}, "zipCode"),
    ],
    ids=lambda value: str(value),
)
def test_invalid_order_is_rejected_with_field_details(
    api: httpx.Client, change: dict[str, Any], field: str
) -> None:
    response = api.post("/api/orders", json=_order(**change))
    assert response.status_code == 400
    body = response.json()
    assert body["error"] == "Invalid order"
    assert field in body["details"]


@pytest.mark.parametrize("raw", ["", "{not json", "[]", "null"])
def test_malformed_body_is_a_400_not_a_500(api: httpx.Client, raw: str) -> None:
    response = api.post("/api/orders", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
