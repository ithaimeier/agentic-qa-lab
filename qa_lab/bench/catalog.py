"""What the benchmark scores against: the seeded faults, and claims known to be false."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from qa_lab.agent.models import Severity

CATALOG = Path(__file__).parent / "faults.yaml"
KNOWN_FALSE = Path(__file__).parent / "known_false.yaml"
# How much finding a fault counts in the weighted recall.
SEVERITY_WEIGHT: dict[Severity, int] = {"critical": 5, "major": 3, "minor": 1}


@dataclass(frozen=True)
class Fault:
    id: str
    charter: str
    symptom: str
    severity: Severity
    persona: str = "tester"


@dataclass(frozen=True)
class KnownFalse:
    id: str
    claim: str
    why: str
    seen_in: str


def load_known_false(path: Path = KNOWN_FALSE) -> list[KnownFalse]:
    return [KnownFalse(**entry) for entry in yaml.safe_load(path.read_text())["claims"]]


def load_faults(path: Path = CATALOG, only: list[str] | None = None) -> list[Fault]:
    faults = [Fault(**entry) for entry in yaml.safe_load(path.read_text())["faults"]]
    if only:
        unknown = set(only) - {fault.id for fault in faults}
        if unknown:
            raise ValueError(f"unknown fault ids: {sorted(unknown)}")
        faults = [fault for fault in faults if fault.id in only]
    return faults
