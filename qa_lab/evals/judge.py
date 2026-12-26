"""LLM-as-judge for faithfulness: is every claim in the summary supported by the transcript?

The judge decomposes the output into atomic claims and labels each one, quoting its
evidence. A per-claim verdict is easier to audit than a single score, and the judge's
own accuracy is measured against hand-labelled cases in `calibrate.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from qa_lab.evals.schema import VideoReview
from qa_lab.llm import ChatModel, Usage

JUDGE_SYSTEM = """\
You check AI-generated summaries of product video reviews for faithfulness to the transcript.

1. Split the summary, every pro, every con and the overall sentiment into atomic factual
   claims (one fact each). Treat the sentiment as the claim "the reviewer's overall view
   is <sentiment>".
2. Label each claim:
   - supported: the transcript states it, or it is a faithful paraphrase. Numbers must
     match exactly in value and unit. The reviewer's opinions count as facts about the
     review.
   - contradicted: the transcript says something incompatible with it.
   - unsupported: the transcript does not say it (including plausible but unstated specs,
     prices, warranties or generalisations beyond what the reviewer said).
   A paraphrase keeps the strength of the original. A claim that is clearly more or less
   favourable, certain or frequent than what the reviewer said ("acceptable" turned into
   praise, "often" into "every time") is contradicted, even when the topic is right. Different
   words of the same strength are supported.
3. For supported or contradicted claims, quote the transcript sentence as evidence;
   otherwise leave evidence empty.
Judge only against the transcript, never against what you know about such products."""


class ClaimVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    evidence: str


class Judgement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[ClaimVerdict]


@dataclass(frozen=True)
class FaithfulnessResult:
    claims: list[ClaimVerdict]
    usage: Usage

    @property
    def problems(self) -> list[ClaimVerdict]:
        return [claim for claim in self.claims if claim.verdict != "supported"]

    @property
    def faithful(self) -> bool:
        return not self.problems

    @property
    def score(self) -> float:
        return 1.0 if not self.claims else 1 - len(self.problems) / len(self.claims)


def judge_faithfulness(model: ChatModel, video: VideoReview, output: dict[str, Any]) -> FaithfulnessResult:
    shown = {key: output.get(key) for key in ("summary", "pros", "cons", "sentiment")}
    prompt = (
        f"Transcript of '{video.title}' by {video.reviewer}:\n{video.text}\n\n"
        f"AI summary to check:\n{json.dumps(shown, indent=2, ensure_ascii=False)}"
    )
    judgement, usage = model.structured(system=JUDGE_SYSTEM, prompt=prompt, schema=Judgement)
    return FaithfulnessResult(judgement.claims, usage)
