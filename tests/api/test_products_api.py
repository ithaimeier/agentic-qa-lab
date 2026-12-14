from __future__ import annotations

import httpx
import pytest

PRODUCT_IDS = [f"prod-{n}" for n in range(1, 7)]


def test_lists_all_products_with_prices(api: httpx.Client) -> None:
    response = api.get("/api/products")
    assert response.status_code == 200
    products = response.json()["products"]
    assert [p["id"] for p in products] == PRODUCT_IDS
    assert all(isinstance(p["price"], float) and p["price"] > 0 for p in products)


@pytest.mark.parametrize("product_id", PRODUCT_IDS)
def test_gets_one_product_and_its_review(api: httpx.Client, product_id: str) -> None:
    product = api.get(f"/api/products/{product_id}")
    assert product.status_code == 200
    assert product.json()["id"] == product_id

    review = api.get(f"/api/products/{product_id}/review")
    assert review.status_code == 200
    body = review.json()
    assert body["productId"] == product_id
    assert body["durationSeconds"] > 0
    assert [s["t"] for s in body["transcript"]] == sorted(s["t"] for s in body["transcript"])
    assert "reference" not in body


@pytest.mark.parametrize("path", ["/api/products/prod-999", "/api/products/prod-999/review"])
def test_unknown_product_is_404_with_json_error(api: httpx.Client, path: str) -> None:
    response = api.get(path)
    assert response.status_code == 404
    assert "prod-999" in response.json()["error"]
