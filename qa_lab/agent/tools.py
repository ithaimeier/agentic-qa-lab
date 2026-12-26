"""The agent's tools: JSON schemas the model sees and the dispatcher that runs them.

Tools are deliberately few and high-level. Each returns a short text result plus any
new oracle signals, and every call is logged as an `Action` so findings can be replayed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from qa_lab.agent.models import Action, Finding, FindingReport
from qa_lab.browser import ActionError, Signal

ROLES = ["button", "link", "checkbox", "textbox", "tab", "combobox", "menuitem", "group"]


class Driver(Protocol):
    """What the tools need from a browser; `BrowserSession` implements it, tests use a fake."""

    def navigate(self, path: str) -> None: ...
    def go_back(self) -> None: ...
    def click(self, role: str, name: str, exact: bool = True, nth: int | None = None) -> None: ...
    def fill(self, label: str, value: str) -> None: ...
    def press(self, key: str) -> None: ...
    def snapshot(self) -> str: ...
    def api_request(self, method: str, path: str, body_text: str | None = None) -> tuple[int, str]: ...
    def screenshot(self, path: Path) -> None: ...
    def ui_audit(self) -> str: ...
    def new_signals(self) -> list[Signal]: ...
    def path(self) -> str: ...
    def wait_for_path(self, path: str) -> bool: ...


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


TOOLS: list[dict[str, Any]] = [
    _tool(
        "snapshot",
        "Return the current URL, title and accessibility tree of the page. Use it to see what is on screen "
        "and to find the role and accessible name of controls before acting.",
        {},
        [],
    ),
    _tool(
        "navigate",
        "Open a path of the app under test, e.g. '/', '/cart', '/products/prod-2'.",
        {"path": {"type": "string"}},
        ["path"],
    ),
    _tool("go_back", "Go back in browser history.", {}, []),
    _tool(
        "click",
        "Click an element by ARIA role and accessible name, as shown in the snapshot. If several elements "
        "share the name, pass nth (0-based), otherwise null.",
        {
            "role": {"type": "string", "enum": ROLES},
            "name": {"type": "string"},
            "nth": {"type": ["integer", "null"]},
        },
        ["role", "name", "nth"],
    ),
    _tool(
        "fill",
        "Replace the value of a form field identified by its exact label text.",
        {"label": {"type": "string"}, "value": {"type": "string"}},
        ["label", "value"],
    ),
    _tool(
        "press",
        "Press a keyboard key on the focused element, e.g. 'Enter' or 'Tab'.",
        {"key": {"type": "string"}},
        ["key"],
    ),
    _tool(
        "api_request",
        "Call one of the app's {api_prefix} routes with the browser's cookies. body_text is sent verbatim as the "
        "request body (it may be deliberately invalid JSON), or null for no body.",
        {
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
            "path": {"type": "string"},
            "body_text": {"type": ["string", "null"]},
        },
        ["method", "path", "body_text"],
    ),
    _tool(
        "ui_audit",
        "Measure the current page in the browser: horizontal overflow, controls without an accessible "
        "name, images without alt text, and text below WCAG AA contrast.",
        {},
        [],
    ),
    _tool(
        "report_finding",
        "Report one bug you have observed. Report each distinct bug once, with steps someone else can "
        "follow from a fresh session, and expected versus actual behaviour.",
        {
            "title": {"type": "string"},
            "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
            "category": {
                "type": "string",
                "enum": ["functional", "calculation", "validation", "crash", "api", "ai-output", "ui"],
            },
            "steps_to_reproduce": {"type": "array", "items": {"type": "string"}},
            "expected": {"type": "string"},
            "actual": {"type": "string"},
        },
        ["title", "severity", "category", "steps_to_reproduce", "expected", "actual"],
    ),
    _tool(
        "finish",
        "End the session when the charter is covered or nothing useful is left to try.",
        {"summary": {"type": "string", "description": "What was covered and what was not."}},
        ["summary"],
    ),
]


OPTIONAL_TOOLS = {"ui_audit"}


def tools_for(extra: tuple[str, ...] = (), api_prefix: str = "/api/") -> list[dict[str, Any]]:
    """The core tools plus the optional ones a persona asks for, in a fixed order."""
    chosen = [tool for tool in TOOLS if tool["name"] not in OPTIONAL_TOOLS or tool["name"] in extra]
    return [
        {**tool, "description": tool["description"].replace("{api_prefix}", api_prefix)} for tool in chosen
    ]


class ToolBox:
    """Runs tool calls against a driver and keeps the action log, findings and signals."""

    def __init__(self, driver: Driver, artifacts_dir: Path) -> None:
        self.driver = driver
        self.artifacts_dir = artifacts_dir
        self.actions: list[Action] = []
        self.findings: list[Finding] = []
        self.signals: list[Signal] = []
        self.finished_summary: str | None = None

    def run(self, name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
        """Executes one call; returns the text for the tool_result and whether it was an error."""
        page = self.driver.path()
        try:
            text = self._dispatch(name, tool_input)
            ok = True
        except ActionError as error:
            text, ok = f"Error: {error}", False
        except ValidationError as error:
            text, ok = f"Error: invalid input: {error.errors()[0]['msg']}", False
        fresh = self.driver.new_signals()
        self.signals.extend(fresh)
        if fresh:
            text += "\n\nNew signals since the last action:\n" + "\n".join(s.describe() for s in fresh)
        if name not in {"report_finding", "finish", "snapshot"}:
            self.actions.append(
                Action(
                    index=len(self.actions), tool=name, input=tool_input, ok=ok, result=text[:500], page=page
                )
            )
        return text, not ok

    def _dispatch(self, name: str, args: dict[str, Any]) -> str:
        match name:
            case "snapshot":
                return self.driver.snapshot()
            case "navigate":
                self.driver.navigate(args["path"])
                return f"Navigated to {args['path']}."
            case "go_back":
                self.driver.go_back()
                return "Went back."
            case "click":
                self.driver.click(args["role"], args["name"], nth=args.get("nth"))
                return f'Clicked {args["role"]} "{args["name"]}".'
            case "fill":
                self.driver.fill(args["label"], args["value"])
                return f'Filled "{args["label"]}".'
            case "press":
                self.driver.press(args["key"])
                return f"Pressed {args['key']}."
            case "api_request":
                status, body = self.driver.api_request(args["method"], args["path"], args.get("body_text"))
                return f"HTTP {status}\n{body}"
            case "ui_audit":
                return self.driver.ui_audit()
            case "report_finding":
                return self._report(FindingReport.model_validate(args))
            case "finish":
                self.finished_summary = args["summary"]
                return "Session finished."
            case _:
                raise ActionError(f"Unknown tool {name}")

    def _report(self, report: FindingReport) -> str:
        finding_id = f"F{len(self.findings) + 1}"
        screenshot = self.artifacts_dir / "screenshots" / f"{finding_id}.png"
        self.driver.screenshot(screenshot)
        recent = [s.describe() for s in self.signals[-5:]]
        self.findings.append(
            Finding(
                **report.model_dump(),
                id=finding_id,
                after_action=len(self.actions),
                page=self.driver.path(),
                signals=recent,
                screenshot=str(screenshot),
            )
        )
        return f"Recorded finding {finding_id}. Continue exploring the charter."
