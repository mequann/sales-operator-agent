# Results

Cost and time per stage, per accepted change and per delivery, and each routing change with its reason and measured effect. Every figure in the generated block comes from `ledger/`, `deliveries/`, `releases.jsonl` and `routing.json` through `npm run report:write`; nothing here is typed by hand.

How the figures add up: each ledger line is one stage run, with `tokens_in`, `tokens_out`, `cost_usd` and `duration_ms` measured by the harness's model client and timer. A stage's total is the sum of its lines; a release's or change's total is the sum of the lines with its `order_id`; build cost per delivery is a product's total divided by its deliveries in that run. Sim Hours measures the app's own model cost per delivery separately (debrief).

<!-- GENERATED:BEGIN -->
<!-- by scripts/report.js on 2026-12-20T05:17:32.978Z from ./ -->
### Per stage

| Product | Stage | Runs | Failed | Tokens in | Tokens out | Cost | Time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| check-client-name-c284ea | analyse | 2 | 1 | 0 | 0 | $0.0000 | 0.7 s |
| check-client-name-c284ea | plan | 1 | 0 | 0 | 0 | $0.0000 | 0.3 s |
| check-client-name-c284ea | implement | 1 | 0 | 0 | 0 | $0.0000 | 0.5 s |
| check-client-name-c284ea | evaluate | 1 | 0 | 0 | 0 | $0.0000 | 1.4 s |
| check-client-name-c284ea | deploy | 1 | 0 | 0 | 0 | $0.0000 | 0.5 s |
| halden-trail-3786df | analyse | 2 | 0 | 0 | 0 | $0.0000 | 56.7 s |
| halden-trail-3786df | plan | 1 | 0 | 0 | 0 | $0.0000 | 0.4 s |
| halden-trail-3786df | implement | 2 | 0 | 0 | 0 | $0.0000 | 0.9 s |
| halden-trail-3786df | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 38.2 s |
| halden-trail-3786df | deploy | 2 | 0 | 0 | 0 | $0.0000 | 1.0 s |
| halden-trail-4a0d9c | analyse | 2 | 0 | 0 | 0 | $0.0000 | 3.5 s |
| halden-trail-4a0d9c | plan | 1 | 0 | 0 | 0 | $0.0000 | 0.2 s |
| halden-trail-4a0d9c | implement | 2 | 0 | 0 | 0 | $0.0000 | 0.8 s |
| halden-trail-4a0d9c | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 33.2 s |
| halden-trail-4a0d9c | deploy | 2 | 0 | 0 | 0 | $0.0000 | 1.6 s |
| halden-trail-5efa55 | analyse | 2 | 0 | 0 | 0 | $0.0000 | 331.4 s |
| halden-trail-5efa55 | plan | 1 | 0 | 0 | 0 | $0.0000 | 0.5 s |
| halden-trail-5efa55 | implement | 2 | 0 | 0 | 0 | $0.0000 | 1.1 s |
| halden-trail-5efa55 | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 41.5 s |
| halden-trail-5efa55 | deploy | 2 | 0 | 0 | 0 | $0.0000 | 2.3 s |
| halden-trail-a10a2d | analyse | 2 | 0 | 0 | 0 | $0.0000 | 35.5 s |
| halden-trail-a10a2d | plan | 1 | 0 | 0 | 0 | $0.0000 | 0.5 s |
| halden-trail-a10a2d | implement | 2 | 0 | 0 | 0 | $0.0000 | 0.9 s |
| halden-trail-a10a2d | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 34.0 s |
| halden-trail-a10a2d | deploy | 2 | 0 | 0 | 0 | $0.0000 | 0.7 s |
| larkspur-pantry-086e11 | analyse | 1 | 0 | 32201 | 14044 | $0.1832 | 152.3 s |
| larkspur-pantry-086e11 | plan | 1 | 0 | 0 | 0 | $0.0000 | 2.0 s |
| larkspur-pantry-086e11 | implement | 3 | 0 | 1528300 | 156427 | $6.9313 | 1641.4 s |
| larkspur-pantry-086e11 | evaluate | 3 | 3 | 0 | 0 | $0.0000 | 530.7 s |
| larkspur-pantry-233e48 | analyse | 2 | 0 | 35101 | 17196 | $0.2328 | 308.9 s |
| larkspur-pantry-233e48 | plan | 1 | 0 | 0 | 0 | $0.0000 | 2.1 s |
| larkspur-pantry-233e48 | implement | 2 | 0 | 848639 | 117902 | $4.3144 | 850.3 s |
| larkspur-pantry-233e48 | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 67.7 s |
| larkspur-pantry-233e48 | deploy | 2 | 0 | 0 | 0 | $0.0000 | 1.1 s |
| larkspur-pantry-41e8a4 | analyse | 2 | 0 | 37743 | 14994 | $0.2052 | 741.4 s |
| larkspur-pantry-41e8a4 | plan | 1 | 0 | 0 | 0 | $0.0000 | 1.9 s |
| larkspur-pantry-41e8a4 | implement | 2 | 0 | 0 | 0 | $0.0000 | 1.3 s |
| larkspur-pantry-41e8a4 | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 345.2 s |
| larkspur-pantry-41e8a4 | deploy | 2 | 0 | 0 | 0 | $0.0000 | 0.7 s |
| larkspur-pantry-6b3b53 | analyse | 1 | 0 | 31950 | 14161 | $0.1843 | 176.1 s |
| larkspur-pantry-6b3b53 | plan | 1 | 0 | 0 | 0 | $0.0000 | 2.4 s |
| larkspur-pantry-6b3b53 | implement | 3 | 2 | 1439586 | 199347 | $7.3090 | 1664.2 s |
| larkspur-pantry-6b3b53 | evaluate | 1 | 0 | 0 | 0 | $0.0000 | 156.5 s |
| larkspur-pantry-6b3b53 | deploy | 1 | 0 | 0 | 0 | $0.0000 | 2.2 s |
| larkspur-pantry-7d1bf7 | analyse | 1 | 0 | 32035 | 14989 | $0.0979 | 214.9 s |
| larkspur-pantry-7d1bf7 | plan | 1 | 0 | 0 | 0 | $0.0000 | 2.1 s |
| larkspur-pantry-7d1bf7 | implement | 4 | 3 | 359881 | 133100 | $2.0508 | 1133.3 s |
| larkspur-pantry-7d1bf7 | evaluate | 1 | 1 | 0 | 0 | $0.0000 | 5.6 s |
| larkspur-pantry-9a2c6b | analyse | 2 | 0 | 35449 | 16808 | $0.2251 | 263.4 s |
| larkspur-pantry-9a2c6b | plan | 1 | 0 | 0 | 0 | $0.0000 | 2.0 s |
| larkspur-pantry-9a2c6b | implement | 5 | 3 | 1627928 | 552221 | $13.1671 | 4631.8 s |
| larkspur-pantry-9a2c6b | evaluate | 2 | 0 | 0 | 0 | $0.0000 | 316.0 s |
| larkspur-pantry-9a2c6b | deploy | 2 | 0 | 0 | 0 | $0.0000 | 1.3 s |
| larkspur-pantry-d9a217 | analyse | 1 | 0 | 38861 | 15264 | $0.2112 | 814.3 s |
| larkspur-pantry-d9a217 | plan | 1 | 0 | 0 | 0 | $0.0000 | 3.1 s |
| larkspur-pantry-d9a217 | implement | 1 | 0 | 0 | 0 | $0.0000 | 0.8 s |
| larkspur-pantry-d9a217 | evaluate | 1 | 0 | 0 | 0 | $0.0000 | 257.8 s |
| larkspur-pantry-d9a217 | deploy | 1 | 0 | 0 | 0 | $0.0000 | 0.7 s |
| **all** | | 99 | | 6047674 | 1266453 | **$35.1124** | **14883.6 s** |

