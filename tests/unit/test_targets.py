from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.prompts import kickoff_message, system_prompt
from qa_lab.agent.session import explore_and_verify
from qa_lab.agent.tools import tools_for
from qa_lab.browser import XSS_CANARY
from qa_lab.cli import main
from qa_lab.config import Settings
from qa_lab.llm import ScriptedModel
from qa_lab.targets import (
    PLACEHOLDER,
    TARGETS_DIR,
    ConfigError,
    Persona,
    load_target,
    target_names,
)


def _write(tmp_path: Path, data: dict[str, object], name: str = "app.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data))
    return path


def _target_data(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "name": "tiny",
        "description": "A tiny app",
        "app": "a to-do app",
        "base_url": "http://localhost:4000",
        "api_prefix": "/v1/",
        "fresh_session": "an empty list",
        "spec": "- Items can be added and ticked off.\n",
        "hints": ["Add items with long names."],
        "charters": {"items": "Add, tick and remove items."},
    }
    return {**data, **changes}


def test_every_target_file_loads() -> None:
    assert {"qa-shop", "ts-demo-shop"} <= set(target_names())
    for name in target_names():
        target = load_target(name)
        assert target.name == name
        assert target.charters


def test_only_the_shop_under_test_has_seeded_faults() -> None:
    assert load_target("qa-shop").fault_cookie == "qa_faults"
    assert load_target("ts-demo-shop").fault_cookie is None


@pytest.mark.parametrize("target_name", ["qa-shop", "ts-demo-shop"])
@pytest.mark.parametrize("persona_name", sorted(PERSONAS))
def test_every_prompt_is_fully_filled_in(target_name: str, persona_name: str) -> None:
    target, persona = load_target(target_name), PERSONAS[persona_name]
    prompt = system_prompt(target, persona)
    assert not PLACEHOLDER.findall(prompt)
    assert target.spec in prompt
    assert target.fresh_session in prompt
    if persona_name == "security":
        assert XSS_CANARY in prompt
    if persona_name == "ux":
        assert f"({persona.viewport[0]}x{persona.viewport[1]} viewport)" in prompt


def test_a_target_from_a_path_drives_the_prompt_and_the_tools(tmp_path: Path) -> None:
    target = load_target(str(_write(tmp_path, _target_data())))
    prompt = system_prompt(target, PERSONAS["tester"])
    assert prompt.startswith("You are an exploratory tester working on a to-do app,")
    assert "- Add items with long names.\n" in prompt
    assert kickoff_message(target, "items", 10).startswith("Charter: Add, tick and remove items.")
    api_tool = next(tool for tool in tools_for((), target.api_prefix) if tool["name"] == "api_request")
    assert "/v1/ routes" in api_tool["description"]


def test_an_unknown_charter_lists_the_target_charters() -> None:
    with pytest.raises(ConfigError, match=r"no charter 'product-pages'.*api, cart, checkout"):
        load_target("ts-demo-shop").charter("product-pages")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"colour": "blue"}, "colour"),
        ({"charters": {}}, "at least one charter"),
        ({"spec": None}, "spec"),
    ],
)
def test_a_malformed_target_is_rejected(tmp_path: Path, changes: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_target(str(_write(tmp_path, _target_data(**changes))))


def test_a_missing_target_says_where_it_looked() -> None:
    with pytest.raises(ConfigError, match="no such file"):
        load_target("no-such-target")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tools": ["screenshot_diff"]}, "unknown tools"),
        ({"role": "Test on a {device}."}, "unknown placeholders"),
        ({"viewport": [390]}, "viewport"),
    ],
)
def test_a_malformed_persona_is_rejected(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Persona.model_validate({"name": "p", "description": "d", **changes})


def test_seeded_faults_need_a_target_that_has_them(tmp_path: Path) -> None:
    model = ScriptedModel([])
    with pytest.raises(ConfigError, match="no seeded faults"):
        explore_and_verify(
            Settings(),
            model,
            model,
            "cart",
            ("cart-subtotal-qty3",),
            tmp_path,
            target=load_target("ts-demo-shop"),
        )


def test_the_target_base_url_applies_unless_qa_base_url_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    target = load_target("ts-demo-shop")
    monkeypatch.delenv("QA_BASE_URL", raising=False)
    assert Settings().url_for(target) == "http://localhost:3100"
    monkeypatch.setenv("QA_BASE_URL", "http://staging.test")
    assert Settings().url_for(target) == "http://staging.test"


def test_cli_rejects_an_unknown_charter_before_any_model_call(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explore", "--target", "ts-demo-shop", "--charter", "product-pages"]) == 2
    assert "no charter 'product-pages'" in capsys.readouterr().err


def test_cli_lists_targets_and_personas(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["targets"]) == 0
    out = capsys.readouterr().out
    assert "qa-shop:" in out and "ts-demo-shop:" in out and "seeded faults via the qa_faults cookie" in out
    assert "personas: " in out and "ux (" in out


def test_target_files_live_in_the_repo() -> None:
    assert (TARGETS_DIR / "qa-shop.yaml").is_file()
