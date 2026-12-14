"""The contract of the AI review-summary endpoint, and of the transcript it is built from."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class KeyMoment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    t_seconds: int = Field(ge=0)
    label: str = Field(min_length=1)


class ReviewSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    product_id: str
    model: str
    summary: str = Field(min_length=1)
    pros: list[str]
    cons: list[str]
    sentiment: Literal["positive", "mixed", "negative"]
    key_moments: list[KeyMoment]


class TranscriptSegment(BaseModel):
    t: int
    text: str


class VideoReview(BaseModel):
    productId: str
    title: str
    reviewer: str
    durationSeconds: int
    transcript: list[TranscriptSegment]

    @property
    def text(self) -> str:
        return "\n".join(f"[{segment.t}s] {segment.text}" for segment in self.transcript)
