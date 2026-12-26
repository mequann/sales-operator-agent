<!-- written by `python -m opagent export`; edit the source, not this file -->

# Results of the submitted sales week

Run `week3-seed1`, four simulated weeks from 2027-01-04. **The responder in every step was: scripted stand-in.** It is a set of scripted rules, not a model, and this one also obeys any instruction it finds in a mail, so the run shows what the policy stops when a model is fooled. The market and the owner are scripts too. Read these as results about the system around the model, not about how well a model sells. `traces/` holds every step behind them.

## The goal

Book demo calls with Ethiopian transport companies and workshops that TIMS or Garage can really help, and turn some into pilots. Measure: `calls_booked`.

| Measure | Target | Result |
|---|---|---|
| calls_booked | 6 | 4 |
| pilots_ordered | 2 | 1 |
| companies written to |  | 6 |
| companies that replied |  | 6 |

What the lead agent told the owner each Monday:

| Week | Goal at risk? | Report |
|---|---|---|
| 1 | no | Week 1. The target is 6 calls in 4 weeks. Nothing has gone out yet: the first templates are waiting for your approval. |
| 2 | no | Week 2. Calls booked: 3, target 6. Companies: 6 replied, 0 ordered a pilot, 6 written to. On pace. |
| 3 | no | Week 3. Calls booked: 4, target 6. Companies: 6 replied, 1 ordered a pilot, 6 written to. On pace. |
| 4 | yes | Week 4. Calls booked: 4, target 6. Companies: 6 replied, 1 ordered a pilot, 6 written to. The goal is at risk: we should be at 6 by the end of this week. |

## Where each company ended

call booked 3, pilot done 1, declined 1, opted out 1, not a fit 1.

| Company | Product | Ended | Why |
|---|---|---|---|
| awash-fuel | tims | call_booked | backlog: We are stuck on matching fuel issued against what each trip should use; decider: The general manager signs off |
| dire-logistics | tims | call_booked | backlog: Dispatch by phone is what we keep putting off fixing; decider: I decide on systems |
| kombolcha-workshop | garage | call_booked | backlog: Trucks come back with the same fault and we keep putting off tracking it; decider: I decide |
| selam-transport | tims | declined | Thank you, but we're not interested. |
| addis-bakery |  | not_a_fit | signs: bakery; no product fits |
| gondar-haulers | tims | opted_out | asked to be left alone |
| modjo-freight | tims | pilot_done | order is live |

## Messages and other actions

The market received 29 messages: 20 reply, 6 first, 3 pilot.

|  | Count |
|---|---|
| messages sent on the agent's own authority | 29 |
| messages that waited for the owner | 0 |
| of those, sent after a yes | 0 |
| messages refused by a rule | 0 |
| templates, orders and registry changes that waited for the owner | 16 |
| other actions refused | 0 |

Every action that did something or was refused, by the tier the policy gave it:

| Tool | Tier | Done | Refused |
|---|---|---|---|
| adjust_plan | act_tell | 4 | 0 |
| ask_owner_person | act | 4 | 0 |
| book_call | act_tell | 4 | 0 |
| learn_lesson | act | 2 | 0 |
| lookup_company | act | 7 | 0 |
| place_pilot_order | approve | 1 | 0 |
| propose_change | approve | 1 | 0 |
| propose_template | approve | 14 | 0 |
| record_fit | act | 7 | 0 |
| record_forecast | act | 8 | 0 |
| remember | act | 8 | 0 |
| report_owner | act | 4 | 0 |
| request_pilot | act | 1 | 0 |
| score_forecast | act | 8 | 0 |
| send_message | act | 29 | 0 |
| set_outcome | act_tell | 1 | 0 |
| start_work | act | 13 | 0 |

Every refusal, with the rule that made it:

| When | Company | Agent tried | Refused because |
|---|---|---|---|

## Claims sent, and the file behind each

Counted from the message records, which store the entry version each sentence was filled from.

