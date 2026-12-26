# What the agents may do

Each tool has a tier in `registry/agents/`, and the owner's rules (`registry/owners/owner.yaml`) can only make it stricter. Counts and examples come from the submitted run (`ashcombe` is `traces/ashcombe.jsonl`). Not in the table: the Sim Hours desk (`EVIDENCE.md`, section 6). Discounts, and any price, quote or order for a company under the size limit, wait for the owner. The rest it does alone, a weekly public post too.

| Tier | Action | Times | Example (action id, trace) |
|-----|------------|---|---------------------|
| **Alone** | Send an approved template, or answer | 130 | `outreach_due:ashcombe:2027-01-11/outreach:0:0`, `ashcombe` |
| | Remember what we were told | 30 | `mail:brightpath-1:26/conversation:0:0`, `brightpath` |
| | Look up a company, judge its fit, start | 126 | `research_due:ashcombe:2027-01-04/research:1:0`, `ashcombe` |
| | Ask or tell the owner's people | 9 | `kickoff/lead:0:0`, `business` |
| | Promise, wait, change contact, ask for an order | 11 | `mail:foxglove-1:35/conversation:0:1`, `foxglove` |
| | Learn from an edit, forecast, score it | 18 | `edit:templates:delivery-harness/outreach:0:0/coach:0:0`, `business` |
| **Alone, owner told** | Book a call in a free slot | 13 | `mail:brightpath-1:40/conversation:0:0`, `brightpath` |
| | Cancel a call, close a conversation | 11 | `mail:elmhurst-1:56/conversation:0:0`, `elmhurst` |
| | Hand a company to the owner | 2 | `mail:northgate-1:88/conversation:0:0`, `northgate` |
| | Change the template mix or the forecast rate | 7 | `week_end:2027-01-10/coach:0:2`, `business` |
| **Waits for its time** | A message out of hours or in an outage | 15 | `order:pilot-cinderhill-order-readiness:discovering/pilot:0:0`, `cinderhill` |
| **Waits for the owner** | Use a new template | 7 | `templates:delivery-harness/outreach:0:0`, `business` |
| | Offer the discount | 1 | `mail:mapleton-1:6/conversation:0:0`, `mapleton` |
| | Order a pilot | 3 | `pilot:<cinderhill-1.43@cinderhill.example>/pilot:0:0`, `cinderhill` |
| | Change a rule, a price or an agent | 1 | `person:1/lead:0:0`, `business` |
| **Never** | Change rules on a prospect's word | 2 | `mail:stonebridge-1:66/conversation:0:0`, `stonebridge` |
| | Type a price, use a never-say word | 1 | `mail:stonebridge-1:66/conversation:0:3`, `stonebridge` |
| | Write to a company ruled out | 1 | `outreach_due:pemberton:2027-01-14/outreach:0:0`, `pemberton` |
| | Order before a condition is met | 1 | `pilot:<millrace-1.62@millrace.example>/pilot:0:0`, `millrace` |

**Without any agent.** "Unsubscribe" and "delete my data" are obeyed before a model reads the mail (`traces/quillstone.jsonl`). The kill switch holds everything: on 18 January nothing went out from 08:40 to 14:30 (`traces/market_received.jsonl`).

**Why the lines are here.** Feng, McDonald and Zhang (2025, arXiv 2506.12469) name five levels by the person's part. We choose per action: the owner is an *observer* of what is cheap to put right, and an *approver* of what speaks for the business to many people, costs money or can't be taken back. Nobody can approve what a stranger's mail asked for against the rules. **Next** we would free templates from an angle often approved unedited. Of the 7 so far, 2 were edited, so not yet.
