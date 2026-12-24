"""Personas: the same exploring agent, pointed at a different class of bugs.

A persona is more than a prompt. Each one brings what it needs to notice its bugs: the UX
persona browses at a phone-sized viewport and gets a `ui_audit` tool that measures layout,
naming and contrast in the browser, since a model cannot judge pixels from an accessibility
tree. The security persona relies on the injection canary signal the browser raises when
markup it typed runs as script. Every persona has seeded faults of its own kind in the
catalog, so it is scored like the default tester.

The personas themselves are data, in personas/<name>.yaml.
"""

from __future__ import annotations

from qa_lab.targets import Persona, load_personas

PERSONAS: dict[str, Persona] = load_personas()
PHONE = PERSONAS["ux"].viewport

__all__ = ["PERSONAS", "PHONE", "Persona"]