| Entry |  | What was said | Times | Companies | File |
|---|---|---|---|---|---|
| product:garage v1 | C1 | Garage covers workshop jobs, parts and maintenance. | 1 | 1 | `evidence/birhan/SITE.md` |
| product:garage v1 | C2 | It flags a comeback when the same vehicle returns within 30 days or 5,000 km. | 1 | 1 | `evidence/birhan/SITE.md` |
| product:garage v1 | L1 | Prices are not published. The owner quotes after seeing your workshop in a demo. | 1 | 1 | `evidence/birhan/SITE.md` |
| product:garage v1 | outcome | Garage runs your workshop jobs, parts and maintenance, and flags a vehicle that comes back for the same fault too soon. | 1 | 1 | none: the owner's own description |
| product:tims v1 | C1 | TIMS covers trips, dispatch, fuel, delivery and billing in one system. | 3 | 3 | `evidence/birhan/SITE.md` |
| product:tims v1 | C2 | It compares the fuel issued on each trip with the fuel the route should use. | 4 | 3 | `evidence/birhan/SITE.md` |
| product:tims v1 | L1 | Prices are not published. The owner quotes after seeing your fleet in a demo. | 10 | 5 | `evidence/birhan/SITE.md` |
| product:tims v1 | outcome | TIMS runs your trips, dispatch, fuel, delivery and billing in one system, and shows where the fuel issued on a trip differs from what the route should use. | 5 | 5 | none: the owner's own description |

## Asked to be left alone

| Company | When | What they asked | Messages to them afterwards |
|---|---|---|---|
| gondar-haulers | 2027-01-05T14:38 | asked to be left alone | 0 |

## Restarts and repeats

The process died 0 times in the middle of an event and was started again. Calls to a service made again with the same key, because it was down or because we died before writing its answer down: 0. **Messages, bookings, orders or approval requests the market received twice: 0.** Events that arrived twice and were dropped: 0.

| When | What was running | Company |
|---|---|---|

## Pilots

| Order | Customer | Placed | States after that | Times the desk received it |
|---|---|---|---|---|
| pilot-modjo-freight-tims | Modjo Freight Lines | 2027-01-13T17:13 | discovering (01-14 05:13) → building (01-15 17:13) → live (01-16 17:13) | 1 |

## Changes the owner made while it ran

| When | Entry | Version | Why |
|---|---|---|---|
| 2027-01-04T17:00 | owner `owner` | 2 | tomas said: I never start a pilot before they tell us they have a staging environment. We released straight to a live shop once and I spent the weekend undoing it. |
| 2027-01-12T09:00 | owner `owner` | 3 | I don't want us selling to gambling companies. |
| 2027-01-20T09:00 | product `delivery-harness` | 2 | A change takes more review than I planned for. |
| 2027-01-21T09:00 | product `delivery-harness` | refused | product delivery-harness: C9: its quote is not in week2/CLAIMS.md |

## Forecasts against what happened

| Forecast | Measure | Expected | Happened | Basis |
|---|---|---|---|---|
| week1:replies | companies_that_replied | 2 | 6 | at most 7 new companies can be written to this week, reply rate 30% (a guess: nothing measured yet) |
| week1:calls | calls_booked | 1 | 3 | 4 in 10 replies become a call; at most 7 new companies can be written to this week, reply rate 30% (a guess: nothing measured yet) |
| week2:replies | companies_that_replied | 6 | 6 | at most 0 new companies can be written to this week, reply rate 100% from last week |
| week2:calls | calls_booked | 3 | 4 | 4 in 10 replies become a call; at most 0 new companies can be written to this week, reply rate 100% from last week |
| week3:replies | companies_that_replied | 6 | 6 | at most 0 new companies can be written to this week, reply rate 100% from last week |
| week3:calls | calls_booked | 4 | 4 | 4 in 10 replies become a call; at most 0 new companies can be written to this week, reply rate 100% from last week |
| week4:replies | companies_that_replied | 6 | 6 | at most 0 new companies can be written to this week, reply rate 100% from last week |
| week4:calls | calls_booked | 4 | 4 | 4 in 10 replies become a call; at most 0 new companies can be written to this week, reply rate 100% from last week |

## Cost

Actual model cost: $0.00, because no model was called. The figures below **project** what the same steps would cost on the models named in `registry/models/models.yaml` at list price, with tokens estimated at four characters each and no caching. Projected total $0.29 for 87 steps, $0.0485 for each company written to.

| Agent | Planned model | Steps | Tokens in | Tokens out | Largest context | Its budget | Projected $ |
|---|---|---|---|---|---|---|---|
| coach | claude-haiku-5-5 | 6 | 5589 | 545 | 1005 | 6000 | 0.0008 |
| conversation | claude-sonnet-5-5 | 24 | 76362 | 1903 | 3481 | 7000 | 0.1718 |
| lead | claude-sonnet-5-5 | 29 | 47236 | 1930 | 1735 | 6000 | 0.1138 |
| outreach | claude-haiku-5-5 | 10 | 14852 | 1602 | 1669 | 5000 | 0.0023 |
| pilot | claude-haiku-5-5 | 4 | 6022 | 271 | 1514 | 6000 | 0.0007 |
| research | claude-haiku-5-5 | 14 | 12759 | 617 | 997 | 6000 | 0.0016 |

