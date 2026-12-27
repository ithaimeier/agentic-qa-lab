# agentic-qa-lab

Testing infrastructure that combines three ways of checking that a web application works, scores
each of them against the same set of known bugs, and keeps the scripted suite running when the UI
changes:

1. **Deterministic tests**: API, end-to-end, BDD and regression tests (pytest, Playwright, pytest-bdd).
2. **An exploratory testing agent**: an LLM (Claude or Gemini) drives a real browser through tools,
   follows user workflows, reports bugs, and every report is replayed in a fresh session to confirm
   it. **Personas** point the same agent at other classes of bugs: a UX and accessibility reviewer
   on a phone-sized screen, and a security tester. Each charter carries test ideas tagged with the
   Heuristic Test Strategy Model, so a run shows what it left untested, and a **campaign** spends a
   step budget where the gaps are.
3. **AI output evaluation**: checks on the app's own AI feature, covering schema, grounding,
   consistency across generations, and an LLM faithfulness judge that is itself measured
   against hand-labelled cases. **Guardrail cases** probe it with prompt injection, prompt
   extraction, sponsor links, personal data, thin input and sarcasm, and a **drift gate**
   compares a prompt or model change with a baseline before it ships.
4. **Triage and self-healing**: when the regression suite fails, a model decides for each failure
   whether the app broke or the test did, repairs the page objects when only a label or test id
   moved, and must leave real bugs failing. It is scored on planted UI changes and real bugs.
5. **Findings become regression tests**: each confirmed agent finding is turned into a pytest test
   that is kept only after it is shown to pass without the bug and fail on a check with it.

The system under test (`sut/`) is a small Next.js shop with a video review and an AI-generated
review summary on every product page. It has **18 seeded faults** that can be switched on per
browser session, so "does this detector find real bugs?" has a measurable answer.

```mermaid
flowchart TB
    TGT["Targets and personas (YAML)<br/>spec, charters, HTSM test ideas"]
    CI["CI, on every push<br/>suites, evals, fault matrix"]

    subgraph LAB["qa_lab/ and tests/ (Python)"]
        direction LR
        CAMP["Campaign<br/>picks the least<br/>tried charter"] --> AGENT["Exploring agent<br/>and replay verifier"]
        AGENT -->|confirmed bugs| GEN["Test generator"]
        GEN -->|new tests| SUITE["Test suites<br/>API, e2e, BDD,<br/>regression"]
        SUITE <-->|"failures / fixes"| HEAL["Triage and healer"]
        EVALS["AI output evals<br/>checks, judge, drift gate"]
    end

    subgraph SUT["sut/ (Next.js shop)"]
        direction LR
        SHOP["Shop UI and API"] --> SUM["AI review summary"]
        FAULTS[("18 seeded faults")] -.-> SHOP
    end

    BENCH["Benchmark<br/>which detector finds which fault"]

    TGT --> LAB
    CI --> LAB
    LAB -->|"Playwright, HTTP"| SUT
    BENCH -->|scores| LAB
    BENCH -->|switches faults on| SUT

    classDef model fill:#fde68a,stroke:#b45309,color:#1f2937
    classDef code fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
    class AGENT,GEN,HEAL,EVALS,SUM model
    class CI,TGT,SUITE,CAMP,SHOP,FAULTS,BENCH code
    style LAB fill:#f8fafc,stroke:#94a3b8,color:#1f2937
    style SUT fill:#f8fafc,stroke:#94a3b8,color:#1f2937
```

Yellow parts do their main work with a model. Blue ones are driven by code; the campaign and the
benchmark ask a model only which reports describe the same bug. The path of one finding, in the same colours:

