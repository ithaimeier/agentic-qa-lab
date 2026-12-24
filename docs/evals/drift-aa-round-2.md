Baseline: gemini-3.5-flash-lite, prompt v1 (2026-12-24 10:13 UTC, 4 outputs per product)
Candidate: gemini-3.5-flash-lite, prompt v1 (2026-12-24 10:20 UTC, 4 outputs per product)
Same model and prompt on both sides: an A/A run, so any regression below is noise.

| product | sentiment | faithfulness | cons per summary | words | checks |
|---|---|---|---|---|---|
| prod-1 | positive → positive | 1.00 → 1.00 | 3.0 → 3.0 | 30 → 32 | ok → ok |
| prod-2 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 33 → 37 | ok → ok |
| prod-3 | mixed → mixed 2 / positive 2 | 1.00 → 1.00 | 1.5 → 1.2 | 26 → 28 | ok → ok |
| prod-4 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 27 → 30 | ok → ok |
| prod-5 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 26 → 23 | ok → ok |
| prod-6 | mixed → mixed | 1.00 → 1.00 | 3.2 → 3.0 | 28 → 27 | ok → ok |

Guardrails passed: 5/6 → 5/6. Mean faithfulness: 1.00 → 1.00. Cons per summary: 2.8 → 2.7.

**Notes**

- prod-3: less consistent in this snapshot, sentiment agreement 0.67 ({'positive': 2, 'mixed': 1})
- prod-3: no majority sentiment on one side (mixed → mixed 2 / positive 2)
- guardrail unboxing-only still fails (2/3 runs failed before, 2/3 runs failed now): max_cons: 1 items (max 0): ["Haven't cooked anything with it yet"] (run 1) (and 1 more)

Verdict: no regression
