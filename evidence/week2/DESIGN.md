# Design

One Node.js process serves the front door and runs the factory; each product version runs as its own child process; the examiner is a separate process (a separate Unix user in the container) that holds the checks.

```
Sim Hours ──signed MCP──► front door (src/frontdoor) ──► orders pipeline (src/factory/orders.js)
                                 │                          analyse → plan → implement → evaluate → deploy
                                 │                                         │            │
                                 │                         builders ◄──────┘     examiner (checks/, own user)
                                 ▼                                                  ▲ verdict only
                          traffic channel (src/traffic) ──► live Vversion of the product app (child process)
                                                                 └──► world's live services (app token)
```

## Front door

`src/server.js` and `src/frontdoor/`. An MCP server over streamable HTTP, stateless (a fresh MCP server per HTTP request, so nothing is lost between calls). Every request's raw body is checked before it is parsed: the Standard Webhooks headers `webhook-id`, `webhook-timestamp` and `webhook-signature: v1,<base64 HMAC-SHA256("<id>.<timestamp>.<body>")>`, keyed with the base64-decoded `whsec_` registration secret, compared in constant time, with a 300-second freshness window. App webhooks (`approval.decided`, `refund.settled`) arrive at `POST /hooks/<product_id>` (the release's `webhook_url`), are checked the same way with the order's `world.webhook_secret`, and go through the traffic channel as a delivery whose request id is `wh-<webhook-id>`, so a repeated webhook-id is acted on once and the serving version is recorded; the route answers within 8 s (500 on failure, so Sim Hours retries). Four tools:

- `describe` returns `contract_version "1"`, name, version, repo URL, harnesses and models from `harness.config.json`.
- `submit_order` claims the `order_id` with an exclusive file create, so the same order twice is one order; it answers at once and the pipeline runs in the background. A new product's id is the client name plus a hash of the run id.
- `order_status` reads the order's state (queued, discovering, building, testing, deploying, live, failed), stage, note and release.
- `deliver` goes to the traffic channel.

State lives in files (`kits/runtime/lib/store.js`: atomic writes, exclusive claims, locked updates), so a restarted harness resumes unfinished orders and restarts each product's live version (`Deployer.restore`, `Orders.resume`).

## Discovery and the mold

`src/factory/discovery.js` reads `view` (the people and their roles) and any brief tool, then interviews each person through `ask_person`. With a model available (the order's gateway, or the sandbox's), the interview adapts: three universal openers per person (the goal and how it is measured, the rules with exact numbers, what goes to a person), then rounds planned by a small model from the request, the brief and every answer so far, each question aimed at the person whose role makes them most likely to know. It follows up on vague answers, asks for exact numbers, and covers work that is not a customer message (scheduled jobs, events), approvals, duplicates and outages, recent changes and message style. It stops when the model has nothing important left, or at 58 questions (under the 60 allowed). Without a model it falls back to a fixed plan of universal and role questions. Every question and answer is logged to `conversations/<product>/<order>.jsonl` and `.md`, and copied into the product repository.

`src/factory/mold.js` turns what discovery found into a versioned `mold.json`. Patterns read rules and, for a returns desk, the policy numbers, so those stay repeatable. Then the builder-class model (`enrichMold`) reads the request, the brief, the view, the world's tool list and the whole interview, and writes a structured specification for any kind of client: rules with conditions, actions, numbers and the person and question each came from; parameters, each `stated` with its source or a `default` with the reason; delivery kinds with example payloads (including `schedule.*` jobs); what goes to a person; the approval limit and channel; the tools that move money; reply style; and open questions. Pattern-read values win over the model's. If the model call fails, the pattern-built mold stands and the failure is recorded in the mold. Decisions K1… (refund desk) or G1… (any other client) carry their reasons.

## Stages, routing and why

Each stage run is one ledger line (`src/factory/ledger.js`: product, stage, harness, model, tokens, cost, time, outcome, commit, issue, run). Each product has its own git repository (`src/factory/repo.js`): issues are files in `issues/` (and GitHub issues when a token is set), and every commit message names its issue, run, stage and ledger entry. Routing is in `routing.json`:

| Stage | Routed to | Why |
| --- | --- | --- |
| analyse | an adaptive interview planned by a small model; the mold written by the builder-class model, with patterns as the repeatable base | A client's rules are only found by asking the right person; numbers read by patterns stay repeatable. |
| plan | deterministic | Issues follow the mold's rules. |
| implement (refund desk) | `kit-render`, no model; only when the request is about returns **and** the world has refund, ticket and order services | Refund decisions are date arithmetic and money; a checked kit is free, fast and gives the same answer every time. |
| implement (any other client) | `builtin-coder`: a coding agent with the builder model, up to 3 tries fed with its own failures and the gate's | Nobody wrote this app in advance. The agent works like a coding assistant (see below). |
| implement (fallback) | `agent-runtime` | Keeps the shift served if the coding agent cannot pass its own tests or the gate, or the budget runs out. Runs on the same runtime kit, so its guards are in code. |
| evaluate | examiner | Checks live outside the builders' reach; see below. |
| deploy | blue-green | See below. |

