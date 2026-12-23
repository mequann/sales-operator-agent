# TRP2 Week 2: verified delivery harness

A delivery harness that implements **Factory contract v1**. Sim Hours (the client) places an order through the front door; the harness asks the client's people questions, writes a mold, builds the app in stages, gates each release on checks the builders cannot read, deploys it blue-green, and serves its live traffic. A change order is built, gated, started beside the live version and switched in while traffic continues.

- How it is put together: [DESIGN.md](DESIGN.md)
- What it claims, the file behind each claim, and its known gaps: [CLAIMS.md](CLAIMS.md)
- Releases and results (generated from the records after real Sim Hours runs): [RELEASES.md](RELEASES.md), [RESULTS.md](RESULTS.md)

## Start it

Needs Node.js 20.12 or newer and git. Settings go in a `.env` file in this folder (copy `.env.example`); it is read at start and never committed.

```bash
npm install
export SIMHOURS_REGISTRATION_SECRET='<the secret Sim Hours shows when you register>'
npm start                     # front door on http://localhost:8080 (MCP at / and /mcp)
```

Useful settings (all optional):

| Variable | What it does |
| --- | --- |
| `PORT` | Port of the front door (default 8080). |
| `SIMHOURS_REGISTRATION_SECRET` | The `whsec_…` secret Sim Hours shows at registration. Every call must carry a valid Standard Webhooks signature (`webhook-id`, `webhook-timestamp`, `webhook-signature`). Without it the front door accepts unsigned calls (local testing only). |
| `PUBLIC_URL` | The harness's public https address (your tunnel). Each release record sends `webhook_url: <PUBLIC_URL>/hooks/<product_id>`, where Sim Hours posts `approval.decided` and `refund.settled`. Without it, approvals never reach the app. |
| `HARNESS_GIT_REMOTE` (or `SIMHOURS_GIT_REMOTE`) | Where each product repository is pushed. Either a URL with `{repo}` in it, for example `https://<user>:<token>@github.com/<user>/{repo}.git`, or a base URL to which `/<product_id>.git` is added. The repositories must exist first, unless `HARNESS_GITHUB_TOKEN` and `HARNESS_GITHUB_OWNER` are set, in which case the harness creates private GitHub repositories and also opens its issues there. |
| `MODEL_ANTHROPIC_BASE_URL`, `MODEL_OPENAI_BASE_URL`, `MODEL_API_KEY`, `MODEL_BUDGET_USD` | A model service for discovery follow-ups and for building an unknown client's app. If the order carries `model_gateway`, that one is used instead. |
| `SIMHOURS_WORKDIR` | Working files (product repositories, app state, logs). Default `./data`. When set, records go to `$SIMHOURS_WORKDIR/records`. |
| `HARNESS_RECORDS_DIR` | Where ledger/, conversations/, deliveries/, gate/ and releases.jsonl are written. Default: this folder, so a local run fills the folders the code submission asks for. |
| `HARNESS_REPO_URL` | The harness repository URL that `describe` reports. |

Kill switch (stops model spending and new stage runs for a run): `node scripts/kill.js <run_id>` or `node scripts/kill.js --all`; `--off` lifts it.

## Expose it over HTTPS and register

Sim Hours needs an https address. Any tunnel or host works; for example, with Cloudflare's free quick tunnel:

```bash
cloudflared tunnel --url http://localhost:8080
```

Then in Sim Hours, under **My agents**, register a **Harness (Factory contract v1)** with the https address the tunnel prints (add `/mcp` if Sim Hours asks for the MCP path; `/` works too). Copy the registration secret it shows once, restart the harness with `SIMHOURS_REGISTRATION_SECRET` set, and run the five-minute **contract check** scenario until it passes. Then start the Halden Trail run, and on Friday the new client's run.

After a run you submit, regenerate the tables:

```bash
npm run report:write          # fills RELEASES.md and RESULTS.md from ledger/, deliveries/ and releases.jsonl
```

## The sandbox image (Final 2)

```bash
docker build --platform linux/amd64 -t trp2-harness .
docker run --init -p 8080:8080 -e SIMHOURS_REGISTRATION_SECRET=... trp2-harness
```

The entrypoint serves the front door on `$PORT`, takes models only from `SIMHOURS_MODEL_OPENAI_BASE_URL`, `SIMHOURS_MODEL_ANTHROPIC_BASE_URL` and `SIMHOURS_MODEL_API_KEY` within `SIMHOURS_BUDGET_USD` (90% for building and apps, 10% for the examiner), pushes product repositories to `SIMHOURS_GIT_REMOTE` and works in `SIMHOURS_WORKDIR`. The examiner runs as its own Unix user and is the only user that can read `/opt/harness/checks`. The image installs nothing at run time; product apps reuse the harness's own packages.

## Check it locally

