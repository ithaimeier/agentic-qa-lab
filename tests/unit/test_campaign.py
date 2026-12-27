from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

import qa_lab.campaign as campaign
from qa_lab.agent.models import Finding, IdeaCoverage, RunReport, RunStats
from qa_lab.campaign import Bug, Campaign, CampaignRun, SameBug, SameBugs, merge, next_charter, render
from qa_lab.cli import main
from qa_lab.config import Settings
from qa_lab.htsm import TestIdea, measure
from qa_lab.llm import ModelError, QuotaExhausted, ScriptedModel
from qa_lab.targets import Charter, Target


def _idea(name: str) -> TestIdea:
    return TestIdea(
        id=name, idea=name, factor="data", criterion="reliability", technique="domain", evidence=["x"]
    )


TARGET = Target(
    name="tiny",
    description="",
    app="a shop",
    base_url="http://localhost:4000",
    fresh_session="empty",
    spec="",
    charters={
        "cart": Charter(mission="Explore the cart.", ideas=[_idea("one"), _idea("two")]),
        "ux": Charter(mission="Look.", persona="ux", ideas=[_idea("a"), _idea("b"), _idea("c")]),
    },
)


def _finding(fid: str, title: str = "t", severity: str = "minor") -> Finding:
    return Finding.model_validate(
        {
            "id": fid,
            "title": title,
            "severity": severity,
            "category": "ui",
            "steps_to_reproduce": [],
            "expected": "e",
            "actual": "a",
            "after_action": 0,
            "verification": "confirmed",
        }
    )


def _same(**answers: str | None) -> ScriptedModel:
    reports = [SameBug(report_id=k, same_as=v, reason="r") for k, v in answers.items()]
    return ScriptedModel(structured_reply=lambda prompt, schema: SameBugs(reports=reports))


def _run(charter: str, new_ideas: int = 1) -> CampaignRun:
    return CampaignRun(charter=charter, persona="tester", run_dir="r", new_ideas=new_ideas)


def test_the_charter_with_the_most_untried_ideas_comes_next() -> None:
    tried: dict[str, set[str]] = {"cart": set(), "ux": set()}
    assert next_charter(TARGET, [], tried) == "ux"
    tried["ux"] = {"a", "b"}
    assert next_charter(TARGET, [_run("ux")], tried) == "cart"


def test_a_charter_whose_last_run_added_nothing_waits_behind_the_others() -> None:
    """Otherwise an idea the agent cannot do would hold the campaign on one charter."""
    tried = {"cart": {"one", "two"}, "ux": {"a"}}
    assert next_charter(TARGET, [_run("ux", new_ideas=0)], tried) == "cart"


def test_the_same_bug_is_kept_once_with_every_sighting() -> None:
    bugs: list[Bug] = []
    first, _ = merge(ScriptedModel(), bugs, [_finding("F1", "contrast on home")], "run-1")
    assert first == ["B1"]  # nothing to compare with, so no model call
    second, note = merge(
        _same(F1="B1", F2=None, F3="F2"),
        bugs,
        [_finding("F1", "contrast on cart", "major"), _finding("F2", "overflow"), _finding("F3", "too wide")],
        "run-2",
    )
    assert (second, note) == (["B2"], "")
    assert [(b.title, len(b.sightings), b.severity) for b in bugs] == [
        ("contrast on home", 2, "major"),
        ("overflow", 2, "minor"),
    ]


@pytest.mark.parametrize("answer", ["B9", "F1", "F2"])
def test_a_match_with_an_unknown_or_later_report_is_ignored(answer: str) -> None:
    bugs: list[Bug] = []
    added, _ = merge(_same(F1=answer), bugs, [_finding("F1"), _finding("F2")], "run")
    assert added == ["B1", "B2"]


def test_findings_are_kept_apart_when_the_model_fails() -> None:
    def fail(prompt: str, schema: type[BaseModel]) -> BaseModel:
        raise ModelError("503")

    bugs: list[Bug] = []
    added, note = merge(ScriptedModel(structured_reply=fail), bugs, [_finding("F1"), _finding("F2")], "run")
    assert added == ["B1", "B2"]
    assert "duplicates not checked" in note


