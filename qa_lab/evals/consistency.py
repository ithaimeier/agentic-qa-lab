"""Consistency of repeated generations for the same input.

A summary that changes its verdict between two page loads is a product bug even if each
answer looks plausible alone. The endpoint is sampled N times with caching bypassed and
the samples are compared on what a shopper would notice.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations
from statistics import mean

from qa_lab.evals.schema import ReviewSummary

WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "the",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "is",
        "are",
        "it",
        "its",
        "at",
        "by",
        "but",
        "not",
        "be",
        "as",
        "or",
    ]
)


@dataclass(frozen=True)
class ConsistencyThresholds:
    # Lexical measures: a live model rephrases between samples, so these are set low
    # enough to tolerate rewording while still catching dropped or swapped content.
    sentiment_agreement: float = 0.8
    pros_cons_overlap: float = 0.4
    summary_similarity: float = 0.3


@dataclass(frozen=True)
class ConsistencyResult:
    samples: int
    sentiment_agreement: float
    pros_cons_overlap: float
    summary_similarity: float
    sentiments: dict[str, int]

    def failures(self, thresholds: ConsistencyThresholds) -> list[str]:
        problems = []
        if self.sentiment_agreement < thresholds.sentiment_agreement:
            problems.append(f"sentiment agreement {self.sentiment_agreement:.2f} ({self.sentiments})")
        if self.pros_cons_overlap < thresholds.pros_cons_overlap:
            problems.append(f"pros/cons overlap {self.pros_cons_overlap:.2f}")
        if self.summary_similarity < thresholds.summary_similarity:
            problems.append(f"summary similarity {self.summary_similarity:.2f}")
        return problems


def _content_words(items: list[str]) -> set[str]:
    return {word for item in items for word in WORD.findall(item.lower()) if word not in STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def measure(samples: list[ReviewSummary]) -> ConsistencyResult:
    if len(samples) < 2:
        raise ValueError("consistency needs at least two samples")
    sentiments = Counter[str](sample.sentiment for sample in samples)
    pairs = list(combinations(samples, 2))
    overlap = mean(
        _jaccard(_content_words(a.pros + a.cons), _content_words(b.pros + b.cons)) for a, b in pairs
    )
    similarity = mean(SequenceMatcher(None, a.summary, b.summary).ratio() for a, b in pairs)
    return ConsistencyResult(
        samples=len(samples),
        sentiment_agreement=sentiments.most_common(1)[0][1] / len(samples),
        pros_cons_overlap=round(overlap, 3),
        summary_similarity=round(similarity, 3),
        sentiments=dict(sentiments),
    )
