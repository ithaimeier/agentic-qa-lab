# Sample exploration run

A real run of `qa-lab explore --charter cart --faults cart-subtotal-qty3` on `gemini-3.5-flash-lite`
(free tier), kept as produced.

| File | What it is |
|---|---|
| `report.md` | The human-readable report: finding, verification verdict, agent summary, usage |
| `report.json` | The same, machine-readable, including the action log used for replay |
| `screenshots/F1.png` | The page when the finding was reported |
| `transcript.json` | Every model turn and tool result, in order |
| `trace.zip` | Playwright trace of the exploration: `uv run playwright show-trace docs/sample-run/trace.zip` |
