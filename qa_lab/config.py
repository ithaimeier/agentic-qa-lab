"""Runtime settings, read from environment variables so CI and local runs share one code path."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from qa_lab.targets import Target

# USD per million tokens: input, output, cache read, cache write (5-minute TTL).
PRICING: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    # Gemini models used on the free tier of Google AI Studio.
    "gemini-3.8-flash": (0.0, 0.0, 0.0, 0.0),
    "gemini-3.5-flash-lite": (0.0, 0.0, 0.0, 0.0),
    "gemini-3.1-flash-lite": (0.0, 0.0, 0.0, 0.0),
}


@dataclass(frozen=True)
class Settings:
    base_url: str = field(default_factory=lambda: os.environ.get("QA_BASE_URL", "http://localhost:3000"))
    # The target the agent explores (targets/<name>.yaml, or a path); its base_url applies
    # unless QA_BASE_URL is set.
    target: str = field(default_factory=lambda: os.environ.get("QA_TARGET", "qa-shop"))
    base_url_set: bool = field(default_factory=lambda: "QA_BASE_URL" in os.environ)
    agent_model: str = field(default_factory=lambda: os.environ.get("QA_AGENT_MODEL", "claude-opus-5-5"))
    judge_model: str = field(default_factory=lambda: os.environ.get("QA_JUDGE_MODEL", "claude-opus-5-5"))
    heal_model: str = field(
        default_factory=lambda: (
            os.environ.get("QA_HEAL_MODEL") or os.environ.get("QA_AGENT_MODEL", "claude-opus-5-5")
        )
    )
    testgen_model: str = field(
        default_factory=lambda: (
            os.environ.get("QA_TESTGEN_MODEL") or os.environ.get("QA_AGENT_MODEL", "claude-opus-5-5")
        )
    )
    agent_effort: str = field(default_factory=lambda: os.environ.get("QA_AGENT_EFFORT", "medium"))
    max_steps: int = field(default_factory=lambda: int(os.environ.get("QA_MAX_STEPS", "40")))
    runs_dir: Path = field(default_factory=lambda: Path(os.environ.get("QA_RUNS_DIR", "runs")))
    headless: bool = field(default_factory=lambda: os.environ.get("QA_HEADED", "") == "")
    faults: tuple[str, ...] = field(
        default_factory=lambda: tuple(f for f in os.environ.get("QA_FAULTS", "").split(",") if f)
    )

    def url_for(self, target: Target) -> str:
        """Where the target runs: QA_BASE_URL when it is set, otherwise the target's own base_url."""
        return self.base_url if self.base_url_set else target.base_url


def estimate_cost(
    model: str, input_tokens: int, output_tokens: int, cache_read: int, cache_write: int
) -> float | None:
    """Dollar cost of a run, or None for a model without a price entry."""
    price = PRICING.get(model)
    if price is None:
        return None
    p_in, p_out, p_read, p_write = price
    return (
        input_tokens * p_in + output_tokens * p_out + cache_read * p_read + cache_write * p_write
    ) / 1_000_000
