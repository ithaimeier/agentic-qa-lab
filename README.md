# agentic-qa-lab

Testing infrastructure that combines three ways of checking that a web application works, and
scores each of them against the same set of known bugs:

1. **Deterministic tests**: API, end-to-end, BDD and regression tests (pytest, Playwright, pytest-bdd).
2. **An exploratory testing agent**: an LLM (Claude) drives a real browser through tools, follows
   user workflows, reports bugs, and every report is replayed in a fresh session to confirm it.
3. **AI output evaluation**: checks on the app's own AI feature, covering schema, grounding,
   consistency across generations, and an LLM faithfulness judge that is itself measured
   against hand-labelled cases.

The system under test (`sut/`) is a small Next.js shop with a video review and an AI-generated
review summary on every product page. It has **12 seeded faults** that can be switched on per
browser session, so "does this detector find real bugs?" has a measurable answer.

```mermaid
flowchart LR
    subgraph SUT["sut/ (Next.js)"]
        UI[Shop UI] --> API["/api routes"]
        API --> SUM[AI review summary<br/>Claude or offline reference]
        F[(qa_faults cookie<br/>12 seeded faults)] -.-> UI & API & SUM
    end
    subgraph LAB["qa_lab/ (Python)"]
        T[Deterministic suite<br/>tests/] --> SUT
        A[Explorer agent<br/>tool loop + oracles] -->|Playwright| SUT
        A --> V[Replay verifier]
        E[AI evals<br/>checks, consistency, judge] --> API
        B[Benchmark<br/>fault x detector] --> T & A
    end
```

## Quick start

