from __future__ import annotations

import re

from playwright.sync_api import Page, expect
from pytest_bdd import given, parsers, scenarios, then, when

from tests.pages.shop import CartPage, CheckoutPage, Customer, HomePage, SuccessPage

scenarios("checkout_validation.feature")


@given(parsers.parse('a cart with "{product}"'))
def cart_with(page: Page, product: str) -> None:
    HomePage(page).open().add_to_cart(product)
    CartPage(page).open().checkout()


@given("the checkout form filled with valid details")
def valid_details(page: Page) -> None:
    CheckoutPage(page).fill(Customer())


@when(parsers.parse('the customer changes "{field}" to "{value}"'))
def change_field(page: Page, field: str, value: str) -> None:
    page.get_by_label(field, exact=True).fill(value)


@when('the customer changes "ZIP Code" to ""')
def clear_zip(page: Page) -> None:
    page.get_by_label("ZIP Code", exact=True).fill("")


@when("tries to pay")
@when("the customer tries to pay")
def pay(page: Page) -> None:
    CheckoutPage(page).place_order()


@then(parsers.parse('the message "{message}" is shown'))
def message_shown(page: Page, message: str) -> None:
    expect(CheckoutPage(page).field_error(message)).to_be_visible()


@then("the customer stays on checkout")
def stays(page: Page) -> None:
    expect(page).to_have_url(re.compile(r"/checkout$"))
    expect(CheckoutPage(page).pay_button).to_be_enabled()


@then("the order is confirmed")
def confirmed(page: Page) -> None:
    SuccessPage(page).wait()
