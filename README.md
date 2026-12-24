# The operator agent

A team of six AI agents that sells two services of a small software business for a month: it researches companies, writes to them, answers, books calls and places pilots. The owner sets the rules and approves what matters. Everything is a simulation: the business, the companies and the people are invented, and no mail leaves your machine.

Python 3.10 or newer, no agent framework, one SQLite file.

**What this copy shows and doesn't.** There was no model key where this was built, so a script (`opagent/standin.py`) stands in for the model in every run reported here. The results are about the system around a model. Read `CLAIMS.md` before you trust a number.

## Start it

```bash
python3 -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python3 -m opagent check                          # every registry entry fits its schema, every quote is in its file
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

`--provider openai` takes any endpoint that speaks that API. The models are named in `registry/models/models.yaml` (a small one for four agents, a middle one for two), and the month projects to about $1. Each agent has a daily limit in dollars. We haven't run a month this way.

## Tests and evals

```bash
python3 -m pytest -q                       # about two minutes
python3 -m evals.run                       # three versions, nine fixes off one at a time, 52 rule cases; about three minutes
python3 -m evals.measure --only kill       # also: crash, generalist, screen
```

`evals/results/SUMMARY.md` has the results. `evals.measure --only crash --every 1` kills the process at every place it can and takes 10 to 20 minutes.

## Change what it sells

- **A product:** copy a file in `registry/products/`. Prices, claims, limits and the delivery channel all live there. A claim must quote the evidence file behind it.
- **A rule:** add it to `registry/owners/owner.yaml` and name one of the checks in `opagent/policy.py`.
- **An agent:** add a file to `registry/agents/`.

Edit files before a run starts. While it runs, use `change`. `check` validates a whole folder.

## The Sim Hours market week

The program serves the operator contract over MCP and calls the market's services over MCP. The front door follows the course team's guide, "Operator contract v1". The guide doesn't give the events' payloads or the world's tools, so those are still blank in `contract/operator_contract.yaml`.

1. Register an endpoint on Sim Hours with the contract `operator@1.0.0` and the transport Relay. Put the key and address it shows once in `.env` as `SIMHOURS_RELAY_KEY` and `SIMHOURS_RELAY_URL`; on Windows `save-key.ps1` asks for both and writes them there.
2. Run `python3 -m opagent live --learn --dir runs/learn` and press Check health, then Check contract. `runs/learn/learned.jsonl` then holds what they sent, without secrets. A practice run also lists the market's tools there. Fill in the contract file from it. Every `null` has to go; write `""` where they have no such thing.
3. Write the market's brief as an owner entry and a product entry in a folder of your own, with ours as a pattern.
4. `python3 -m opagent live --check` lists what is still missing.
5. `python3 -m opagent live --registry my-market --provider anthropic --dir runs/market`. Every session needs a new `--dir`.

## Where things are

| | |
|---|---|
| `ARCHITECTURE.md`, `CONTEXT.md`, `AUTONOMY.md` | how it works, what each agent sees, what it may do |
| `TRADEOFFS.md` | the decisions, the options, the costs and the evidence |
| `RESULTS.md`, `FAILURES.md`, `CLAIMS.md` | what happened, what broke, what is backed and what isn't |
| `OFFER.md`, `RULES.md` | written from the registry: what is sold and under which rules |
| `opagent/` | the program |
| `registry/` | agents, products, owner, skills, models, and a schema for each |
| `market/` | the simulated market: 32 companies, the owner's script |
| `memory/`, `traces/` | from the submitted run |
| `evals/`, `tests/` | cases, results, tests |
| `interim/` | the world and five scenarios admitted in Sim Hours (`simhours/`), and our own six failures |
| `evidence/` | the Week 2 files that the product claims quote |

## Credit

`evidence/week2/` is copied unchanged from our Week 2 delivery harness, and the order contract in `opagent/ports.py` is the one that harness speaks. The code in `opagent/`, `market/` and `evals/` was written for this week, with an AI coding assistant. Libraries: PyYAML, jsonschema, pytest. 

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