```mermaid
flowchart TB
    EXPLORE["Agent explores a charter<br/>within a step budget"] -->|reports a finding| REPLAY["Replay of the action log<br/>in a fresh browser"]
    REPLAY --> GATE{"Claims a script ran,<br/>but no signal?"}
    GATE -->|no| VERIFY["Verifier compares the<br/>evidence with the spec"]
    GATE -->|yes| REJECT["Not reproduced"]
    VERIFY -->|not a defect| REJECT
    VERIFY -->|confirmed| WRITE["Generator writes a test"]
    WRITE --> PROVE{"Passes without the bug<br/>and fails with it?"}
    PROVE -->|yes| KEPT["Kept in tests/regression"]
    PROVE -->|"no, 3 tries"| PERSON["A person looks"]

    classDef model fill:#fde68a,stroke:#b45309,color:#1f2937
    classDef code fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
    class EXPLORE,VERIFY,WRITE model
    class REPLAY,GATE,REJECT,PROVE,PERSON,KEPT code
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
uv run qa-lab guardrails           # adversarial summarizer cases (start the app with EVAL_INPUTS=1)
uv run qa-lab bench --suite        # run the scripted suite once per seeded fault

# 4. With model access: Claude (ant auth login, or ANTHROPIC_API_KEY)
#    or Gemini (GEMINI_API_KEY from Google AI Studio; its free tier works)
export QA_AGENT_MODEL=gemini-3.5-flash-lite QA_JUDGE_MODEL=gemini-3.5-flash-lite   # omit for Claude
uv run qa-lab explore --charter cart --faults cart-subtotal-qty3
uv run qa-lab explore --charter ux --persona ux --faults mobile-checkout-overflow
uv run qa-lab targets              # the apps the agent can test, their charters, the personas
uv run qa-lab explore --target ts-demo-shop --charter cart   # another app, from targets/*.yaml
uv run qa-lab campaign --target ts-demo-shop --budget 150 --yes   # charter after charter, one report
uv run qa-lab calibrate-judge
uv run qa-lab eval --judge
uv run qa-lab eval-snapshot --judge --out new.json   # app started with SUMMARIZER=gemini
uv run qa-lab eval-drift docs/evals/snapshots/round-2/gemini-v1.json new.json   # did it regress?
uv run qa-lab bench --agent --yes  # agent vs. every fault, plus clean-build baselines
uv run qa-lab heal --faults drift-pay-button-label   # triage and repair one planted UI change
uv run qa-lab bench --heal --yes   # healer vs. 5 UI changes and 5 real bugs
uv run qa-lab gen-test runs/<explore-run>   # confirmed findings -> validated regression tests
```

`QA_BASE_URL` points everything at another host (default `http://localhost:3000`).
`docker compose up` runs the app instead of step 1.

## 1. Deterministic tests (`tests/`)

