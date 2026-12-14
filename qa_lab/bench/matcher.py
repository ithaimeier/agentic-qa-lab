"""Decides which of an agent's findings, if any, describe a seeded fault.

Findings are free text, so matching them to a fault is itself a judgement call. It is
made by a model with a narrow instruction and a structured answer, and every decision
keeps its reason so a person can audit the benchmark's scoring.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from qa_lab.agent.models import Finding
from qa_lab.bench.catalog import Fault
from qa_lab.llm import ChatModel

MATCHER_SYSTEM = """\
You score a bug-finding benchmark. You get the description of one known, seeded bug and a
list of bug reports. List the ids of the reports that describe this same bug: the same
faulty behaviour, even if worded differently or observed through a different symptom of
the same root cause. A report about a different behaviour does not match, even in the same
area of the app. If none match, return an empty list."""


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matching_finding_ids: list[str]
    reason: str


def match_fault(model: ChatModel, fault: Fault, findings: list[Finding]) -> MatchResult:
    if not findings:
        return MatchResult(matching_finding_ids=[], reason="no findings to match")
    listing = "\n\n".join(f"[{f.id}] {f.title}\nExpected: {f.expected}\nActual: {f.actual}" for f in findings)
    prompt = f"Seeded bug: {fault.symptom}\n\nBug reports:\n{listing}"
    result, _ = model.structured(system=MATCHER_SYSTEM, prompt=prompt, schema=MatchResult)
    known = {f.id for f in findings}
    result.matching_finding_ids = [fid for fid in result.matching_finding_ids if fid in known]
    return result
