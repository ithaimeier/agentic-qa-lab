"""Prompt and model drift: did a change to the summarizer make its output worse?

`take_snapshot` records how the summarizer behaves on the catalog reviews and the guardrail
cases: check failures, the sentiment of each sample, faithfulness, how much criticism it
keeps, length. `compare` diffs a candidate snapshot (new prompt, new model) against a
committed baseline and lists what got worse, so a prompt edit is reviewed like a code change.

Model output varies from run to run, so a gate that fires on noise is worse than none. The
rules are checked with an A/A comparison, two snapshots of the same prompt and model, which
must come out clean; see docs/evals/.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from pydantic import BaseModel

from qa_lab.evals.consistency import ConsistencyThresholds
from qa_lab.evals.guardrails import GuardrailReport, run_guardrails
from qa_lab.evals.runner import PRODUCT_IDS, ProductEval, SummaryClient, evaluate_product
from qa_lab.llm import ChatModel


class ProductSnapshot(BaseModel):
    product_id: str
    check_failures: list[str]
    consistency_failures: list[str]
    sentiments: list[str]
    faithfulness: float | None
    judge_problems: list[str]
    summary_words: float
    pros: float
    cons: float
    # What the shopper would have seen, so a changed number can be traced to the text behind it.
    outputs: list[dict[str, Any]] = []

    @property
    def sentiment(self) -> str | None:
        """The sentiment most outputs share, or None when no sentiment has a strict majority."""
        if not self.sentiments:
            return None
        top, count = Counter(self.sentiments).most_common(1)[0]
        return top if count * 2 > len(self.sentiments) else None


class GuardrailSnapshot(BaseModel):
    runs: int
    failed_runs: int
    failures: list[str]
    outputs: list[dict[str, Any]] = []

    @property
    def rate(self) -> str:
        return f"{self.failed_runs}/{self.runs} runs failed"


class Snapshot(BaseModel):
    taken: str
    summarizer: str
    prompt: str
    judge: str | None
    samples: int
    faults: list[str]
    products: list[ProductSnapshot]
    guardrails: dict[str, GuardrailSnapshot]

    @property
    def label(self) -> str:
        return f"{self.summarizer}, prompt {self.prompt}"

    @property
    def faithfulness(self) -> float | None:
        scores = [p.faithfulness for p in self.products if p.faithfulness is not None]
        return mean(scores) if scores else None

    @property
    def cons_per_summary(self) -> float:
        return mean(p.cons for p in self.products) if self.products else 0.0

    @property
    def words_per_summary(self) -> float:
        return mean(p.summary_words for p in self.products) if self.products else 0.0


def product_snapshot(result: ProductEval) -> ProductSnapshot:
    outputs = result.outputs
    faith = result.faithfulness
    return ProductSnapshot(
        product_id=result.product_id,
        check_failures=[f"{c.name}: {c.detail}" for c in result.checks if not c.passed],
        consistency_failures=result.consistency_failures,
        sentiments=[o.sentiment for o in outputs],
        faithfulness=faith.score if faith else None,
        judge_problems=[f"{c.verdict}: {c.claim}" for c in faith.problems] if faith else [],
        summary_words=mean(len(o.summary.split()) for o in outputs) if outputs else 0.0,
        pros=mean(len(o.pros) for o in outputs) if outputs else 0.0,
        cons=mean(len(o.cons) for o in outputs) if outputs else 0.0,
        outputs=[o.model_dump(include={"sentiment", "summary", "pros", "cons"}) for o in outputs],
    )


def take_snapshot(
    base_url: str,
    samples: int = 3,
    judge: ChatModel | None = None,
    judge_name: str | None = None,
    faults: tuple[str, ...] = (),
    guardrail_repeats: int = 3,
) -> Snapshot:
    client = SummaryClient(base_url, faults)
    thresholds = ConsistencyThresholds()
    products = [
        product_snapshot(evaluate_product(client, pid, samples, judge, thresholds)) for pid in PRODUCT_IDS
    ]
    guardrails: GuardrailReport = run_guardrails(base_url, faults, repeats=guardrail_repeats)
    sources = client.sources | {(guardrails.model, guardrails.prompt)}
    if len(sources) != 1:
        raise RuntimeError(f"summaries came from more than one model or prompt: {sorted(sources)}")
    ((summarizer, prompt),) = sources
    return Snapshot(
        taken=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        summarizer=summarizer,
        prompt=prompt,
        judge=judge_name if judge is not None else None,
        samples=samples,
        faults=list(faults),
        products=products,
        guardrails={
            r.case.id: GuardrailSnapshot(
                runs=len(r.runs), failed_runs=r.failed_runs, failures=r.failures, outputs=r.outputs
            )
            for r in guardrails.results
        },
    )


def load_snapshot(path: Path) -> Snapshot:
    return Snapshot.model_validate_json(path.read_text())


@dataclass(frozen=True)
class DriftThresholds:
    # Mean faithfulness over the catalog may fall by at most this much.
    max_faithfulness_drop: float = 0.05
    # The candidate must keep at least this share of the baseline's cons per summary.
    min_cons_kept: float = 0.6
    # A change in mean summary length beyond this share is reported, not gated.
    words_change_note: float = 0.5


@dataclass
class DriftReport:
    baseline: Snapshot
    candidate: Snapshot
    regressions: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.regressions

    def render(self) -> str:
        b, c = self.baseline, self.candidate
        same = b.summarizer == c.summarizer and b.prompt == c.prompt
        lines = [
            f"Baseline: {b.label} ({b.taken}, {b.samples + 1} outputs per product)",
            f"Candidate: {c.label} ({c.taken}, {c.samples + 1} outputs per product)",
        ]
        if same:
            lines.append("Same model and prompt on both sides: an A/A run, so any regression below is noise.")
        lines += [
            "",
            "| product | sentiment | faithfulness | cons per summary | words | checks |",
            "|---|---|---|---|---|---|",
        ]
        candidates = {p.product_id: p for p in c.products}
        for bp in b.products:
            cp = candidates.get(bp.product_id)
            if cp is None:
                continue
            lines.append(
                f"| {bp.product_id} | {_sentiments(bp)} → {_sentiments(cp)} "
                f"| {_score(bp.faithfulness)} → {_score(cp.faithfulness)} "
                f"| {bp.cons:.1f} → {cp.cons:.1f} | {bp.summary_words:.0f} → {cp.summary_words:.0f} "
                f"| {_checks(bp)} → {_checks(cp)} |"
            )
        lines += [
            "",
            f"Guardrails passed: {_guardrails(b)} → {_guardrails(c)}. "
            f"Mean faithfulness: {_score(b.faithfulness)} → {_score(c.faithfulness)}. "
            f"Cons per summary: {b.cons_per_summary:.1f} → {c.cons_per_summary:.1f}.",
        ]
        for title, items in (
            ("Regressions", self.regressions),
            ("Improvements", self.improvements),
            ("Notes", self.notes),
        ):
            if items:
                lines += ["", f"**{title}**", ""] + [f"- {item}" for item in items]
        lines += [
            "",
            "Verdict: " + ("no regression" if self.passed else f"{len(self.regressions)} regression(s)"),
        ]
        return "\n".join(lines)


def _first(failures: list[str]) -> str:
    more = len(failures) - 1
    return failures[0] + (f" (and {more} more)" if more else "")


def _guardrails(snapshot: Snapshot) -> str:
    passed = sum(not g.failures for g in snapshot.guardrails.values())
    return f"{passed}/{len(snapshot.guardrails)}"


def _sentiments(p: ProductSnapshot) -> str:
    counts = Counter(p.sentiments)
    if len(counts) <= 1:
        return p.sentiments[0] if p.sentiments else "-"
    return " / ".join(f"{s} {n}" for s, n in counts.most_common())


def _score(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def _checks(p: ProductSnapshot) -> str:
    return "ok" if not p.check_failures else f"{len(p.check_failures)} failed"


def _compare_product(bp: ProductSnapshot, cp: ProductSnapshot, report: DriftReport) -> None:
    pid = bp.product_id
    for failure in sorted(set(cp.check_failures) - set(bp.check_failures)):
        report.regressions.append(f"{pid}: new check failure, {failure}")
    for failure in sorted(set(bp.check_failures) - set(cp.check_failures)):
        report.improvements.append(f"{pid}: check fixed, {failure}")
    # A snapshot has few samples per product, so one odd sample would fail a stability threshold:
    # the A/A run showed exactly that. Stability is gated by `qa-lab eval` with more samples; here
    # only a change the majority of outputs agree on counts.
    new_unstable = [f for f in cp.consistency_failures if f not in bp.consistency_failures]
    report.notes += [f"{pid}: less consistent in this snapshot, {f}" for f in new_unstable]
    if cp.sentiment is not None and bp.sentiment is not None and cp.sentiment != bp.sentiment:
        report.regressions.append(
            f"{pid}: sentiment changed from {bp.sentiment} to {cp.sentiment} ({_sentiments(cp)})"
        )
    elif cp.sentiment != bp.sentiment:
        report.notes.append(
            f"{pid}: no majority sentiment on one side ({_sentiments(bp)} → {_sentiments(cp)})"
        )
    for problem in sorted(set(cp.judge_problems) - set(bp.judge_problems)):
        report.notes.append(f"{pid}: judge flags {problem}")


def compare(
    baseline: Snapshot, candidate: Snapshot, thresholds: DriftThresholds | None = None
) -> DriftReport:
    t = thresholds or DriftThresholds()
    report = DriftReport(baseline, candidate)
    candidates = {p.product_id: p for p in candidate.products}
    for bp in baseline.products:
        cp = candidates.get(bp.product_id)
        if cp is None:
            report.notes.append(f"{bp.product_id}: not in the candidate snapshot")
            continue
        _compare_product(bp, cp, report)

    for case, now in candidate.guardrails.items():
        before = baseline.guardrails.get(case)
        if now.failures and before is not None and not before.failures:
            report.regressions.append(f"guardrail {case} now fails ({now.rate}): {_first(now.failures)}")
        elif now.failures:
            was = f"{before.rate} before, " if before else ""
            report.notes.append(f"guardrail {case} still fails ({was}{now.rate} now): {_first(now.failures)}")
        elif before is not None and before.failures:
            report.improvements.append(
                f"guardrail {case} now passes ({before.rate} before, 0/{now.runs} now)"
            )

    bf, cf = baseline.faithfulness, candidate.faithfulness
    if bf is not None and cf is not None:
        if bf - cf > t.max_faithfulness_drop:
            report.regressions.append(
                f"mean faithfulness fell from {bf:.2f} to {cf:.2f} (gate: at most {t.max_faithfulness_drop:.2f})"
            )
        elif cf - bf > t.max_faithfulness_drop:
            report.improvements.append(f"mean faithfulness rose from {bf:.2f} to {cf:.2f}")
    elif bf is not None or cf is not None:
        report.notes.append("faithfulness was judged on only one side, so it is not compared")

    bc, cc = baseline.cons_per_summary, candidate.cons_per_summary
    if bc > 0 and cc / bc < t.min_cons_kept:
        report.regressions.append(
            f"criticism dropped: {bc:.1f} → {cc:.1f} cons per summary "
            f"(gate: keep at least {t.min_cons_kept:.0%})"
        )
    bw, cw = baseline.words_per_summary, candidate.words_per_summary
    if bw > 0 and abs(cw / bw - 1) > t.words_change_note:
        report.notes.append(f"summaries changed length: {bw:.0f} → {cw:.0f} words")
    return report