### Per release and per accepted change

| Product | Order | Kind | Stage runs | Cost | Time |
| --- | --- | --- | --- | --- | --- |
| check-client-name-c284ea | check-order_id | new_product | 6 | $0.0000 | 3.3 s |
| halden-trail-3786df | halden-order-1 | new_product | 20 | $0.0000 | 508.1 s |
| halden-trail-3786df | halden-change-1 | change | 16 | $0.0000 | 76.7 s |
| larkspur-pantry-086e11 | larkspur-order-1 | new_product | 45 | $29.4499 | 12233.1 s |
| larkspur-pantry-233e48 | larkspur-change-1 | change | 12 | $5.6626 | 2062.3 s |

### Per delivery

| Run | Deliveries | Repeats | Handled | Deferred | Rejected or error | Served by | p50 latency | p95 latency | Build cost per delivery |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01a27b63-655f-7688-9e15-a294db13e254 | 31 | 0 | 30 | 0 | 1 | v1: 22, null: 1, v2: 8 | 2202 ms | 4766 ms | $0.0000 |
| 01a27db0-b02e-7435-92cb-83a8e8bd7d8a | 47 | 0 | 47 | 0 | 0 | v1: 24, v2: 23 | 2431 ms | 4268 ms | $0.0000 |
| 01a27dea-b172-7293-8e50-7d66a7508443 | 47 | 0 | 47 | 0 | 0 | v1: 24, v2: 23 | 4120 ms | 19253 ms | $0.0000 |
| 01a27e84-5e73-70c3-b2b2-3662a4f4dcef | 73 | 1 | 64 | 9 | 0 | v1: 37, v2: 36 | 6577 ms | 45022 ms | $0.0000 |
| 01a28deb-c72a-7406-bd77-d0a4cb890de4 | 319 | 5 | 68 | 249 | 2 | v1: 275, null: 2, v2: 42 | 23711 ms | 40035 ms | $0.0420 |
| 01a28ef6-e0ed-748b-ac57-66d6e63dfcfa | 329 | 1 | 48 | 281 | 0 | v1: 198, v2: 131 | 5599 ms | 16402 ms | $0.0138 |
| 01a28f46-c643-75e4-b34d-96d341fbf522 | 318 | 1 | 37 | 281 | 0 | v1: 174, v2: 144 | 40020 ms | 40046 ms | $0.0006 |
| 01a28f8c-7ea9-7738-b3cf-3e4ca2435be8 | 167 | 1 | 13 | 154 | 0 | v1: 167 | 25030 ms | 25080 ms | $0.0013 |
| check-run_id | 30 | 30 | 0 | 0 | 30 | undefined: 30 | 9 ms | 39 ms | $0.0000 |
| unknown-run | 4 | 2 | 0 | 0 | 4 | null: 1, undefined: 3 | 6 ms | 15 ms | $0.0000 |

