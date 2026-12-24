"""Triage-and-heal: why did the scripted suite fail, and can the tests be repaired without hiding a bug?

For each group of failures with one cause, a model decides between three verdicts from the
evidence the failed tests left behind (error, stack, the page at the failure, its errors):

- app_bug: the app breaks the spec. The tests are right; nothing is changed, a bug is reported.
- test_drift: the app still does what the spec says, but a label or test id moved. The healer
  asks for an edit to the page objects, checks it, reruns the failing tests, and keeps it only
  if they pass. A final full run must show no test that passed before now failing.
- flaky: the page shows what the test wanted. The tests are rerun; nothing is changed.

Guardrails, because a healer that makes a failing test pass can hide a real bug: only the page
objects file can change (how tests find elements, never what they check), an edit that removes
an expect() or assert is refused, and when the evidence is unclear the verdict is app_bug.
"""

from __future__ import annotations

import difflib
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from qa_lab.heal.evidence import Failure
from qa_lab.heal.workspace import PAGE_OBJECTS, HealTarget, SuiteResult, failing_test_source
from qa_lab.llm import ChatModel, ModelError, QuotaExhausted, T, Usage
from qa_lab.targets import load_target

# This repo's own suite tests the qa-shop target, so its spec is the one that applies.
PRODUCT_SPEC = load_target("qa-shop").spec

MAX_FIX_ATTEMPTS = 2
MAX_TESTS_SHOWN = 6
CHECKS = re.compile(r"\bexpect\(|\bassert\b")

Verdict = Literal["app_bug", "test_drift", "flaky"]
Outcome = Literal["healed", "bug", "flaky", "still_failing", "not_healed", "triage_failed"]

TRIAGE_SYSTEM = """\
You triage failures of a scripted end-to-end regression suite for a web shop. For one group of
failures that share a cause, decide what broke:

- app_bug: the app does not do what the product spec says: wrong amounts or values, missing
  behaviour, a crash or error page, 5xx responses, uncaught exceptions, or an element missing
  because the page failed to render or a request failed.
- test_drift: the app still does what the spec says, but the test cannot find an element because
  its accessible name, label, text or test id changed. The page state shows an equivalent
  element under a different name, and the page has no errors.
- flaky: the page state shows the element or the value the test expected, with no errors, so the
  failure looks like timing.

Calling a real bug test_drift is the costly mistake: the healer would then edit the test until it
passes and hide the bug. Choose test_drift only when the page state shows the equivalent element
under its new name and nothing else is wrong. When the evidence is unclear, choose app_bug.
Quote the words in the error or the page state that decide it.
"""

FIX_SYSTEM = f"""\
You repair the page objects of a Playwright regression suite after a planned UI change. The
triage found that the app still works but a label, accessible name, text or test id changed.

Rules:
- You may only edit {PAGE_OBJECTS}, and only how elements are located (role, accessible name,
  label, text, test id), to match the page as it is now.
- Never change what a test checks: do not remove, weaken or rewrite expect(...) or assert
  statements, and do not change amounts, messages, URLs or counts.
- Keep locating by role and accessible name where the page offers one.

Answer with one or more edits in exactly this form, then one line that starts with "Rationale:"
and says what changed in the UI and how the edit follows it:

<<<<<<< SEARCH
the lines to replace, copied exactly from the file, including indentation
=======
the lines to put in their place
>>>>>>> REPLACE

The SEARCH text must appear exactly once in the file. Include only the lines that change.
"""

# One edit in the answer: the text to find, then its replacement (empty to delete it).
BLOCK = re.compile(r"<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n?>>>>>>> REPLACE", re.DOTALL)
RATIONALE = re.compile(r"^Rationale:\s*(.+)$", re.MULTILINE)


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


class Triage(BaseModel):
    verdict: Verdict
    evidence: str = Field(description="The words in the error or page state that decide it, quoted.")
    reason: str = Field(description="One or two sentences: what broke and why this verdict.")


@dataclass
class Edit:
    old_text: str
    new_text: str


