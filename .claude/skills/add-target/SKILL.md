---
name: add-target
description: Point the exploratory testing agent at another web app by writing a targets/<name>.yaml file, checking it without model calls, and reviewing the first run's findings. Use when asked to test a new app or site with the agent, add a target, or write charters or a spec for one.
---

# Add a target

A target is one YAML file; no code changes. The fields are defined by `Target` in
`qa_lab/targets.py`, and `targets/ts-demo-shop.yaml` is a complete example.

Only target an app the user owns or may test. The agent submits forms and calls the API, and the
security persona sends injection payloads. Prefer a local or staging copy over production.

## 1. Write the spec from what the app promises

Use its README, feature files, API docs and tests. Do not describe what the app does today: a spec
copied from behaviour turns its bugs into requirements. If a source and the app disagree, keep the
source's version, so the agent can report the difference.

- State exact rules: limits, formats, rounding, status codes. The agent can only call something a
  bug if the spec says otherwise.
- List intended oddities ("payment is simulated"), or they come back as false findings.
- Do not list bugs you already know. That gives the agent the answer.

## 2. Fill in the rest

- `name` must equal the file name. `base_url` is the app's own; `QA_BASE_URL` overrides it.
- `api_prefix`: `api_request` refuses any path outside it.
- `fault_cookie`: leave it out unless the app has seeded faults of its own.
- `charters`: one area each, small enough for 40 steps. `mission` says what to explore and which
  values to compare, not what is broken. Add `ux` and `security` charters if those personas will be
  used, with `persona:` set.
- `ideas`: 5 to 10 per charter, each from the spec or the mission. Go through the HTSM lists in
  `qa_lab/htsm.py` to find angles you forgot, and tag each idea with one entry from each list.
  `evidence` patterns match the lines that `htsm.line()` makes of the actions, in order, one action
  per pattern. Make them as strict as the idea: a loose one reports coverage that did not happen.

## 3. Check it without a model

```bash
uv run qa-lab targets              # loads and validates every target file
uv run pytest tests/unit/test_targets.py
```

Add the name to the parametrized prompt test in `tests/unit/test_targets.py`. Then open the app and
confirm that the start page, `api_prefix` and `fresh_session` are what the file says, and that
control names match the evidence patterns.

## 4. First run

This makes real model calls: ask first, and see "Model calls" in `CLAUDE.md`.

```bash
uv run qa-lab explore --target <name> --charter <charter> [--persona ux|security]
```

## 5. Review every confirmed finding by hand

"Confirmed" means that a replay and a second model call agreed, and both can be wrong. Reproduce each
finding yourself in a browser or with `curl`, then label it:

- **real bug**: the app breaks the spec;
- **false positive**: the app is right. Add it to `qa_lab/bench/known_false.yaml` if the agent could
  make the same claim on `qa-shop`. Find out why it was reported. An unclear spec line is fixed in
  the target file; a harness mistake is fixed in `qa_lab/` with a test;
- **spec gap**: neither source nor spec decides it. Ask the user.

Report all three counts, not only the real bugs.
