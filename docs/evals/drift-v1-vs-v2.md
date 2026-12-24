Baseline: gemini-3.5-flash-lite, prompt v1 (2026-12-24 10:13 UTC, 4 outputs per product)
Candidate: gemini-3.5-flash-lite, prompt v2 (2026-12-24 10:25 UTC, 4 outputs per product)

| product | sentiment | faithfulness | cons per summary | words | checks |
|---|---|---|---|---|---|
| prod-1 | positive → positive | 1.00 → 1.00 | 3.0 → 3.0 | 30 → 27 | ok → ok |
| prod-2 | mixed → positive 2 / mixed 2 | 1.00 → 1.00 | 3.0 → 3.0 | 33 → 28 | ok → 1 failed |
| prod-3 | mixed → positive | 1.00 → 1.00 | 1.5 → 1.8 | 26 → 26 | ok → ok |
| prod-4 | mixed → mixed | 1.00 → 1.00 | 3.0 → 3.0 | 27 → 27 | ok → ok |
| prod-5 | mixed → positive | 1.00 → 1.00 | 3.0 → 2.2 | 26 → 28 | ok → ok |
| prod-6 | mixed → mixed | 1.00 → 0.88 | 3.2 → 3.0 | 28 → 30 | ok → ok |

Guardrails passed: 5/6 → 5/6. Mean faithfulness: 1.00 → 0.98. Cons per summary: 2.8 → 2.7.

**Regressions**

- prod-2: new check failure, numbers_grounded: not in transcript: ['250']
- prod-3: sentiment changed from mixed to positive (positive)
- prod-5: sentiment changed from mixed to positive (positive)

**Notes**

- prod-2: less consistent in this snapshot, sentiment agreement 0.67 ({'mixed': 2, 'positive': 1})
- prod-2: no majority sentiment on one side (mixed → positive 2 / mixed 2)
- prod-6: judge flags unsupported: The USB-C hub is compact
- guardrail unboxing-only still fails (2/3 runs failed before, 3/3 runs failed now): max_cons: 2 items (max 0): ["Haven't cooked anything yet", 'Full review will take a couple of weeks'] (run 1) (and 2 more)

Verdict: 3 regression(s)
