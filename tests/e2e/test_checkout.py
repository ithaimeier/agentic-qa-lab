from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.pages.shop import CartPage, CheckoutPage, Customer, HomePage, SuccessPage


def _cart_with(page: Page, products: dict[str, int]) -> CartPage:
    home = HomePage(page).open()
    for product, quantity in products.items():
        home.add_to_cart(product, times=quantity)
    return CartPage(page).open()


@pytest.mark.parametrize(
    "products",
    [
        {"Wireless Headphones": 1},
        {"Smart Watch": 2, "USB-C Hub": 1},
        {"Laptop Backpack": 1, "Wireless Mouse": 3},
    ],
    ids=["single", "several", "with-backpack"],
)
def test_purchase_charges_the_cart_total_and_empties_the_cart(page: Page, products: dict[str, int]) -> None:
    cart = _cart_with(page, products)
    cart_total, cart_tax = cart.amount("total"), cart.amount("tax")
    cart.checkout()

    checkout = CheckoutPage(page)
    assert checkout.tax() == cart_tax
    assert checkout.total() == cart_total
    checkout.fill(Customer())
    checkout.place_order()

    success = SuccessPage(page).wait()
    assert re.fullmatch(r"ORD-\d+-[A-Z0-9]+", success.order_id())
    assert success.charged() == cart_total

    CartPage(page).open()
    expect(page.get_by_role("heading", name="Your Cart is Empty")).to_be_visible()


def test_empty_cart_cannot_reach_checkout(page: Page) -> None:
    page.goto("/checkout")
    expect(page).to_have_url(re.compile(r"/cart$"))