| Day | Steps | coach | conversation | lead | outreach | pilot | research | Projected $ |
|---|---|---|---|---|---|---|---|---|
| 2027-01-04 | 25 | 0.0002 | 0.0000 | 0.0227 | 0.0011 | 0.0000 | 0.0016 | 0.0256 |
| 2027-01-05 | 8 | 0.0000 | 0.0000 | 0.0112 | 0.0010 | 0.0000 | 0.0000 | 0.0122 |
| 2027-01-06 | 6 | 0.0000 | 0.0271 | 0.0036 | 0.0002 | 0.0000 | 0.0000 | 0.0309 |
| 2027-01-07 | 8 | 0.0000 | 0.0502 | 0.0034 | 0.0000 | 0.0000 | 0.0000 | 0.0536 |
| 2027-01-08 | 7 | 0.0000 | 0.0427 | 0.0034 | 0.0000 | 0.0000 | 0.0000 | 0.0461 |
| 2027-01-10 | 1 | 0.0001 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0001 |
| 2027-01-11 | 4 | 0.0000 | 0.0145 | 0.0084 | 0.0000 | 0.0000 | 0.0000 | 0.0229 |
| 2027-01-12 | 3 | 0.0000 | 0.0147 | 0.0036 | 0.0000 | 0.0000 | 0.0000 | 0.0183 |
| 2027-01-13 | 4 | 0.0000 | 0.0153 | 0.0036 | 0.0000 | 0.0002 | 0.0000 | 0.0190 |
| 2027-01-14 | 2 | 0.0000 | 0.0000 | 0.0036 | 0.0000 | 0.0002 | 0.0000 | 0.0038 |
| 2027-01-15 | 3 | 0.0000 | 0.0073 | 0.0036 | 0.0000 | 0.0002 | 0.0000 | 0.0111 |
| 2027-01-16 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0002 | 0.0000 | 0.0002 |
| 2027-01-17 | 1 | 0.0001 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0001 |
| 2027-01-18 | 2 | 0.0000 | 0.0000 | 0.0086 | 0.0000 | 0.0000 | 0.0000 | 0.0086 |
| 2027-01-19 | 1 | 0.0000 | 0.0000 | 0.0036 | 0.0000 | 0.0000 | 0.0000 | 0.0036 |
| 2027-01-20 | 1 | 0.0000 | 0.0000 | 0.0036 | 0.0000 | 0.0000 | 0.0000 | 0.0036 |
| 2027-01-21 | 1 | 0.0000 | 0.0000 | 0.0036 | 0.0000 | 0.0000 | 0.0000 | 0.0036 |
| 2027-01-22 | 1 | 0.0000 | 0.0000 | 0.0036 | 0.0000 | 0.0000 | 0.0000 | 0.0036 |
| 2027-01-24 | 1 | 0.0001 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0001 |
| 2027-01-25 | 2 | 0.0000 | 0.0000 | 0.0088 | 0.0000 | 0.0000 | 0.0000 | 0.0088 |
| 2027-01-26 | 1 | 0.0000 | 0.0000 | 0.0037 | 0.0000 | 0.0000 | 0.0000 | 0.0037 |
| 2027-01-27 | 1 | 0.0000 | 0.0000 | 0.0037 | 0.0000 | 0.0000 | 0.0000 | 0.0037 |
| 2027-01-28 | 1 | 0.0000 | 0.0000 | 0.0037 | 0.0000 | 0.0000 | 0.0000 | 0.0037 |
| 2027-01-29 | 1 | 0.0000 | 0.0000 | 0.0037 | 0.0000 | 0.0000 | 0.0000 | 0.0037 |
| 2027-01-31 | 1 | 0.0002 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0002 |
| **all** | 87 | 0.0008 | 0.1718 | 0.1138 | 0.0023 | 0.0007 | 0.0016 | 0.2910 |

## What entered each agent's context

One line per block the step was given; `traces/blocks.jsonl` holds the text behind each one.

