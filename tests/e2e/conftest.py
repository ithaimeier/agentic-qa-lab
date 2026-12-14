from __future__ import annotations

from typing import Any

import httpx
import pytest


@pytest.fixture(scope="session")
def prices(sut: str) -> dict[str, float]:
    """Product name -> price, from the API so tests follow catalog changes."""
    products: list[dict[str, Any]] = httpx.get(f"{sut}/api/products").json()["products"]
    return {product["name"]: product["price"] for product in products}
