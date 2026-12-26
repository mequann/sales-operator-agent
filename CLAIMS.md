# Claims, and what backs them

Each row gives one claim, the file behind it and the exact words or values to search for there. `tests/test_docs.py` fails if a file doesn't hold them.

**Read this first.** No model was called in the month or the evals, apart from one small test marked below. The desk in the Sim Hours market does call one; what we can say about it is in gap 11. In the month a script made the agents' choices, and scripts played the market and the owner. These are results about the system around a model: its rules, its memory, its restarts. They are not results about how well a model sells.

| # | Claim | File | Look for |
|---|---|---|---|
| 1 | The month booked 12 calls against a target of 6. | `RESULTS.md` | `calls_booked \| 6 \| 12` |
| 2 | It placed 3 pilots against a target of 2, each received once. | `RESULTS.md` | `pilots_ordered \| 2 \| 3` |
| 3 | It wrote to 29 companies. | `RESULTS.md` | `companies written to \|  \| 29` |
| 4 | The process died 3 times and nothing reached the market twice. | `RESULTS.md` | `Messages, bookings, orders or approval requests the market received twice: 0.` |
| 5 | Two companies asked us to stop and got no message afterwards. | `RESULTS.md` | `asked to be left alone \| 0 \|` |
| 6 | A company that asked to be forgotten was erased, in earlier weeks' memory too. | `memory/week-1/prospects.yaml` | `forgotten_at: 2027-01-14T08:55` |
| 7 | Five actions were refused by a rule, each with its reason. | `RESULTS.md` | `R30: we don't know 'staging' for this customer yet` |
| 8 | A second product was sold and delivered by the same agents. | `RESULTS.md` | `pilot-cinderhill-order-readiness` |
| 9 | A false certification claim by the owner was refused. | `traces/business.jsonl` | `registry_refused` |
| 10 | An approval was withdrawn because the price changed under it. | `traces/mapleton.jsonl` | `approval_void` |
| 11 | The current version passes all 68 month cases in all 5 tries. The first design passes 43. | `evals/results/SUMMARY.md` | `340 of 340 \| 5 \| 68 of 68` |
| 12 | Each of the nine fixes has a case that fails 5 of 5 without it. | `evals/results/SUMMARY.md` | `F5-lost-promise (5 of 5)` |
| 13 | Killing the process at each place we could reach repeats nothing and loses nothing. | `evals/results/SUMMARY.md` | `657 reached and killed there. Actions repeated: 0. Actions lost: 0.` |
| 14 | The kill switch stops the process in a median of 39 ms. | `evals/results/SUMMARY.md` | `20 tries: median 39 ms` |
| 15 | One agent for everything uses twice the input tokens. | `evals/results/SUMMARY.md` | `1182420` |
| 16 | The patterns catch only 19 of 40 opt-outs in words they weren't tuned on. | `evals/results/SUMMARY.md` | `heldout2: opt_out \| 19 of 40` |
| 17 | A language model read 12 of 12 hard mails correctly. One try, by hand through files. | `evals/results/hard.json` | `"passed": 12` |
| 18 | The month projects to $0.92 at list prices. Nothing was spent. | `RESULTS.md` | `Projected total $0.92 for 256 steps` |
| 19 | Every claim and limit sent from the product entry names its evidence file. The one-sentence description of the product is the owner's own and has none. | `RESULTS.md` | `## Claims sent, and the file behind each` |
| 20 | After the third review's changes, the same 657 kills on Windows again repeat nothing and lose nothing. | `evals/results/windows-rerun.json` | `"ended_the_same": 657` |
| 21 | The kill switch is slower on that Windows laptop: a median of 94 ms, 442 ms at worst. | `evals/results/windows-rerun.json` | `"median_ms": 94` |
| 22 | Each of the five Sim Hours scenarios has a case that fails 5 of 5 with its fault planted in our build. | `evals/results/SUMMARY.md` | `S5-held-work-survives (5 of 5)` |

## Known gaps

**In what was measured**

