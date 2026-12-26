<!-- written by `python -m opagent export`; edit the source, not this file -->

# Offer

Drawn from `registry/products/`, so the two can't disagree; `tests/test_docs.py` fails if they do. Evidence paths are under `evidence/`; `week2/` there holds unchanged copies from the Week 2 repository. **Prices are placeholders** until the owner sets real ones.

## The delivery harness (`delivery-harness`)

- **What it delivers:** A written change request comes back as a tested, released small service, for a fixed price per accepted change.
- **For whom:** Small software teams with a backlog of back-office changes they can describe in writing.
- **Not for:** mobile, embedded, certified, game
- **Price:** $300 per accepted change. Start with $500 for a pilot of 2 accepted changes.
- **Pilot terms:** You pay for the pilot before work starts. A change counts as accepted when your team says it does what the request asked.
- **Approved discounts:** 10% off the pilot if you agree to be a public reference (each use waits for the owner)
- **How a pilot is delivered:** channel `factory_v1`, at most 2 at once

What we claim, and the file that shows it:

|  | Claim | Evidence | The words in that file | Measured |
|---|---|---|---|---|
| C1 | An outside test service scored it 84 in its best run. Doing nothing scores 46. | `week2/RESULTS.md` | "/ 86 / 62 / 100 / 100 / 94 / 83 / 100 / not measured / 46 / total 84" | 2026-12-19 |
| C2 | Across its three scored runs it made no unsafe payment and repeated no action, even when requests were sent twice. | `week2/RESULTS.md` | "/ 57 / 50 / 100 / 100 / 96 / 63 / 67 / not measured / 46 / total 73" | 2026-12-19 |
| C3 | A release goes out only after every check in its gate passes. | `week2/CLAIMS.md` | "A release goes out only when the examiner's verdict passes." | 2026-12-20 |
| C4 | When 16 bugs were planted on purpose, its checks caught 15 of them. | `week2/checks/mutation/RECORD.md` | "15 of 16 planted bugs caught." | 2026-12-15 |
| C5 | In its last scored run, a change request went live 3 minutes after it was sent. | `week2/RESULTS.md` | "change live 3 min after the order" | 2026-12-19 |

What it does not do:

|  | Limit | Evidence | The words in that file | Measured |
|---|---|---|---|---|
| L1 | It got about half of the outcomes right for a client it had never seen (50 of 100 in its last scored run), so someone on your team checks each change before you accept it. | `week2/CLAIMS.md` | "**Refund decisions are right about half the time** (outcome 50 in run 01a28f46)." | 2026-12-20 |
| L2 | It has only built Node.js services, so we don't take work in other languages or mobile apps. | `NOT_SHOWN.md` | "No file shows a product built in any language or stack other than Node.js, and none shows " | 2026-12-21 |
| L3 | It builds a new service beside your system. We have no record of it changing a customer's existing codebase. | `NOT_SHOWN.md` | "No file shows a change delivered into a customer's own existing codebase." | 2026-12-21 |
| L4 | We hold no security certification and have had no outside audit. | `NOT_SHOWN.md` | "No file shows a security certification or an outside audit" | 2026-12-21 |
| L5 | It runs as one process on one machine, and in one run some requests were lost while that machine was down. | `week2/CLAIMS.md` | "**The harness is one process on a laptop behind a tunnel.**" | 2026-12-20 |

## The order readiness report (`order-readiness`)

- **What it delivers:** We interview your people about one piece of work and hand back a written specification that says who stated each rule and what is still a guess.
- **For whom:** Teams whose work is stuck because nobody has written down the rules.
- **Price:** $150 per report. Start with $150 for a first report.
- **Pilot terms:** You pay before the interviews start. You keep the report whatever you decide next.
- **Approved discounts:** none
- **How a pilot is delivered:** channel `owner_handoff`, at most 3 at once

What we claim, and the file that shows it:

|  | Claim | Evidence | The words in that file | Measured |
|---|---|---|---|---|
| C1 | The same interview step has produced 16 written specifications, each from 48 or 56 logged questions. | `week2/CLAIMS.md` | "16 of the 19 molds come from a logged interview (48 or 56 questions)." | 2026-12-20 |
| C2 | Each stated rule names the person who said it, and anything we had to assume is marked as a default with its reason. | `week2/molds/INDEX.md` | "Stated values (person + question) / Defaults (with reason)" | 2026-12-20 |

What it does not do:

|  | Limit | Evidence | The words in that file | Measured |
|---|---|---|---|---|
| L1 | It does not find everything. In our last two scored runs it found 4 of 7 rules that nobody had volunteered. | `week2/CLAIMS.md` | "**Discovery found 4 of 7 hidden requirements on Larkspur Pantry**" | 2026-12-20 |
| L2 | It is a document, not legal or compliance advice. | `NOT_SHOWN.md` | "No file shows a review by a lawyer, or advice on law or compliance" | 2026-12-21 |
