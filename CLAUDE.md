# agentic-qa-lab

Python test infrastructure (`qa_lab/`, `tests/`) around a small Next.js shop (`sut/`) with seeded
faults. The README explains the design and the results; this file is what to know before changing it.

## Commands

```bash
# App under test. EVAL_INPUTS=1 is needed by `qa-lab guardrails` and its API tests.
cd sut && npm ci && npm run build && EVAL_INPUTS=1 npx next start -p 3000

# The checks CI runs, in its order. Only the first line works without the app running.
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest tests/unit
uv run pytest tests
uv run qa-lab eval
uv run qa-lab guardrails
uv run qa-lab bench --suite     # the whole suite once per fault, so slow; --faults <id> runs one
```

`QA_BASE_URL` points tests and commands at another port. `QA_FAULTS=<id>` runs the suite with a
fault on. After editing `sut/`, rebuild and restart it: `next start` serves the old build.

## Model calls

`explore`, `campaign`, `heal`, `gen-test`, `calibrate-judge`, `bench --agent`, `bench --heal` and anything with
`--judge` call a real model. The default is Claude, which is billed. For Gemini's free tier set
`QA_AGENT_MODEL` and `QA_JUDGE_MODEL` to `gemini-3.5-flash-lite` (500 requests a day; one explore
run uses about 45). Ask before starting any of them. Unit tests use `ScriptedModel` and never call one.

## Rules

- A seeded fault is off by default, and the clean build has no known bugs. If a check fails on the
  clean build, fix the app or the check; do not loosen the check.
- The agent never sees the fault list. Keep fault ids and symptoms out of `targets/`, `personas/`
  and the agent's prompts, or its benchmark score means nothing. A test idea restates the spec or
  its charter's mission; it does not point at a fault.
- What code can decide, code decides: coverage, stopping, budgets, whether a script ran. Use a model
  only for judgement on free text.
- `qa_lab/bench/known_false.yaml` holds only claims a person has reviewed and rejected.
- Tests find elements through the page objects in `tests/pages/shop.py`, by role and accessible
  name. No fixed waits: use Playwright's `expect`.
- `tests/regression/` holds tests written by `qa-lab gen-test` and checked against their bug. After
  changing one by hand, check again that it fails with its fault on.
- The healer's limits (only page objects change, no check is removed) are enforced in
  `qa_lab/heal/`. Do not move them into a prompt.
- Ask a model for code as plain text, not inside JSON: Gemini drops `$` after a backslash there.
- Numbers in the README and `docs/` come from real runs. Do not edit one without a run behind it.

## Skills

- `add-target`: point the exploring agent at another web app.
- `add-seeded-fault`: add a known bug to the shop and to the benchmark.
