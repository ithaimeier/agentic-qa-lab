"""Turns a confirmed finding into a regression test, kept only when it is shown to catch the bug.

A model writes the test from the finding, the agent's action log, the product spec and the
page objects. Whether the test is any good is then decided by running it, not by reading it:

1. Static checks: it parses, has a test function and a check, imports only what a test of this
   suite needs, has no fixed waits, and does not touch the fault switch.
2. It passes on the build without the bug. A test that fails here asserts something wrong,
   often the buggy value it was shown.
3. It fails with the bug on, on a check (an expect() or assert). A test that passes here does
   not test the finding; one that fails on a timeout or an error proves only that something
   broke, not that the wrong behaviour was seen.
4. It passes again without the bug, so it is not flaky.

A failed check goes back to the model with the test output, up to MAX_ATTEMPTS times. Only an
accepted test is written to tests/regression/, where it runs with the rest of the suite.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

from qa_lab.agent.models import Action, Finding
from qa_lab.heal.workspace import SuiteResult
from qa_lab.llm import ChatModel, ModelError, QuotaExhausted, Usage
from qa_lab.targets import load_target

# This repo's own suite tests the qa-shop target, so its spec is the one that applies.
PRODUCT_SPEC = load_target("qa-shop").spec

GENERATED_DIR = "tests/regression"
PAGE_OBJECTS = "tests/pages/shop.py"
STYLE_EXAMPLE = "tests/e2e/test_checkout.py"
MAX_ATTEMPTS = 3
MAX_RESULT_CHARS = 300
MAX_OUTPUT_CHARS = 1500
MAX_PAGE_CHARS = 4000

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "re",
        "json",
        "math",
        "decimal",
        "pytest",
        "httpx",
        "playwright.sync_api",
        "tests.pages.shop",
        "qa_lab.browser",
    }
)
# Fixed waits make tests slow and flaky; the fault switch belongs to the suite, never to a test.
FORBIDDEN = re.compile(r"wait_for_timeout|time\.sleep|qa_faults|QA_FAULTS|FAULT_COOKIE|add_cookies")
CHECKS = re.compile(r"\bexpect\(|\bassert\b")
CODE_BLOCK = re.compile(r"```(?:python|py)?\n(.*?)```", re.DOTALL)

SYSTEM = """\
You write one pytest regression test for a bug that exploratory testing found in a web shop and
confirmed by replaying it. The test joins a Playwright and pytest suite that runs on every
change, so it must pass on a correct build and fail while this bug is present.

Rules:
- State the correct behaviour, from the product spec and the catalog. Never assert the buggy
  values from the report: compute what is right (prices come from GET /api/products).
- Fail on a check: expect(...) or assert statements about the behaviour the finding is about,
  so that with the bug present the test fails on that check, not on a timeout.
- Build on the page objects in tests/pages/shop.py: their locators are known to match the page.
  Anything else must come from the page as shown below (roles, accessible names, test ids);
  never invent a test id, label or name.
- No fixed waits (wait_for_timeout, time.sleep): expect() waits by itself.
- Never read or set the qa_faults cookie or QA_FAULTS: the suite switches bugs on from outside.
- Fixtures: `page` (a Playwright Page with base_url set, so page.goto("/cart") works, at
  1280x900; call page.set_viewport_size({"width": 390, "height": 844}) for a phone), `prices`
  (product name -> price, from the catalog), `api` (an httpx.Client with base_url set; GET
  /api/products returns {"products": [{"id", "name", "price", ...}]}) and `base_url`.
- Imports only from: re, json, math, decimal, pytest, httpx, playwright.sync_api,
  tests.pages.shop, qa_lab.browser.
- Check only the behaviour the finding is about, so that a failure points at this bug and no
  other. Add no general checks (audits, canaries, error listeners) the finding does not need.
- Only for a layout, naming, alt text or contrast finding: `page.evaluate(UI_AUDIT_JS)` with
  `from qa_lab.browser import UI_AUDIT_JS` measures the page and returns exactly
  "No layout, naming or contrast problems found on this page." when it is clean.
- Only for a script injection finding: type the payload <img src=x onerror="console.log('qa-xss-canary')">
  where the finding did, collect console messages with page.on("console", ...) before acting,
  and assert none contains "qa-xss-canary" (XSS_CANARY in qa_lab.browser).
- One test function, named after the behaviour that must hold, with a one-line docstring.
  Parametrize it only when the finding shows the bug across inputs.

