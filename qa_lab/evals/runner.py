"""Runs the AI-output eval suite against the live review-summary endpoint and gates on it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from qa_lab.browser import FAULT_COOKIE
from qa_lab.evals.checks import CheckResult, parse_summary, run_checks
from qa_lab.evals.consistency import ConsistencyResult, ConsistencyThresholds, measure
from qa_lab.evals.judge import FaithfulnessResult, judge_faithfulness
from qa_lab.evals.schema import ReviewSummary, VideoReview
from qa_lab.llm import ChatModel

PRODUCT_IDS = [f"prod-{n}" for n in range(1, 7)]


@dataclass
class ProductEval:
    product_id: str
    checks: list[CheckResult]
    consistency: ConsistencyResult | None
    consistency_failures: list[str]
    faithfulness: FaithfulnessResult | None

    @property
    def failures(self) -> list[str]:
        problems = [f"{c.name}: {c.detail}" for c in self.checks if not c.passed]
        problems += [f"consistency: {p}" for p in self.consistency_failures]
        if self.faithfulness is not None and not self.faithfulness.faithful:
            problems += [f"faithfulness: {c.verdict} '{c.claim}'" for c in self.faithfulness.problems]
        return problems


@dataclass
class EvalReport:
    products: list[ProductEval] = field(default_factory=list)
    judge_used: bool = False

    @property
    def passed(self) -> bool:
        return all(not product.failures for product in self.products)

    def render(self) -> str:
        lines = ["| product | checks | consistency | faithfulness | result |", "|---|---|---|---|---|"]
        for p in self.products:
            checks = f"{sum(c.passed for c in p.checks)}/{len(p.checks)}"
            consistency = (
                f"sentiment {p.consistency.sentiment_agreement:.2f}, overlap {p.consistency.pros_cons_overlap:.2f}"
                if p.consistency
                else "-"
            )
            faith = f"{p.faithfulness.score:.2f}" if p.faithfulness else "skipped"
            lines.append(
                f"| {p.product_id} | {checks} | {consistency} | {faith} | {'FAIL' if p.failures else 'ok'} |"
            )
        lines.append("")
        for p in self.products:
            lines += [f"- **{p.product_id}**: {problem}" for problem in p.failures]
        if not self.judge_used:
            lines.append("\nFaithfulness judge not run (pass --judge to include it).")
        return "\n".join(lines)


class SummaryClient:
    def __init__(self, base_url: str, faults: tuple[str, ...] = ()) -> None:
        cookies = {FAULT_COOKIE: ",".join(faults)} if faults else None
        self._http = httpx.Client(base_url=base_url, cookies=cookies, timeout=120)

    def video(self, product_id: str) -> VideoReview:
        response = self._http.get(f"/api/products/{product_id}/review")
        response.raise_for_status()
        return VideoReview.model_validate(response.json())

    def summary(self, product_id: str, fresh: bool = False) -> dict[str, Any]:
        response = self._http.get(
            f"/api/products/{product_id}/review-summary", params={"fresh": "1"} if fresh else None
        )
        response.raise_for_status()
        data: dict[str, Any] = response.json()
        return data


def evaluate_product(
    client: SummaryClient,
    product_id: str,
    samples: int,
    judge: ChatModel | None,
    thresholds: ConsistencyThresholds,
) -> ProductEval:
    video = client.video(product_id)
    first = client.summary(product_id)
    checks = run_checks(first, video)

    parsed: list[ReviewSummary] = []
    for _ in range(samples):
        summary, _result = parse_summary(client.summary(product_id, fresh=True))
        if summary is not None:
            parsed.append(summary)
    consistency = measure(parsed) if len(parsed) >= 2 else None
    consistency_failures = consistency.failures(thresholds) if consistency else []
    if len(parsed) < samples:
        consistency_failures.append(f"{samples - len(parsed)} of {samples} samples failed the schema")

    faithfulness = judge_faithfulness(judge, video, first) if judge is not None else None
    return ProductEval(product_id, checks, consistency, consistency_failures, faithfulness)


def run_evals(
    base_url: str,
    faults: tuple[str, ...] = (),
    judge: ChatModel | None = None,
    samples: int = 8,
    products: list[str] | None = None,
    thresholds: ConsistencyThresholds | None = None,
) -> EvalReport:
    client = SummaryClient(base_url, faults)
    report = EvalReport(judge_used=judge is not None)
    for product_id in products or PRODUCT_IDS:
        report.products.append(
            evaluate_product(client, product_id, samples, judge, thresholds or ConsistencyThresholds())
        )
    return report
