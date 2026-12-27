"""Labels an agent's findings: the seeded fault, a claim known to be false, or neither.

Findings are free text, so matching them is itself a judgement call. It is made by a model
with a narrow instruction and a structured answer, and every decision keeps its reason so a
person can audit the benchmark's scoring. A finding that matches nothing is not counted as
wrong: it may be a bug nobody planted, so it is listed for review.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from qa_lab.agent.models import Finding
from qa_lab.bench.catalog import Fault, KnownFalse
from qa_lab.llm import ChatModel

MATCHER_SYSTEM = """\
You score a bug-finding benchmark. You get a list of known entries and a list of bug reports.
An entry is either the bug that was planted in the app or a claim that a person has checked and
rejected. For each report give the id of the entry it describes, or null when it describes none.
A report describes an entry when it is about the same behaviour, even if worded differently or
observed through a different symptom of the same root cause. A report about a different behaviour
does not match, even in the same area of the app. Answer once for every report."""

Label = Literal["seeded", "known-false", "unreviewed"]


class ReportMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    entry_id: str | None
    reason: str


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matches: list[ReportMatch]


class LabelledFinding(BaseModel):
    """A finding as the benchmark scores it."""

    finding_id: str
    title: str
    confirmed: bool
    label: Label
    entry_id: str | None = None
    reason: str = ""


def label_findings(
    model: ChatModel, fault: Fault | None, known_false: list[KnownFalse], findings: list[Finding]
) -> list[LabelledFinding]:
    """One label per finding, confirmed or not. `fault` is None on a clean build."""
    if not findings:
        return []
    entries = [f"[{fault.id}] Planted bug: {fault.symptom}"] if fault else []
    entries += [f"[{claim.id}] Rejected claim: {claim.claim} ({claim.why})" for claim in known_false]
    reports = [f"[{f.id}] {f.title}\nExpected: {f.expected}\nActual: {f.actual}" for f in findings]
    prompt = "Known entries:\n" + "\n".join(entries) + "\n\nBug reports:\n" + "\n\n".join(reports)
    result, _ = model.structured(system=MATCHER_SYSTEM, prompt=prompt, schema=MatchResult)
    by_id = {match.finding_id: match for match in result.matches}
    false_ids = {claim.id for claim in known_false}
    labelled = []
    for finding in findings:
        match = by_id.get(finding.id)
        entry = match.entry_id if match else None
        label: Label = "unreviewed"
        if fault is not None and entry == fault.id:
            label = "seeded"
        elif entry in false_ids:
            label = "known-false"
        labelled.append(
            LabelledFinding(
                finding_id=finding.id,
                title=finding.title,
                confirmed=finding.verification == "confirmed",
                label=label,
                entry_id=entry if label != "unreviewed" else None,
                reason=match.reason if match else "the matcher gave no answer for this finding",
            )
        )
    return labelled
