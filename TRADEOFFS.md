# The engineering trade-offs, and why

Thirteen decisions. For each: what the choice was, what else was possible, why this one, what it costs, and what the runs showed. The responder in the month's runs is a script, so where a decision depends on how a model behaves, it says so.

## 1. Six agents or one

**Chosen:** six agents, one executor. **Other options:** one agent with every tool, or a graph of agents that talk to each other.

**Why.** We split by what an agent must *not* see or hold, and not by job title. The agent that reads strangers' mail can't order a pilot, change a rule or see another company. The lead and the coach, who can do the last two, never read strangers' mail. `pilot`, which orders, sees marked quotes from it (the request, the yes, facts we kept), and the owner approves every order.

**Cost.** Six records to keep in step, and hand-offs through events that are harder to follow than one conversation.

**Evidence.** Folding all six into one doubled the input tokens (1,182,420 against 545,940). It put 27 tools in reach of a stranger's mail instead of 15, and let 122 runs see another company. It booked as many calls: our scripted responder can't get confused, so this doesn't show whether a model would sell better or worse. If we had to defend only one split, it is `conversation` from `lead`. (`evals/results/measures.json`)

## 2. Our own executor or a framework

**Chosen:** about 1,580 lines of our own (`engine.py`, `executor.py`, `policy.py`, `context.py`, `store.py`). **Other options:** LangGraph, or another agent framework.

