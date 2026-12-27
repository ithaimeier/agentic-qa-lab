"""Records an exploration run produces: the action log, findings and the run report."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["critical", "major", "minor"]
Category = Literal["functional", "calculation", "validation", "crash", "api", "ai-output", "ui"]
VerificationStatus = Literal["confirmed", "not-reproduced", "unverified"]


# ui_audit changes nothing, but replaying it puts a fresh measurement in front of the verifier.
REPLAYABLE = {"navigate", "click", "fill", "press", "go_back", "api_request", "ui_audit"}


class Action(BaseModel):
    """One tool call the agent made. Replayable actions rebuild the state a finding was seen in."""

    index: int
    tool: str
    input: dict[str, Any]
    ok: bool
    result: str
    page: str | None = Field(None, description="Path the browser was on when the action started")

    @property
    def replayable(self) -> bool:
        return self.ok and self.tool in REPLAYABLE


class FindingReport(BaseModel):
    """What the agent fills in through the `report_finding` tool."""

    model_config = ConfigDict(extra="forbid")

    title: str
    severity: Severity
    category: Category
    steps_to_reproduce: list[str]
    expected: str
    actual: str


class Finding(FindingReport):
    id: str
    after_action: int = Field(description="Number of actions taken when the finding was reported")
    page: str | None = Field(None, description="Path the browser was on when the finding was reported")
    signals: list[str] = Field(default_factory=list)
    screenshot: str | None = None
    verification: VerificationStatus = "unverified"
    verification_note: str = ""


class IdeaCoverage(BaseModel):
    """One of the charter's test ideas, with its HTSM tags, and whether the run tried it."""

    id: str
    idea: str
    factor: str
    criterion: str
    technique: str
    exercised_at: int | None = Field(description="Index of the action that completed it; None if not tried")

    @property
    def exercised(self) -> bool:
        return self.exercised_at is not None


class RunStats(BaseModel):
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None
    duration_s: float = 0.0
    stopped_because: str = ""


class RunReport(BaseModel):
    charter: str
    persona: str = "tester"
    target: str = "qa-shop"
    faults: list[str]
    model: str
    findings: list[Finding]
    actions: list[Action]
    signals: list[str]
    summary: str
    stats: RunStats
    coverage: list[IdeaCoverage] = Field(default_factory=list)

    @property
    def confirmed(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.verification == "confirmed"]