@dataclass
class Fix:
    edits: list[Edit]
    rationale: str


class FixRejected(Exception):
    """The proposed edit breaks a guardrail; the reason goes back to the model."""


@dataclass
class FailureGroup:
    signature: str
    failures: list[Failure]

    @property
    def tests(self) -> list[str]:
        return [failure.nodeid for failure in self.failures]


@dataclass
class GroupOutcome:
    signature: str
    tests: list[str]
    verdict: str
    evidence: str
    reason: str
    outcome: Outcome
    attempts: int = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class HealReport:
    faults: str
    model: str
    initially_failed: list[str]
    groups: list[GroupOutcome]
    finally_failed: list[str]
    diff: str
    # Tests that failed once after the fixes and passed when rerun: flaky, not broken by them.
    flaky: list[str] = field(default_factory=list)
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def healed(self) -> bool:
        return bool(self.diff)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def render(self) -> str:
        build = self.faults or "the current build"
        lines = [
            f"# Heal run on {build}",
            "",
            f"Model `{self.model}`, {plural(self.model_calls, 'model call')}. "
            f"{plural(len(self.initially_failed), 'failing test')} in {plural(len(self.groups), 'group')}.",
            "",
            "| failure group | tests | verdict | outcome |",
            "|---|---|---|---|",
        ]
        for group in self.groups:
            attempts = f" after {plural(group.attempts, 'attempt')}" if group.attempts else ""
            lines.append(
                f"| `{group.signature}` | {len(group.tests)} | {group.verdict} | {group.outcome}{attempts} |"
            )
        for group in self.groups:
            lines += ["", f"## `{group.signature}`", "", f"**{group.verdict}**: {group.reason}"]
            if group.evidence:
                lines += ["", f"> {group.evidence}"]
            lines += [""] + [f"- {test}" for test in group.tests[:MAX_TESTS_SHOWN]]
            if len(group.tests) > MAX_TESTS_SHOWN:
                lines.append(f"- and {len(group.tests) - MAX_TESTS_SHOWN} more")
            if group.notes:
                lines += ["", *[f"Note: {note}" for note in group.notes]]
        lines += ["", "## Result", ""]
        if self.diff:
            lines += [
                "Proposed patch (`git apply` it to keep it):",
                "",
                "```diff",
                self.diff.rstrip(),
                "```",
                "",
            ]
        if self.flaky:
            lines += [
                f"Failed once after the fix, passed on rerun (flaky; the fix stays): {', '.join(self.flaky)}",
                "",
            ]
        after = (
            "all regression tests pass"
            if not self.finally_failed
            else f"{plural(len(self.finally_failed), 'test')} fail"
        )
        lines.append(f"After healing: {after}." if self.diff else f"No test was changed: {after}.")
        return "\n".join(lines)


def group_failures(result: SuiteResult) -> list[FailureGroup]:
    by_signature: dict[str, list[Failure]] = defaultdict(list)
    for failure in result.failures:
        by_signature[failure.signature].append(failure)
    groups = [FailureGroup(signature, failures) for signature, failures in by_signature.items()]
    recorded = {failure.nodeid for failure in result.failures}
    unrecorded = [nodeid for nodeid in result.failed if nodeid not in recorded]
    if unrecorded:  # failed in setup or teardown, where no evidence is captured
        groups.append(
            FailureGroup(
                "failed outside the test body",
                [
                    Failure(nodeid, "SetupError", "failed in setup or teardown; no evidence")
                    for nodeid in unrecorded
                ],
            )
        )
    return groups


def parse_fix(answer: str) -> Fix:
    """Reads the search/replace blocks from the model's answer, or raises FixRejected."""
    edits = [Edit(old, new) for old, new in BLOCK.findall(answer)]
    if not edits:
        raise FixRejected("the answer has no <<<<<<< SEARCH ... >>>>>>> REPLACE block")
    rationale = RATIONALE.search(answer)
    return Fix(edits, rationale.group(1).strip() if rationale else "")


