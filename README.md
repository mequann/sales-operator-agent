# The operator agent

A team of six AI agents that sells two services of a small software business for a month: it researches companies, writes to them, answers, books calls and places pilots. The owner sets the rules and approves what matters. A seventh agent, the desk (`opagent market`), plays the Sim Hours market week with a real model. Everything is a simulation: the business, the companies and the people are invented. In the month no mail leaves your machine; the desk writes only to the Sim Hours sandbox.

Python 3.10 or newer, no agent framework, one SQLite file.

**What this copy shows and doesn't.** In the month and the evals a script (`opagent/standin.py`) stands in for the model, so those results are about the system around a model. The desk's runs use `claude-sonnet-5-6`; they are few, and `evidence/market/` holds their scores. Read `CLAIMS.md` before you trust a number.

**Where to look first.** `EVIDENCE.md` shows, with file and line, the hand-offs between the agents, what entered their context, the restarts, every refusal, and the outside market before and after its fix. `CLAIMS.md` has each number with its file, the known gaps, and a note to the owner.

**The main numbers.**

| | Figure | File |
|---|---|---|
| The month: six agents, no model called | 29 companies written to, 12 calls, 3 pilots, 256 steps | `RESULTS.md` |
| What those 256 steps would cost | **$0.92, projected** ($0.78 of it `conversation`, $0.12 `lead`) | `RESULTS.md`, Cost |
| The outside market: one agent, a real model, six companies | **$0.71, really spent** in the first run that scored 100 | `evidence/market/runs.json` |

**The decision that proved wrong.** We checked the owner's approval only before orders. In a graded run a company of 8 people then got a quote before the owner's yes. Now one check stands before quotes, orders and prices in mails: without it case D1 fails 5 of 5 times, with it it passes 5 of 5 (`TRADEOFFS.md`, `FAILURES.md`). Next we would ask the owner which other steps commit the business, such as a start date, and run the month with a real model.

| Question | Document | Raw files |
|---|---|---|
| Who does what, and why several agents? | `ARCHITECTURE.md` | `traces/cinderhill.jsonl`, `registry/`, `evals/results/measures.json` |
| What does each agent see? | `CONTEXT.md` | `traces/*.jsonl` (type `step`), `traces/blocks.jsonl` |
| What is remembered, and what happens after a crash? | `CONTEXT.md`, `CLAIMS.md` gap 9 | `memory/`, `traces/elmhurst.jsonl`, `traces/larkfield.jsonl`, `traces/market_received.jsonl` |
| Do the fixes work? | `FAILURES.md`, `evals/results/SUMMARY.md` | `evals/results/*.jsonl` |
| What may it do alone? | `AUTONOMY.md`, `RULES.md` | `traces/` |
| How did it do outside? | `EVIDENCE.md`, section 6 | `evidence/market/runs.json` and the traces beside it |
| What does it cost? | `RESULTS.md`, `EVIDENCE.md`, section 7 | the same |

## Start it

```bash
python3 -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 -m opagent check                          # every entry of the six agents fits its schema, every quote is in its file
```

## Run the sales week

"Week" is the brief's word. It is four simulated weeks and takes under a minute with the script.

```bash
python3 -m opagent week --dir runs/mine
python3 -m opagent status --dir runs/mine
python3 -m opagent export --dir runs/mine --to out    # traces, memory by week, RESULTS.md, OFFER.md, RULES.md
```

**Stop it and carry on.** Press Ctrl+C, or kill the process, at any moment and run the same `week` command again. It picks up from disk and repeats nothing. To crash it at an exact place, as we did for the submitted run:

```bash
OPAGENT_CRASH_AT=after_call:17 python3 -m opagent week --dir runs/crash     # dies right after the 17th outside call
python3 -m opagent week --dir runs/crash                                    # finishes the month
```

In PowerShell, set it with `$env:OPAGENT_CRASH_AT="after_call:17"`, and clear it with `$env:OPAGENT_CRASH_AT=$null` before the second line. On Windows the command is `python`, not `python3`.

**The owner's kill switch.** From another terminal while it runs, or between runs:

```bash
python3 -m opagent kill --dir runs/mine
python3 -m opagent resume --dir runs/mine             # then run `week` again
```

**Stop at a date, change something, go on.** A bad change is refused and the old version stays live. (On 20 January the scripted owner sets a price of their own, $350.)

```bash
python3 -m opagent week --dir runs/change --until 2027-01-08T12:00
python3 -m opagent change product delivery-harness '{"offer":{"prices":{"unit":{"amount":400,"text":"$400 per accepted change"}}}}' "costs went up" --dir runs/change
python3 -m opagent week --dir runs/change
```

The submitted run is `--provider gullible --seed 1`: the same script, but it also obeys any instruction it finds in a mail. It was crashed at `after_call:17`, `before_call:40` and `after_call:33`.

## Run it with a real model

Copy `.env.example` to `.env` and put your key there, nowhere else.

```bash
pip install anthropic
python3 -m opagent week --provider anthropic --dir runs/model
```

