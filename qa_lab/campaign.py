"""Runs charter after charter against one target and ends with a single report.

The orchestrator is plain code. Which charter comes next is a question of which test ideas no
run has tried yet, and when to stop is a question of budget and of runs that add nothing; both
are counted, not judged. A model is used for one step only: deciding whether two bug reports,
written in free text, describe the same bug.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from qa_lab.agent.models import Finding, IdeaCoverage, RunReport, Severity
from qa_lab.agent.session import explore_and_verify
from qa_lab.config import Settings
from qa_lab.htsm import measure, render_coverage
from qa_lab.llm import ChatModel, ModelError, QuotaExhausted
from qa_lab.targets import Target

# A run needs a few steps to reach anything, so a smaller rest of the budget is left unspent.
MIN_STEPS = 10
# Runs in a row that try no new idea and find no new bug, counted once every charter has had a run.
DRY_RUNS = 2
SEVERITIES: tuple[Severity, ...] = ("critical", "major", "minor")

SAME_BUG_SYSTEM = """\
You remove duplicates from bug reports about one app. You get the known bugs and then new
reports. For each new report give, in `same_as`, the id of the known bug or of an earlier new
report that describes the same defect, or null when it is a new one. Two reports are the same
defect when one fix would solve both, for example one shared colour that is hard to read on
three pages. The same page or the same kind of problem is not enough: when in doubt, answer null.
Answer once for every new report."""


class SameBug(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: str
    same_as: str | None
    reason: str


class SameBugs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reports: list[SameBug]


class Sighting(BaseModel):
    run_dir: str
    finding_id: str
    title: str


class Bug(BaseModel):
    """One distinct bug and every confirmed finding that reported it."""

    id: str
    severity: Severity
    title: str
    expected: str
    actual: str
    sightings: list[Sighting]


class CampaignRun(BaseModel):
    charter: str
    persona: str
    run_dir: str
    steps: int = 0
    reported: int = 0
    confirmed: int = 0
    new_bugs: list[str] = Field(default_factory=list)
    new_ideas: int = 0
    cost_usd: float | None = None
    error: str | None = None

    @property
    def dry(self) -> bool:
        return not self.new_bugs and not self.new_ideas


class CampaignReport(BaseModel):
    target: str
    model: str
    faults: list[str]
    budget: int
    runs: list[CampaignRun] = Field(default_factory=list)
    bugs: list[Bug] = Field(default_factory=list)
    coverage: list[IdeaCoverage] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    stopped_because: str = "still running"

    @property
    def steps(self) -> int:
        return sum(run.steps for run in self.runs)


def next_charter(target: Target, runs: list[CampaignRun], tried: dict[str, set[str]]) -> str:
    """The charter to explore next, in this order of preference:

    1. one whose last run still added something, or that has not run at all;
    2. the most test ideas nobody has tried;
    3. the fewest runs so far, then the order in the target file.
    """

    def rank(name: str) -> tuple[bool, int, int]:
        own = [run for run in runs if run.charter == name]
        untried = sum(idea.id not in tried[name] for idea in target.charters[name].ideas)
        return (bool(own) and own[-1].dry, -untried, len(own))

    return min(target.charters, key=rank)  # min keeps the first of equals: the file's order


def merge(model: ChatModel, bugs: list[Bug], findings: list[Finding], run_dir: str) -> tuple[list[str], str]:
    """Adds confirmed findings to `bugs`, joining those that describe a bug already there.

    Returns the ids of the bugs that are new, and a note when the findings could not be compared.
    Joining keeps every sighting, so a wrong one can be seen and undone by a reader.
    """
    if not findings:
        return [], ""
    same_as: dict[str, str | None] = {}
    note = ""
    if bugs or len(findings) > 1:
        known = [f"[{b.id}] {b.title}\nExpected: {b.expected}\nActual: {b.actual}" for b in bugs]
        new = [f"[{f.id}] {f.title}\nExpected: {f.expected}\nActual: {f.actual}" for f in findings]
        prompt = "Known bugs:\n" + ("\n\n".join(known) or "(none)") + "\n\nNew reports:\n" + "\n\n".join(new)
        try:
            answer, _ = model.structured(system=SAME_BUG_SYSTEM, prompt=prompt, schema=SameBugs)
            same_as = {item.report_id: item.same_as for item in answer.reports}
        except (ModelError, ValidationError) as error:
            note = f"{run_dir}: duplicates not checked ({type(error).__name__}), so some bugs may repeat"
    home = {bug.id: bug for bug in bugs}  # where a known bug or an earlier report ended up
    added = []
    for finding in findings:
        sighting = Sighting(run_dir=run_dir, finding_id=finding.id, title=finding.title)
        bug = home.get(same_as.get(finding.id) or "")
        if bug is None:
            bug = Bug(
                id=f"B{len(bugs) + 1}",
                severity=finding.severity,
                title=finding.title,
                expected=finding.expected,
                actual=finding.actual,
                sightings=[sighting],
            )
            bugs.append(bug)
            added.append(bug.id)
        else:
            bug.sightings.append(sighting)
            bug.severity = min(bug.severity, finding.severity, key=SEVERITIES.index)
        home[finding.id] = bug
    return added, note


@dataclass
class Campaign:
    settings: Settings
    agent: ChatModel
    judge: ChatModel
    target: Target
    budget: int
    out: Path
    faults: tuple[str, ...] = ()
    tried: dict[str, set[str]] = field(default_factory=dict)

    def run(self) -> CampaignReport:
        report = CampaignReport(
            target=self.target.name, model=self.agent.model, faults=list(self.faults), budget=self.budget
        )
        self.tried = {name: set() for name in self.target.charters}
        for name, charter in self.target.charters.items():
            report.coverage += [
                item.model_copy(update={"id": f"{name}/{item.id}"}) for item in measure(charter.ideas, [])
            ]
        while (reason := self._stop_reason(report)) is None:
            name = next_charter(self.target, report.runs, self.tried)
            try:
                report.runs.append(self._explore(name, report))
            except QuotaExhausted as error:
                reason = f"quota used up: {error}"
                break
            last = report.runs[-1]
            print(
                f"[campaign] {last.run_dir}: {last.error or f'{len(last.new_bugs)} new bugs'}, "
                f"{last.new_ideas} new ideas, {report.steps}/{self.budget} steps",
                file=sys.stderr,
                flush=True,
            )
            write_report(report, self.out)  # an interrupted campaign keeps what it has
        report.stopped_because = reason
        write_report(report, self.out)
        return report

    def _stop_reason(self, report: CampaignReport) -> str | None:
        latest = report.runs[-DRY_RUNS:]
        if len(latest) == DRY_RUNS and all(run.error for run in latest):
            return f"{DRY_RUNS} runs in a row failed"
        waiting = set(self.target.charters) - {run.charter for run in report.runs}
        if not waiting and len(latest) == DRY_RUNS and all(run.dry for run in latest):
            return f"{DRY_RUNS} runs in a row tried no new idea and found no new bug"
        if self.budget - report.steps < MIN_STEPS:
            return f"step budget of {self.budget} used"
        return None

    def _explore(self, name: str, report: CampaignReport) -> CampaignRun:
        persona = self.target.charter(name).persona
        run_dir = self.out / f"{len(report.runs) + 1:02}-{name}"
        run = CampaignRun(charter=name, persona=persona, run_dir=str(run_dir))
        settings = replace(self.settings, max_steps=min(self.settings.max_steps, self.budget - report.steps))
        try:
            result = explore_and_verify(
                settings,
                self.agent,
                self.judge,
                name,
                self.faults,
                run_dir,
                persona,
                self.target,
                frozenset(self.tried[name]),
            )
        except QuotaExhausted:
            raise
        except Exception as error:  # one failed run must not cost the results of the others
            run.error = f"{type(error).__name__}: {str(error)[:200]}"
            return run
        self._record(run, result, report)
        return run

    def _record(self, run: CampaignRun, result: RunReport, report: CampaignReport) -> None:
        run.steps = result.stats.steps
        run.cost_usd = result.stats.cost_usd
        run.reported, run.confirmed = len(result.findings), len(result.confirmed)
        fresh = {i.id: i for i in result.coverage if i.exercised and i.id not in self.tried[run.charter]}
        self.tried[run.charter] |= set(fresh)
        run.new_ideas = len(fresh)
        for item in report.coverage:
            charter, _, idea = item.id.partition("/")
            if charter == run.charter and idea in fresh:
                item.exercised_at = fresh[idea].exercised_at
        run.new_bugs, note = merge(self.judge, report.bugs, result.confirmed, run.run_dir)
        if note:
            report.notes.append(note)


def write_tests(report: CampaignReport, model: ChatModel, repo: Path, base_url: str) -> None:
    """Asks gen-test for a regression test per distinct bug, from the first run that saw it."""
    from qa_lab.testgen.run import generate_for_run

    for bug in report.bugs:
        first = bug.sightings[0]
        try:
            results, skipped = generate_for_run(
                model, repo, Path(first.run_dir), base_url, [first.finding_id]
            )
        except ModelError as error:
            report.notes.append(f"{bug.id}: no regression test, the model failed: {str(error)[:200]}")
            continue
        for result in results:
            kept = f"kept as `{result.path}`" if result.accepted else "rejected by its checks"
            report.notes.append(f"{bug.id}: regression test {kept}")
        report.notes += [f"{bug.id}: no regression test, {reason}" for reason in skipped]


def render(report: CampaignReport) -> str:
    costs = [run.cost_usd for run in report.runs if run.cost_usd is not None]
    lines = [
        f"# Campaign on {report.target}",
        "",
        f"- Model: `{report.model}`  ",
        f"- Seeded faults: {', '.join(report.faults) or 'none'}  ",
        f"- {len(report.runs)} runs, {report.steps} of {report.budget} steps, cost ${sum(costs):.2f}  ",
        f"- Stopped: {report.stopped_because}",
        "",
        f"## Bugs ({len(report.bugs)} distinct, {sum(run.confirmed for run in report.runs)} confirmed findings)",
        "",
    ]
    for bug in sorted(report.bugs, key=lambda b: SEVERITIES.index(b.severity)):
        lines += [f"### {bug.id}: {bug.title}", "", f"{bug.severity}", ""]
        lines += [f"- Expected: {bug.expected}", f"- Actual: {bug.actual}"]
        lines += [f"- Seen in `{s.run_dir}`, {s.finding_id}: {s.title}" for s in bug.sightings]
        lines.append("")
    lines += [
        "## Runs",
        "",
        "| # | charter | persona | steps | reported | confirmed | new bugs | new ideas tried |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for number, run in enumerate(report.runs, 1):
        new = run.error or ", ".join(run.new_bugs) or "-"
        lines.append(
            f"| {number} | {run.charter} | {run.persona} | {run.steps} | {run.reported} | {run.confirmed} "
            f"| {new} | {run.new_ideas} |"
        )
    lines += ["", *render_coverage(report.coverage, whole_target=True)]
    if report.notes:
        lines += ["## Notes", "", *[f"- {note}" for note in report.notes], ""]
    return "\n".join(lines)


def write_report(report: CampaignReport, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "campaign.json").write_text(report.model_dump_json(indent=2))
    (out / "campaign.md").write_text(render(report))