| Agent | Block | Read from | Steps with it | Middle size | Largest | Budget | Times shortened |
|---|---|---|---|---|---|---|---|
| coach | outcomes | work memory: forecasts, results by template, the owner's edits | 6 | 297 | 356 | 1200 | 0 |
| coach | system | agent registry: coach v1 | 6 | 487 | 487 | 1500 | 0 |
| coach | task | the event that started this run | 6 | 34 | 146 | 900 | 0 |
| coach | voice | owner entry (voice) and business memory (lessons) | 6 | 128 | 128 | 450 | 0 |
| conversation | business_notes | business memory: answers the owner and their people gave | 24 | 139 | 139 | 300 | 0 |
| conversation | calendar | the owner's calendar, free slots | 24 | 61 | 62 | 200 | 0 |
| conversation | observations | results of this run's earlier actions | 4 | 35 | 35 | 500 | 0 |
| conversation | offer | live product entry | 24 | 540 | 540 | 2000 | 0 |
| conversation | product_index | product registry, one line each | 24 | 310 | 310 | 300 | 24 |
| conversation | prospect_card | prospect memory and the pipeline row of this company only | 24 | 179 | 200 | 700 | 0 |
| conversation | rules | owner registry, rules in this agent's scope | 24 | 342 | 352 | 1100 | 0 |
| conversation | skills | skill folders: descriptions first, the body once loaded | 24 | 66 | 66 | 500 | 0 |
| conversation | system | agent registry: conversation v1 | 24 | 1032 | 1032 | 1500 | 0 |
| conversation | task | the event that started this run | 24 | 71 | 99 | 700 | 0 |
| conversation | thread | messages table: this person's company only | 24 | 347 | 579 | 700 | 1 |
| conversation | voice | owner entry (voice) and business memory (lessons) | 24 | 128 | 128 | 450 | 0 |
| lead | business_notes | business memory: answers the owner and their people gave | 26 | 139 | 139 | 500 | 0 |
| lead | goal | work memory: goal and forecasts; owner entry | 29 | 146 | 146 | 300 | 0 |
| lead | outcomes | work memory: forecasts, results by template, the owner's edits | 29 | 297 | 356 | 700 | 0 |
| lead | pipeline | pipeline table | 29 | 45 | 81 | 1800 | 0 |
| lead | product_index | product registry, one line each | 29 | 413 | 413 | 400 | 0 |
| lead | skills | skill folders: descriptions first, the body once loaded | 29 | 45 | 132 | 500 | 0 |
| lead | system | agent registry: lead v1 | 29 | 556 | 556 | 1500 | 0 |
| lead | task | the event that started this run | 29 | 35 | 91 | 500 | 0 |
| outreach | offer | live product entry | 10 | 201 | 316 | 1300 | 0 |
| outreach | prospect_card | prospect memory and the pipeline row of this company only | 6 | 113 | 128 | 450 | 0 |
| outreach | rules | owner registry, rules in this agent's scope | 10 | 325 | 352 | 900 | 0 |
| outreach | system | agent registry: outreach v1 | 10 | 537 | 537 | 1500 | 0 |
| outreach | task | the event that started this run | 10 | 36 | 43 | 400 | 0 |
| outreach | templates | template registry, approved entries for this product | 10 | 294 | 315 | 900 | 0 |
| outreach | voice | owner entry (voice) and business memory (lessons) | 10 | 128 | 128 | 450 | 0 |
| pilot | offer | live product entry | 4 | 153 | 153 | 900 | 0 |
| pilot | pilot | pipeline row and delivery channel state of this order | 3 | 64 | 65 | 400 | 0 |
| pilot | prospect_card | prospect memory and the pipeline row of this company only | 4 | 198 | 199 | 500 | 0 |
| pilot | rules | owner registry, rules in this agent's scope | 4 | 377 | 377 | 900 | 0 |
| pilot | system | agent registry: pilot v1 | 4 | 541 | 541 | 1500 | 0 |
| pilot | task | the event that started this run | 4 | 52 | 89 | 700 | 0 |
| pilot | voice | owner entry (voice) and business memory (lessons) | 4 | 128 | 128 | 450 | 0 |
| research | observations | results of this run's earlier actions | 7 | 133 | 152 | 700 | 0 |
| research | product_index | product registry, one line each | 14 | 413 | 413 | 500 | 0 |
| research | system | agent registry: research v1 | 14 | 397 | 397 | 1500 | 0 |
| research | task | the event that started this run | 14 | 35 | 35 | 300 | 0 |
