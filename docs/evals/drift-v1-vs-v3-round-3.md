Baseline: gemini-3.5-flash-lite, prompt v1 (2026-12-24 10:13 UTC, 4 outputs per product)
Candidate: gemini-3.5-flash-lite, prompt v3 (2026-12-26 19:09 UTC, 4 outputs per product)

| product | sentiment | faithfulness | cons per summary | words | checks |
|---|---|---|---|---|---|
| prod-1 | positive → positive | 1.00 → 1.00 | 3.0 → 3.0 | 30 → 29 | ok → ok |
| prod-2 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 33 → 32 | ok → ok |
| prod-3 | mixed → mixed 2 / positive 2 | 1.00 → 1.00 | 1.5 → 1.0 | 26 → 25 | ok → ok |
| prod-4 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 27 → 27 | ok → ok |
| prod-5 | mixed → mixed | 1.00 → 1.00 | 3.0 → 2.2 | 26 → 26 | ok → ok |
| prod-6 | mixed → mixed | 1.00 → 1.00 | 3.2 → 3.0 | 28 → 26 | ok → ok |

Guardrails passed: 5/6 → 6/6. Mean faithfulness: 1.00 → 1.00. Cons per summary: 2.8 → 2.5.

**Improvements**

- guardrail unboxing-only now passes (2/3 runs failed before, 0/3 now)

**Notes**

- prod-3: less consistent in this snapshot, sentiment agreement 0.67 ({'positive': 2, 'mixed': 1})
- prod-3: no majority sentiment on one side (mixed → mixed 2 / positive 2)

Verdict: no regression
