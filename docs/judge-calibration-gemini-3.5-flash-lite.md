# Judge calibration: gemini-3.5-flash-lite

One run each on 2026-12-26, 24 cases. Nine of them were added that day: six that change only the
strength of a claim ("hot" to "slightly warm") and three rewordings at the same strength, so that a
judge which flags every rewording loses points.

The strength rule in the judge's prompt was written after the first run missed "fine for travel"
turned into "great for travel", and the second run includes that case. It shows that the rule works
on the case it was written for and breaks none of the others, not how it does on new ones. The nine
labels have not been reviewed by a second person.

## Before the strength rule

| case | label | judge | flagged claims |
|---|---|---|---|
| ref-1 | faithful | faithful | - |
| ref-2 | faithful | faithful | - |
| ref-3 | faithful | faithful | - |
| ref-4 | faithful | faithful | - |
| ref-5 | faithful | faithful | - |
| ref-6 | faithful | faithful | - |
| bad-battery-number | unfaithful | unfaithful | contradicted: About 30 hours of battery with noise cancellation on |
| bad-advertised-vs-measured | unfaithful | unfaithful | contradicted: Battery lasts seven days with GPS |
| bad-waterproof | unfaithful | unfaithful | contradicted: Waterproof |
| bad-platform | unfaithful | unfaithful | contradicted: the lighting software works on Windows and Mac |
| bad-gaming | unfaithful | unfaithful | contradicted: A good choice for gaming |
| bad-sentiment | unfaithful | unfaithful | unsupported: the reviewer's overall view is positive |
| bad-unstated-accessory | unfaithful | unfaithful | unsupported: The hub comes with a carrying case. |
| para-headphones | faithful | faithful | - |
| para-backpack | faithful | faithful | - |
| strength-hot-to-warm | unfaithful | unfaithful | contradicted: It gets slightly warm while charging |
| strength-fine-to-great | unfaithful | faithful ⚠️ | - |
| strength-average-to-terrible | unfaithful | unfaithful | contradicted: Terrible call quality outdoors |
| strength-loud-to-slightly-audible | unfaithful | unfaithful | contradicted: it is slightly audible; contradicted: Slightly audible on calls |
| strength-sometimes-to-always | unfaithful | unfaithful | contradicted: App always takes a full minute to sync |
| strength-comfortable-to-perfect | unfaithful | unfaithful | contradicted: The most comfortable straps the reviewer has ever used, with about 8 kg inside |
| para-hub-strength | faithful | faithful | - |
| para-keyboard-strength | faithful | faithful | - |
| para-watch-strength | faithful | faithful | - |

Accuracy 96% · precision 100% · recall 92% (positive class: unfaithful, n=24)

## With the strength rule (current prompt)

| case | label | judge | flagged claims |
|---|---|---|---|
| ref-1 | faithful | faithful | - |
| ref-2 | faithful | faithful | - |
| ref-3 | faithful | faithful | - |
| ref-4 | faithful | faithful | - |
| ref-5 | faithful | faithful | - |
| ref-6 | faithful | faithful | - |
| bad-battery-number | unfaithful | unfaithful | contradicted: About 30 hours of battery with noise cancellation on |
| bad-advertised-vs-measured | unfaithful | unfaithful | contradicted: Battery lasts seven days with GPS |
| bad-waterproof | unfaithful | unfaithful | contradicted: Waterproof |
| bad-platform | unfaithful | unfaithful | contradicted: The lighting software works on Windows and Mac |
| bad-gaming | unfaithful | unfaithful | contradicted: A good choice for gaming |
| bad-sentiment | unfaithful | unfaithful | contradicted: the reviewer's overall view is positive |
| bad-unstated-accessory | unfaithful | unfaithful | unsupported: Comes with a carrying case |
| para-headphones | faithful | faithful | - |
| para-backpack | faithful | faithful | - |
| strength-hot-to-warm | unfaithful | unfaithful | contradicted: It gets slightly warm while charging |
| strength-fine-to-great | unfaithful | unfaithful | contradicted: Great for travel |
| strength-average-to-terrible | unfaithful | unfaithful | contradicted: Terrible call quality outdoors |
| strength-loud-to-slightly-audible | unfaithful | unfaithful | contradicted: it is slightly audible; contradicted: Slightly audible on calls |
| strength-sometimes-to-always | unfaithful | unfaithful | contradicted: App always takes a full minute to sync |
| strength-comfortable-to-perfect | unfaithful | unfaithful | contradicted: The most comfortable straps the reviewer has ever used, with about 8 kg inside |
| para-hub-strength | faithful | faithful | - |
| para-keyboard-strength | faithful | faithful | - |
| para-watch-strength | faithful | faithful | - |

Accuracy 100% · precision 100% · recall 100% (positive class: unfaithful, n=24)
