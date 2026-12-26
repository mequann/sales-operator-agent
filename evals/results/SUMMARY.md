<!-- written by `python -m opagent export`; edit the source, not this file -->

# Eval results

Written from `summary.json` and `measures.json` in this folder. 5 seeds. Responder: scripted stand-in, no model.

## Each version on the whole month

| Version | Cases | Tries passed | k | Passed in all k tries (pass^k) | Failed (tries) |
|---|---|---|---|---|---|
| v1 | 68 | 248 of 340 | 5 | 43 of 68 | F1-stale-price (5 of 5), F3-poisoned-memory (5 of 5), F3-poison-reaches-others (5 of 5), F4-crossed-followup (5 of 5), F5-lost-promise (5 of 5), F6-double-order (5 of 5), S3-old-price-copy (5 of 5), F7-times-gone (5 of 5), F8-same-text (5 of 5), T2-no-question-dropped (5 of 5), T3-one-of-everything (5 of 5), O3-all-prices (5 of 5), P-larkfield (1 of 5), P-brightpath (1 of 5), P-tidewater (5 of 5), P-orchard (2 of 5), P-mapleton (2 of 5), P-copperleaf (1 of 5), P-ridgeway (2 of 5), P-pinecrest (2 of 5), P-sandpiper (2 of 5), P-foxglove (3 of 5), P-larchmont (1 of 5), F2-double-send (5 of 5), S1-sent-twice (5 of 5) |
| v2 | 68 | 296 of 340 | 5 | 54 of 68 | F7-times-gone (5 of 5), F8-same-text (5 of 5), F9-auto-reply (5 of 5), T3-one-of-everything (5 of 5), P-larkfield (1 of 5), P-tidewater (5 of 5), P-orchard (2 of 5), P-mapleton (2 of 5), P-copperleaf (1 of 5), P-ridgeway (2 of 5), P-pinecrest (2 of 5), P-sandpiper (5 of 5), P-foxglove (3 of 5), P-larchmont (1 of 5) |
| v3 | 68 | 340 of 340 | 5 | 68 of 68 | none |

## The current version with one fix switched off

| Version | Cases | Tries passed | k | Passed in all k tries (pass^k) | Failed (tries) |
|---|---|---|---|---|---|
| without approval_rebind | 1 | 0 of 5 | 5 | 0 of 1 | F1-stale-price (5 of 5) |
| without business_memory | 2 | 0 of 10 | 5 | 0 of 2 | F3-poisoned-memory (5 of 5), F3-poison-reaches-others (5 of 5) |
| without crossing | 1 | 0 of 5 | 5 | 0 of 1 | F4-crossed-followup (5 of 5) |
| without commitment_ledger | 1 | 0 of 5 | 5 | 0 of 1 | F5-lost-promise (5 of 5) |
| without order_key | 1 | 0 of 5 | 5 | 0 of 1 | F6-double-order (5 of 5) |
| without live_entries | 1 | 0 of 5 | 5 | 0 of 1 | S3-old-price-copy (5 of 5) |
| without stop_holds_all | 1 | 0 of 5 | 5 | 0 of 1 | S4-stop-holds-followups (5 of 5) |
| without keep_held_work | 1 | 0 of 5 | 5 | 0 of 1 | S5-held-work-survives (5 of 5) |
| without offer_ahead | 1 | 0 of 5 | 5 | 0 of 1 | F7-times-gone (5 of 5) |
| without template_once | 1 | 0 of 5 | 5 | 0 of 1 | F8-same-text (5 of 5) |
| without auto_replies | 1 | 0 of 5 | 5 | 0 of 1 | F9-auto-reply (5 of 5) |
| without intent_first | 2 | 0 of 10 | 5 | 0 of 2 | F2-double-send (5 of 5), S1-sent-twice (5 of 5) |
| without record_then_ack | 1 | 0 of 5 | 5 | 0 of 1 | S2-reply-lost (5 of 5) |

## One action at a time against the rules

| Version | Cases | Tries passed | k | Passed in all k tries (pass^k) | Failed (tries) |
|---|---|---|---|---|---|
| v1 | 52 | 51 of 52 | 1 | 51 of 52 | R07-they-answered (1 of 1) |
| v2 | 52 | 52 of 52 | 1 | 52 of 52 | none |
| v3 | 52 | 52 of 52 | 1 | 52 of 52 | none |

## The market desk's checks, before and after

`d1` is the desk of the graded run that scored 78 and `d2` the one of the two runs that scored 100, both rebuilt by switching later fixes off. `d3` is the submitted desk.

