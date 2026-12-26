"""A Playwright browser session the agent drives through tools, plus passive oracles.

The agent acts by accessible role and name (what a screen-reader user would use) and
observes through the page's accessibility tree, not raw HTML or CSS selectors. Console
errors, uncaught exceptions and failed or 5xx requests are collected on every page and
handed to the agent as signals, so crashes are noticed even when the agent is not
looking for them. Console output carrying the injection canary is a separate signal:
it means markup the agent typed into the app was executed as script.
"""

from __future__ import annotations

import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Literal
from urllib.parse import urlparse

from playwright.sync_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Locator,
    Page,
    Playwright,
    Request,
    Response,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

FAULT_COOKIE = "qa_faults"
SNAPSHOT_LIMIT = 8000
BODY_LIMIT = 4000
ACTION_TIMEOUT_MS = 5000
SETTLE_TIMEOUT_MS = 3000
QUIET_MS = 150
DESKTOP = (1280, 900)
XSS_CANARY = "qa-xss-canary"

# Measures what a model cannot judge reliably from an accessibility tree: layout width,
# unnamed controls, missing alt text and WCAG text contrast. Returns plain findings.
UI_AUDIT_JS = r"""
() => {
  const out = [];
  const vw = window.innerWidth;
  const sw = document.documentElement.scrollWidth;
  const describe = (el) => {
    const id = el.getAttribute("data-testid") || el.id;
    const text = (el.innerText || "").trim().replace(/\s+/g, " ").slice(0, 40);
    return `<${el.tagName.toLowerCase()}${id ? ` "${id}"` : ""}>${text ? ` "${text}"` : ""}`;
  };
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && st.display !== "none";
  };
  if (sw > vw + 1) {
    const wide = [...document.body.querySelectorAll("*")]
      .filter((el) => visible(el) && el.getBoundingClientRect().right > vw + 1)
      .sort((a, b) => b.getBoundingClientRect().width - a.getBoundingClientRect().width)
      .slice(0, 3).map((el) => `${describe(el)} is ${Math.round(el.getBoundingClientRect().width)}px wide`);
    out.push(`Horizontal overflow: the page is ${sw}px wide in a ${vw}px viewport. Widest: ${wide.join("; ")}`);
  }
  const named = (el) => {
    if ((el.getAttribute("aria-label") || "").trim()) return true;
    const by = el.getAttribute("aria-labelledby");
    if (by && by.split(/\s+/).some((id) => (document.getElementById(id)?.textContent || "").trim())) return true;
    if (el.labels && [...el.labels].some((l) => l.textContent.trim())) return true;
    if ((el.getAttribute("title") || "").trim()) return true;
    const clone = el.cloneNode(true);
    clone.querySelectorAll('[aria-hidden="true"]').forEach((n) => n.remove());
    if (clone.textContent.trim()) return true;
    return [...el.querySelectorAll("img[alt]")].some((img) => img.alt.trim());
  };
  const unnamed = [...document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea, [role=button]")]
    .filter((el) => visible(el) && !named(el));
  if (unnamed.length) out.push(`${unnamed.length} controls have no accessible name: ${unnamed.slice(0, 4).map(describe).join("; ")}`);
  const noAlt = [...document.querySelectorAll("img")].filter((img) => visible(img) && !img.hasAttribute("alt"));
  if (noAlt.length) out.push(`${noAlt.length} images have no alt attribute`);
  const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
  const lum = ([r, g, b]) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const background = (el) => {
    for (let n = el; n; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (c.length >= 3 && (c.length === 3 || c[3] > 0.5)) return c.slice(0, 3);
    }
    return [255, 255, 255];
  };
  const low = [];
  for (const el of document.body.querySelectorAll("*")) {
    const ownText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!ownText || !visible(el)) continue;
    const st = getComputedStyle(el);
    const [l1, l2] = [lum(rgb(st.color)), lum(background(el))].sort((a, b) => b - a);
    const ratio = (l1 + 0.05) / (l2 + 0.05);
    const size = parseFloat(st.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(st.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) low.push(`${describe(el)} contrast ${ratio.toFixed(2)}:1`);
  }
  if (low.length) out.push(`${low.length} text elements are below WCAG AA contrast: ${low.slice(0, 4).join("; ")}`);
  return out.length ? out.join("\n") : "No layout, naming or contrast problems found on this page.";
}
"""


