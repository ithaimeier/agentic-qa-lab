"""Shared fixtures. Tests outside tests/unit need the app under test running at QA_BASE_URL.

QA_FAULTS switches seeded faults on for every browser context and API client, which is
how `qa-lab bench --suite` measures which faults this suite catches.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import BrowserContext

from qa_lab.browser import FAULT_COOKIE

BASE_URL = os.environ.get("QA_BASE_URL", "http://localhost:3000").rstrip("/")
FAULTS = os.environ.get("QA_FAULTS", "")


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