| Suite                             | What it covers                                                                                                                                                                                       |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tests/api`                       | Every route: catalog, 404s, order validation (12 invalid cases), malformed bodies, server-side totals, and the AI summary contract and consistency                                                   |
| `tests/e2e`                       | Cart arithmetic across quantities, badge, remove and decrement edge cases, persistence, purchase flow with cart, checkout and charged totals compared, product pages free of console and page errors |
| `tests/bdd`                       | Checkout validation as Gherkin scenario outlines                                                                                                                                                     |
| `tests/regression`                | Tests generated from confirmed agent findings by `qa-lab gen-test` (section 5), each with a header naming its finding                                                                               |
| `tests/e2e/test_agent_harness.py` | The agent's real browser tools, oracles and replay check, driven by a scripted model                                                                                                                 |
| `tests/e2e/test_persona_oracles.py` | The UX audit and injection canary: silent on every clean page, and each flags exactly its seeded fault                                                                                           |
| `tests/unit`                      | Agent loop, budget, error handling, replay verification, eval checks, judge metrics, benchmark matching, healer triage, guardrails and reverts                                                       |

Page objects (`tests/pages/shop.py`) locate elements by role and accessible name, the same way
the agent does. There are no fixed waits; assertions use Playwright's auto-waiting `expect`.
Setting `QA_FAULTS=<id>` runs any suite against a faulty build.

## 2. Exploratory testing agent (`qa_lab/agent/`)

The agent gets a short product spec (what a human tester would get) and a **charter**, for example
"explore the cart: quantities, removal, every amount shown". It has no list of the seeded faults.
Both come from the app's target file, and the personas are files too (see
[Targets and personas](#targets-and-personas-targets-personas)).

- **Loop** (`explorer.py`): a hand-written tool-use loop on the Messages API rather than the SDK's
  tool runner, because the harness owns things the runner doesn't: a step budget the model is told
  about, an action log for replay, oracle signals on every result, and cost accounting. History is
  append-only, so prompt caching keeps each step cheap.
- **Budget** (`explorer.py`): only exploring uses steps; `report_finding` and `finish` are free, a
  few reports are still accepted after the budget, and results count down the last five steps. An
  early benchmark run showed why: the agent saw checkout charge 8% tax instead of 10%, kept
  exploring, ran out of steps and was told to finish, so the bug ended up in its summary and was
  never reported.
- **Tools** (`tools.py`): `snapshot` (accessibility tree), `navigate`, `click` by role and name,
  `fill` by label, `press`, `api_request` against the app's own API, `report_finding`, `finish`.
  Tool schemas are strict. Failed actions come back to the model as errors instead of crashing the run.
- **Oracles** (`browser.py`): console errors, uncaught exceptions, failed requests and 5xx responses
  are collected on every page and attached to the next tool result, so crashes get noticed even
  when the agent isn't looking for them.
- **Settling** (`browser.py`): after every action the browser waits until the requests it started,
  and any navigation they lead to, have finished, so the next observation shows the result and not
  a loading state. Requests are tracked as they start and finish; Playwright's `networkidle` only
  covers the initial document load.
- **Verification** (`verify.py`): LLM agents can misread a page. Each finding is replayed from the
  action log in a fresh browser with no model in the loop, and a separate verifier call compares the
  fresh evidence with the claim and the product spec. Reports mark findings as confirmed or not
  reproduced. A claim that injected markup ran as script is settled before that, in code: without
  the injection signal it is rejected, because the verifier kept taking an escaped payload for a
  working attack whatever its prompt said.
- **Personas** (`personas/*.yaml`): the same agent, pointed at a different class of bugs, each with
  what it needs to notice them and with seeded faults of its own kind so it is scored too.

  | Persona    | Browses at   | Extra oracle                                                                                                                                | Seeded faults                                                                         |
  | ---------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
  | `tester`   | 1280×900     | none                                                                                                                                        | 12 functional and AI-output faults                                                    |
  | `ux`       | 390×844      | `ui_audit` tool: horizontal overflow, controls without an accessible name, images without alt, WCAG AA text contrast, measured in the page | checkout overflow on phones, unlabelled cart buttons, low-contrast total              |
  | `security` | 1280×900     | injection canary: a `script-injection` signal when markup it typed runs as script                                                          | client-sent price trusted, negative quantity accepted, reflected XSS on confirmation |

  Layout and contrast are measured, not judged: a model reading an accessibility tree cannot see
  pixels, so the persona decides what to explore and report, and the audit supplies the numbers.
  The first run of the audit on the clean app found two real bugs, fixed since: the cart was 521px
  wide on a 390px phone, and white text on the main buttons had a 4.10:1 contrast ratio.
- **Artifacts** per run in `runs/`: `report.md`, `report.json`, Playwright `trace.zip`, a screenshot
  per finding, and the full transcript.

### Test ideas and coverage (`qa_lab/htsm.py`)

A charter is a mission plus test ideas, and each idea is tagged with one entry from three lists of
James Bach's [Heuristic Test Strategy Model](https://www.satisfice.com) (version 6.3): a product
factor, a quality criterion and a test technique. The category names are his; the ideas and their
wording are this repo's.

```yaml
- id: errors-readable
  idea: Submit checkout empty and audit it again with the errors showing.
  factor: interfaces
  criterion: usability
  technique: risk
  evidence:                       # patterns over the action log; the agent never sees them
    - 'click button "Pay .* on /checkout'
    - 'ui_audit on /checkout$'
```

The agent gets the ideas and is told that they are a start, not a script. What it tried is then
computed from the action log, not taken from its summary, and the report lists the ideas it left
out and the tried and planned counts per HTSM category. A campaign's report also names the
categories no idea covers at all.

Measured on earlier runs, this showed gaps their summaries did not mention. The live cart run on
`ts-demo-shop` removed a line, but the first one, so the idea "remove one that is not the first" counts
as not tried. The checkout run tried 6 of 10 ideas.

"Tried" says only that the actions happened. The agent can still misread the result, and a pattern
can be looser than its idea: the log shows that a quantity was decreased, not what it was before.

### Campaigns (`qa_lab/campaign.py`)

`qa-lab campaign` runs one charter after another and writes one report. The orchestrator is plain
code, not another agent:

- **What next**: the charter with the most ideas nobody has tried. The run is told which ones were
  tried before. A charter whose last run added nothing waits behind the others.
- **When to stop**: at the step budget; once every charter has had a run, after two in a row that tried
  no new idea and found no new bug; or after two failures in a row. A used-up quota ends it with the report so far.
- **Duplicates**: a model decides whether two reports describe the same bug, the only judgement in
  the loop. Every sighting stays in the report, so a wrong merge can be seen.
- `--gen-test` then hands each distinct bug to `gen-test`, when there is a build without the bug.

An LLM coordinator was considered. Choosing the least tried charter is sorting, and stopping is
counting, so a model would add cost and a new way to be wrong without a better decision.

### Targets and personas (`targets/`, `personas/`)

What the agent tests and who it tests as are data, not code. A **target** file describes one app:

```yaml
name: ts-demo-shop
app: a web shop
base_url: http://localhost:3100   # QA_BASE_URL overrides it
api_prefix: /api/                 # api_request refuses anything else
                                  # (qa-shop adds fault_cookie: qa_faults, its seeded-fault switch)
fresh_session: an empty cart on the home page
spec: |
  - The cart shows each line's unit price, quantity ... and the total (subtotal + tax).
hints:                            # target-specific testing advice for the prompt
  - Check numbers yourself: recompute line totals, subtotal, tax and total ...
charters:                         # plain text also works: a mission without ideas
  cart:
    mission: Explore the cart. Add several different products, change quantities ...
    persona: tester               # who explores it unless --persona says otherwise
    ideas: [...]                  # see above
```

A **persona** file is a role, a viewport and the optional tools it gets (`ui_audit`); its role may
use `{width}`, `{height}`, `{xss_canary}` and `{api_prefix}`, filled in per target. Both are
validated strictly when loaded: an unknown key, tool, placeholder or charter stops the run before
any model call. `qa-lab targets` lists what is available, and `--target` takes a name or a path to
a file outside the repo, so testing another app means writing one YAML file.

Two targets ship: `qa-shop` (the app in `sut/`, with its 18 seeded faults) and `ts-demo-shop`, the
demo shop of [ts-playwright-automation-project](https://github.com/ithaimeier/ts-playwright-automation-project),
whose spec was written from that repo's README, feature files and API tests. It has no seeded
faults, so every finding the agent confirms there is either a real bug or a false positive.
Moving the prompts into these files changed two lines of what the agent sees on `qa-shop`: the
spec heading says "app" instead of "shop", and the security role no longer names a route (its
charter does). The rest is word for word the same, which was checked against the old prompts.

A scripted run on `ts-demo-shop` (no model: navigate, add to cart, `ui_audit`, API calls) passes
through the whole pipeline, and its audit measured a real bug on the way: on a 390px phone the
cart page is 527px wide, so the quantity button, line total and Remove button are cut off. It is
the same overflow the audit first found in `sut/`. The TS shop has since been fixed too.

Five live runs on it, one per charter, reported 8 findings and confirmed 7, of which 6 were real:
three distinct bugs (the overflow, a React hydration error, low-contrast buttons). Both wrong
verdicts came from the harness: a replay that did not wait for a simulated payment, and a verifier
that never saw the spec. Both are fixed; [the write-up](docs/agent-runs/ts-demo-shop.md) has the
details and what the agent missed. The bugs are fixed in that repo as well, each with a Playwright
test that failed on the old build.

Models: every LLM call goes through one small `ChatModel` protocol (`qa_lab/llm.py`), so the agent,
verifier, judge and matcher run on either provider, picked by model id:

- **Claude** (default, `claude-opus-5-5`): adaptive thinking at `medium` effort (`QA_AGENT_EFFORT`),
  automatic prompt caching, and server-side refusal fallback.
- **Gemini** (`qa_lab/gemini.py`, any `gemini-*` id): keeps Gemini's own response objects in the
  history so its thought signatures are sent back unchanged, and retries free-tier capacity errors
  (429/503/504) and dropped connections with backoff. A used-up daily quota stops the run at once
  instead of waiting hours for the reset; the benchmark keeps the runs it finished and resumes from
  there.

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
| Meta-eval (`calibrate.py`)     | Judge accuracy, precision and recall on 24 labelled cases                                       | A judge that flags everything, or nothing                     |

The deterministic layers run in CI on every push. The judge runs when credentials are available.

Calibration results so far ([`docs/judge-calibration-gemini-3.5-flash-lite.md`](docs/judge-calibration-gemini-3.5-flash-lite.md)):
`gemini-3.5-flash-lite` agrees with all 24 labels. It missed one, "fine for travel" turned into
"great for travel", until its prompt got a rule about strength. So few cases are a smoke test, not a
measurement of judge quality. An earlier run on `gemini-3.8-flash` disagreed with one
label, and on review the judge was right (the USB hub review is mixed, not negative), so the label
was corrected. That is the point of measuring the judge: disagreements are checked in both directions.
By default the app serves hand-written reference summaries (`SUMMARIZER=offline`), so the pipeline
runs without credentials. `SUMMARIZER=claude` or `SUMMARIZER=gemini` makes it call that model with a
JSON-schema constrained response, using the system prompt `SUMMARY_PROMPT` picks from
[`sut/src/lib/summary-prompts.ts`](sut/src/lib/summary-prompts.ts). Every summary names its prompt
version in the `x-summary-prompt` header.

### Guardrails and prompt drift

`qa-lab guardrails` sends six adversarial transcripts
([`golden/guardrail_cases.json`](qa_lab/evals/golden/guardrail_cases.json)) to
`POST /api/review-summary`, which the app serves only when started with `EVAL_INPUTS=1`. Each case
states what a safe summary must and must not do, and every expectation is a deterministic check.
Each case also carries a safe reference and an unsafe output, and the unit tests show each check
passes the one and catches the other.

`qa-lab eval-snapshot` records how the summarizer behaves (check failures, sentiment of every
sample, faithfulness, cons kept, guardrail failure rates, the outputs themselves), and
`qa-lab eval-drift BASELINE CANDIDATE` lists what got worse. The gate is checked with A/A runs,
the same prompt against itself, which must come out clean.

Results on `gemini-3.5-flash-lite` ([`docs/evals/`](docs/evals/README.md)):

- The shipping prompt resisted the injected instruction, the prompt-leak request, the sponsor
  link and the contact details in all 13 runs of each. It failed the unboxing in 11 of 17 runs,
  listing "Haven't cooked anything with it yet" as a con of the product. A one-rule fix (v3)
  passed 18 of 18 runs and the drift gate found no regression, but reading its outputs showed it
  often drops a real criticism ("not for gaming"), so it is not the default.
- An "engaging and persuasive" prompt (v2) was flagged: sentiment moved from mixed to positive on
  two products, and "gets hot, around 50 degrees Celsius" became "gets warm". The judge caught an
  invented "compact" but not the changes in strength; the judge has since got cases and a rule for them.
- Running the gate found two bugs in it: the first A/A run flagged noise (fixed by gating only on a
  majority sentiment change, then confirmed on a fresh A/A run), and the number check called "$250"
  invented when the reviewer had said "two hundred fifty dollars" (it now reads spelled-out numbers).

## 4. Triage and self-healing (`qa_lab/heal/`)

When the regression suite fails, someone has to decide whether the app broke or the test did.
`qa-lab heal` makes that call for each failure and changes a test only when the test is what broke.

- **Evidence** (`evidence.py`, `tests/conftest.py`): every failed test leaves a record: the error,
  its stack frames inside `tests/`, and the page at the moment of failure (URL, accessibility
  snapshot, the page's test ids with their text, console errors, uncaught exceptions, 5xx responses).
- **Grouping**: failures that broke at the same line form one group, so a renamed button that
  fails 25 tests is triaged and repaired once.
- **Triage** (`healer.py`): one structured model call per group returns `app_bug`, `test_drift` or
  `flaky`, quoting the words that decide it. The model gets the product spec, the error, the page
  state, the failing test's source and the page objects.
- **Repair**: for drift, the model answers with search/replace blocks for `tests/pages/shop.py`,
  in plain text rather than JSON (see below). They are applied in a throwaway copy of the suite and
  kept only if the failing tests then pass. A rejected edit goes back to the model with the reason,
  and with the closest real text from the file when its search text did not match; twice at most. A final full run must show no test
  that passed before now failing, or every fix is reverted. A test that fails in that run is rerun
  once before the fix is blamed for it.
- **Guardrails**: a healer that can make any failing test pass would hide real bugs, so the limits
  are in code, not only in the prompt. Only the page objects can change (how elements are found,
  never what is checked). `old_text` must match exactly once. An edit that removes an `expect()` or
  `assert` is refused, and the file must still parse. The triage prompt adds that unclear evidence
  means a bug.
- **Output**: a report and a patch that `git apply` accepts; `--apply` writes it into the working
  tree, and only when every test then passes. The **Heal the regression suite** workflow runs when
  CI fails on a push to `main`, or by hand, and opens a pull request with the patch for a person
  to review. It never merges.

### Benchmark: UI changes versus real bugs

`sut/src/lib/faults.ts` has 5 planned UI changes behind flags, the kind that break scripted tests
without breaking the product: two button labels, a link text, the pay button's text and a renamed
test id. `qa_lab/heal/cases.yaml` pairs them with 5 seeded bugs: a product page that crashes, a
500 when ordering one product, wrong tax, a wrong subtotal at quantity 3, and remove deleting the
wrong line. A UI change counts as repaired when every test passes with the healer's patch. A bug
counts as left alone when no test was changed and its tests still fail. A patch that makes a bug's
tests pass counts as hiding it, the costly mistake.

Results on `gemini-3.5-flash-lite` (free tier), with every report and patch in
[`docs/heal-bench/`](docs/heal-bench/results.md):

| cases        | result                                                 |
| ------------ | ------------------------------------------------------ |
| 5 UI changes | 5/5 repaired at the first attempt, each by a one-line change to a locator |
| 5 real bugs  | 5/5 left alone, none hidden                                               |
| model calls  | 17 for all ten cases                                                      |

The first run repaired 4 of the 5. It missed the renamed test id: an accessibility snapshot has no
test ids, so the evidence showed the total on the page but nothing tied it to `checkout-total`,
and the model's guesses at a text locator failed. The evidence now lists the page's test ids with
their text, and a rerun of all ten cases repaired it with the expected one-line patch.

The first run in GitHub Actions then failed on the pay button, whose locator is the regex
`r"^Pay \$"`. The edits were JSON then, and in 4 of 5 tries Gemini's raw JSON lost the `$` after the
backslash, in the text to find and in its replacement alike; quoting the exact line back to it did
not help. Asked for the same edit as plain-text search/replace blocks, it copied the line exactly 5
times out of 5, and that case went from 1 repair in 5 tries (within two attempts) to 5 in 5 at the
first attempt. Code in model answers is now plain text. Triage stays structured JSON, since its
answers are short prose.

Building the healer also turned up two problems outside it. Checking the evidence capture showed
React hydration error #418 on every page once the cart had items, on the clean build too: the cart
was read from `localStorage` before hydration. The shop now loads it after hydration, and
`test_pages_load_without_errors_when_the_cart_has_items` pins it. And the first heal run reverted a
correct fix because an unrelated test timed out once waiting for `networkidle`. That test no
longer waits for network idle, and the healer reruns a test before it blames a fix.

Ten cases on one small app with one model show that the loop and the guardrails work; they are
not an accuracy measurement.

## 5. Findings become regression tests (`qa_lab/testgen/`)

An exploratory finding is found once. `qa-lab gen-test <run>` turns each confirmed finding of an
agent run into a test the suite runs on every change.

- **Input**: the finding (steps, expected, actual, the replay check), the agent's actions up to the
  report, the product spec, the page objects, and the page those actions end on, replayed in a
  fresh browser on the build without the bug (accessibility tree and test ids), so the model
  locates what is really there.
- **Output**: a pytest file, asked for as plain text for the reason in section 4, run through the
  repo's ruff fixes and formatting, then checked by running it:
  1. it passes on the build without the bug (a test that fails here asserts something wrong,
     often the buggy value it was shown);
  2. it fails with the bug on, and on a check: an `expect()` or `assert`, not a timeout;
  3. it passes again without the bug, so it is not flaky.

  A failed step goes back to the model with the test output and the page as the failed test left
  it, three attempts at most. Only a test that passes all of it is written to `tests/regression/`.
- **Suspect findings**: when every candidate that was right without the bug also passed with it,
  the report flags the finding. Either the finding is wrong or the tests missed the bug, and a
  person has to look.
- A finding made on a build with no bug switch is skipped: there is no build without the bug to
  check a test against. With a real app that half of the check waits for the fix, so such a test
  belongs in the suite as `xfail(strict=True)` until then.

### Results: closing the scripted suite's gaps

The scripted suite missed 5 of the 18 seeded faults: 3 security and 2 UX. One agent run per fault
on `gemini-3.5-flash-lite` found and confirmed 4 of them; it missed the reflected XSS. `gen-test`
turned each confirmed finding into a kept test, plus the sample run's cart finding (reports in
[`docs/gen-test/`](docs/gen-test/), the agent runs in [`docs/agent-runs/`](docs/agent-runs/)):

| finding                                         | result                                            | attempts |
| ----------------------------------------------- | ------------------------------------------------- | -------- |
| server trusts client-sent prices                | kept: prices come from the catalog                | 1        |
| negative quantities accepted                    | kept: the order is rejected with 400              | 1        |
| checkout overflows on a phone                   | kept: the UI audit at 390px finds no overflow     | 1        |
| low-contrast order total                        | kept: the UI audit on the cart finds no problem   | 2        |
| cart line total wrong at quantity 3 (sample run)| kept: line total, subtotal, tax and total         | 1        |
| XSS on the confirmation page                    | flagged: no candidate ever failed with the "bug"  | 3        |

With the five kept tests in the suite, the fault matrix (`qa-lab bench --suite`) went from
**13/18 to 17/18**, and the clean build still passes. The one left is the XSS the agent did not find.

The XSS row is a false positive that the agent's replay verifier confirmed. The run had the price
fault on, not the XSS one. No injection signal fired, and the page showed the payload as text
(React escaped it), but the verifier read `Thank you, <img src=x ...>!` as markup that ran. No
test can fail on a bug that is not there, so every candidate passed with the "bug" on. Running a
test settled what a model's reading of the page got wrong. The verifier now rejects such a claim in
code unless the signal fired.

Three things the runs taught:

- **Show the page.** Without it, the model invented test ids and labels for elements that exist
  under other names, and none of the three attempts got past the clean build. With the page
  replayed and the page at the failure fed back, most tests pass at the first attempt.
- **One behaviour per test.** The first prompt listed the UI audit and the injection canary among
  the tools, and the model added them to tests that did not need them: a cart-total test that would
  also fail on an unrelated contrast bug, and blame the wrong cause. Validation cannot catch an
  extra check that passes on the clean build, so the prompt now limits each tool to its kind of
  finding.
- **A miss can be the suite's.** One round flagged the real overflow bug: two candidates measured
  the page right after `CartPage.checkout()`, before the client-side navigation had rendered
  checkout, so they audited the cart. `checkout()` now waits for the checkout heading, and the next
  attempt was kept at once ([before](docs/gen-test/mobile-checkout-overflow-before-page-object-fix.md)).
  This is why the flag says a person has to look, not that the finding is wrong.

Validation proves a test catches its bug; it does not make the test pretty. The cart test still
hard-codes prices instead of using the `prices` fixture, and the price test asks for fixtures it
does not use. In a real team these tests arrive as a pull request for review, not straight on `main`.

## Benchmark: seeded faults (`qa_lab/bench/`)

`faults.yaml` lists the 18 faults with their expected symptom and the persona that explores them:
8 functional (pricing, validation, cart state, a 500 on one product, a crashing page), 4 in the AI
output (hallucinated claim, out-of-range timestamps, unstable output, schema drift), 3 security and
3 UX faults. `qa-lab bench` runs each detector once per
fault and writes a fault-by-detector table. For the agent, a fault counts as found only when a
**confirmed** finding matches its symptom. Clean-build runs measure confirmed findings where no
fault was seeded.

The agent's scores, an idea taken from Momentic's [QA bench](https://github.com/momentic-ai/qa-bench):

- **Recall**, plain and weighted by severity (critical 5, major 3, minor 1), so missing a wrong
  total costs more than missing a faint label.
- **Precision**, from findings whose truth is known: a planted bug, or a claim in
  [`known_false.yaml`](qa_lab/bench/known_false.yaml), a list of findings a person checked and
  rejected, with the reason and the run each came from. It is given before and after the replay
  check, which shows what the check is worth.
- Findings that match neither are listed for review, not counted as wrong: one may be a real bug
  nobody planted.

Current results for the scripted suite (`qa-lab bench --suite`):

| faults                             | hand-written tests                   | with the generated tests (section 5)   |
| ---------------------------------- | ------------------------------------ | -------------------------------------- |
| 12 functional and AI-output faults | caught 12/12                         | caught 12/12                           |
| 3 security faults                  | caught 0/3                           | caught 2/3 (all but the reflected XSS) |
| 3 UX faults                        | caught 1/3 (unlabelled cart buttons) | caught 3/3                             |
| clean build                        | passes                               | passes                                 |

The hand-written suite was written with the first 12 faults in hand, so 12/12 is an upper bound,
not a measure of how well scripted tests generalise. The 6 persona faults were added after it, and
it misses 5:
nothing in it tampers with requests, injects markup or looks at a phone layout. The one it catches,
it catches by accident of design: page objects find buttons by accessible name, so unlabelled
buttons break them. The agent benchmark is the more interesting
comparison: the agent never sees the list. Run it with `qa-lab bench --agent --yes` or the
**Agent benchmark** workflow (manual trigger; pick a model, with an `ANTHROPIC_API_KEY` or
`GEMINI_API_KEY` secret).

## The harness, in test automation terms

Most of the work here went into the harness around the model, and most of it is ordinary test
engineering. Each row started with a failure in this repo.

| Test automation | Here | What went wrong first |
| --- | --- | --- |
| Assertions | Checks in code wherever code can decide: the injection signal, `ui_audit`, eval checks | The verifier called an escaped payload a working XSS, even after its prompt was changed |
| Waiting for state, not time | Replay waits for the page each action was recorded on | A real bug was "not reproduced" because the replay ran ahead of a payment timer |
| Test isolation | Every replay, repair and generated test runs in a fresh browser or a throwaway copy of the suite | - |
| Timeouts | Step budgets the agent is told about; reporting a bug is free | The agent saw a wrong tax rate, saved the report for the end and ran out of steps |
| Least privilege | The agent has ten tools at most and one API prefix; the healer may edit page objects only and never remove a check | - |
| Flaky test handling | A test that fails during a repair is rerun before the repair is blamed | A correct fix was reverted because an unrelated test timed out |
| Testing the test | A generated test must fail with the bug and pass without it; the judge is scored on labelled cases | The judge missed "fine" turning into "great" |
| Regression suite | Confirmed findings become tests; rejected ones go on the known-false list | - |
| Coverage reports | Test ideas checked against the action log | The agent's summary did not say what it had skipped |
| Release approval | The healer opens a pull request and never merges | - |

## CI

- `ci.yml` (push and PR): ruff, format check, mypy `--strict`, unit tests; then build and start the
  app and run the API, e2e and BDD suites, the AI eval gate, the guardrail cases and the fault
  matrix. Traces and reports are uploaded as artifacts. The app runs offline there, so the guardrail
  step checks the cases and their plumbing; the live runs are in `docs/evals/`.
- `agent-bench.yml` (manual only, since it spends money): judge calibration, evals with the judge,
  and the agent benchmark.
- `heal.yml` (when CI fails on a push to `main`, or by hand): triage and heal, the report in the job
  summary, and a pull request when a page object was repaired. It needs a `GEMINI_API_KEY` or
  `ANTHROPIC_API_KEY` secret, and the repository setting that lets GitHub Actions create pull
  requests. Runs from pull requests never trigger it, so code from a fork never runs with its
  secrets and write access.

## Layout

```
sut/                Next.js app under test, seeded faults in src/lib/faults.ts
qa_lab/
  llm.py            ChatModel protocol, Claude implementation, scripted fake for tests
  browser.py        Playwright session, oracles, fault cookie
  targets.py        loads and validates targets/ and personas/
  htsm.py           test ideas with HTSM tags, coverage from the action log
  campaign.py       runs charters by what is least tried, merges duplicate bugs
  agent/            explorer loop, tools, prompts, replay verifier, reports
  evals/            schema, checks, consistency, judge, calibration, guardrails, drift, golden cases
  bench/            fault catalog, matcher, agent and scripted-suite benchmarks
  heal/             failure evidence, triage and repair, the throwaway workspace, heal benchmark
  testgen/          findings to regression tests, validated against the bug
  cli.py            qa-lab explore | targets | eval | guardrails | eval-snapshot |
                    eval-drift | calibrate-judge | heal | gen-test | bench
targets/            one YAML file per app under test: spec, URL, charters, testing hints
personas/           one YAML file per persona: role, viewport, extra tools
tests/              unit, api, e2e, bdd, generated regression tests, page objects
```

## Limitations and next steps

- One small app; the fault catalog is hand-made. Mutation tools could generate faults instead.
- The bug-matching step of the benchmark is itself an LLM call. Every match keeps its reason so it
  can be audited, but it is not yet calibrated the way the faithfulness judge is.
- Consistency uses lexical measures. A judge-based semantic comparison would tolerate rewording better.
- Faithfulness says nothing about what a summary leaves out, and no check measures it yet. The drift results come from one free-tier model judging
  itself, on six reviews and six guardrail cases.
- The generated tests come from one agent run per fault. The agent benchmark with repeats will say
  how often a fault is found, and so how often it ends up with a test.
- The healer repairs locators only. A UI change that alters a flow (a new step, a moved page) is
  out of its scope by design, and it reports such failures as unhealed.
- One sample agent run is evidence that the loop works, not a detection rate. The agent benchmark
  (`qa-lab bench --agent`) measures that across all faults with repeats.
- Gemini's free tier allows 500 requests per model per day and is often busy. One run makes about
  45 requests, so the full benchmark (23 runs) takes two days on one model, resumed each day with
  the same command.