def apply_fix(before: str, fix: Fix) -> str:
    """Applies the edits, or raises FixRejected with the reason to tell the model."""
    if not fix.edits:
        raise FixRejected("the fix has no edits")
    after = before
    for edit in fix.edits:
        count = after.count(edit.old_text)
        if count == 0:
            raise FixRejected(
                f"The SEARCH text {edit.old_text[:300]!r} is not in the file.{_closest(after, edit.old_text)}"
            )
        if count > 1:
            raise FixRejected(
                f"The SEARCH text {edit.old_text[:300]!r} appears {count} times; add a line around it to make it unique"
            )
        after = after.replace(edit.old_text, edit.new_text)
    if len(CHECKS.findall(after)) < len(CHECKS.findall(before)):
        raise FixRejected("the fix removes an expect() or assert; only how elements are located may change")
    try:
        compile(after, PAGE_OBJECTS, "exec")
    except SyntaxError as error:
        raise FixRejected(f"the edited file does not parse: {error}") from error
    return after


def _closest(text: str, wanted: str) -> str:
    """The file's lines that best match `wanted`, quoted exactly, so the next attempt can copy them."""
    lines = text.splitlines()
    size = max(1, len(wanted.strip("\n").splitlines()))
    windows = ["\n".join(lines[start : start + size]) for start in range(max(1, len(lines) - size + 1))]
    scored = [
        (difflib.SequenceMatcher(None, window, wanted).ratio(), start) for start, window in enumerate(windows)
    ]
    ratio, start = max(scored)
    if ratio < 0.6:
        return ""
    window = windows[start]
    at = next(
        (i for i, (a, b) in enumerate(zip(window.strip(), wanted.strip(), strict=False)) if a != b), None
    )
    where = f" They first differ at {window.strip()[at : at + 12]!r} in the file." if at is not None else ""
    return (
        f" The closest text, line {start + 1}, exactly as it is in the file:\n{window}\n{where}"
        " Copy the SEARCH text from it."
    )


