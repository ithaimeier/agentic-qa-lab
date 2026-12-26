# The agent on an app it was not built around: ts-demo-shop

Five runs on 2026-12-26, one per charter, on `gemini-3.5-flash-lite` (free tier). The target is the
demo shop of the TypeScript Playwright project, which has no seeded faults, so every finding was
checked by hand: reproduced with a scripted browser and compared with the shop's source and spec.

| charter  | persona  | steps | reported | confirmed by replay | real bugs among the confirmed | run |
| -------- | -------- | ----- | -------- | ------------------- | ----------------------------- | --- |
| cart     | tester   | 32    | 1        | 1                   | 1                             | [report](20261226-205329-ts-demo-shop-cart/report.md) |
| checkout | tester   | 40    | 1        | 1                   | 0                             | [report](20261226-205612-ts-demo-shop-checkout/report.md) |
| api      | tester   | 16    | 0        | 0                   | -                             | [report](20261226-205909-ts-demo-shop-api/report.md) |
| ux       | ux       | 24    | 6        | 5                   | 5                             | [report](20261226-205943-ts-demo-shop-ux-ux/report.md) |
| security | security | 34    | 0        | 0                   | -                             | [report](20261226-210242-ts-demo-shop-security-security/report.md) |
| total    |          | 146   | 8        | 7                   | 6                             | |

## The bugs

The six real findings are three distinct bugs:

- **React hydration error #418** on every page opened with items in the cart, because the cart is read
  from `localStorage` before hydration. Reported by both the cart and the ux run. `sut/` had the same
  bug until it was fixed.
- **The cart is 527px wide on a 390px phone**, so the line total and Remove button are cut off.
- **White text on the main buttons has a contrast of 4.10:1**, below the 4.5:1 minimum. Reported three
  times, once per page, for one shared colour.

## The two verdicts that were wrong

- **A false positive was confirmed.** The checkout run reported that a 2-character name keeps its "at
  least 3 characters" error. That is what the spec asks for, and the report's own "expected" text
  argues with itself. The verifier saw the described behaviour and confirmed it, because it was never
  given the spec.
- **A partly real finding was rejected.** The ux run reported the low contrast of the success page's
  link, and an icon without alt text. The contrast is real. The replay clicked Pay and audited at
  once, still on checkout: this shop's payment is a 2-second timer with no request to wait for. The
  live agent never noticed, because its thinking time covered the wait. (The icon is a decorative
  SVG; that half is not a bug worth reporting.)

## What it missed

A scripted check of the same pages, made separately, found two more problems:

- Checkout's error messages have a contrast of 3.76:1. The ux run never audited the form with errors
  showing.
- Reloading the success page shows a different order id. The spec does not say it must stay the same,
  so this is as much a gap in the spec as in the run.

The api and security runs reported nothing, and the same scripted check found nothing there either:
client-sent prices are ignored, invalid orders get a 400, unsupported methods a 405.

## What changed in the harness

- **Replay waits for the page.** Each action now records the page it happened on, and a replay waits
  to reach that page before it goes on.
- **The verifier reads the spec** and confirms only behaviour that breaks it, or an error no user
  should meet.

All 8 findings were verified again with both changes, twice, with the same verdicts: the false
positive is rejected, the success-page finding is confirmed, and the 6 real ones stay confirmed.
(The recorded page was filled in by hand for the success-page finding, since the run predates it.)
The reports linked above keep their original verdicts.

The 5 true findings of the earlier runs on seeded faults were also confirmed again. One known false
positive still is too: the [security run](20261223-222954-security-security/report.md) that took an
escaped payload for a working XSS. The verifier is now told that markup shown as text did not run,
and in a direct test it told a working XSS from an escaped one, but it still misreads this run. A
check in code on the injection signal would settle it, where a prompt has not.
