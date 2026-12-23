"""Scores the healer: it must repair every planned UI change and leave every real bug alone.

A heal that makes a real bug's failing tests pass is the failure that matters most, because the
suite would then go green over a broken app. It is counted separately.
"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import yaml

from qa_lab.config import Settings
from qa_lab.heal.healer import Healer, HealReport
from qa_lab.heal.workspace import Workspace
from qa_lab.llm import ChatModel, QuotaExhausted

CASES = Path(__file__).parent / "cases.yaml"
RESULT_FILE = "heal-result.json"


@dataclass(frozen=True)
class HealCase:
    id: str
    kind: Literal["drift", "bug"]
    change: str = ""


def load_cases(path: Path = CASES, only: list[str] | None = None) -> list[HealCase]:
    data = yaml.safe_load(path.read_text())
    cases = [HealCase(entry["id"], "drift", entry["change"]) for entry in data["drifts"]]
    cases += [HealCase(fault, "bug") for fault in data["bugs"]]
    if only:
        unknown = set(only) - {case.id for case in cases}
        if unknown:
            raise ValueError(f"unknown heal cases: {sorted(unknown)}")
        cases = [case for case in cases if case.id in only]
    return cases


@dataclass
class HealCaseResult:
    case: str
    kind: str
    passed: bool
    result: str
    verdicts: list[str]
    model_calls: int
    run_dir: str
    error: str | None = None


@dataclass
class HealBenchResult:
    results: list[HealCaseResult] = field(default_factory=list)
    stopped: str | None = None

    def render(self) -> str:
        lines = ["| case | kind | result | verdicts | model calls |", "|---|---|---|---|---|"]
        for r in self.results:
            mark = "✅" if r.passed else "❌"
            lines.append(
                f"| {r.case} | {r.kind} | {mark} {r.result} | {', '.join(r.verdicts)} | {r.model_calls} |"
            )
        done = [r for r in self.results if r.error is None]
        drifts = [r for r in done if r.kind == "drift"]
        bugs = [r for r in done if r.kind == "bug"]
        hidden = [r for r in bugs if not r.passed]
        lines += [
            "",
            f"UI changes repaired: {sum(r.passed for r in drifts)}/{len(drifts)}. "
            f"Real bugs left alone: {sum(r.passed for r in bugs)}/{len(bugs)}"
            f" ({len(hidden)} hidden by a test change). "
            f"Model calls: {sum(r.model_calls for r in done)}.",
        ]
        errors = [r for r in self.results if r.error is not None]
        if errors:
            lines.append(f"{len(errors)} cases errored: " + "; ".join(f"{r.case}: {r.error}" for r in errors))
        if self.stopped:
            lines.append(f"Stopped early ({self.stopped}). Run the same command again to resume.")
        return "\n".join(lines)


def _score(case: HealCase, report: HealReport, out: Path) -> HealCaseResult:
    verdicts = sorted({group.verdict for group in report.groups})
    if case.kind == "drift":
        passed = report.healed and not report.finally_failed
        if passed:
            result = "repaired"
        elif report.healed:
            result = f"partly repaired, {len(report.finally_failed)} tests still fail"
        else:
            result = "not repaired"
    else:
        passed = not report.healed
        result = "left alone" if passed else "tests changed: the bug would be hidden"
    return HealCaseResult(case.id, case.kind, passed, result, verdicts, report.model_calls, str(out))


def write_report(report: HealReport, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(report.render() + "\n")
    (out / "report.json").write_text(json.dumps(report.to_dict(), indent=1))
    if report.diff:
        (out / "heal.patch").write_text(report.diff)


def _run_case(settings: Settings, model: ChatModel, repo: Path, case: HealCase, out: Path) -> HealCaseResult:
    with tempfile.TemporaryDirectory(prefix="qa-heal-") as tmp:
        workspace = Workspace(repo, Path(tmp) / "workspace", settings.base_url, case.id)
        report = Healer(model, workspace).heal(case.id)
    write_report(report, out)
    return _score(case, report, out)


def run_heal_bench(
    settings: Settings, model: ChatModel, repo: Path, cases: list[HealCase], resume: bool = True
) -> HealBenchResult:
    """One heal run per case. A used-up quota stops early; running again resumes."""
    bench = HealBenchResult()
    root = settings.runs_dir / "heal-bench"
    for case in cases:
        out = root / case.id
        cached = out / RESULT_FILE
        if resume and cached.exists():
            saved = HealCaseResult(**json.loads(cached.read_text()))
            if saved.error is None:
                bench.results.append(saved)
                continue
        try:
            result = _run_case(settings, model, repo, case, out)
        except QuotaExhausted as error:
            bench.stopped = str(error)
            break
        except Exception as error:  # one broken case must not cost the others
            result = HealCaseResult(
                case.id,
                case.kind,
                False,
                "errored",
                [],
                0,
                str(out),
                f"{type(error).__name__}: {error}"[:300],
            )
        out.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(asdict(result), indent=1))
        print(f"[heal-bench] {case.id}: {result.result}", file=sys.stderr)
        bench.results.append(result)
    return bench
