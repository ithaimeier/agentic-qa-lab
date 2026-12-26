"""A scriptable stand-in for the browser, so the agent loop runs without Playwright."""

from __future__ import annotations

from pathlib import Path

from qa_lab.browser import ActionError, Signal


class FakeDriver:
    def __init__(
        self, pages: dict[str, str] | None = None, api: dict[str, tuple[int, str]] | None = None
    ) -> None:
        self.pages = pages or {"/": '- heading "Products"'}
        self.api = api or {}
        self.url = "/"
        self.calls: list[str] = []
        self.pending: list[Signal] = []
        self.screenshots: list[Path] = []
        self.delayed_url: str | None = None  # where a timer takes the page, if something waits for it
        self.audit = "No layout, naming or contrast problems found on this page."

    def emit(self, signal: Signal) -> None:
        self.pending.append(signal)

    def path(self) -> str:
        return self.url

    def wait_for_path(self, path: str) -> bool:
        self.calls.append(f"wait_for_path {path}")
        if path == self.delayed_url:
            self.url = path
        return self.url == path

    def navigate(self, path: str) -> None:
        self.calls.append(f"navigate {path}")
        if path not in self.pages:
            raise ActionError(f"no page {path}")
        self.url = path

    def go_back(self) -> None:
        self.calls.append("go_back")

    def click(self, role: str, name: str, exact: bool = True, nth: int | None = None) -> None:
        self.calls.append(f"click {role} {name}")

    def fill(self, label: str, value: str) -> None:
        self.calls.append(f"fill {label}={value}")

    def press(self, key: str) -> None:
        self.calls.append(f"press {key}")

    def snapshot(self) -> str:
        return f"URL: {self.url}\n{self.pages[self.url]}"

    def api_request(self, method: str, path: str, body_text: str | None = None) -> tuple[int, str]:
        self.calls.append(f"api {method} {path}")
        return self.api.get(f"{method} {path}", (404, "{}"))

    def ui_audit(self) -> str:
        self.calls.append(f"ui_audit {self.url}")
        return self.audit

    def screenshot(self, path: Path) -> None:
        self.screenshots.append(path)

    def new_signals(self) -> list[Signal]:
        fresh, self.pending = self.pending, []
        return fresh