class ActionError(Exception):
    """An action the agent asked for could not be performed; the message goes back to the agent."""


@dataclass(frozen=True)
class Signal:
    kind: Literal["console-error", "page-error", "http-5xx", "request-failed", "script-injection"]
    detail: str
    url: str

    def describe(self) -> str:
        return f"[{self.kind}] {self.detail} (at {self.url})"


class BrowserSession:
    """One isolated browser context against the app under test, optionally with seeded faults."""

    def __init__(
        self,
        base_url: str,
        faults: tuple[str, ...] = (),
        headless: bool = True,
        trace_path: Path | None = None,
        browser: Browser | None = None,
        viewport: tuple[int, int] = DESKTOP,
        api_prefix: str = "/api/",
        fault_cookie: str = FAULT_COOKIE,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.faults = faults
        self.api_prefix = api_prefix
        self.fault_cookie = fault_cookie
        self.headless = headless
        self.trace_path = trace_path
        self.viewport = viewport
        self.signals: list[Signal] = []
        self._seen = 0
        self._inflight: set[Request] = set()
        self._pw: Playwright | None = None
        self._browser: Browser | None = browser
        self._owns_browser = browser is None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def __enter__(self) -> BrowserSession:
        if self._owns_browser:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=self.headless)
        assert self._browser is not None
        self._context = self._browser.new_context(
            base_url=self.base_url, viewport={"width": self.viewport[0], "height": self.viewport[1]}
        )
        self._context.set_default_timeout(ACTION_TIMEOUT_MS)
        if self.faults:
            self._context.add_cookies(
                [{"name": self.fault_cookie, "value": ",".join(self.faults), "url": self.base_url}]
            )
        if self.trace_path:
            self._context.tracing.start(screenshots=True, snapshots=True)
        self._page = self._context.new_page()
        self._watch(self._page)
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        if self._context is not None:
            if self.trace_path:
                self.trace_path.parent.mkdir(parents=True, exist_ok=True)
                self._context.tracing.stop(path=str(self.trace_path))
            self._context.close()
        if self._owns_browser and self._browser is not None:
            self._browser.close()
        if self._pw is not None:
            self._pw.stop()

    @property
    def page(self) -> Page:
        if self._page is None:
            raise RuntimeError("BrowserSession used outside its `with` block")
        return self._page

    def _watch(self, page: Page) -> None:
        origin = urlparse(self.base_url).netloc

        def on_console(message: ConsoleMessage) -> None:
            if XSS_CANARY in message.text:
                self.signals.append(
                    Signal(
                        "script-injection", f"injected markup ran as script: {message.text[:200]}", page.url
                    )
                )
            elif message.type == "error":
                self.signals.append(Signal("console-error", message.text[:300], page.url))

        def on_page_error(error: PlaywrightError) -> None:
            self.signals.append(Signal("page-error", str(error)[:300], page.url))

        def on_response(response: Response) -> None:
            if response.status >= 500 and urlparse(response.url).netloc == origin:
                self.signals.append(
                    Signal(
                        "http-5xx", f"{response.request.method} {response.url} -> {response.status}", page.url
                    )
                )

        def on_request_failed(request: Request) -> None:
            self._inflight.discard(request)
            failure = request.failure or ""
            if urlparse(request.url).netloc == origin and "ERR_ABORTED" not in failure:
                self.signals.append(
                    Signal("request-failed", f"{request.method} {request.url}: {failure}", page.url)
                )

        page.on("console", on_console)
        page.on("pageerror", on_page_error)
        page.on("response", on_response)
        page.on("requestfailed", on_request_failed)
        page.on("request", self._inflight.add)
        page.on("requestfinished", self._inflight.discard)

    def new_signals(self) -> list[Signal]:
        fresh = self.signals[self._seen :]
        self._seen = len(self.signals)
        return fresh

    def _settle(self) -> None:
        """Waits until the requests an action started, and any navigation they lead to, are done.

        A click can start a fetch whose response triggers a client-side navigation, which
        fetches again. wait_for_load_state("networkidle") does not cover this: it only
        tracks the document load and returns at once after it. Instead, requests are
        tracked as they start and finish, and the page counts as settled after two quiet
        polls in a row, so the next observation shows the result rather than a loading state.
        """
        deadline = time.monotonic() + SETTLE_TIMEOUT_MS / 1000
        quiet_polls = 0
        while quiet_polls < 2 and time.monotonic() < deadline:
            self.page.wait_for_timeout(QUIET_MS)  # also lets Playwright deliver request events
            quiet_polls = 0 if self._inflight else quiet_polls + 1
        with suppress(PlaywrightTimeout):
            self.page.wait_for_load_state("load", timeout=SETTLE_TIMEOUT_MS)

    def path(self) -> str:
        """The current path, asked of the page itself: page.url can lag behind a client-side navigation."""
        try:
            return str(self.page.evaluate("location.pathname"))
        except PlaywrightError:  # mid-navigation
            return urlparse(self.page.url).path

    def wait_for_path(self, path: str) -> bool:
        """Waits for a navigation no request announces, such as one behind a timer; False if it never comes."""
        try:
            self.page.wait_for_function("path => location.pathname === path", arg=path)
        except PlaywrightTimeout:
            return False
        self._settle()
        return True

    def navigate(self, path: str) -> None:
        if not path.startswith("/"):
            raise ActionError("Only paths on the app under test are allowed, e.g. '/cart'.")
        self.page.goto(path)
        self._settle()

    def go_back(self) -> None:
        self.page.go_back()
        self._settle()

    def _await_match(self, locator: Locator) -> int:
        # count() does not wait. After client-side navigation the next page can still be
        # rendering, which a replay with no snapshot in between hits every time.
        with suppress(PlaywrightTimeout):
            locator.first.wait_for(state="attached", timeout=SETTLE_TIMEOUT_MS)
        return locator.count()

    def click(self, role: str, name: str, exact: bool = True, nth: int | None = None) -> None:
        locator = self.page.get_by_role(role, name=name, exact=exact)  # type: ignore[arg-type]
        count = self._await_match(locator)
        if count == 0:
            raise ActionError(f'No {role} named "{name}" on the page. Take a snapshot to see what is there.')
        if count > 1 and nth is None:
            raise ActionError(f'{count} {role}s are named "{name}". Pass nth (0-based) to pick one.')
        try:
            locator.nth(nth or 0).click()
        except PlaywrightTimeout as error:
            raise ActionError(
                f'{role} "{name}" could not be clicked: {error.message.splitlines()[0]}'
            ) from error
        self._settle()

    def fill(self, label: str, value: str) -> None:
        field = self.page.get_by_label(label, exact=True)
        count = self._await_match(field)
        if count != 1:
            raise ActionError(f'Expected one field labelled "{label}", found {count}.')
        field.fill(value)

    def press(self, key: str) -> None:
        self.page.keyboard.press(key)
        self._settle()

    def snapshot(self) -> str:
        tree = self.page.locator("body").aria_snapshot()
        if len(tree) > SNAPSHOT_LIMIT:
            tree = tree[:SNAPSHOT_LIMIT] + "\n… (truncated)"
        return f"URL: {self.page.url}\nTitle: {self.page.title()}\n\n{tree}"

    def api_request(self, method: str, path: str, body_text: str | None = None) -> tuple[int, str]:
        """Calls the app's API with the session's cookies; the body is sent verbatim so it can be malformed."""
        if not path.startswith(self.api_prefix):
            raise ActionError(f"api_request only calls the app's own {self.api_prefix} routes.")
        if self._context is None:
            raise RuntimeError("BrowserSession used outside its `with` block")
        response = self._context.request.fetch(
            path,
            method=method,
            data=body_text,
            headers={"Content-Type": "application/json"} if body_text is not None else None,
            fail_on_status_code=False,
        )
        text = response.text()
        return response.status, text[:BODY_LIMIT]

    def ui_audit(self) -> str:
        """Layout, naming and contrast checks of the current page, measured in the browser."""
        self._settle()
        return str(self.page.evaluate(UI_AUDIT_JS))

    def screenshot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(path), full_page=True)
