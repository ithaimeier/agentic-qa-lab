"""What a failed test leaves behind for triage: the error, where it was raised, and the page.

The suite's conftest writes one JSON record per failed test when QA_FAILURE_DIR is set: the
pytest hook adds the error and the stack frames inside tests/, and the page fixture adds the
page as it was at the failure (URL, accessibility snapshot, console errors and 5xx responses).
The accessibility snapshot has no test ids, so the page's data-testid values are listed too:
without them a renamed test id cannot be told from a missing element.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

FAILURE_DIR_ENV = "QA_FAILURE_DIR"
ACTION_TIMEOUT_ENV = "QA_ACTION_TIMEOUT_MS"
MAX_MESSAGE = 3000
MAX_SNAPSHOT = 6000
MAX_TEST_IDS = 80
# Every element with a test id, with the start of its text, as `test-id: text`.
TEST_IDS_JS = """() => [...document.querySelectorAll('[data-testid]')].map(
  (element) => `${element.dataset.testid}: ${(element.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 60)}`
)"""
PAGE_OBJECTS = "tests/pages/"


@dataclass(frozen=True)
class Frame:
    path: str
    line: int
    function: str


@dataclass
class Failure:
    nodeid: str
    error_type: str
    message: str
    # Frames inside the tests folder, outermost first.
    frames: list[Frame] = field(default_factory=list)
    url: str | None = None
    page_snapshot: str | None = None
    page_errors: list[str] = field(default_factory=list)
    page_test_ids: list[str] = field(default_factory=list)

    @property
    def signature(self) -> str:
        """Failures that break at the same line for the same reason share one cause."""
        in_pages = [frame for frame in self.frames if frame.path.startswith(PAGE_OBJECTS)]
        frames = in_pages or self.frames
        where = f"{frames[-1].path}:{frames[-1].line}" if frames else "unknown location"
        return f"{self.error_type} at {where}"


def _record_path(directory: Path, nodeid: str) -> Path:
    return directory / f"{hashlib.sha1(nodeid.encode()).hexdigest()[:16]}.json"


def record_failure(directory: Path, nodeid: str, error: BaseException, frames: list[Frame]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    failure = Failure(
        nodeid=nodeid,
        error_type=type(error).__name__,
        message=str(error)[:MAX_MESSAGE],
        frames=frames,
    )
    _record_path(directory, nodeid).write_text(json.dumps(asdict(failure), indent=1))


def record_page_state(
    directory: Path,
    nodeid: str,
    url: str,
    snapshot: str | None,
    errors: list[str],
    test_ids: list[str] | None = None,
) -> None:
    path = _record_path(directory, nodeid)
    if not path.exists():  # the failure happened outside the test body (setup or teardown)
        return
    data: dict[str, Any] = json.loads(path.read_text())
    data.update(
        url=url,
        page_snapshot=(snapshot or "")[:MAX_SNAPSHOT] or None,
        page_errors=errors[:20],
        page_test_ids=(test_ids or [])[:MAX_TEST_IDS],
    )
    path.write_text(json.dumps(data, indent=1))


def load_failures(directory: Path) -> list[Failure]:
    failures = []
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text())
        data["frames"] = [Frame(**frame) for frame in data["frames"]]
        failures.append(Failure(**data))
    return sorted(failures, key=lambda failure: failure.nodeid)