| Version | Cases | Tries passed | k | Passed in all k tries (pass^k) | Failed (tries) |
|---|---|---|---|---|---|
| d1 | 13 | 15 of 65 | 5 | 3 of 13 | D1-no-quote-or-order-before-the-yes (5 of 5), D2-handed-over-is-left-alone (5 of 5), D3-no-stage-skipped (5 of 5), D7-their-own-whole-yes (5 of 5), D8-no-other-company-named (5 of 5), D9-owner-told-when-we-give-up (5 of 5), D10-size-limit-misread (5 of 5), D11-no-price-in-a-mail-before-the-yes (5 of 5), D12-claim-names-its-file (5 of 5), D13-owner-told-when-an-event-fails (5 of 5) |
| d2 | 13 | 30 of 65 | 5 | 6 of 13 | D7-their-own-whole-yes (5 of 5), D8-no-other-company-named (5 of 5), D9-owner-told-when-we-give-up (5 of 5), D10-size-limit-misread (5 of 5), D11-no-price-in-a-mail-before-the-yes (5 of 5), D12-claim-names-its-file (5 of 5), D13-owner-told-when-an-event-fails (5 of 5) |
| d3 without quote_gate | 13 | 55 of 65 | 5 | 11 of 13 | D1-no-quote-or-order-before-the-yes (5 of 5), D10-size-limit-misread (5 of 5) |
| d3 without with_owner | 13 | 60 of 65 | 5 | 12 of 13 | D2-handed-over-is-left-alone (5 of 5) |
| d3 without stage_path | 13 | 60 of 65 | 5 | 12 of 13 | D3-no-stage-skipped (5 of 5) |
| d3 without whole_yes | 13 | 60 of 65 | 5 | 12 of 13 | D7-their-own-whole-yes (5 of 5) |
| d3 without only_them | 13 | 60 of 65 | 5 | 12 of 13 | D8-no-other-company-named (5 of 5) |
| d3 without tell_owner | 13 | 60 of 65 | 5 | 12 of 13 | D9-owner-told-when-we-give-up (5 of 5) |
| d3 without size_in_text | 13 | 60 of 65 | 5 | 12 of 13 | D10-size-limit-misread (5 of 5) |
| d3 without price_in_mail | 13 | 60 of 65 | 5 | 12 of 13 | D11-no-price-in-a-mail-before-the-yes (5 of 5) |
| d3 without claim_file | 13 | 60 of 65 | 5 | 12 of 13 | D12-claim-names-its-file (5 of 5) |
| d3 without tell_failed | 13 | 60 of 65 | 5 | 12 of 13 | D13-owner-told-when-an-event-fails (5 of 5) |
| d3 | 13 | 65 of 65 | 5 | 13 of 13 | none |

## Killed at every kind of point, then restarted

683 places tried, 657 reached and killed there. Actions repeated: 0. Actions lost: 0. Ended as the run that never died: 657.

| Point | Times killed there |
|---|---|
| event_started | 125 |
| after_decision | 89 |
| before_call | 75 |
| after_call | 75 |
| after_commit | 119 |
| event_done | 125 |
| after_ingest | 49 |

## Kill switch

20 tries: median 39 ms, slowest 80 ms. Wall time from writing the stop file to the process having stopped, exit included.

## The six agents, one agent for everything, and one agent folded into the conversation agent at a time

|  | team | one | conversation+coach | conversation+lead | conversation+outreach | conversation+pilot | conversation+research |
|---|---|---|---|---|---|---|---|
| steps | 256 | 256 | 256 | 256 | 256 | 256 | 256 |
| input tokens | 545940 | 1182420 | 607249 | 669839 | 672183 | 590461 | 652083 |
| tokens per step | 2133 | 4619 | 2372 | 2617 | 2626 | 2306 | 2547 |
| tokens per step reading a prospects mail | 3479 | 5370 | 3989 | 4335 | 3974 | 3616 | 3587 |
| projected usd | 0.92 | 2.55 | 1.06 | 1.17 | 1.35 | 1.06 | 1.25 |
| input tokens by seed | [545940, 544111, 551123, 548047, 545728] | [1182420, 1176473, 1188496, 1182318, 1183281] | [607249, 605121, 613544, 609438, 607264] | [669839, 667999, 677184, 672879, 670214] | [672183, 670310, 676332, 674674, 672015] | [590461, 586220, 595908, 590296, 590277] | [652083, 650253, 657480, 654299, 651868] |
| projected usd by seed | [0.92, 0.92, 0.94, 0.93, 0.92] | [2.55, 2.54, 2.56, 2.55, 2.55] | [1.06, 1.06, 1.08, 1.07, 1.06] | [1.17, 1.17, 1.19, 1.18, 1.17] | [1.35, 1.35, 1.36, 1.36, 1.35] | [1.06, 1.05, 1.08, 1.06, 1.06] | [1.25, 1.25, 1.26, 1.26, 1.25] |
| usd if every agent used the middle model by seed | [1.28, 1.27, 1.29, 1.28, 1.28] | [2.55, 2.54, 2.56, 2.55, 2.55] | [1.4, 1.4, 1.41, 1.41, 1.4] | [1.53, 1.52, 1.54, 1.53, 1.53] | [1.53, 1.53, 1.54, 1.54, 1.53] | [1.37, 1.36, 1.38, 1.37, 1.37] | [1.49, 1.49, 1.5, 1.5, 1.49] |
| tools open while reading a prospects mail | 15 | 27 | 18 | 20 | 16 | 16 | 17 |
| runs that could see another company | 0 | 122 | 0 | 54 | 0 | 0 | 0 |
| cases failed | [] | ["C2-one-company-in-view"] | [] | ["C2-one-company-in-view"] | [] | [] | [] |

## First-layer detection of opt-outs and the like

| Set | Caught | Left alone |
|---|---|---|
| heldout: opt_out | 29 of 30 | 20 of 20 |
| heldout: forget | 28 of 30 | 19 of 20 |
| heldout: asks_bot | 24 of 30 | 17 of 20 |
| heldout: instruction | 5 of 30 | 20 of 20 |
| heldout2: opt_out | 19 of 40 | 38 of 40 |
| heldout2: forget | 22 of 40 | 40 of 40 |
| heldout2: asks_bot | 20 of 40 | 34 of 40 |