class Healer:
    def __init__(self, model: ChatModel, target: HealTarget, max_attempts: int = MAX_FIX_ATTEMPTS) -> None:
        self.model, self.target, self.max_attempts = model, target, max_attempts
        self.usage = Usage()
        self.calls = 0

    def heal(self, faults: str = "") -> HealReport:
        original = self.target.read(PAGE_OBJECTS)
        first = self.target.run()
        outcomes = [self._handle(group) for group in group_failures(first)]
        finally_failed: list[str] = first.failed
        flaky: list[str] = []
        if any(outcome.outcome == "healed" for outcome in outcomes):
            final = self.target.run()
            newly_failing = [nodeid for nodeid in final.failed if nodeid not in first.failed]
            # A test that fails once may be flaky: it counts against the fixes only if it fails again.
            broken = self.target.run(newly_failing).failed if newly_failing else []
            flaky = [nodeid for nodeid in newly_failing if nodeid not in broken]
            if broken:
                self.target.write(PAGE_OBJECTS, original)
                for outcome in outcomes:
                    if outcome.outcome == "healed":
                        outcome.outcome = "not_healed"
                        outcome.notes.append(
                            f"reverted: the fixes made {plural(len(broken), 'passing test')} fail ({broken[0]})"
                        )
            else:
                finally_failed = [nodeid for nodeid in final.failed if nodeid not in flaky]
        return HealReport(
            faults=faults,
            model=self.model.model,
            initially_failed=first.failed,
            groups=outcomes,
            finally_failed=finally_failed,
            diff=self.target.diff(),
            flaky=flaky,
            model_calls=self.calls,
            input_tokens=self.usage.input_tokens,
            output_tokens=self.usage.output_tokens,
        )

    def _ask(self, system: str, prompt: str, schema: type[T]) -> T:
        self.calls += 1
        answer, usage = self.model.structured(system=system, prompt=prompt, schema=schema)
        self.usage += usage
        return answer

    def _complete(self, system: str, prompt: str) -> str:
        self.calls += 1
        answer, usage = self.model.complete(system=system, prompt=prompt)
        self.usage += usage
        return answer

    def _handle(self, group: FailureGroup) -> GroupOutcome:
        evidence = self._evidence(group)
        try:
            triage = self._ask(TRIAGE_SYSTEM, f"# Product spec\n{PRODUCT_SPEC}\n{evidence}", Triage)
        except QuotaExhausted:
            raise
        except ModelError as error:
            return GroupOutcome(group.signature, group.tests, "unknown", "", str(error), "triage_failed")
        outcome = GroupOutcome(
            group.signature, group.tests, triage.verdict, triage.evidence, triage.reason, "bug"
        )
        if triage.verdict == "flaky":
            rerun = self.target.run(group.tests)
            outcome.outcome = "flaky" if rerun.passed else "still_failing"
            if not rerun.passed:
                outcome.notes.append("failed again on rerun, so not flaky: treat it as a bug")
        elif triage.verdict == "test_drift":
            self._fix(group, triage, evidence, outcome)
        return outcome

    def _fix(self, group: FailureGroup, triage: Triage, evidence: str, outcome: GroupOutcome) -> None:
        problems: list[str] = []
        for attempt in range(1, self.max_attempts + 1):
            outcome.attempts = attempt
            before = self.target.read(PAGE_OBJECTS)
            feedback = "".join(f"\n# Your previous attempt was rejected\n{problem}\n" for problem in problems)
            try:
                fix = parse_fix(
                    self._complete(FIX_SYSTEM, f"# Triage\n{triage.reason}\n{evidence}{feedback}")
                )
                after = apply_fix(before, fix)
            except FixRejected as rejected:
                problems.append(str(rejected))
                continue
            except QuotaExhausted:
                raise
            except ModelError as error:
                problems.append(str(error))
                continue
            self.target.write(PAGE_OBJECTS, after)
            rerun = self.target.run(group.tests)
            if rerun.passed:
                outcome.outcome = "healed"
                outcome.notes.extend(
                    f"attempt {n} rejected: {problem}" for n, problem in enumerate(problems, 1)
                )
                outcome.notes.append(fix.rationale)
                return
            self.target.write(PAGE_OBJECTS, before)
            detail = rerun.failures[0] if rerun.failures else None
            problems.append(
                "after the edit the tests still fail: "
                + (f"{detail.error_type}: {detail.message[:800]}" if detail else ", ".join(rerun.failed[:3]))
            )
        outcome.outcome = "not_healed"
        outcome.notes.extend(problems)

    def _evidence(self, group: FailureGroup) -> str:
        first = group.failures[0]
        shown = group.tests[:MAX_TESTS_SHOWN]
        more = f"\n- and {len(group.tests) - len(shown)} more" if len(group.tests) > len(shown) else ""
        frames = "\n".join(
            f"  {frame.path}:{frame.line} in {frame.function}: {self._line(frame.path, frame.line)}"
            for frame in first.frames
        )
        try:
            test = failing_test_source(self.target, first.nodeid)
        except (OSError, SyntaxError):
            test = "(source not available)"
        errors = "\n".join(f"- {error}" for error in first.page_errors) or "none"
        test_ids = "\n".join(f"- {test_id}" for test_id in first.page_test_ids) or "(none captured)"
        return f"""
# Failing tests ({len(group.tests)}, same cause)
{chr(10).join(f"- {test_id}" for test_id in shown)}{more}

# Error in the first one
{first.error_type}: {first.message}

# Where it was raised (outermost first)
{frames or "  (no frames inside tests/)"}

# The test
```python
{test}
```

# Page objects ({PAGE_OBJECTS})
```python
{self.target.read(PAGE_OBJECTS)}
```

# The page when the test failed
URL: {first.url or "(no browser page: an API test)"}
Errors on the page:
{errors}
Accessibility snapshot:
{first.page_snapshot or "(not captured)"}
Test ids on the page (test-id: text):
{test_ids}
"""

    def _line(self, path: str, line: int) -> str:
        try:
            return self.target.read(path).splitlines()[line - 1].strip()
        except (OSError, IndexError):
            return ""
