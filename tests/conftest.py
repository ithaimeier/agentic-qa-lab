"""Shared fixtures. Tests outside tests/unit need the app under test running at QA_BASE_URL.

QA_FAULTS switches seeded faults on for every browser context and API client, which is
how `qa-lab bench --suite` measures which faults this suite catches.

QA_FAILURE_DIR makes every failed test leave evidence for triage (see qa_lab/heal/evidence.py),
and QA_ACTION_TIMEOUT_MS shortens Playwright's action timeout so a broken locator fails fast.
"""

from __future__ import annotations

import os
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError

from qa_lab.browser import FAULT_COOKIE
from qa_lab.heal.evidence import (
    ACTION_TIMEOUT_ENV,
    FAILURE_DIR_ENV,
    TEST_IDS_JS,
    Frame,
    record_failure,
    record_page_state,
)

BASE_URL = os.environ.get("QA_BASE_URL", "http://localhost:3000").rstrip("/")
FAULTS = os.environ.get("QA_FAULTS", "")
FAILURE_DIR = os.environ.get(FAILURE_DIR_ENV)
ACTION_TIMEOUT_MS = int(os.environ.get(ACTION_TIMEOUT_ENV) or 0)
TESTS_DIR = Path(__file__).parent
CALL_FAILED = pytest.StashKey[bool]()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    unit_dir = Path(__file__).parent / "unit"
    for item in items:
        if unit_dir not in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.sut)


@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE_URL


@pytest.fixture(scope="session")
def sut(base_url: str) -> str:
    try:
        httpx.get(f"{base_url}/api/products", timeout=5).raise_for_status()
    except httpx.HTTPError as error:
        pytest.exit(f"The app under test is not reachable at {base_url} ({error}). Start it: see README.", 2)
    return base_url


@pytest.fixture(scope="session")
def prices(sut: str) -> dict[str, float]:
    """Product name -> price, from the API so tests follow catalog changes."""
    products: list[dict[str, Any]] = httpx.get(f"{sut}/api/products").json()["products"]
    return {product["name"]: product["price"] for product in products}


@pytest.fixture
def api(sut: str) -> Iterator[httpx.Client]:
    cookies = {FAULT_COOKIE: FAULTS} if FAULTS else None
    with httpx.Client(base_url=sut, cookies=cookies, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any], base_url: str) -> dict[str, Any]:
    return {**browser_context_args, "base_url": base_url, "viewport": {"width": 1280, "height": 900}}


@pytest.fixture
def context(context: BrowserContext, sut: str) -> BrowserContext:
    if FAULTS:
        context.add_cookies([{"name": FAULT_COOKIE, "value": FAULTS, "url": sut}])
    return context


def _frames(error: pytest.ExceptionInfo[BaseException]) -> list[Frame]:
    frames = []
    for entry in error.traceback:
        path = Path(str(entry.path))
        if TESTS_DIR in path.parents:
            frames.append(Frame(path.relative_to(TESTS_DIR.parent).as_posix(), entry.lineno + 1, entry.name))
    return frames


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if report.when == "call":
        item.stash[CALL_FAILED] = report.failed
        if report.failed and FAILURE_DIR and call.excinfo is not None:
            record_failure(Path(FAILURE_DIR), item.nodeid, call.excinfo.value, _frames(call.excinfo))
    return report


def _aria_snapshot(page: Page) -> str | None:
    try:
        return page.locator("body").aria_snapshot(timeout=3000)
    except PlaywrightError:
        return None


def _test_ids(page: Page) -> list[str]:
    try:
        return list(page.evaluate(TEST_IDS_JS))
    except PlaywrightError:
        return []


@pytest.fixture
def page(page: Page, request: pytest.FixtureRequest) -> Iterator[Page]:
    if ACTION_TIMEOUT_MS:
        page.set_default_timeout(ACTION_TIMEOUT_MS)
    errors: list[str] = []
    if FAILURE_DIR:
        page.on(
            "console",
            lambda message: (
                errors.append(f"console error: {message.text}") if message.type == "error" else None
            ),
        )
        page.on("pageerror", lambda error: errors.append(f"uncaught exception: {error}"))
        page.on(
            "response",
            lambda response: (
                errors.append(f"{response.status} {response.request.method} {response.url}")
                if response.status >= 500
                else None
            ),
        )
    yield page
    if FAILURE_DIR and request.node.stash.get(CALL_FAILED, False):
        record_page_state(
            Path(FAILURE_DIR), request.node.nodeid, page.url, _aria_snapshot(page), errors, _test_ids(page)
        )
