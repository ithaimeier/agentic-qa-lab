"""A throwaway copy of the test code, where the healer runs the suite and tries its edits.

The healer never touches the repository: it works on a copy of tests/ and pyproject.toml and
hands back a unified diff, which a person (or a CI job opening a pull request) applies.
"""

from __future__ import annotations

import ast
import difflib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from qa_lab.heal.evidence import ACTION_TIMEOUT_ENV, FAILURE_DIR_ENV, Failure, load_failures

# The regression suite the healer looks after. Harness tests (the agent's own browser) and
# persona oracle tests drive the app directly and are not page-object based.
REGRESSION_PATHS = (
    "tests/regression",
    "tests/api",
    "tests/e2e/test_cart.py",
    "tests/e2e/test_checkout.py",
    "tests/e2e/test_product_pages.py",
    "tests/bdd",
)
# The only file the healer may change: how tests find elements, never what they check.
PAGE_OBJECTS = "tests/pages/shop.py"
# A broken locator fails after this long instead of Playwright's 30 s default.
ACTION_TIMEOUT_MS = 5000


@dataclass
class SuiteResult:
    failed: list[str]
    failures: list[Failure] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failed


class HealTarget(Protocol):
    """What the healer needs from the place it works in; the unit tests fake it."""

    def run(self, nodeids: list[str] | None = None) -> SuiteResult: ...

    def read(self, path: str) -> str: ...

    def write(self, path: str, text: str) -> None: ...

    def diff(self) -> str: ...


def _failed_nodeids(output: str) -> list[str]:
    failed = []
    for line in output.splitlines():
        for prefix in ("FAILED ", "ERROR "):
            if line.startswith(prefix):
                failed.append(line[len(prefix) :].split(" - ")[0])
    return failed


def failing_test_source(target: HealTarget, nodeid: str) -> str:
    """The failing test function's source, or its whole file when it is generated (pytest-bdd)."""
    path, _, name = nodeid.partition("::")
    name = name.split("[", 1)[0]
    source = target.read(path)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node) or source
    return source


class Workspace:
    def __init__(self, repo: Path, root: Path, base_url: str, faults: str = "") -> None:
        self.repo, self.root = repo, root
        self.base_url, self.faults = base_url, faults
        self._runs = 0
        root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(repo / "tests", root / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(repo / "pyproject.toml", root / "pyproject.toml")

    def read(self, path: str) -> str:
        return (self.root / path).read_text()

    def write(self, path: str, text: str) -> None:
        (self.root / path).write_text(text)

    def diff(self) -> str:
        before = (self.repo / PAGE_OBJECTS).read_text().splitlines(keepends=True)
        after = self.read(PAGE_OBJECTS).splitlines(keepends=True)
        return "".join(difflib.unified_diff(before, after, f"a/{PAGE_OBJECTS}", f"b/{PAGE_OBJECTS}"))

    def run(self, nodeids: list[str] | None = None, faults: str | None = None) -> SuiteResult:
        """Runs the given tests (default: the regression suite) on its build, or with `faults` on."""
        self._runs += 1
        failure_dir = self.root / "failures" / f"run-{self._runs}"
        env = {
            **os.environ,
            "QA_BASE_URL": self.base_url,
            "QA_FAULTS": self.faults if faults is None else faults,
            FAILURE_DIR_ENV: str(failure_dir),
            ACTION_TIMEOUT_ENV: str(ACTION_TIMEOUT_MS),
        }
        # cwd is the copy: pytest puts it first on sys.path, so `tests` is the copied package.
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                *(nodeids or REGRESSION_PATHS),
                "-q",
                "-p",
                "no:cacheprovider",
                "-rfE",
            ],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        failed = _failed_nodeids(completed.stdout)
        if completed.returncode not in (0, 1) and not failed:
            raise RuntimeError(
                f"pytest could not run (exit {completed.returncode}):\n{completed.stdout[-2000:]}"
            )
        failures = load_failures(failure_dir) if failure_dir.exists() else []
        return SuiteResult(failed=failed, failures=failures)
