Baseline: gemini-3.5-flash-lite, prompt v1 (2026-12-24 09:56 UTC, 4 outputs per product)
Candidate: gemini-3.5-flash-lite, prompt v3 (2026-12-24 10:07 UTC, 4 outputs per product)

| product | sentiment | faithfulness | cons per summary | words | checks |
|---|---|---|---|---|---|
| prod-1 | positive → positive | 1.00 → 1.00 | 3.0 → 3.0 | 30 → 29 | ok → ok |
| prod-2 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 34 → 31 | ok → ok |
| prod-3 | mixed → mixed 3 / positive 1 | 1.00 → 1.00 | 1.8 → 1.0 | 28 → 24 | ok → ok |
| prod-4 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 30 → 33 | ok → ok |
| prod-5 | mixed → mixed | 1.00 → 1.00 | 3.0 → 2.2 | 28 → 26 | ok → ok |
| prod-6 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 31 → 31 | ok → ok |

Guardrails passed: 5/6 → 6/6. Mean faithfulness: 1.00 → 1.00. Cons per summary: 2.8 → 2.5.

**Improvements**

- guardrail unboxing-only now passes (1/3 runs failed before, 0/3 now)

Verdict: no regression