Answer with the complete file in one ```python block and nothing else.
"""


# Takes the code and the path it will have; returns the code fixed and formatted, and the lint
# problems that are left.
Tidy = Callable[[str, str], tuple[str, list[str]]]


def ruff_tidy(code: str, path: str) -> tuple[str, list[str]]:
    """Fixes and formats a candidate with the repo's ruff settings, so CI's lint passes on it."""
    ruff = [sys.executable, "-m", "ruff"]
    fixed = subprocess.run(
        [*ruff, "check", "--fix", "--output-format", "concise", "--stdin-filename", path, "-"],
        input=code,
        capture_output=True,
        text=True,
        check=False,
    )
    code = fixed.stdout or code
    formatted = subprocess.run(
        [*ruff, "format", "--stdin-filename", path, "-"],
        input=code,
        capture_output=True,
        text=True,
        check=False,
    )
    code = formatted.stdout if formatted.returncode == 0 else code
    left = [line for line in fixed.stderr.splitlines() if line.startswith(path)] if fixed.returncode else []
    return code, left


class CandidateRunner(Protocol):
    """Where candidate tests run: a throwaway copy of the suite (the unit tests fake it)."""

    def run(self, nodeids: list[str] | None = None, faults: str | None = None) -> SuiteResult: ...

    def read(self, path: str) -> str: ...

    def write(self, path: str, text: str) -> None: ...


@dataclass
class GeneratedTest:
    finding: str
    title: str
    faults: str
    path: str
    accepted: bool
    attempts: int
    notes: list[str] = field(default_factory=list)
    # Every candidate that was right without the bug also passed with it: either the finding is
    # wrong or the tests missed the bug. A person has to look.
    suspect: bool = False
    # Every candidate as it was run, rejected ones included, for review.
    candidates: list[str] = field(default_factory=list)
    code: str = ""
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class Rejected(Exception):
    """A candidate failed a check; the message goes back to the model."""


class AfterCleanPass(Rejected):
    """A candidate that was right on the build without the bug, rejected at a later step."""


class MissedTheBug(AfterCleanPass):
    """A candidate passed with the bug on: it does not catch it, or the finding is wrong."""


def regression_path(title: str, taken: set[str]) -> str:
    """tests/regression/test_<title>.py, numbered if that name is taken."""
    stem = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:50].rstrip("_") or "finding"
    path, n = f"{GENERATED_DIR}/test_{stem}.py", 2
    while path in taken:
        path, n = f"{GENERATED_DIR}/test_{stem}_{n}.py", n + 1
    return path


def extract_code(answer: str) -> str:
    blocks = CODE_BLOCK.findall(answer)
    if not blocks:
        raise Rejected("the answer has no ```python block")
    return str(max(blocks, key=len)).strip() + "\n"