Requirements: Node 22, Python 3.12+, [uv](https://docs.astral.sh/uv/).

```bash
# 1. Start the app under test
cd sut && npm ci && npm run build && npx next start -p 3000 &
cd ..

# 2. Install the Python side
uv sync
uv run playwright install chromium

# 3. Deterministic suites, no model calls needed
uv run pytest                      # unit + API + e2e + BDD + agent-harness tests
uv run qa-lab eval                 # AI output gate: schema, grounding, consistency
uv run qa-lab bench --suite        # run the scripted suite once per seeded fault

# 4. With model access: Claude (ant auth login, or ANTHROPIC_API_KEY)
#    or Gemini (GEMINI_API_KEY from Google AI Studio; its free tier works)
export QA_AGENT_MODEL=gemini-3.5-flash-lite QA_JUDGE_MODEL=gemini-3.5-flash-lite   # omit for Claude
uv run qa-lab explore --charter cart --faults cart-subtotal-qty3
uv run qa-lab calibrate-judge
uv run qa-lab eval --judge
uv run qa-lab bench --agent --yes  # agent vs. every fault, plus clean-build baselines
```

`QA_BASE_URL` points everything at another host (default `http://localhost:3000`).
`docker compose up` runs the app instead of step 1.

## 1. Deterministic tests (`tests/`)

| Suite                             | What it covers                                                                                                                                                                                       |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tests/api`                       | Every route: catalog, 404s, order validation (12 invalid cases), malformed bodies, server-side totals, and the AI summary contract and consistency                                                   |
| `tests/e2e`                       | Cart arithmetic across quantities, badge, remove and decrement edge cases, persistence, purchase flow with cart, checkout and charged totals compared, product pages free of console and page errors |
| `tests/bdd`                       | Checkout validation as Gherkin scenario outlines                                                                                                                                                     |
| `tests/e2e/test_agent_harness.py` | The agent's real browser tools, oracles and replay check, driven by a scripted model                                                                                                                 |
| `tests/unit`                      | Agent loop, budget, error handling, replay verification, eval checks, judge metrics, benchmark matching                                                                                              |

Page objects (`tests/pages/shop.py`) locate elements by role and accessible name, the same way
the agent does. There are no fixed waits; assertions use Playwright's auto-waiting `expect`.
Setting `QA_FAULTS=<id>` runs any suite against a faulty build.

## 2. Exploratory testing agent (`qa_lab/agent/`)

The agent gets a short product spec (what a human tester would get) and a **charter**, for example
"explore the cart: quantities, removal, every amount shown". It has no list of the seeded faults.

- **Loop** (`explorer.py`): a hand-written tool-use loop on the Messages API rather than the SDK's
  tool runner, because the harness owns things the runner doesn't: a step budget the model is told
  about, an action log for replay, oracle signals on every result, and cost accounting. History is
  append-only, so prompt caching keeps each step cheap.
- **Tools** (`tools.py`): `snapshot` (accessibility tree), `navigate`, `click` by role and name,
  `fill` by label, `press`, `api_request` against the app's own API, `report_finding`, `finish`.
  Tool schemas are strict. Failed actions come back to the model as errors instead of crashing the run.
- **Oracles** (`browser.py`): console errors, uncaught exceptions, failed requests and 5xx responses
  are collected on every page and attached to the next tool result, so crashes get noticed even
  when the agent isn't looking for them.
- **Verification** (`verify.py`): LLM agents can misread a page. Each finding is replayed from the
  action log in a fresh browser with no model in the loop, and a separate verifier call compares the
  fresh evidence with the claim. Reports mark findings as confirmed or not reproduced.
- **Artifacts** per run in `runs/`: `report.md`, `report.json`, Playwright `trace.zip`, a screenshot
  per finding, and the full transcript.

Models: every LLM call goes through one small `ChatModel` protocol (`qa_lab/llm.py`), so the agent,
verifier, judge and matcher run on either provider, picked by model id:

- **Claude** (default, `claude-opus-5-5`): adaptive thinking at `medium` effort (`QA_AGENT_EFFORT`),
  automatic prompt caching, and server-side refusal fallback.
- **Gemini** (`qa_lab/gemini.py`, any `gemini-*` id): keeps Gemini's own response objects in the
  history so its thought signatures are sent back unchanged, and retries free-tier capacity errors
  (429/503/504) and dropped connections with backoff.

### Sample run

[`docs/sample-run/`](docs/sample-run/) is a real run on `gemini-3.5-flash-lite` (free tier) with the
`cart-subtotal-qty3` fault on and the `cart` charter: 27 steps, 26 s, $0. The agent raised a line to
quantity 3, computed the expected totals itself, reported that the line showed 2 × the price, and
the replay in a fresh browser confirmed it. It contains the report, the screenshot, the full
transcript and a Playwright trace (`uv run playwright show-trace docs/sample-run/trace.zip`).

The first attempt at this run is a useful story too: the agent found the same bug, but the replay
marked it not reproduced. The cause was in the harness, not the model: replay clicked before a
client-side navigation had rendered the next page. `test_replay_waits_for_the_next_page_after_client_side_navigation`
pins the fix.

## 3. AI output evaluation (`qa_lab/evals/`)

The target is `GET /api/products/{id}/review-summary`, a structured summary of a video review
transcript (summary, pros, cons, sentiment, key moments with timestamps).

| Layer                          | Check                                                                                           | Catches                                                       |
| ------------------------------ | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------- |
| Deterministic (`checks.py`)    | Strict schema                                                                                   | Format drift, renamed or extra fields, bad enum values        |
|                                | Key moments inside the video, ordered, on segment starts                                        | Hallucinated or broken timestamps                             |
|                                | Every number in the output occurs in the transcript                                             | Invented specs, prices, warranties                            |
|                                | Length limits                                                                                   | Rambling output                                               |
| Consistency (`consistency.py`) | N generations with caching bypassed: sentiment agreement, pros/cons overlap, summary similarity | Unstable output that changes between page loads               |
| Judge (`judge.py`)             | Claim-by-claim faithfulness with quoted evidence                                                | Unsupported or contradicted claims the cheap checks can't see |
| Meta-eval (`calibrate.py`)     | Judge accuracy, precision and recall on 15 hand-labelled cases                                  | A judge that flags everything, or nothing                     |

The deterministic layers run in CI on every push. The judge runs when credentials are available.

Calibration results so far ([`docs/judge-calibration-gemini-3.5-flash-lite.md`](docs/judge-calibration-gemini-3.5-flash-lite.md)):
`gemini-3.5-flash-lite` agrees with all 15 labels. Fifteen cases written by one person are a smoke
test, not a measurement of judge quality. An earlier run on `gemini-3.8-flash` disagreed with one
label, and on review the judge was right (the USB hub review is mixed, not negative), so the label
was corrected. That is the point of measuring the judge: disagreements are checked in both directions.
By default the app serves hand-written reference summaries (`SUMMARIZER=offline`), so the pipeline
runs without credentials. `SUMMARIZER=claude` makes it call Claude with a JSON-schema constrained
response.

## Benchmark: seeded faults (`qa_lab/bench/`)

`faults.yaml` lists the 12 faults with their expected symptom: 8 functional (pricing, validation,
cart state, a 500 on one product, a crashing page) and 4 in the AI output (hallucinated claim,
out-of-range timestamps, unstable output, schema drift). `qa-lab bench` runs each detector once per
fault and writes a fault-by-detector table. For the agent, a fault counts as found only when a
**confirmed** finding matches its symptom. Clean-build runs measure confirmed findings where no
fault was seeded.

Current results for the scripted suite (`qa-lab bench --suite`):

| fault  | scripted suite                   |
| ------ | -------------------------------- |
| all 12 | caught 12/12; clean build passes |

The scripted suite was written with the fault list in hand, so 12/12 is an upper bound, not a
measure of how well scripted tests generalise. The agent benchmark is the more interesting
comparison: the agent never sees the list. Run it with `qa-lab bench --agent --yes` or the
**Agent benchmark** workflow (manual trigger, needs an `ANTHROPIC_API_KEY` secret).

## CI

- `ci.yml` (push and PR): ruff, format check, mypy `--strict`, unit tests; then build and start the
  app and run the API, e2e and BDD suites, the AI eval gate and the fault matrix. Traces and reports
  are uploaded as artifacts.
- `agent-bench.yml` (manual only, since it spends money): judge calibration, evals with the judge,
  and the agent benchmark.

## Layout

```
sut/                Next.js app under test, seeded faults in src/lib/faults.ts
qa_lab/
  llm.py            ChatModel protocol, Claude implementation, scripted fake for tests
  browser.py        Playwright session, oracles, fault cookie
  agent/            explorer loop, tools, prompts and charters, replay verifier, reports
  evals/            schema, checks, consistency, judge, calibration, golden cases
  bench/            fault catalog, matcher, agent and scripted-suite benchmarks
  cli.py            qa-lab explore | eval | calibrate-judge | bench
tests/              unit, api, e2e, bdd, page objects
```

## Limitations and next steps

- One small app; the fault catalog is hand-made. Mutation tools could generate faults instead.
- The bug-matching step of the benchmark is itself an LLM call. Every match keeps its reason so it
  can be audited, but it is not yet calibrated the way the faithfulness judge is.
- Consistency uses lexical measures. A judge-based semantic comparison would tolerate rewording better.
- Findings could be turned into generated regression tests once confirmed.
- One sample agent run is evidence that the loop works, not a detection rate. The agent benchmark
  (`qa-lab bench --agent`) measures that across all faults with repeats.
- Gemini's free tier is rate-limited and often busy: runs slow down under 503 and 429 backoff, and a
  full benchmark on it takes a long time.
