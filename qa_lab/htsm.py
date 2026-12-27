"""Test ideas tagged with the Heuristic Test Strategy Model, and what a run did with them.

James Bach's HTSM (https://www.satisfice.com, version 6.3) is a set of lists that remind a
tester what to think about: the factors of a product, the criteria people judge it by, and
general techniques for designing tests. A charter here holds test ideas, each tagged with one
entry from each list. The category names are his; the one-line descriptions are ours, and the
model itself says far more.

An idea also says what trying it looks like in the action log. Coverage is computed from that
log in code, never from the agent's own summary, and it means only that the idea was tried: an
agent can still do the right thing and misread the result.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

from qa_lab.agent.models import Action, IdeaCoverage

Factor = Literal["structure", "function", "data", "interfaces", "platform", "operations", "time"]
Criterion = Literal[
    "capability",
    "reliability",
    "usability",
    "charisma",
    "security",
    "scalability",
    "compatibility",
    "performance",
    "installability",
    "development",
]
Technique = Literal["function", "claims", "domain", "user", "stress", "risk", "flow", "tool", "scenario"]

DIMENSIONS: dict[str, tuple[str, ...]] = {
    "factor": get_args(Factor),
    "criterion": get_args(Criterion),
    "technique": get_args(Technique),
}
HEADINGS = {"factor": "Product factors", "criterion": "Quality criteria", "technique": "Test techniques"}


class TestIdea(BaseModel):
    __test__ = False  # not a pytest class
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    idea: str = Field(description="What the agent is told to try")
    factor: Factor
    criterion: Criterion
    technique: Technique
    evidence: list[str] = Field(
        min_length=1,
        description="Patterns that successful actions must match, in this order, one action each (see `line`)",
    )

    @field_validator("evidence")
    @classmethod
    def _patterns_compile(cls, evidence: list[str]) -> list[str]:
        for pattern in evidence:
            try:
                re.compile(pattern)
            except re.error as error:
                raise ValueError(f"evidence {pattern!r} is not a valid pattern: {error}") from error
        return evidence


def _compact(body: str) -> str:
    try:
        return json.dumps(json.loads(body), separators=(",", ":"))
    except ValueError:
        return f"<not JSON> {body}"


def line(action: Action) -> str:
    """One action as the text that evidence patterns match against, for example:

    navigate /cart
    click button "Remove Smart Watch" on /cart
    click button "Remove item" #1 on /cart
    fill "ZIP Code" = "123" on /checkout
    ui_audit on /cart
    POST /api/orders {"items":[]} -> 400
    POST /api/orders <not JSON> {"items": -> 400
    """
    args = action.input
    where = f" on {action.page}" if action.page else ""
    match action.tool:
        case "navigate":
            return f"navigate {args['path']}"
        case "click":
            which = f" #{args['nth']}" if args.get("nth") else ""  # 0-based; the first one is not marked
            return f'click {args["role"]} "{args["name"]}"{which}{where}'
        case "fill":
            return f'fill "{args["label"]}" = "{args["value"]}"{where}'
        case "press":
            return f"press {args['key']}{where}"
        case "api_request":
            body = f" {_compact(args['body_text'])}" if args.get("body_text") else ""
            status = re.match(r"HTTP (\d+)", action.result)
            return f"{args['method']} {args['path']}{body} -> {status.group(1) if status else '?'}"
        case _:
            return f"{action.tool}{where}"


def exercised_at(idea: TestIdea, actions: Sequence[Action]) -> int | None:
    """Index of the action that completed the idea's evidence, or None when the run never tried it."""
    wanted = iter(idea.evidence)
    pattern = next(wanted)
    for action in actions:
        if action.ok and re.search(pattern, line(action)):
            following = next(wanted, None)
            if following is None:
                return action.index
            pattern = following
    return None


def measure(ideas: Iterable[TestIdea], actions: Sequence[Action]) -> list[IdeaCoverage]:
    return [
        IdeaCoverage(
            **idea.model_dump(exclude={"evidence"}),
            exercised_at=exercised_at(idea, actions),
        )
        for idea in ideas
    ]


def render_coverage(coverage: Sequence[IdeaCoverage], whole_target: bool = False) -> list[str]:
    """Markdown lines: the ideas not tried, then tried/planned per HTSM category.

    For a whole target it also lists the categories without any idea. One charter is never meant
    to cover them all, so there the list would be noise.
    """
    if not coverage:
        return []
    tried = [item for item in coverage if item.exercised]
    lines = [f"## Coverage ({len(tried)} of {len(coverage)} test ideas tried)", ""]
    missed = [item for item in coverage if not item.exercised]
    if missed:
        lines += ["Not tried:", "", *[f"- {item.idea} (`{item.id}`)" for item in missed], ""]
    lines += ["| HTSM | tried / planned |" + (" no idea planned |" if whole_target else "")]
    lines += ["|---|---|" + ("---|" if whole_target else "")]
    for dimension, categories in DIMENSIONS.items():
        counts = []
        empty = []
        for category in categories:
            planned = [item for item in coverage if getattr(item, dimension) == category]
            if planned:
                counts.append(f"{category} {sum(i.exercised for i in planned)}/{len(planned)}")
            else:
                empty.append(category)
        row = f"| {HEADINGS[dimension]} | {', '.join(counts)} |"
        lines.append(row + (f" {', '.join(empty) or '-'} |" if whole_target else ""))
    return [*lines, ""]
