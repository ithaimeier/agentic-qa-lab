"""Page objects for the shop, located by role and accessible name like a user would."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from playwright.sync_api import Locator, Page, expect


def money(text: str) -> float:
    match = re.search(r"\$([\d,]+\.\d{2})", text)
    if not match:
        raise AssertionError(f"no amount in {text!r}")
    return float(match.group(1).replace(",", ""))


@dataclass(frozen=True)
class Customer:
    email: str = "dana@example.com"
    full_name: str = "Dana Levi"
    address: str = "12 Herzl Street"
    city: str = "Haifa"
    zip_code: str = "31000"
    card_number: str = "4242 4242 4242 4242"
    expiry: str = "12/29"
    cvc: str = "123"


class HomePage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def open(self) -> HomePage:
        self.page.goto("/")
        expect(self.page.get_by_role("heading", name="Products")).to_be_visible()
        return self

    def add_to_cart(self, product: str, times: int = 1) -> None:
        for _ in range(times):
            self.page.get_by_role("button", name=f"Add {product} to cart").click()

    @property
    def cart_badge(self) -> Locator:
        return self.page.get_by_test_id("cart-count")


class CartPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def open(self) -> CartPage:
        self.page.goto("/cart")
        return self

    def line(self, product: str) -> Locator:
        return self.page.get_by_test_id(re.compile(r"^cart-item-prod-")).filter(has_text=product)

    def quantity(self, product: str) -> Locator:
        return self.page.get_by_label(f"Quantity of {product}", exact=True)

    def increase(self, product: str) -> None:
        self.page.get_by_role("button", name=f"Increase quantity of {product}").click()

    def decrease(self, product: str) -> None:
        self.page.get_by_role("button", name=f"Decrease quantity of {product}").click()

    def remove(self, product: str) -> None:
        self.page.get_by_role("button", name=f"Remove {product}").click()

    def amount(self, test_id: str) -> float:
        return money(self.page.get_by_test_id(test_id).inner_text())

    def checkout(self) -> None:
        self.page.get_by_role("link", name="Proceed to Checkout").click()
        # The link navigates on the client. Wait for the next page, so that whatever comes next
        # (page.evaluate, a screenshot) sees checkout and not the cart.
        expect(self.page.get_by_role("heading", name="Checkout", exact=True)).to_be_visible()


class CheckoutPage:
    FIELDS: ClassVar[dict[str, str]] = {
        "email": "Email",
        "full_name": "Full Name",
        "address": "Address",
        "city": "City",
        "zip_code": "ZIP Code",
        "card_number": "Card Number",
        "expiry": "Expiry Date",
        "cvc": "CVC",
    }

    def __init__(self, page: Page) -> None:
        self.page = page

    def fill(self, customer: Customer) -> None:
        for attribute, label in self.FIELDS.items():
            self.page.get_by_label(label, exact=True).fill(getattr(customer, attribute))

    @property
    def pay_button(self) -> Locator:
        return self.page.get_by_role("button", name=re.compile(r"^Pay \$"))

    def place_order(self) -> None:
        self.pay_button.click()

    def total(self) -> float:
        return money(self.page.get_by_test_id("order-total").inner_text())

    def tax(self) -> float:
        return money(self.page.get_by_test_id("order-tax").inner_text())

    def field_error(self, message: str) -> Locator:
        return self.page.get_by_text(message, exact=True)


class SuccessPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def wait(self) -> SuccessPage:
        expect(self.page.get_by_role("heading", name="Order Confirmed!")).to_be_visible()
        return self

    def order_id(self) -> str:
        return self.page.get_by_test_id("order-id").inner_text()

    def charged(self) -> float:
        return money(self.page.get_by_test_id("charged-total").inner_text())


class ProductPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def open(self, product_id: str) -> ProductPage:
        self.page.goto(f"/products/{product_id}")
        return self

    @property
    def summary(self) -> Locator:
        return self.page.get_by_test_id("ai-summary")