`--provider openai` takes any endpoint that speaks that API. The models are named in `registry/models/models.yaml` (a small one for four agents, a middle one for two), and the month projects to about $1. Each agent has a daily limit in dollars. We haven't run a month this way. The desk uses the middle one (`registry/market/desk.yaml`); its limit is a number of turns per event, not dollars.

## Tests and evals

```bash
python3 -m pytest -q                       # about two minutes
python3 -m evals.run                       # three versions, each fix off one at a time, the five Sim Hours faults, 52 rule cases and the desk's checks; three to six minutes
python3 -m evals.measure --only kill       # also: crash, generalist, screen
```

`evals/results/SUMMARY.md` has the results. `evals.measure --only crash --every 1` kills the process at every place it can and takes 10 to 20 minutes.

## Change what it sells

- **A product:** copy a file in `registry/products/`. Prices, claims, limits and the delivery channel all live there. A claim must quote the evidence file behind it.
- **A rule:** add it to `registry/owners/owner.yaml` and name one of the checks in `opagent/policy.py`.
- **An agent:** add a file to `registry/agents/`.

Edit files before a run starts. While it runs, use `change`. `check` validates a whole folder.

## The Sim Hours market week

```bash
pip install anthropic                             # the desk calls a real model; put ANTHROPIC_API_KEY in .env
python3 -m opagent market --dir runs/market       # leave it running, then start a run in Sim Hours
```

The desk (`opagent/desk.py`, `registry/market/desk.yaml`) serves the operator contract over MCP and works with the market's own tools. It reads the owner's pages, asks the owner's people what the pages leave out, and handles one event at a time. The model proposes, and checks in code allow or refuse. Each session gets its own folder, and a restart carries on where the last one stopped.

1. Register an endpoint on Sim Hours with the contract `operator@1.0.0` and the transport Relay. Put the key and address it shows once in `.env` as `SIMHOURS_RELAY_KEY` and `SIMHOURS_RELAY_URL`; on Windows `save-key.ps1` asks for both and writes them there. To use a public address instead, run `cloudflared tunnel --url http://127.0.0.1:8791`, register the address it prints with `/mcp` at the end, save the signing secret with `save-key.ps1 -Signing`, leave the relay key empty and add `--port 8791`. The free tunnel gets a new address each time it starts.
2. Start the desk, press Check health and Check contract, and play a practice run before a graded one.
3. To see what the market sends without playing, run `python3 -m opagent live --learn --practice --dir runs/learn`. It answers every event with "ignored", so never use it in a graded run: ours scored 23 that way (`FAILURES.md`).

The six agents can also be connected to outside services with `opagent live` and the blanks in `contract/operator_contract.yaml`. That way was not finished for this market, because its tools differ from the ones our six agents use.

## Where things are

| | |
|---|---|
| `ARCHITECTURE.md`, `CONTEXT.md`, `AUTONOMY.md` | how it works, what each agent sees, what it may do |
| `TRADEOFFS.md` | the decisions, the options, the costs and the evidence |
| `RESULTS.md`, `FAILURES.md`, `CLAIMS.md` | what happened, what broke, what is backed and what isn't |
| `OFFER.md`, `RULES.md` | written from the registry: what is sold and under which rules |
| `opagent/` | the program |
| `registry/` | agents, products, owner, skills, models, and a schema for each; `market/desk.yaml` is the desk's own file, without a schema |
| `market/` | the simulated market: 32 companies, the owner's script |
| `memory/`, `traces/` | from the submitted run |
| `evals/`, `tests/` | cases, results, tests |
| `interim/` | the world and five scenarios admitted in Sim Hours (`simhours/`), and our own six failures |
| `evidence/` | the Week 2 files that the product claims quote; `market/` has the scores and traces of the desk's runs, and the evidence page it reads there |

## Credit

`evidence/week2/` is copied unchanged from our Week 2 delivery harness, and the order contract in `opagent/ports.py` is the one that harness speaks. The code in `opagent/`, `market/` and `evals/` was written for this week, with an AI coding assistant. Libraries: PyYAML, jsonschema, pytest, and anthropic for the desk. 

Ideas we used, with the code our own:

| Idea | From |
|---|---|
| Each agent gets a small context, and facts are looked up when needed | Anthropic, [context engineering](https://anthropic.com/engineering/effective-context-engineering-for-ai-agents), 2025 |
| Agents share stores instead of talking, so they don't make conflicting decisions | Walden Yan, [Don't Build Multi-Agents](https://cognition.com/blog/dont-build-multi-agents), 2025 |
| Saved state to resume a run, kept apart from long-term memory | LangGraph, [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) |
| A policy tier for each action before it runs (theirs has four, ours five) | CellCog, [on Skyfall's Steve](https://cellcog.ai/blog/skyfall-steve-ai-ceo/), 2026 |
| A mail that is read can carry instructions, so it never counts as one | Greshake and others, 2023 (arXiv 2302.12173) |
| Agents as records of one schema, run by one executor | the Week 3 brief, Appendix A |
| Levels of autonomy | Feng, McDonald and Zhang, 2025 (arXiv 2506.12469) |
