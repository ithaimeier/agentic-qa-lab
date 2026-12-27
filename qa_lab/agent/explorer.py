"""The exploration loop: the model chooses tool calls, the harness runs them, until it finishes.

The loop is written by hand rather than with the SDK's tool runner because the harness
owns things the runner does not: a step budget the model is told about, an action log
for replay, oracle signals appended to every result, and cost accounting.

The conversation is append-only: each turn's content (thinking blocks included) is sent
back unchanged, which keeps prompt caching effective and thinking valid across turns.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from qa_lab.agent.models import RunReport, RunStats
from qa_lab.agent.personas import PERSONAS
from qa_lab.agent.prompts import BUDGET_EXHAUSTED, budget_reminder, kickoff_message, system_prompt
from qa_lab.agent.tools import Driver, ToolBox, tools_for
from qa_lab.config import estimate_cost
from qa_lab.htsm import measure
from qa_lab.llm import ChatModel, Usage
from qa_lab.targets import Persona, Target, load_target

# After the budget is spent the model gets one turn to call finish; a second over-budget turn ends the run.
MAX_BUDGET_REJECTIONS = 2
# Reporting and finishing are not exploration, so they never use the budget: a model that pays
# for a report holds it back until the end and then runs out of steps before filing it.
UNBUDGETED_TOOLS = frozenset({"report_finding", "finish"})
# Bugs seen on the last steps can still be reported after the budget, up to this many.
MAX_LATE_REPORTS = 5
# With this many exploration steps left, every result says so.
LOW_BUDGET = 5


def _jsonable(value: Any) -> Any:
    # SDK objects in the history: Anthropic blocks have to_dict, Gemini Content is pydantic.
    for method, kwargs in (("to_dict", {}), ("model_dump", {"mode": "json", "exclude_none": True})):
        dump = getattr(value, method, None)
        if callable(dump):
            return dump(**kwargs)
    return str(value)


class Explorer:
    def __init__(
        self,
        model: ChatModel,
        max_steps: int = 40,
        persona: Persona = PERSONAS["tester"],
        target: Target | None = None,
    ) -> None:
        self.model = model
        self.max_steps = max_steps
        self.persona = persona
        self.target = target or load_target()
        self.system = system_prompt(self.target, persona)
        self.tools = tools_for(persona.extra_tools, self.target.api_prefix)

    def run(
        self,
        driver: Driver,
        charter: str,
        faults: tuple[str, ...],
        artifacts_dir: Path,
        tried: frozenset[str] = frozenset(),
    ) -> RunReport:
        """`tried` holds the ids of test ideas that earlier runs covered, so this one starts elsewhere."""
        started = time.monotonic()
        toolbox = ToolBox(driver, artifacts_dir)
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": kickoff_message(self.target, charter, self.max_steps, tried)}
        ]
        usage = Usage()
        steps = 0
        budget_rejections = 0
        late_reports = 0
        stopped_because = ""

        while True:
            turn = self.model.turn(system=self.system, messages=messages, tools=self.tools)
            usage += turn.usage
            messages.append({"role": "assistant", "content": turn.assistant_content})
            if not turn.tool_calls:
                stopped_because = "model ended its turn without a tool call"
                break

            results = []
            rejected = False
            for call in turn.tool_calls:
                over_budget = steps >= self.max_steps
                late_report = over_budget and call.name == "report_finding"
                if over_budget and (
                    call.name not in UNBUDGETED_TOOLS or (late_report and late_reports >= MAX_LATE_REPORTS)
                ):
                    text, is_error, rejected = BUDGET_EXHAUSTED, True, True
                else:
                    text, is_error = toolbox.run(call.name, call.input)
                    late_reports += late_report
                    if call.name not in UNBUDGETED_TOOLS:
                        steps += 1
                        if 0 < self.max_steps - steps <= LOW_BUDGET:
                            text += "\n" + budget_reminder(self.max_steps - steps)
                results.append(
                    {"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": is_error}
                )
            messages.append({"role": "user", "content": results})

            if toolbox.finished_summary is not None:
                stopped_because = "finished"
                break
            budget_rejections += rejected
            if budget_rejections >= MAX_BUDGET_REJECTIONS:
                stopped_because = "step budget exhausted"
                break

        artifacts_dir.mkdir(parents=True, exist_ok=True)
        (artifacts_dir / "transcript.json").write_text(json.dumps(messages, default=_jsonable, indent=1))

        return RunReport(
            charter=charter,
            persona=self.persona.name,
            target=self.target.name,
            faults=list(faults),
            model=self.model.model,
            findings=toolbox.findings,
            actions=toolbox.actions,
            signals=[signal.describe() for signal in toolbox.signals],
            summary=toolbox.finished_summary or "",
            coverage=measure(self.target.charter(charter).ideas, toolbox.actions),
            stats=RunStats(
                steps=steps,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read,
                cache_write_tokens=usage.cache_write,
                cost_usd=estimate_cost(
                    self.model.model,
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.cache_read,
                    usage.cache_write,
                ),
                duration_s=round(time.monotonic() - started, 1),
                stopped_because=stopped_because,
            ),
        )