```bash
npm test          # 103 tests (102 pass; on Windows the remote-push test fails on a path, see evidence/local-tests.txt) (test/*.test.js): policy, reader and replies, the desk against a local world, discovery, mold, change orders, orders, repo, gate, front door over HTTP, traffic channel, deployer, runtime
npm run sim       # plays Sim Hours end to end against a fake Halden Trail world (temp folder, nothing written here)
npm run sim:generic  # an unknown client (Ridgeline Climbing Gym: bookings, a nightly no-show job, a change order) end to end; needs a model
npm run mutation  # plants 16 bugs in the refund desk and records which checks catch them (checks/mutation/RECORD.md)
HARNESS_URL=http://127.0.0.1:8080/mcp HARNESS_SECRET=... npm run sim   # same simulation against a running harness or container
```

The local simulation uses a fake world written from the brief (`sim/`). It is not Sim Hours: the real world's tool names, argument names and payloads may differ, which is why the world client maps names and arguments loosely (`kits/runtime/lib/world.js`).

## Coding harnesses and models registered

Reported by `describe` from `harness.config.json`; routing per stage is in `routing.json`.

| Harness | Kind | Used for |
| --- | --- | --- |
| `kit-render` | deterministic | Refund desks: renders the refund-desk kit from the mold's parameters, only when the request is about returns and the world has refund, ticket and order services. No model. |
| `builtin-coder` | model | Any client the kits do not cover: a coding agent lists, reads and writes files, runs the app against the practice services, reads its logs, fixes, and finishes only when its own smoke test passes. It builds on the runtime kit (`kits/runtime/lib/app-kit.js`), which enforces idempotency keys, the approval limit, virtual-time rules and deadline-safe deferral in code. Up to 3 tries, fed with the gate's failures. |
| `agent-runtime` | model | Default app for non-refund clients since run 01a28f46 (routing.json changes, RESULTS.md), and the fallback: a guarded model loop that answers each delivery from the mold, on the same runtime kit, so its guards are in code. |
| `examiner` | deterministic, plus a model for an unknown client | Separate process that holds the checks and returns verdicts only. |

| Model id | Role |
| --- | --- |
| `deterministic` | analyse, plan, refund decisions, Halden Trail checks |
| `claude-sonnet-5-5` | builder (coding agent), mold writer, change-order reader for non-refund clients |
| `claude-haiku-5-5` | discovery interview planner, reader inside apps (what a customer wants), refund change-order sentences the patterns miss, agent-runtime |
| `gpt-5-mini` | examiner's scenario writer for an unknown client (a different model family from the builder) |

Any model service works: the order's `model_gateway`, the sandbox's `SIMHOURS_MODEL_*`, or `MODEL_OPENAI_BASE_URL` / `MODEL_ANTHROPIC_BASE_URL` with `MODEL_API_KEY` (for example OpenRouter at `https://openrouter.ai/api/v1`). Names are matched to what the service lists, ignoring a `vendor/` prefix and dots against dashes (`claude-haiku-5-5` finds `anthropic/claude-haiku-5.5`). If a named model is not offered, the harness picks the closest one and records the model actually used in the ledger.

## Credits and what is mine

Reused open-source code (installed from npm, not copied in):

- [`@modelcontextprotocol/sdk`](https://github.com/modelcontextprotocol/typescript-sdk) (MIT): MCP server and client, streamable HTTP transport.
- [`zod`](https://github.com/colinhacks/zod) (MIT): required by the MCP SDK.
- The `node:22-bookworm` Docker base image (Node.js, MIT; Debian packages under their own licences).

Published techniques used: HMAC request signing (RFC 2104), blue-green deployment, idempotency keys, mutation testing (DeMillo, Lipton and Sayward 1978), pass^k repeated checks for money-moving behaviour.

Everything else in this folder was written for this assignment: `src/` (front door, orders pipeline, discovery and mold, ledger, repos, gate, deployer, traffic channel, model gateway client), `kits/` (refund-desk and agent-runtime apps, shared runtime), `checks/` (examiner, Halden Trail suite, generic suite, mutation runner), `sim/` (fake world and contract simulation), `test/`, `scripts/`, `docker/` and the documents. It was written with an AI coding assistant; CLAIMS.md says what that means for trusting it.

## Where the records are

| What | Where |
| --- | --- |
| Discovery (every question and answer) | `conversations/<product>/<order>.jsonl` and `.md` |
| Molds (one per released version) | `molds/<product>/<version>.json`, copied from each product repository |
| Product repositories and issues | `github.com/mequannt-products/<product>`, created by the harness's GitHub App (`src/factory/repo.js`) |
| Stage runs (cost, tokens, time, commit, issue, run) | `ledger/<product>.jsonl` |
| Deliveries (request id, serving version, latency) | `deliveries/<run>.jsonl` |
| Releases | `releases.jsonl`, `RELEASES.md` |
| Gate verdicts | `gate/<product>/<version>.json` |
| Figures and routing changes | `RESULTS.md` (generated by `npm run report:write`) |
| Checks | `checks/` in this repository, run by the separate examiner process |