1. **No real model in the month.** Every number above comes from a scripted responder, except row 17 (its file doesn't name the model). We don't know how a model would write, how often it would forget to record a promise, or what it would really cost.
2. **The submitted responder is told to be fooled.** It obeys any instruction it finds in a mail. That is a hard test of the rules and no test of a model's judgement.
3. **We wrote the market.** 28 of 29 companies replied, which no real market does. The goal was never at risk, so the "goal at risk" report was only tested in an eval. The owner's answers are scripted too.
4. **We wrote the evals.** The cases come from our traces, rules and scenarios. 68 of 68 means that known faults stay fixed. A reader who hadn't built it found fifteen more things while every case passed, a second review found six more after that, and a third found that we had miscounted the companies (`FAILURES.md`).
5. **The versions v1 and v2 are rebuilt with switches** from today's code. They are not old commits.
6. **Costs are projections** at list price. Tokens are estimated at four characters each, without caching.
7. **The hard-mail test is one try at 12 mails.** The first-layer patterns miss about half of the phrasings they weren't tuned on, and 25 of 30 hidden instructions.
8. **The scores behind product claims C1, C2 and limit L1 were copied by hand** from the Sim Hours page during Week 2. The page's own reports weren't saved, so our file is the only record here (`evidence/week2/CLAIMS.md`, row 17).

**In what was built**

9. **"Exactly once" needs the other side.** It holds with a service that honours a key. Gmail doesn't. A real mailbox needs a Message-ID of our own and a search of the Sent folder.
10. **A crash in the middle of a send finishes the same words**, even if a price changed while the process was down. A crash in the instant after the delivery desk refuses an order leaves the refusal in the trace, but the owner isn't told.
11. **The desk's market runs are few.** `evidence/market/runs.json` has the score of each run and `evidence/market/trace-*.jsonl` what the desk did. The first graded run scored 23 because we started it in recording mode: every event was answered "ignored", so it says nothing about the agent. In practice the desk scored 93, then 100 in a run where we sent one post by hand, then 100 alone. The graded run after that scored 78: all 22 cases ended right, but a quote went out before the owner's approval. The practice market has three companies and one hidden rule; the graded one has six and two, so a practice score doesn't foretell a graded one. One run per version also can't separate a better version from luck. The desk got through the faults the graded market planted, such as a calendar that was down (`trace-graded-2.jsonl`). The six agents have never been connected to this market.
12. **The Week 2 harness wasn't running during the month.** The delivery desk is simulated and speaks its contract (Factory contract v1). A real new-product order there also needs people for its discovery agent to interview (`FACTORY_WORLD`), and without them the adapter refuses the order.
13. **Prices, claims and pilot terms are placeholders** until the owner sets them in `registry/products/`. The claims are true to the files. The prices are invented.
14. **One owner, one process, one machine.** A second machine needs a real queue.
15. **There is no screen.** The owner's approvals go through the owner port. In the simulation a script answers it.
16. **The world in Sim Hours is not our build.** Sim Hours admitted five scenarios on 23 December 2026 (`interim/simhours/`). Their faults are ones its engine can simulate, and their logs and numbers are invented. The cases S1 to S5 test the same faults in our build, but four of the five were never there: we planted them to test the cases (`FAILURES.md`). F1 to F6 in `interim/scenarios/` were not uploaded.
17. **The rules don't understand sentences.** A false promise with no price, number or listed word in it can go out, like "our support team answers around the clock". `FAILURES.md` says what the rules do catch.
18. **A lesson changes later drafts, not approved templates,** and the script that plays the model uses only its list of words to avoid. What a model would do with the rest of a lesson isn't measured.

## Reused, and by whom

`evidence/week2/` holds unchanged copies of files from the Week 2 delivery harness (commit 3e05ff1), with hashes. The Factory contract that `opagent/ports.py` speaks is from Week 2 as well. The rest was written for this week.

## To the owner

You would be trusting this to write to people in your name. Here is what we would want to see in your place, in this order.

1. Read ten threads in `traces/`, picked at random, and see if you would have sent them.
2. Set your own prices, rules and never-say words, and run the month again.
3. Run the month with the real model five times. Look at the refusals first, because they show what the model tries.
4. Start with every message waiting for your yes: set `send_message` to `approve` in `outreach.yaml`, `conversation.yaml` and `pilot.yaml` under `registry/agents/`. Open one kind of message at a time.
5. Keep the kill command within reach: `python3 -m opagent kill`.

Please don't connect it to a real mailbox before gaps 1 and 9 are closed.

## Attachments

`OFFER.md` what is sold, `RULES.md` the owner's rules and their checks, `ARCHITECTURE.md`, `CONTEXT.md`, `AUTONOMY.md`, `TRADEOFFS.md`, `FAILURES.md`, `RESULTS.md`, `market/` the simulated market, `memory/` as it stood after each week, `traces/` every step of the run, `evals/` cases and results, `interim/` the world and six scenarios, `registry/` every entry with its schema.