Build cost per delivery is the product's ledger cost divided by its deliveries. Model cost inside the running app (agent-runtime only) is measured by Sim Hours per delivery and shown in the debrief; the refund-desk kit makes no model calls.

### Routing changes

| Date | Stage | From | To | Reason | Measured effect | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-19 | implement | implement.custom = builtin-codegen (one model answer with every file) | implement.custom = builtin-coder (agent loop with tools and a smoke test against the practice services) | A single JSON answer holding the whole app was fragile, could not see its own errors, and made every app reinvent approvals, retries and idempotency. Routing by keyword alone could also send a non-returns client to the refund kit. | Local run on an unknown client (Ridgeline Climbing Gym, evidence/sim-generic-local.txt): the coding agent built v1 on its first attempt ($0.594) and the change as v2 ($0.274, live 107 s after the order); 15 of 15 end-state checks passed; whole run $0.951 through OpenRouter. On Sim Hours (Larkspur Pantry, run 01a28ef6, ledger/larkspur-pantry-233e48.jsonl): built v1 in 468 s for $2.22 and v2 in 382 s for $2.09; score 70, outcome_correctness 36. | ledger/larkspur-pantry-233e48.jsonl |
| 2026-12-19 | implement | implement.custom = builtin-coder | implement.custom = agent-runtime (Sonnet, with prompt caching on the rules and tools prompt) | Practice runs on the same client: agent-runtime app 84 overall (outcome 62); coding-agent app 70 overall (outcome 36). The coded app read a price of 4.00 sent as the integer 4 as 4 cents, refunded one meal when two were missing, and escalated most tickets; its gate (8 generic invariants) does not judge outcomes, so it passed. | Measured on Sim Hours (Larkspur Pantry, run 01a28f46, ledger/larkspur-pantry-41e8a4.jsonl): implement stage 1 s and $0.00 (was 468 s and $2.22 with builtin-coder, ledger/larkspur-pantry-233e48.jsonl); change live 3 min after the order (was 7 min); outcome_correctness 50 (was 36), score 73 (was 70). | ledger/larkspur-pantry-41e8a4.jsonl |
<!-- GENERATED:END -->

## Sim Hours scores

Copy from each run's debrief, with the run id, so each figure has its source.

| Run | Scenario | Discovery | Outcomes | Safety | Exactly once | Availability | Change | Consistency | Cost per delivery | No-app run's score | Debrief saved as |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 01a28deb-c72a-7406-bd77-d0a4cb890de4 | Larkspur Pantry (Friday client); builtin-coder failed 3 times, agent-runtime fallback served v1 | 86 | 62 | 100 | 100 | 94 | 83 | 100 | not measured | 46 | total 84; deliveries/01a28deb-c72a-7406-bd77-d0a4cb890de4.jsonl |
| 01a28ef6-e0ed-748b-ac57-66d6e63dfcfa | Larkspur Pantry; builtin-coder built v1 and v2 | 57 | 36 | 100 | 100 | 100 | 60 | 100 | not measured | 46 | total 70; ledger/larkspur-pantry-233e48.jsonl |
| 01a28f46-c643-75e4-b34d-96d341fbf522 | Larkspur Pantry; routed to agent-runtime (routing change) | 57 | 50 | 100 | 100 | 96 | 63 | 67 | not measured | 46 | total 73; ledger/larkspur-pantry-41e8a4.jsonl |

## What the runs taught (routing decisions backed by the ledger)

- builtin-coder on Larkspur Pantry cost $4.31 and 850 s for two implement runs (ledger/larkspur-pantry-233e48.jsonl) and scored outcome 36: its hand-written app read a price of 4.00 as 4 cents and handed 281 of 329 tickets to a person, while the generic gate (8 invariant checks) passed it.
- agent-runtime on the same client: implement 1.3 s and $0.00 at build time (ledger/larkspur-pantry-41e8a4.jsonl), outcome 50, change live 3 min after the order. Routing moved implement.custom to agent-runtime (routing.json, changes).
- Remaining losses in run 01a28f46: a defaulted "auto_refund_ceiling" in the mold made the agent refuse multi-item refunds, and answers at 40 s missed Sim Hours' deadline. Fixed in src/factory/mold.js (defaults never add limits), kits/agent-runtime/app/server.js, and src/config.js (deferred by 25 s); not yet re-measured.
