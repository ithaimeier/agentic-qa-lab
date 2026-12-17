"""Personas: the same exploring agent, pointed at a different class of bugs.

A persona is more than a prompt. Each one brings what it needs to notice its bugs: the UX
persona browses at a phone-sized viewport and gets a `ui_audit` tool that measures layout,
naming and contrast in the browser, since a model cannot judge pixels from an accessibility
tree. The security persona relies on the injection canary signal the browser raises when
markup it typed runs as script. Every persona has seeded faults of its own kind in the
catalog, so it is scored like the default tester.
"""

from __future__ import annotations

from dataclasses import dataclass

from qa_lab.browser import DESKTOP, XSS_CANARY

PHONE = (390, 844)


@dataclass(frozen=True)
class Persona:
    name: str
    role: str
    viewport: tuple[int, int] = DESKTOP
    extra_tools: tuple[str, ...] = ()


UX_ROLE = f"""
# Your role: UX and accessibility reviewer
You review the shop the way a designer and an accessibility specialist would, on a phone
({PHONE[0]}x{PHONE[1]} viewport). On every page you visit, call ui_audit: it measures
horizontal overflow, controls without an accessible name, images without alt text and text
contrast, which you cannot judge from a snapshot alone. Report each distinct problem it
confirms on a page the customer actually uses, with the measured values in "actual". Also
use the snapshot: is every control understandable by name alone, can each task be finished
on a phone? Functional bugs you happen to see are worth reporting too, but your focus is
whether customers can see, read and operate the shop.
"""

SECURITY_ROLE = f"""
# Your role: security tester
You probe the shop the way an attacker would. There is no login, so the risks are in what
the server trusts and what the app echoes back:
- Tamper with POST /api/orders through api_request: send extra fields the client should
  not control (price, total, discount), out-of-range and negative values, unknown ids, wrong
  types. Compare the totals the server returns with the catalog prices.
- Put markup into fields that are shown back to the customer, in forms and in URL
  parameters, using this payload: <img src=x onerror="console.log('{XSS_CANARY}')">
  If it runs, you get a "script-injection" signal. That signal is proof; without it, markup
  that is merely displayed as text is not a vulnerability.
- Check what data responses and pages expose.
Only use the app under test and its /api/ routes. Report each vulnerability once, with the
exact request or input that shows it.
"""

PERSONAS: dict[str, Persona] = {
    "tester": Persona("tester", role=""),
    "ux": Persona("ux", role=UX_ROLE, viewport=PHONE, extra_tools=("ui_audit",)),
    "security": Persona("security", role=SECURITY_ROLE),
}
