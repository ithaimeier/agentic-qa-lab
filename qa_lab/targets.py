"""Targets and personas as data: what the agent tests, and who it tests as.

A target (`targets/<name>.yaml`) describes one app: its spec, where it runs, its API
prefix, how seeded faults are switched on if it has any, testing hints and charters. A
persona (`personas/<name>.yaml`) is a role, a viewport and extra tools. Pointing the agent at
a new app means writing a target file, not changing code; `qa-lab explore --target` also takes
a path to a file outside the repo.

Both are validated strictly when loaded, so a typo in a key, an unknown tool or an unknown
placeholder fails before any model call is made.
"""

from __future__ import annotations

import os
import re
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from qa_lab.agent.tools import OPTIONAL_TOOLS
from qa_lab.browser import DESKTOP, XSS_CANARY
from qa_lab.htsm import TestIdea

CONFIG_ROOT = Path(os.environ.get("QA_CONFIG_DIR", Path(__file__).resolve().parent.parent))
TARGETS_DIR = CONFIG_ROOT / "targets"
PERSONAS_DIR = CONFIG_ROOT / "personas"
DEFAULT_TARGET = "qa-shop"
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
ROLE_PLACEHOLDERS = frozenset({"width", "height", "xss_canary", "api_prefix"})


class ConfigError(ValueError):
    """A target or persona file that is missing, malformed or refers to something unknown."""


class Charter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mission: str
    persona: str = Field("tester", description="Who explores it when no other persona is asked for")
    ideas: list[TestIdea] = []

    @field_validator("ideas")
    @classmethod
    def _unique_ids(cls, ideas: list[TestIdea]) -> list[TestIdea]:
        ids = [idea.id for idea in ideas]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate idea ids: {sorted({i for i in ids if ids.count(i) > 1})}")
        return ideas


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    app: str = Field(description='What the agent is testing, as in "working on a web shop"')
    base_url: str
    api_prefix: str = "/api/"
    fault_cookie: str | None = Field(None, description="Cookie that switches on seeded faults, if any")
    fresh_session: str = Field(description="How a fresh session starts, for reproduction steps")
    spec: str
    hints: list[str] = []
    charters: dict[str, Charter]

    @field_validator("charters", mode="before")
    @classmethod
    def _text_is_a_mission(cls, charters: object) -> object:
        """A charter can be plain text: a mission without test ideas."""
        if not isinstance(charters, dict):
            return charters
        return {name: {"mission": c} if isinstance(c, str) else c for name, c in charters.items()}

    @field_validator("charters")
    @classmethod
    def _has_charters(cls, charters: dict[str, Charter]) -> dict[str, Charter]:
        if not charters:
            raise ValueError("a target needs at least one charter")
        return charters

    def charter(self, name: str) -> Charter:
        if name not in self.charters:
            raise ConfigError(
                f"target {self.name} has no charter {name!r}; it has: {', '.join(sorted(self.charters))}"
            )
        return self.charters[name]


class Persona(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    viewport: tuple[int, int] = DESKTOP
    tools: tuple[str, ...] = ()
    role: str = ""

    @field_validator("tools")
    @classmethod
    def _known_tools(cls, tools: tuple[str, ...]) -> tuple[str, ...]:
        unknown = set(tools) - OPTIONAL_TOOLS
        if unknown:
            raise ValueError(f"unknown tools {sorted(unknown)}; optional tools are {sorted(OPTIONAL_TOOLS)}")
        return tools

    @field_validator("role")
    @classmethod
    def _known_placeholders(cls, role: str) -> str:
        unknown = set(PLACEHOLDER.findall(role)) - ROLE_PLACEHOLDERS
        if unknown:
            raise ValueError(f"unknown placeholders {sorted(unknown)}; allowed: {sorted(ROLE_PLACEHOLDERS)}")
        return role

    @property
    def extra_tools(self) -> tuple[str, ...]:
        return self.tools

    def role_for(self, target: Target) -> str:
        """The role text with its placeholders filled in for this target."""
        values = {
            "width": str(self.viewport[0]),
            "height": str(self.viewport[1]),
            "xss_canary": XSS_CANARY,
            "api_prefix": target.api_prefix,
        }
        return PLACEHOLDER.sub(lambda m: values[m.group(1)], self.role)


def _load_yaml(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ConfigError(f"no such file: {path}")
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must hold a mapping")
    return data


def _path(name_or_path: str, folder: Path) -> Path:
    candidate = Path(name_or_path)
    return candidate if candidate.suffix in {".yaml", ".yml"} else folder / f"{name_or_path}.yaml"


@cache
def load_target(name_or_path: str = DEFAULT_TARGET) -> Target:
    """A target by name (`targets/<name>.yaml`) or by path to a YAML file."""
    path = _path(name_or_path, TARGETS_DIR)
    try:
        return Target.model_validate(_load_yaml(path))
    except ValueError as error:
        raise ConfigError(f"{path}: {error}") from error


@cache
def load_personas() -> dict[str, Persona]:
    personas: dict[str, Persona] = {}
    for path in sorted(PERSONAS_DIR.glob("*.yaml")):
        try:
            persona = Persona.model_validate(_load_yaml(path))
        except ValueError as error:
            raise ConfigError(f"{path}: {error}") from error
        if persona.name != path.stem:
            raise ConfigError(f"{path}: name {persona.name!r} does not match the file name")
        personas[persona.name] = persona
    if "tester" not in personas:
        raise ConfigError(f"{PERSONAS_DIR} has no tester.yaml, the default persona")
    return personas


def target_names() -> list[str]:
    return sorted(path.stem for path in TARGETS_DIR.glob("*.yaml"))
