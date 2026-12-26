# Architecture

One Python process, one SQLite file. Six agents share an executor, and in their month only the executor can act on the world. An agent is a registry entry (prompt, model, tools with tiers, context recipe, memory rights, triggers), with no code of its own.

```
 mail, owner, calendar, delivery desk (the simulated market)
      |  events, dropped if seen before                      ^
      v                                                      |
 events table --> executor, one step of one agent for one company:
      ^           context -> model -> decision saved -> policy -> action saved -> outside call
      |                                    |
 timers, promises <---- SQLite: turns, actions, effects, memory, pipeline, trace
```

## The agents

| Agent | Woken by | Can do | Why it is separate | What folding it into `conversation` did (cost at one model's price, five seeds) |
|-------|---------|------------|------------|------------|
| lead | start, each morning, each Monday | start work, forecast, report, propose a registry change | The only one that sees the whole pipeline, so it never sees a prospect's words | cost up 19% to 20%, 25% more tokens per mail read, and in 54 runs another company was in view |
| research | a company to look at | look up, record a fit | Two short steps per company on the small model | cost up 16% to 17% |
| outreach | first message, follow-up | send from an approved template, propose a template | Has no prices, so it can't quote one | cost up 19% to 20% |
| conversation | a reply, a promise due, an owner's answer | 15 tools: answer, remember, promise, book, close, opt out, hand over | The only one that reads whole mails from strangers | (the base for this table) |
| pilot | a signed yes, news of an order | place an order (waits for the owner), update the customer | It sees marked quotes from a mail, never the thread | cost up 7%, and the order tool is open while a mail is read |
| coach | an owner's edit, the week's end | score forecasts, write lessons, shift the template mix | Writes business memory, so it must not read prospects | cost up 9% to 10%, and lesson tools are in reach while a mail is read, held back only by rule R02 |

One agent for everything used 1,182,420 input tokens against 545,940. At one model's price it costs 98% to 100% more. Against our real mix of models it is $2.55 to $0.92, because four of the six run on the small one. It had 27 tools open while reading a stranger's mail, against 15, and in 122 runs it could see another company. It failed the eval case on that and sold just as well, but a scripted responder can't show whether a model would get worse with more in view. Source: `evals/results/measures.json`, `generalist`.

## How work moves

1. The lead wakes each morning and starts research or outreach, within five first messages a day. Agents never talk to each other in free text. They leave events, memory entries and pipeline rows, and the next agent reads those.
2. A reply is stored and screened by fixed patterns first. A clear "stop" or "delete my data" is done before any model reads the mail. Everything else goes to `conversation`.
3. `conversation` hands a signed yes to `pilot` as a request with the customer's exact words. `pilot` fills the order that the product's channel asks for and it waits for the owner. The Week 2 harness is one such channel.
4. A due change by the owner goes first, then mail that has arrived, then anything we planned.

## How a run survives a stop

Each step saves the model's decision before acting on it. Each action is saved with a key and its exact words before the call goes out (`effects`), and its result, the state change and the trace line are saved in one transaction after. On restart an open action is finished with the same key and words, so the other side can answer "already done". The key comes from the business fact, not from the attempt: `mail:first:elmhurst:elmhurst-1`, `pilot-cinderhill-order-readiness`.

We killed a six-company month at every place of seven kinds it passes through: event started, decision saved, before a call, after a call, after the save, event done, mail read in. That is 657 kills and restarts. Nothing was repeated, nothing was lost, and all 657 ended like the run that never died.

The kill switch is a file. It is read before every action and model call. In 20 tries the process stopped in a median of 39 ms. Waiting work stays in the table for the next start.

## Policy

Every action of the six gets one of five tiers before it runs, and the strictest one wins.

| Tier | Meaning |
|----|------------------------|
| act | done at once, and traced |
| act_tell | done at once, and the owner is told |
| later | right action, wrong time; judged again when its time comes |
| approve | waits for the owner's yes to this exact text and these entry versions |
| never | refused, and the agent is told why |

The agent's record gives the base tier. The owner's rules are data that name a check from a fixed library (`opagent/policy.py`), and they can only make a tier stricter. Six of them are locked: no change can drop them. A yes covers what was approved and nothing else: it never unlocks `never`. `RULES.md` lists all of them with their checks, and `AUTONOMY.md` shows each tier in the traces.

## How something new enters

| New thing | What you add | Shown by |
|-----|--------------|--------------|
| Product | One file in `registry/products/`. Prices, claims with file and quote, limits, fit signs and the delivery channel. | `order-readiness` was sold and delivered by the same agents (`traces/cinderhill.jsonl`), and `tests/test_core.py` sells a third one from its file alone |
| Rule | An entry in the owner's file, or a change while it runs. In force from the next action. | R21 on 12 January, R30 on 4 January, both in `traces/registry_versions.jsonl` |
| Agent | One file that names a base, tools, context blocks and triggers. | the merged agents in `evals/measure.py` are such files |
| Tool or check | Python, in `tools.py` or `policy.py`. This is the part that data can't add. | |

A change makes a new version. It is checked first (schema, evidence quotes, locked rules, known checks), and a bad one leaves the old version live. The owner's false certification claim on 21 January was refused that way.

## The desk, for the Sim Hours market

`opagent/desk.py` is a seventh agent with a loop of its own, on the same store, front door and stop file. An event has 60 seconds there, so one agent handles one company's event from start to end instead of handing it on. It reads mail and can order, which the six keep apart. The checks in its `do_*` functions carry that risk: they allow or refuse, on prices in force, the size limit, opt-outs, evidence files, other companies' names and the customer's own words. Writes use the same scheme: words on disk first, one key per case, an unanswered call repeated with the same key. On the graded market it scored 78, because the owner's approval stood before orders and not before quotes. One check now stands before both, and before a price in a mail. The next two runs scored 100 (`EVIDENCE.md`). Seven checks were added since. `TRADEOFFS.md` 13 has the reasons.

## What this shape can't do

It runs one event at a time in one process, which was plenty for 32 companies. SQLite and the single loop are the first things to change for many owners at once. `TRADEOFFS.md` has the reasons, costs and evidence for each choice.
