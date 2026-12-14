from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.pages.shop import ProductPage

PRODUCT_IDS = [f"prod-{n}" for n in range(1, 7)]


def _seconds(clock: str) -> int:
    minutes, seconds = clock.split(":")
    return int(minutes) * 60 + int(seconds)


@pytest.mark.parametrize("product_id", PRODUCT_IDS)
def test_product_page_renders_review_and_summary_without_errors(page: Page, product_id: str) -> None:
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

    product = ProductPage(page).open(product_id)
    expect(page.get_by_test_id("product-title")).to_be_visible()
    expect(page.get_by_test_id("video-review")).to_be_visible()
    expect(product.summary.get_by_test_id("summary-text")).not_to_be_empty()

    duration = _seconds(page.get_by_test_id("video-duration").inner_text())
    moments = product.summary.get_by_test_id("summary-key-moments").get_by_role("listitem").all_inner_texts()
    assert moments, "the summary lists no key moments"
    for moment in moments:
        clock = re.match(r"(\d+:\d{2})", moment)
        assert clock, f"key moment without a valid time: {moment!r}"
        assert _seconds(clock.group(1)) <= duration, f"{moment!r} is after the end of the video"

    expect(product.summary.get_by_test_id("summary-sentiment")).to_have_text(
        re.compile(r"Overall: (positive|mixed|negative)$")
    )
    assert errors == []


def test_unknown_product_shows_not_found(page: Page) -> None:
    ProductPage(page).open("prod-999")
    expect(page.get_by_role("heading", name="Product not found")).to_be_visible()
