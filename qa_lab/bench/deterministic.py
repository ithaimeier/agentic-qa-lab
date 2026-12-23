"""Runs the deterministic test suite once per seeded fault: does any test fail?

This is mutation testing at the product level. A fault the regression suite lets
through is a gap in the suite; comparing this matrix with the agent's detection rate
shows what exploratory testing adds on top of scripted tests, and the reverse.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

from qa_lab.bench.catalog import Fault

SUITE_PATHS = ["tests/api", "tests/e2e", "tests/bdd", "tests/regression"]


@dataclass(frozen=True)
class SuiteRun:
    fault: str | None
    caught: bool
    failed_tests: list[str]


def _run_suite(base_url: str, fault: str | None) -> SuiteRun:
    env = {**os.environ, "QA_BASE_URL": base_url, "QA_FAULTS": fault or ""}
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *SUITE_PATHS,
            "-q",
            "-p",
            "no:cacheprovider",
            "-x",
            "--no-header",
            "-rf",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    failed = [
        line.split(" ", 1)[1].split(" - ")[0]
        for line in completed.stdout.splitlines()
        if line.startswith("FAILED ")
    ]
    return SuiteRun(fault=fault, caught=completed.returncode != 0, failed_tests=failed)


def run_fault_matrix(base_url: str, faults: list[Fault]) -> tuple[SuiteRun, list[SuiteRun]]:
    """Returns the clean run (which must pass) and one run per fault."""
    clean = _run_suite(base_url, None)
    return clean, [_run_suite(base_url, fault.id) for fault in faults]
