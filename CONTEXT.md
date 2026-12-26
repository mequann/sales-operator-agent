# Context and memory

This page describes the six agents. The Sim Hours desk gets one fixed list of blocks (`Desk.context` in `opagent/desk.py`): the owner's pages and answers, prices in force, mail in full, what was done, approvals, and the event with outside text marked as untrusted. When the event is about one company, only that company's mail and record are in it. On a tick, an owner's change or an owner's note, **every company's are**, because the desk has to look for open work. Then code holds it: a mail goes only to the last person who wrote at that company, and one that names another company is refused. It has no size budgets. In the graded runs that scored 100 a step took 5,800 tokens in the middle and 12,951 at most.

Every step of an agent starts from nothing. What it sees is a list of blocks, set in the agent's registry entry. Each block has one source, a form and a size budget, and nothing enters by another way. `opagent/context.py` builds them, and the trace of a step names each block, its size and a hash of its text (`traces/blocks.jsonl` holds the text).

Blocks are YAML inside a `<block name source>` tag, so a person can read them too. A prospect's words sit inside `<inbound>` tags wherever they appear: the new mail, the thread, the facts we kept and the request behind an order. A mail can't close the tag itself, because the tag is cut out of its text. Sizes are estimates at four characters a token; a real provider's own count goes into the trace beside them.

## What enters each agent

Size is the middle and the largest seen in the submitted run, then the budget. The full list with sources is at the end of `RESULTS.md`.

| Agent | Blocks (middle, largest, budget in tokens) | Whole step: largest, budget | May write | Kept out |
|---|---|---|---|---|
| lead | goal (138, 138, 300), pipeline (79, 179, 1800), outcomes (378, 442, 700), product_index (216, 216, 400), business_notes (159, 159, 500), skills (45, 132, 500), task (35, 91, 500) | 1653, 6000 | work: forecasts, reports | message threads, prospects' words, prices |
| research | product_index (216, 216, 500), what it just looked up (122, 159, 700), task (35, 36, 300) | 808, 6000 | the company's fit | prices, threads, other companies, the pipeline |
| outreach | templates (333, 400, 900), offer without prices (316, 316, 1300), rules (352, 362, 900), prospect_card (110, 140, 450), voice (108, 108, 450), task (36, 43, 400) | 1901, 5000 | nothing | prices, other companies, the pipeline, forecasts |
| conversation | offer (947, 947, 2000), rules (368, 379, 1100), thread (369, 628, 700), product_index (216, 216, 300), business_notes (139, 159, 300), prospect_card (140, 206, 700), voice (108, 108, 450), task (74, 124, 700), skills (66, 66, 500), calendar (61, 62, 200), commitments (43, 43, 400) | 3847, 7000 | facts this person told us, promises | other companies, the pipeline, forecasts and results |
| pilot | rules (415, 426, 900), offer: prices and terms (236, 236, 900), prospect_card (194, 237, 500), voice (108, 108, 450), pilot order (55, 57, 400), task (53, 98, 700), commitments (never open for a pilot in this run, 300) | 1658, 6000 | work: the order | other companies, the sales talk beyond the signed request |
| coach | outcomes (379, 442, 1200), voice (108, 108, 450), task (34, 146, 900) | 1071, 6000 | business: lessons; work: scores, plan | prospects' names and words, prices |

Every agent also gets its own instructions (`system`, 397 to 1,032 tokens, budget 1,500) and, on a second turn, the results of its first actions (`observations`).

Budgets are loose on purpose. The thread is the one block that grows with time, and it has the tightest budget compared with its size.

`EVIDENCE.md`, section 2, counts the blocks that really entered each agent in the month: no block came from two sources, and none was over its budget.

## Where each shared fact lives

One fact has one home. Everything else reads it when it needs it.

| Fact | Home | Who changes it |
|---|---|---|
| Price, claim, limit, pilot terms | product entry, versioned | the owner |
| Rule, target, cadence, voice | owner entry, versioned | the owner |
| What an agent may do and see | agent entry, versioned | the owner |
| Stage and end of a company | `pipeline` table | the executor, after an action |
| Every mail | `messages` table | the executor |
| What this person told us | prospect memory | `conversation` |
| What we promised, forecasts, plan | work memory | `conversation`, `lead`, `coach` |
| Answers from the owner and their people, lessons | business memory | the owner's own words only, and `coach` from the owner's edits |
| What went out, and under which key | `effects` table | the executor |
| Who must never be written to | `suppression` table, as hashed addresses | the executor, on an opt-out |
| Model names and list prices | `registry/models/models.yaml`, for the desk too | the owner |

A price never sits in a prompt or in memory. An agent writes `{{price:unit}}`, and the text is filled from the live entry when the message leaves. If it types an amount itself, rule R03 refuses the message. The desk is the exception: it sees the prices in force and types them, and code refuses any amount that isn't one of them.

## Memory

An entry has a scope, a subject, a key, a value, a source, a level of trust and a time.

- **Scoped:** `prospect` is about one company and is only read while working on that company. `work` is what we did and owe. `business` is read by every conversation, so only the owner, their people or the system can be its source. The store enforces that, whatever a prompt says.
- **Replaced:** a new value for the same key marks the old one as replaced and keeps it. `memory/week-2/work.yaml` shows week 1's forecast before and after its score.
- **Forgotten:** when someone asks to be forgotten, their words are blanked in memory, messages, traces, saved decisions and saved contexts, and in the memory files of earlier weeks. The rows and their times stay, with a hash of the address, so we never write again. Willowmere asked on 14 January: 4 memory entries and 6 messages.
- **Exported:** `memory/week-1` to `week-4` hold the three scopes as they stood at the end of each week, apart from the words erased later.

## Long conversations

The latest mails stay in full and older ones become one line each. That happened in 9 steps of the submitted run. A shortened thread keeps what was said first and loses what is still owed, so promises don't live there. `promise` writes a ledger entry with a due date and its own wake-up, in the same step as the mail. Open promises are a block of their own, and the thread can shrink without touching them.

Foxglove asked on 7 January who owns the code, and we promised an answer by 11 January. The owner hadn't answered by then, so that promise was missed: the ledger woke the agent on the day, it told the customer so, and promised again (`traces/foxglove.jsonl`, lines 25 to 27). The owner answered on 12 January. The step that used the answer had a shortened thread, and the second promise was still there in `commitments` (run `answer:35/conversation`). With the ledger switched off, that promise was never kept in 5 of 5 months (case F5-lost-promise).

## What we don't do

- No embeddings and no search over memory. An agent gets every live entry in its scope, which fits: the largest prospect card was 237 tokens of 500. This stops working at hundreds of facts per company.
- No model summarises anything. Summaries by a model cost a call and can change what was said.
- Sizes were measured with a scripted responder. A model writes longer mails and remembers more, so the thread would be shortened more often.