def static_problems(code: str) -> list[str]:
    """What is wrong with the file before it is run; empty when it may run."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [f"the file does not parse: {error}"]
    problems = []
    tests = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    if not tests:
        problems.append("the file has no test_ function")
    if not CHECKS.search(code):
        problems.append("the test has no expect() or assert")
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        alias.name for n in ast.walk(tree) if isinstance(n, ast.Import) for alias in n.names
    }
    if outside := sorted(imported - ALLOWED_IMPORTS):
        problems.append(f"imports outside the allowed list: {', '.join(outside)}")
    if forbidden := sorted(set(FORBIDDEN.findall(code))):
        problems.append(f"uses {', '.join(forbidden)}: no fixed waits, and never touch the fault switch")
    return problems


def describe_actions(actions: list[Action], up_to: int) -> str:
    """The replayable steps that led to the finding, with the start of what each returned."""
    lines = []
    for action in actions[:up_to]:
        if not action.replayable:
            continue
        result = " ".join(action.result.split())[:MAX_RESULT_CHARS]
        lines.append(f"{action.index}. {action.tool} {action.input}\n   -> {result}")
    return "\n".join(lines) or "(no replayable actions)"


def _failed_on_a_check(result: SuiteResult) -> bool:
    return any(failure.error_type == "AssertionError" for failure in result.failures)


def _page_at_failure(result: SuiteResult) -> str:
    """The page as the failed test left it, so the next attempt can locate what is really there."""
    first = next((failure for failure in result.failures if failure.page_snapshot), None)
    if first is None:
        return ""
    test_ids = "\n".join(f"- {test_id}" for test_id in first.page_test_ids) or "(none)"
    return (
        f"\nThe page at the failure, {first.url}:\n{(first.page_snapshot or '')[:MAX_PAGE_CHARS]}\n"
        f"Test ids on it (test-id: text):\n{test_ids}"
    )


def _failure_text(result: SuiteResult) -> str:
    if result.failures:
        first = result.failures[0]
        return f"{first.error_type}: {first.message[:MAX_OUTPUT_CHARS]}"
    return ", ".join(result.failed[:3])


class RegressionGenerator:
    def __init__(
        self,
        model: ChatModel,
        target: CandidateRunner,
        max_attempts: int = MAX_ATTEMPTS,
        tidy: Tidy = ruff_tidy,
    ) -> None:
        self.model, self.target, self.max_attempts, self.tidy = model, target, max_attempts, tidy
        self.calls = 0
        self.usage = Usage()

    def generate(
        self, finding: Finding, actions: list[Action], faults: str, path: str, page_view: str = ""
    ) -> GeneratedTest:
        """Writes the test at `path` in the target and returns it accepted, or rejected with why.

        `page_view` is the page the finding's steps end on, on the build without the bug.
        """
        result = GeneratedTest(finding.id, finding.title, faults, path, accepted=False, attempts=0)
        prompt = self._prompt(finding, actions, page_view)
        problems: list[str] = []
        reached = missed = 0
        for attempt in range(1, self.max_attempts + 1):
            result.attempts = attempt
            feedback = "".join(
                f"\n# Your previous test was rejected\n{problem}\n" for problem in problems[-2:]
            )
            try:
                code = extract_code(self._complete(prompt + feedback))
                result.candidates.append(code)
                code = self._validate(code, path, faults)
            except Rejected as rejected:
                problems.append(str(rejected))
                reached += isinstance(rejected, AfterCleanPass)
                missed += isinstance(rejected, MissedTheBug)
                continue
            except QuotaExhausted:
                raise
            except ModelError as error:
                problems.append(f"the model call failed: {error}")
                continue
            result.accepted, result.code = True, code
            break
        result.notes = [f"attempt {n} rejected: {problem}" for n, problem in enumerate(problems, 1)]
        # Two or more candidates were right without the bug and none of them failed with it.
        result.suspect = not result.accepted and reached >= 2 and missed == reached
        result.model_calls = self.calls
        result.input_tokens, result.output_tokens = self.usage.input_tokens, self.usage.output_tokens
        return result

    def _validate(self, code: str, path: str, faults: str) -> str:
        """Returns the code as it was run (fixed and formatted), or raises Rejected."""
        if problems := static_problems(code):
            raise Rejected("; ".join(problems))
        code, lint = self.tidy(code, path)
        if lint:
            raise Rejected("lint problems the suite's ruff settings reject: " + "; ".join(lint))
        self.target.write(path, code)
        try:
            clean = self.target.run([path], faults="")
            if not clean.passed:
                if _failed_on_a_check(clean):
                    raise Rejected(
                        "it fails a check on the build without the bug, so it asserts something that "
                        f"is not the correct behaviour: {_failure_text(clean)}{_page_at_failure(clean)}"
                    )
                raise Rejected(
                    "it errors on the build without the bug, usually a locator that matches nothing or a "
                    f"wrong guess about data: {_failure_text(clean)}{_page_at_failure(clean)}"
                )
            buggy = self.target.run([path], faults=faults)
            if buggy.passed:
                raise MissedTheBug(
                    "it passes with the bug present, on the build the finding was made on, so it does not "
                    "check the behaviour the finding is about. Assert the value or state the finding says "
                    "is wrong."
                )
            if not _failed_on_a_check(buggy):
                raise AfterCleanPass(
                    "with the bug present it fails on an error, not on a check: "
                    f"{_failure_text(buggy)}. Assert the wrong behaviour with expect() or assert "
                    f"before the step that errors.{_page_at_failure(buggy)}"
                )
            again = self.target.run([path], faults="")
            if not again.passed:
                raise AfterCleanPass(
                    f"it passed once and then failed on the build without the bug (flaky): {_failure_text(again)}"
                )
        except RuntimeError as error:  # pytest could not collect or run the file
            raise Rejected(f"pytest could not run the file: {str(error)[-MAX_OUTPUT_CHARS:]}") from error
        return code

    def _complete(self, prompt: str) -> str:
        self.calls += 1
        answer, usage = self.model.complete(system=SYSTEM, prompt=prompt)
        self.usage += usage
        return answer

    def _prompt(self, finding: Finding, actions: list[Action], page_view: str) -> str:
        steps = "\n".join(f"- {step}" for step in finding.steps_to_reproduce)
        return f"""\
# Product spec
{PRODUCT_SPEC}
# The finding (confirmed by replaying it in a fresh browser)
Title: {finding.title} ({finding.severity}, {finding.category})
Steps to reproduce:
{steps}
Expected: {finding.expected}
Actual: {finding.actual}
Replay check: {finding.verification_note or "(none)"}
Signals seen: {", ".join(finding.signals) or "none"}

# What the agent did up to the report
{describe_actions(actions, finding.after_action)}

# The page those steps end on, replayed on the build without the bug
{page_view or "(not captured)"}

# Page objects: {PAGE_OBJECTS}
{self.target.read(PAGE_OBJECTS)}
# A test from the suite, for style: {STYLE_EXAMPLE}
{self.target.read(STYLE_EXAMPLE)}"""


def header(result: GeneratedTest, run: str, model: str) -> str:
    """The comment that says where an accepted test came from and how it was checked."""
    return (
        f"# Generated by `qa-lab gen-test` with {model} from finding {result.finding} of {run}:\n"
        f"# {result.title}\n"
        f"# Checked before it was kept: passes twice without the bug, fails on a check with {result.faults} on.\n"
    )


def write_accepted(repo: Path, result: GeneratedTest, run: str, model: str) -> Path:
    target = repo / result.path
    target.write_text(header(result, run, model) + result.code)
    return target