class FakeExplorer:
    """Stands in for explore_and_verify: each run tries `ideas` more of the charter's ideas."""

    def __init__(
        self, ideas: int = 2, steps: int = 30, errors: tuple[int, ...] = (), quota: int = 99
    ) -> None:
        self.ideas, self.steps, self.errors, self.quota = ideas, steps, errors, quota
        self.calls: list[tuple[str, str, int, frozenset[str]]] = []

    def __call__(
        self,
        settings: Settings,
        agent: object,
        judge: object,
        charter: str,
        faults: tuple[str, ...],
        out: Path,
        persona: str,
        target: Target,
        tried: frozenset[str],
    ) -> RunReport:
        self.calls.append((charter, persona, settings.max_steps, tried))
        if len(self.calls) > self.quota:
            raise QuotaExhausted("daily quota")
        if len(self.calls) in self.errors:
            raise ModelError("503")
        coverage = measure(target.charter(charter).ideas, [])
        for item in [i for i in coverage if i.id not in tried][: self.ideas]:
            item.exercised_at = 1
        return RunReport(
            charter=charter,
            persona=persona,
            faults=[],
            model="scripted",
            findings=[_finding("F1", f"bug in {charter}")] if not tried else [],
            actions=[],
            signals=[],
            summary="",
            stats=RunStats(steps=min(self.steps, settings.max_steps), cost_usd=0.0),
            coverage=coverage,
        )


def _campaign(
    explorer: FakeExplorer, budget: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> campaign.CampaignReport:
    monkeypatch.setattr(campaign, "explore_and_verify", explorer)
    judge = _same(F1=None)
    return Campaign(Settings(max_steps=40), ScriptedModel(), judge, TARGET, budget, tmp_path).run()


def test_a_campaign_covers_every_idea_and_stops_when_runs_add_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    explorer = FakeExplorer()
    report = _campaign(explorer, 500, tmp_path, monkeypatch)
    assert [call[0] for call in explorer.calls] == ["ux", "cart", "ux", "cart", "ux"]
    assert explorer.calls[0][1] == "ux"  # the charter's own persona
    assert explorer.calls[2][3] == {"a", "b"}  # the second ux run is told what the first one tried
    assert report.stopped_because == "2 runs in a row tried no new idea and found no new bug"
    assert all(item.exercised for item in report.coverage)
    assert [bug.title for bug in report.bugs] == ["bug in ux", "bug in cart"]

    saved = json.loads((tmp_path / "campaign.json").read_text())
    assert len(saved["runs"]) == 5
    text = (tmp_path / "campaign.md").read_text()
    assert "## Coverage (5 of 5 test ideas tried)" in text
    assert (
        "| Product factors | data 5/5 | structure, function, interfaces, platform, operations, time |" in text
    )


def test_runs_that_add_nothing_do_not_end_it_before_every_charter_had_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    three = TARGET.model_copy(
        update={"charters": {**TARGET.charters, "api": Charter(mission="Call it.", ideas=[_idea("z")])}}
    )
    explorer = FakeExplorer(ideas=0)
    monkeypatch.setattr(campaign, "explore_and_verify", explorer)
    monkeypatch.setattr(campaign, "merge", lambda *_: ([], ""))  # nothing new in any run
    Campaign(Settings(), ScriptedModel(), ScriptedModel(), three, 500, tmp_path).run()
    assert [call[0] for call in explorer.calls] == ["ux", "cart", "api"]


def test_the_budget_limits_the_last_run_and_ends_the_campaign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    explorer = FakeExplorer(ideas=1)
    report = _campaign(explorer, 75, tmp_path, monkeypatch)
    assert [call[2] for call in explorer.calls] == [40, 40, 15]
    assert report.steps == 75
    assert report.stopped_because == "step budget of 75 used"


def test_one_failed_run_does_not_end_the_campaign_but_two_in_a_row_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    once = _campaign(FakeExplorer(errors=(1,)), 500, tmp_path / "once", monkeypatch)
    assert once.runs[0].error == "ModelError: 503"
    assert len(once.runs) > 2
    twice = _campaign(FakeExplorer(errors=(1, 2)), 500, tmp_path / "twice", monkeypatch)
    assert (len(twice.runs), twice.stopped_because) == (2, "2 runs in a row failed")


def test_a_used_up_quota_ends_the_campaign_with_what_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _campaign(FakeExplorer(quota=1), 500, tmp_path, monkeypatch)
    assert report.stopped_because == "quota used up: daily quota"
    assert len(report.runs) == 1
    assert "bug in ux" in render(report)


def test_the_cli_asks_before_spending(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["campaign", "--target", "ts-demo-shop", "--budget", "90"]) == 2
    assert "up to 90 steps" in capsys.readouterr().out


def test_the_cli_rejects_faults_on_a_target_without_any(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["campaign", "--target", "ts-demo-shop", "--faults", "cart-subtotal-qty3", "--yes"]) == 2
    assert "no seeded faults" in capsys.readouterr().err


def test_coverage_ids_name_their_charter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = _campaign(FakeExplorer(), 60, tmp_path, monkeypatch)
    assert isinstance(report.coverage[0], IdeaCoverage)
    assert {item.id.split("/")[0] for item in report.coverage} == {"cart", "ux"}
