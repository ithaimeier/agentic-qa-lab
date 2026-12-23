# Regression tests from docs/agent-runs/20261223-223905-ux-ux

Model `gemini-3.5-flash-lite`. A test is kept only if it passes twice without the bug and fails on a check with it.

| finding | test | result | attempts |
|---|---|---|---|
| F1: Checkout page has horizontal overflow on mobile viewport | `tests/regression/test_checkout_page_has_horizontal_overflow_on_mobile_vi.py` | ⚠️ no candidate failed with the bug: the finding or the tests missed | 3 |

## F1

- attempt 1 rejected: it passes with the bug present, on the build the finding was made on, so it does not check the behaviour the finding is about. Assert the value or state the finding says is wrong.
- attempt 2 rejected: it passes with the bug present, on the build the finding was made on, so it does not check the behaviour the finding is about. Assert the value or state the finding says is wrong.
- attempt 3 rejected: lint problems the suite's ruff settings reject: tests/regression/test_checkout_page_has_horizontal_overflow_on_mobile_vi.py:20:30: F821 Undefined name `re`
