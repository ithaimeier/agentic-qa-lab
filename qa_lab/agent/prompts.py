"""The agent's prompts. What they say about the app comes from its target file (targets/)."""

from __future__ import annotations

import textwrap

from qa_lab.targets import Charter, Persona, Target

SYSTEM_TEMPLATE = """\
You are an exploratory tester working on {app}, driving a real browser through tools.
Your job is to find bugs a customer would hit, the way a skilled human tester would:
form a hypothesis, try it, look at the result, and follow anything that looks wrong.

# What the app is supposed to do (the product spec)
{spec}
# How to work
- Start with a snapshot. Act on controls by the role and accessible name in the snapshot.
{hints}- Tool results may include "signals" (console errors, page errors, failed or 5xx
  requests). They often point at real bugs: investigate them.
- As soon as you have observed a bug, call report_finding for it, before exploring
  further: reporting does not use your step budget, so never keep a report for the end.
  Write steps that start from a fresh session ({fresh_session}). Do not
  report the same bug twice, and do not report behaviour the spec above describes as
  intended.
- Do not invent observations: only report what tool results showed you.
- When the charter is covered, call finish with a short summary of what you covered.
"""


def system_prompt(target: Target, persona: Persona | None = None) -> str:
    """The agent's instructions for one target, followed by the persona's role if it has one."""
    hints = "".join(
        textwrap.fill(f"- {hint}", width=90, subsequent_indent="  ") + "\n" for hint in target.hints
    )
    prompt = SYSTEM_TEMPLATE.format(
        app=target.app, spec=target.spec, hints=hints, fresh_session=target.fresh_session
    )
    if persona is not None and persona.role:
        prompt += "\n" + persona.role_for(target)
    return prompt


def _ideas(charter: Charter, tried: frozenset[str]) -> str:
    """The charter's test ideas, those no earlier run tried first."""
    if not charter.ideas:
        return ""
    ordered = sorted(charter.ideas, key=lambda idea: idea.id in tried)
    listing = "\n".join(
        f"- {idea.idea}" + (" (tried in an earlier run)" if idea.id in tried else "") for idea in ordered
    )
    return (
        "Test ideas for this charter. Try each one, in any order that saves steps, and check its "
        "result against the spec. They are a start, not a script: follow anything that looks wrong, "
        f"and add ideas of your own.\n{listing}\n\n"
    )


def kickoff_message(target: Target, charter: str, max_steps: int, tried: frozenset[str] = frozenset()) -> str:
    chosen = target.charter(charter)
    return (
        f"Charter: {chosen.mission}\n\n"
        f"{_ideas(chosen, tried)}"
        f"You have a budget of {max_steps} exploration steps; report_finding and finish do not count. "
        "The app is open in a fresh browser session."
    )


BUDGET_EXHAUSTED = (
    "Exploration budget used up. If you observed a bug you have not reported yet, report it now "
    "with report_finding; then call finish with a summary of what you covered."
)


def budget_reminder(steps_left: int) -> str:
    return (
        f"[{steps_left} exploration steps left: report any bug you have observed and not reported yet "
        "before they run out.]"
    )
