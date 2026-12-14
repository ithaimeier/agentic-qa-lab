from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.pages.shop import CartPage, HomePage

HEADPHONES = "Wireless Headphones"
WATCH = "Smart Watch"


@pytest.mark.parametrize("quantity", [1, 2, 3, 5])
def test_line_total_and_summary_follow_quantity(page: Page, prices: dict[str, float], quantity: int) -> None:
    HomePage(page).open().add_to_cart(HEADPHONES, times=quantity)
    cart = CartPage(page).open()
    expect(cart.quantity(HEADPHONES)).to_have_text(str(quantity))

    expected = round(prices[HEADPHONES] * quantity, 2)
    assert cart.amount("cart-item-total") == expected
    assert cart.amount("subtotal") == expected
    assert cart.amount("tax") == round(expected * 0.1, 2)
    assert cart.amount("total") == round(expected + round(expected * 0.1, 2), 2)


def test_header_badge_counts_units(page: Page) -> None:
    home = HomePage(page).open()
    home.add_to_cart(HEADPHONES, times=2)
    home.add_to_cart(WATCH)
    expect(home.cart_badge).to_have_text("3")


def test_decreasing_below_one_removes_the_line(page: Page) -> None:
    HomePage(page).open().add_to_cart(HEADPHONES)
    cart = CartPage(page).open()
    cart.decrease(HEADPHONES)
    expect(page.get_by_role("heading", name="Your Cart is Empty")).to_be_visible()


def test_remove_removes_exactly_that_line(page: Page) -> None:
    home = HomePage(page).open()
    home.add_to_cart(HEADPHONES)
    home.add_to_cart(WATCH)
    cart = CartPage(page).open()
    cart.remove(WATCH)
    expect(cart.line(WATCH)).to_have_count(0)
    expect(cart.line(HEADPHONES)).to_have_count(1)


def test_cart_survives_a_reload(page: Page) -> None:
    HomePage(page).open().add_to_cart(WATCH)
    cart = CartPage(page).open()
    page.reload()
    expect(cart.quantity(WATCH)).to_have_text("1")
