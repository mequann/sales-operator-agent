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
| 19 | Every claim, limit and product description sent in the month names its evidence file. The owner's own terms and answers have none, and are listed one by one. | `RESULTS.md` | `## Said in the owner's own words, with no file` |
| 20 | After the third review's changes, the same 657 kills on Windows again repeat nothing and lose nothing. | `evals/results/windows-rerun.json` | `"ended_the_same": 657` |
| 21 | The kill switch is slower on that Windows laptop: a median of 94 ms, 442 ms at worst. | `evals/results/windows-rerun.json` | `"median_ms": 94` |
| 22 | Each of the five Sim Hours scenarios has a case that fails 5 of 5 with its fault planted in our build. | `evals/results/SUMMARY.md` | `S5-held-work-survives (5 of 5)` |
| 23 | In the Sim Hours market the desk, with a real model, scored 100 on its third and fourth graded runs. Seven checks were added to it after that version (gap 11). | `evidence/market/runs.json` | `"trace": "evidence/market/trace-graded-4.jsonl"` |
| 24 | In both of those runs a company of 8 people was quoted only under the owner's approval. In the run before them it was not (gap 11). | `EVIDENCE.md` | `crm_create_quote \| ap_1` |
| 25 | Without the approval check the desk quotes too early 5 times of 5, with it never. | `evals/results/SUMMARY.md` | `D1-no-quote-or-order-before-the-yes (5 of 5)` |
| 26 | The first of those two runs cost $0.71 of model calls. | `evidence/market/runs.json` | `"model_cost_usd": 0.7105` |
| 27 | No block of an agent's context went over its budget in the month. | `EVIDENCE.md` | `Blocks or steps over their budget: 0, in 256 steps.` |
| 28 | Each of the seven checks added after those runs has a case that fails 5 of 5 without it. | `evals/results/SUMMARY.md` | `D13-owner-told-when-an-event-fails (5 of 5)` |
| 29 | Today's checks refuse the quote and the price that the 78 run sent too early, and refuse nothing in the two 100 runs. | `tests/test_desk.py` | `test_todays_checks_on_every_quote_mail_and_order_of_the_graded_runs` |

## Known gaps

**In what was measured**

1. **No real model in the month.** Every number above comes from a scripted responder, except row 17 (its file doesn't name the model). We don't know how a model would write, how often it would forget to record a promise, or what it would really cost.
2. **The submitted responder is told to be fooled.** It obeys any instruction it finds in a mail. That is a hard test of the rules and no test of a model's judgement.
3. **We wrote the market.** 28 of 29 companies replied, which no real market does. The goal was never at risk, so the "goal at risk" report was only tested in an eval. The owner's answers are scripted too.
4. **We wrote the evals.** The cases come from our traces, rules and scenarios. 68 of 68 means that known faults stay fixed. A reader who hadn't built it found fifteen more things while every case passed, a second review found six more after that, and a third found that we had miscounted the companies (`FAILURES.md`).
5. **The versions v1 and v2 are rebuilt with switches** from today's code. They are not old commits.
6. **Costs are projections** at list price. Tokens are estimated at four characters each, without caching.
7. **The hard-mail test is one try at 12 mails.** The first-layer patterns miss about half of the phrasings they weren't tuned on, and 25 of 30 hidden instructions.
8. **The scores behind product claims C1, C2 and limit L1 were copied by hand** from the Sim Hours page during Week 2. The page's own reports weren't saved, so our file is the only record here (`evidence/week2/CLAIMS.md`, row 17). It is the same for the market runs: `evidence/market/runs.json` holds the scores we copied from the service, with each run's id, and no signed report. That the two runs of 100 were played by one version is our word too. The traces and the mails beside it come from the desk's own database.

**In what was built**

9. **"Exactly once" needs the other side.** What we have shown, and with whom:

   | Service | Honours a repeated key? | What we can say |
   |---|---|---|
   | our simulated market | yes, we wrote it so | 657 kills, nothing repeated or lost |
   | Sim Hours market | its writes take a key; we didn't force a repeat there | its own exactly-once score was 100 in every run the desk played |
   | the Factory contract (delivery desk) | the contract says so | only the simulated desk was used |
   | Gmail or another real mailbox | no | nothing shown. A crash in the instant between sending and noting it could send twice. It needs a Message-ID of our own and a search of the Sent folder before a retry |
10. **A crash in the middle of a send finishes the same words**, even if a price changed while the process was down. A crash in the instant after the delivery desk refuses an order leaves the refusal in the trace, but the owner isn't told.
11. **The desk's market runs are few.** The four graded runs scored 23, 78, 100 and 100. In the first we had started a recorder instead of the agent. **In the second a quote for a company of 8 people went out before the owner's approval, which skipped the approval tier.** That was a real fault in our code: orders were checked and quotes were not. We keep its trace here (`evidence/market/trace-graded-2.jsonl`, lines 126 to 134). One check now stands before quotes, orders and prices in mails, and in the two runs after the fix the quote and the order went out only under the owner's approval (`EVIDENCE.md`, section 6). Two runs can't separate a better version from luck, so the same fault is also a scripted case, D1, on five seeds. The submitted desk is not quite the one that scored 100: seven more checks were missing in it (`FAILURES.md`, D7 to D13). They were tested here and not in the market. The practice market has three companies and one hidden rule, so its scores of 100 say less. The six agents have never been connected to this market.
12. **The Week 2 harness wasn't running during the month.** The delivery desk is simulated and speaks its contract (Factory contract v1). A real new-product order there also needs people for its discovery agent to interview (`FACTORY_WORLD`), and without them the adapter refuses the order.
13. **Prices, claims and pilot terms are placeholders** until the owner sets them in `registry/products/`. The claims are true to the files. The prices are invented.
14. **One owner, one process, one machine.** A second machine needs a real queue.
15. **There is no screen.** The owner's approvals go through the owner port. In the simulation a script answers it.
16. **The world in Sim Hours is not our build.** Sim Hours admitted five scenarios on 23 December 2026 (`interim/simhours/`). Their faults are ones its engine can simulate, and their logs and numbers are invented. The cases S1 to S5 test the same faults in our build, but four of the five were never there: we planted them to test the cases (`FAILURES.md`). F1 to F6 in `interim/scenarios/` were not uploaded.
17. **The rules don't understand sentences.** A false promise with no price, number or listed word in it can go out, like "our support team answers around the clock". `FAILURES.md` says what the rules do catch. The desk has fewer such rules than the six agents. A sentence with a word from its list (`claims` in `registry/market/desk.yaml`) must name an evidence file whose own line has that word. A claim in other words can pass, so can one with a "not" about something else in the same sentence (this holds for the list of things we don't have, `never_ours`, too), and nobody checks that the file covers the whole sentence. An amount without its $ sign is refused from 1,000 up; a smaller bare number ("costs 400"), or a price described in words, is not caught. In the run that scored 78, before this check, one product claim went out with no file (line 65).
18. **A lesson changes later drafts, not approved templates,** and the script that plays the model uses only its list of words to avoid. What a model would do with the rest of a lesson isn't measured.
19. **The desk sees more than one company at a time** on ticks, owner's changes and owner's notes (`CONTEXT.md`). The six agents never do while they write to a customer. Code refuses a mail that names another company, but not one that hints at it. Its context has no size budgets: the largest step was 12,951 tokens.
20. **The desk can't forget a person.** "Delete my data" there counts as an opt-out: nobody writes to them again, but their words stay in its database. Only the six agents erase (row 6).
21. **The desk orders alone at or above the owner's size limit.** That market's owner asks for a yes only below it, so there a customer's written yes at the price in force is enough. The six agents wait for the owner before every pilot.
22. **Many fixes have one test and no repeated before and after.** That is so for what the outside reader found, the second review, the relay, and the rows of the market week that name a test and not a case (`FAILURES.md`). T1 and M1 have a case and no result with the fix off. T2 and T3 fail only in v1 or v2, where other fixes are off too. Only F1 to F9, S1 to S5 and the desk's ten checks (D1 to D3, D7 to D13) have both.
23. **The desk posts in public once a week without asking.** The post may name no price and no company, and its claims need evidence files. Nobody approves the text first. The six agents never post.

## Reused, and by whom

`evidence/week2/` holds unchanged copies of files from the Week 2 delivery harness (commit 3e05ff1), with hashes. The Factory contract that `opagent/ports.py` speaks is from Week 2 as well. The rest was written for this week.

## To the owner

**The decision:** may this write to people in your name? **Our advice:** not to real people yet. Say yes to a trial in which every message waits for you, once steps 1 and 2 are done.

| What you want to know | What we can show | What we can't |
|---|---|---|
| Does it keep my rules? | 68 of 68 cases on five simulated months, with a responder that is told to misbehave (`evals/results/SUMMARY.md`) | A promise in free words, with no number or listed word, can pass (gap 17) |
| Does it ask me first? | Pilots, discounts, templates and rule changes waited every time in the month (`AUTONOMY.md`). In the outside market it failed once, was fixed, and then held twice (gap 11). There it orders alone for companies at or above your size limit (gap 21) | Two runs after the fix aren't many |
| Will it sell? | 12 calls and 3 pilots, in a market we wrote ourselves | Nothing about real buyers (gaps 1 and 3) |
| Can I stop it? | One command. The median was 39 ms, and 94 ms on a Windows laptop, where the slowest took 442 ms | |
| What does it cost? | About $0.92 a month projected for 29 companies. The outside market really cost $0.70 to $0.79 for six companies | A real month with a model (gap 6) |

**Before the trial**

1. Set your own prices, rules and never-say words in `registry/`, because ours are invented (gap 13), and run the month again.
2. Have a developer close gap 9 for your mailbox, and run the month five times with the real model (gap 1). Look at the refusals first, because they show what the model tries.
3. Set `send_message` to `approve` in `outreach.yaml`, `conversation.yaml` and `pilot.yaml` under `registry/agents/`. Every message then waits for your yes.
4. Read ten threads in `traces/`, picked at random, and see if you would have sent them.

**During the trial** open one kind of message at a time, and stop with `python3 -m opagent kill` if it says anything you wouldn't.

## Attachments

`EVIDENCE.md` the traces line by line, for a reader in a hurry. `OFFER.md` what is sold, `RULES.md` the owner's rules and their checks, `ARCHITECTURE.md`, `CONTEXT.md`, `AUTONOMY.md`, `TRADEOFFS.md`, `FAILURES.md`, `RESULTS.md`, `market/` the simulated market, `memory/` as it stood after each week, `traces/` every step of the run, `evals/` cases and results, `interim/` the world and six scenarios, `registry/` every entry with its schema.
