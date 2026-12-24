from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from qa_lab.agent.explorer import Explorer
from qa_lab.agent.models import Action
from qa_lab.agent.personas import PERSONAS, PHONE
from qa_lab.agent.verify import replay
from qa_lab.bench.catalog import load_faults
from qa_lab.bench.matcher import MatchResult
from qa_lab.config import Settings
from qa_lab.llm import ScriptedModel, ToolCall
from qa_lab.targets import load_target
from tests.unit.fakes import FakeDriver


def test_only_the_ux_persona_gets_the_audit_tool_and_a_phone_viewport(tmp_path: Path) -> None:
    tester, ux = ScriptedModel(), ScriptedModel()
    Explorer(tester, max_steps=3).run(FakeDriver(), "cart", (), tmp_path / "t")
    Explorer(ux, max_steps=3, persona=PERSONAS["ux"]).run(FakeDriver(), "ux", (), tmp_path / "u")

    assert "ui_audit" not in tester.tool_names and "ui_audit" in ux.tool_names
    assert "Your role" not in tester.system and "UX and accessibility" in ux.system
    assert PERSONAS["ux"].viewport == PHONE and PERSONAS["tester"].viewport != PHONE


def test_audit_results_reach_the_agent_and_the_action_log(tmp_path: Path) -> None:
    driver = FakeDriver(pages={"/": "home", "/checkout": "form"})
    driver.audit = "Horizontal overflow: the page is 586px wide in a 390px viewport."
    model = ScriptedModel(
        [[ToolCall("1", "navigate", {"path": "/checkout"})], [ToolCall("2", "ui_audit", {})]]
    )
    report = Explorer(model, max_steps=5, persona=PERSONAS["ux"]).run(driver, "ux", (), tmp_path)

    assert "586px wide" in model.requests[2][-1]["content"][0]["content"]
    assert [a.tool for a in report.actions] == ["navigate", "ui_audit"]
    assert report.persona == "ux"


def test_replay_takes_a_fresh_audit_for_the_verifier() -> None:
    driver = FakeDriver(pages={"/": "home", "/checkout": "form"})
    driver.audit = "Horizontal overflow: the page is 586px wide in a 390px viewport."
    actions = [
        Action(index=0, tool="navigate", input={"path": "/checkout"}, ok=True, result=""),
        Action(index=1, tool="ui_audit", input={}, ok=True, result=""),
    ]
    log = replay(driver, actions)
    assert driver.calls == ["navigate /checkout", "ui_audit /checkout"]
    assert "586px wide" in log[1]


def test_every_fault_names_a_known_persona_and_charter() -> None:
    faults = load_faults()
    assert {fault.persona for fault in faults} <= set(PERSONAS)
    assert {fault.charter for fault in faults} <= set(load_target().charters)
    assert {"ux", "security"} <= {fault.persona for fault in faults}


def test_bench_runs_each_fault_with_its_own_persona_unless_overridden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import qa_lab.bench.agent_bench as bench
    from tests.unit.test_bench import _report

    seen: list[tuple[str, str, str]] = []

    def explore(settings, agent, judge, charter, faults, out, persona="tester"):  # type: ignore[no-untyped-def]
        seen.append((charter, persona, out.name))
        return _report(charter, faults, confirmed=False)

    def match(prompt: str, schema: type[BaseModel]) -> BaseModel:
        return MatchResult(matching_finding_ids=[], reason="none")

    monkeypatch.setattr(bench, "explore_and_verify", explore)
    settings = Settings(runs_dir=tmp_path)
    faults = load_faults(only=["low-contrast-total", "cart-not-cleared"])
    judge = ScriptedModel(structured_reply=match)

    bench.run_agent_bench(settings, ScriptedModel(), judge, faults)
    assert ("ux", "ux", "low-contrast-total-0") in seen
    assert ("checkout", "tester", "cart-not-cleared-0") in seen
    assert ("ux", "ux", "clean-ux-0") in seen

    seen.clear()
    bench.run_agent_bench(settings, ScriptedModel(), judge, faults, resume=False, persona="tester")
    assert ("ux", "tester", "low-contrast-total-as-tester-0") in seen
    assert ("checkout", "tester", "cart-not-cleared-0") in seen  # its own persona: same results dir