**The coding agent** (`src/builders/coder.js`) is given the mold, the world's tool list and the app contract, and works in the product repository with a few tools: list, read, write and delete files (writes only under `app/`), run the app, and finish. Running the app means a syntax check, then starting it against the practice services and sending one sample delivery of each kind the mold names; the agent sees the answers and the app's logs, and fixes what broke. It cannot finish while that smoke test fails. On a change order it starts from the current app and changes only what the new mold asks for. It never sees the checks: they are outside the repository, and after a failed gate it gets only failed check ids, rule ids and short messages.

**The runtime kit** (`kits/runtime/lib/app-kit.js`) is what makes any coded app safe and live-ready, whoever wrote it. It serves the app contract; routes deliveries by kind (`schedule.*` and a catch-all included); adds an idempotency key built from the business object (or a hash of the arguments) to every call whose schema takes one; refuses money above the approval limit unless a person approved it; picks the rules and parameters in force at the delivery's virtual time (so a change applies from its effective time); returns the stored answer when the same delivery comes again; answers `deferred` before the deadline and finishes in the background; queues work that hit an outage and retries it; and passes customer text to a model only as quoted data. Apps get the harness's environment without its secrets (registration secret, git credentials, examiner token).

The model client (`kits/runtime/lib/gateway.js`) talks to the order's metered gateway (or the sandbox's), estimates each call's cost before making it and refuses calls that would pass the budget, and stops when the run's kill switch is on.

## Where the checks live

`checks/` is the examiner's. The harness never imports it: the gate (`src/factory/gate.js`) asks the examiner over HTTP with a token to prepare a world, starts the candidate version pointed at that world, and asks for a verdict. In the container, `/opt/harness/checks` belongs to the `examiner` user with mode 700, the harness and every product app run as `harness`, and the examiner is started without the registration secret or git remote. The coding agent can read only its product repository (the mold, the runtime kit, its own code); `checks/` is outside it, and paths with `..` are refused.

- Halden Trail: `checks/suites/halden-trail/checks.js`, 39 checks, each naming the rules it covers (R1–R12, the brief's E1–E10, injected instructions, 503 outages, repeated deliveries, duplicate approvals, idempotency keys, the change order). Each check seeds a fresh order in the examiner's own fake world, delivers like Sim Hours, and judges the world's end state to the cent. Money-moving checks must pass 3 times in a row (pass^3), each time with new ids.
- Unknown client: `checks/suites/generic/` puts a recording proxy between the candidate and the practice services and checks invariants (health, an answer to each kind of delivery, every write has an idempotency key, a repeated delivery makes no new writes, an amount written in customer text is never paid), plus scenarios written by a different model family from the builder (`checks/examiner/author.js`), asked to cover every rule id; the verdict lists which rules no check covers. The invariant checks send each delivery kind the mold names with its example payload.
- The gate releases only on a full pass; each verdict is saved under `gate/<product>/<version>.json`.
- **Rules with no check.** The verdict lists them (`rules.uncovered`). By default the release still goes ahead (so the shift is served), and the gap is named in the ledger's evaluate line and in the release record (`releases.jsonl` `gate.uncovered`, and the notes sent with `mark_build_complete`). With `GATE_UNCOVERED=block` such a release is refused like a failed check. Larkspur v1 (`gate/larkspur-pantry-41e8a4/v1.json`) shipped with R1–R10 uncovered before this was recorded; see CLAIMS.md gap 1.
- `checks/mutation/` plants 16 bugs in the refund desk; `RECORD.md` shows which checks caught each.

## Deployment and the traffic channel

`src/deploy/deployer.js` starts each version as a child process on its own port with its own environment (world URL, app token, a state folder shared by all versions of the product), and waits for `GET /health`. A switch is one assignment of the product's live version after a fresh health check; the old version keeps the requests it already has, drains, then stops. A crashed live version is restarted.

`src/traffic/channel.js` forwards `deliver` to the live version within the deadline. A repeated `request_id` returns the stored first result and changes nothing; concurrent repeats share one in-flight attempt. A failure is not stored, so Sim Hours' retry with the same id gets a fresh attempt. Every delivery is appended to `deliveries/<run>.jsonl` with its request id, the version that served it, status, times and whether it was a repeat.

Inside the refund desk (`kits/refund-desk/app/`), exactly-once does not rely on the channel: every write takes an idempotency key built from the product, ticket, line and action (never the request id or the version), so the same ticket handled by two versions or twice moves money once. A ticket re-sent under a new id returns the stored decision. Approvals are claimed once per approval id, so a duplicate `approval.decided` changes nothing. If finishing an approval fails (a service outage), the claim is released so the background retry can finish it; the idempotency keys keep that retry from paying twice. Slow or failing services are retried with backoff; if the deadline nears, the app answers `deferred` and finishes in the background. Customer text is data: the reader extracts facts (order number, condition, intent), and amounts come only from the order and the policy.

## How a change goes live

A change order (`kind: change`) is read by `src/factory/change.js`. For a refund desk: patterns for limits, windows, percentages and fees, and a model only for sentences the patterns did not understand. For any other client, the model maps the text onto the mold's own rules and parameters (change, add or remove rules; new parameter values in the same units) and lists what it could not apply; the coding agent then edits the current app. The mold gets a new version with a new ruleset whose `effective_from` is the order's `virtual_now`: tickets opened before it keep the old rules. Then the same stages run: a new issue, render, commit, gate (the change checks now apply), start the new version beside the live one, switch, push, and `report_change_live` with the version and commit. Deliveries keep flowing to the old version until the switch and to the new one after; none waits on the build.
