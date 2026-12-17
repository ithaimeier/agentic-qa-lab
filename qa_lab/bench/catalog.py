"""The seeded-fault catalog the benchmark scores against."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

CATALOG = Path(__file__).parent / "faults.yaml"


@dataclass(frozen=True)
class Fault:
    id: str
    charter: str
    symptom: str
    persona: str = "tester"


def load_faults(path: Path = CATALOG, only: list[str] | None = None) -> list[Fault]:
    faults = [Fault(**entry) for entry in yaml.safe_load(path.read_text())["faults"]]
    if only:
        unknown = set(only) - {fault.id for fault in faults}
        if unknown:
            raise ValueError(f"unknown fault ids: {sorted(unknown)}")
        faults = [fault for fault in faults if fault.id in only]
    return faults