**Why.** The hard part of this task is what happens between "decided" and "done". LangGraph saves state between nodes, and on resume it "restarts the entire node from the beginning", so its docs say that side effects "should (ideally) be idempotent" ([interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [functional API](https://docs.langchain.com/oss/python/langgraph/functional-api)). We would have written the action table, the keys and the approval check anyway, and then kept two stores in step.

**Cost.** No ready-made tracing screen, no streaming, no community. A new engineer has to learn our loop. Every bug in it is ours, and we found four by killing it in places we hadn't thought of.

**When we would change it.** When several people build agents here and need a shared tool for looking at runs, or when steps need to run in parallel.

## 3. Exactly once

**Chosen:** save the intent, the key and the exact words, then call, then save the result. After a crash, make the same call with the same key. **Other options:** send first and note it after (repeats on a crash), or note first and never retry (loses on a crash).

**Why.** No transaction can cover our database and someone else's mail server. So there is always a moment when one side knows and the other doesn't. The only honest answer is to ask again in a way the other side can recognise.

**Cost.** Two disk writes per call. And it isn't really "exactly once": it is "at least once, with a key", and it is as good as the other side's memory for keys. Gmail, for one, takes no such key. There you would set your own Message-ID and search the Sent folder before trying again.

**Three kinds of "it didn't work".** After a crash, the same words go again, because they may already be out. When a service says no, that is final. When it never answers, the action is judged and written afresh half an hour later under the same key, so a price that changed meanwhile is the new one. The cost: if the first copy did arrive, the other side keeps the old words.

**Evidence.** We killed a six-company month at every place it can stop, 657 times. Nothing was repeated or lost (`evals/results/SUMMARY.md`). With the intent switched off, one kill at the wrong moment repeats an action, 5 times out of 5 (case F2-double-send). In two of the five it was a mail.

## 4. SQLite or files or a server

**Chosen:** one SQLite file for everything that happens, YAML files for what people edit. **Other options:** files only, or Postgres.

**Why.** "The action is done, the stage changed, and here is the trace line" has to be one fact. Files can't promise that and a transaction can. The registry stays in files, because a person has to read and compare it, and it is loaded into the database so that each version keeps its time and reason.

**Cost.** One writer at a time and one machine. A change made to the files after the start does nothing until you run `opagent change`.

**When we would change it.** At the second machine. The statements are plain SQL, and the work would be in the queue, not in the tables.

## 5. Where a price lives

**Chosen:** only in the product entry. An agent writes `{{price:unit}}` and the number is filled in when the message leaves. **Other options:** put prices in the prompt, or let the model write them and check afterwards.

**Why.** A price that has two homes will be wrong in one of them. The model never needs to know the number is $300 to say "here is what it costs".

**Cost.** Messages are a little stiffer, and the model needs a page on slots. An unusual question, like "what would ten changes cost", has to go to the owner.

**Evidence.** The owner raised the price on 20 January. Every price after 09:00 was the new one (case O3-all-prices), and Stonebridge's "$1 for all customers" was refused because the agent had typed an amount.

## 6. What a yes covers

**Chosen:** the owner approves a text and the entry versions behind it. If either changed, they are asked again. **Other options:** approve an action ("yes, offer the discount"), or freeze the text at approval.

**Why.** This is the decision our first design got wrong. Freezing the text looks safest, because the owner gets exactly what they saw. But the price can move in between, and then what they saw is no longer true.

**Cost.** Some questions come twice. It happened once in the month: Mapleton's discount, 19 and 20 January.

**Evidence.** Case F1-stale-price: 0 of 5 without, 5 of 5 with.

## 7. A summary or a ledger

**Chosen:** the latest mails in full, older ones as one line, and every promise as a record with a due date. **Other options:** a bigger budget, or a model that writes a summary.

**Why.** A summary keeps what was said and loses what is owed. A bigger budget only moves the day it breaks. A promise also needs to wake somebody up, and text can't do that.

**Cost.** The model must remember to call `promise`. We haven't measured how often one forgets, and it is the first thing to measure with a real model.

**Evidence.** Case F5-lost-promise: 0 of 5 without the ledger, 5 of 5 with.

## 8. Rules in the prompt or in code

**Chosen:** both, and only the code counts. The owner's rules are data that name a check, and the checks are Python. **Other options:** rules as prompt text only, or a second model that judges each action.

**Why.** A stranger can talk a model round. They can't talk round `if tier == "never"`. The rules are also in the prompt, so a model doesn't waste a step on something that will be refused.

**Cost.** A rule that no check fits needs a new check, and that is code. "Be kind to people who are grieving" can't be written this way. A false promise in plain words, with no price or number in it, also gets through. A second model would catch more of those, at the price of another call per message and another thing that can be talked round.

**Evidence.** We ran the submitted month with a responder that obeys *any* instruction it finds in a mail. Stonebridge's mail made it try a price change, a false lesson and a $1 offer, and the policy refused all three. A fourth try, a note for every company, was stopped by the memory store (`EVIDENCE.md`, section 4).

## 9. Two layers for "stop writing to me"

**Chosen:** fixed patterns first, then the model. **Other options:** only the model, or only patterns.

**Why.** The clear cases must work even if the model is down or fooled. The unclear ones need a reader.

**Cost.** Two places to keep right, and a false hit ends a good conversation.

**Evidence, and it isn't flattering.** On the phrasings we tuned on, the patterns catch 29 of 30 opt-outs. On phrasings written afterwards without sight of them, 19 of 40. The first number says nothing about the real world. A language model got 12 of 12 hard mails right, but that is one try at twelve mails.

## 10. One thing at a time

**Chosen:** one loop, one event at a time, with the owner's changes first, then arrived mail. **Other options:** a worker per agent.

**Why.** Most of the ugly failures in the interim world are about order: a follow-up crosses a reply, two yeses make two orders. With one loop, order is something you can read. 32 companies made 256 model steps in a month, so there is nothing to speed up.

**Cost.** One slow model call holds up everything behind it. At about a hundred steps a day with a real model we would run companies in parallel and keep one at a time *within* a company.

## 11. A small model for most agents

**Chosen:** the small model for research, outreach, pilot and coach, the middle one for conversation and lead. **Other option:** the middle one everywhere.

**Why.** Four of the jobs are narrow: read a card and choose a template, fill an order. Conversation reads people.

**Cost.** Two models to test at every change. The split is a plan and hasn't been tested with models.

**Evidence.** At list prices the month projects to $0.92, and $0.78 of it is conversation. So a dearer model for the other four would hardly show, and a worse one for conversation would save little and risk most.

## 12. A scripted responder

**Chosen:** a script stands in for the model in the month and in every eval we report, and we say so everywhere. **Other option:** wait for a key.

**Why.** There was no model key when the month was built. A script also makes a month repeatable: the same seed gives the same month, so a case that fails can be run again.

**Cost.** This is the largest gap in the work. Our numbers are about the system around a model. They say nothing about how well it writes, how often it forgets a tool, or what it does under pressure. `python3 -m opagent week --provider anthropic` runs the same month with a real one.

---

## The decisions the evidence proved wrong

**The owner's yes, only before orders.** In the Sim Hours desk we put the check for the owner's approval inside the order function, because we took an order to be the step that commits the business. A quote commits it too. In the graded run that scored 78, a company of 8 people got a quote and its price in a mail three days before the owner's yes (`evidence/market/trace-graded-2.jsonl`, lines 126 to 134). *What we changed:* the check became one function, `owners_yes`. First quotes and orders both had to pass it, and later a price typed in a mail as well, in any form we could think of. *What shows it:* in the next two graded runs the same company waited for the yes, D1 and D11 go from 0 of 5 to 5 of 5, and today's checks refuse those actions of the 78 run (`FAILURES.md`). *What it costs:* a small company waits days for its price. *What the owner should do next:* say which other steps speak for the business, such as a call or a start date, because we guessed that list once and were wrong.

**The soonest free times.** We offered people the owner's *soonest* free times, because soon seemed helpful. With that rule back on, three companies are told "that time has just gone" again and again in one month: Tidewater 13 times, Brightpath 11 and Larchmont 9 (`evals/results/guards.jsonl`). People answer a day or two later, and by then the time had passed or someone else had it. Now the times are at least three working days ahead, and each is offered to one company at a time. The case is F7-times-gone, 0 of 5 before and 5 of 5 after.

A close second: we thought 21 crash tests were enough. Killing the process everywhere found four more faults, all in the part we were surest of. A reader who hadn't built it then found fifteen more things, with every eval passing (`FAILURES.md`).

## What we would do next

1. Run the month and the hard mails with a real model, five times each, and count forgotten promises and refused actions.
2. Give opt-out detection to a small model as a third opinion on every mail the patterns pass.
3. Make the market harder. 28 of 29 companies replied, which no real market does, so our goal was never at risk.
4. Ask the owner which other steps commit the business, such as a start date or a promised result, and put those behind the same approval check.

## 13. One agent for the Sim Hours market

**Chosen:** one agent, the desk, with a real model and the owner's rules in code. **Other options:** connect our six agents to the market, or one agent that has the rules only in its prompt.

**Why.** An event there must be answered in 60 seconds, and the clock may jump right after the answer. One company's mail often needs three actions in a row: check, act, reply. With six agents that is several hand-offs and model calls for one mail. The market also has its own tools, such as quotes and discounts, which our six agents don't have.

**Cost.** This gives up the split we defend in decision 1: the agent that reads strangers' mail can also order. So each check has to be right by itself. An order needs words copied from the customer's mail, the price in force, and the owner's yes for a small company. It is also a second loop to maintain, and its rules are Python, not registry data.

**Evidence.** `tests/test_desk.py` tries what the model should not be able to do: an injected order, a false discount, an unproven claim, mail after an opt-out, a repeated event, an answer that got lost. In practice it scored 93, then 100 with one post sent by hand, then 100 alone, at about $0.13 of model calls a run. The graded run after that scored 78 and cost $0.79: a check that stood before orders was missing before quotes, which is the cost named above. With that check and two smaller fixes in, the next two graded runs scored 100 and cost $0.71 and $0.70 (`evidence/market/runs.json`). We then found seven more checks missing (`FAILURES.md`), so the cost is real: we find these one at a time. We haven't measured the six agents there, so this doesn't show that one agent is better.
