---
name: add-seeded-fault
description: Add a seeded fault (a known bug behind a switch) to the shop in sut/ and to the benchmark catalog, and prove that it is off by default and detectable. Use when asked to add a fault, a planted bug or a benchmark case, or to extend the fault matrix.
---

# Add a seeded fault

A fault is only useful if the clean build is unaffected and the symptom can be seen from outside.

## 1. Choose it

- It breaks a line of the spec in `targets/qa-shop.yaml`. If no line covers it, the agent cannot
  know it is a bug: add the rule to the spec as a product rule, without hinting at the fault.
- It has one symptom that a user or an API client can observe, and no existing fault has the same one.
- The id is kebab-case and names the defect, for example `cart-subtotal-qty3`.

A changed label or test id that breaks no spec line is not a fault. It is a planned UI change:
`DRIFT_IDS` in `faults.ts` and `drifts` in `qa_lab/heal/cases.yaml`.

## 2. Implement it

1. `sut/src/lib/faults.ts`: add the id to `FAULT_IDS`.
2. The app: `useFault("<id>")` in a client component; in server code,
   `faults.includes("<id>")` on the list from `faultsFromRequest(request)`. Keep the correct code
   path intact and make the faulty one a small branch.
3. `qa_lab/bench/faults.yaml`: add it at the same position as in `FAULT_IDS` (a unit test compares
   the lists in order), with
   - `severity`: `critical`, `major` or `minor`, as defined at the top of the file,
   - `charter`: one in `targets/qa-shop.yaml` whose scope reaches the fault,
   - `persona`: only when it is not `tester`,
   - `symptom`: what a correct bug report would say. The matcher compares findings with this text,
     so describe what is observed, not the code.

A `ux` or `security` fault also needs a case in `tests/e2e/test_persona_oracles.py`, which shows that
the oracle flags it and stays silent on the clean build.

## 3. Prove it

Rebuild and restart the app first (`npm run build`, then `next start`).

```bash
(cd sut && npm run typecheck)
uv run pytest tests/unit/test_bench.py tests/unit/test_personas.py
uv run pytest tests                               # clean build: everything passes
uv run qa-lab bench --suite --faults <id>         # is it caught, and by which test?
```

Then see the symptom yourself, with the `qa_faults=<id>` cookie set in a browser or with
`curl -b qa_faults=<id>`.

If the suite misses the fault, report that. A miss is a result, and the agent may still find it. Do
not write a test only to turn the row green; `qa-lab gen-test` adds one from a confirmed finding.

## 4. Update the docs

The fault count appears in several places: `grep -rnE "18|fault" README.md targets/qa-shop.yaml`.
Change the count and the persona table. Change the results tables only after rerunning the full
`qa-lab bench --suite`; until then, say that they predate the new fault.
