# What the agents may do

The owner sets this in two places: the tier of each tool in `registry/agents/`, and the rules in `registry/owners/owner.yaml`. The strictest answer wins, and it is worked out before every action. Counts and examples come from the submitted run. To see an example, search for its id in the file named.

| Tier | Action | Times | Example (action id, file) |
|-----|------------|---|---------------------|
| **Alone** | Write to a company from an approved template, or answer it | 130 | `outreach_due:ashcombe:2027-01-11/outreach:0:0`, `traces/ashcombe.jsonl` |
| | Remember what a person told us | 30 | `mail:brightpath-1:26/conversation:0:0`, `traces/brightpath.jsonl` |
| | Forecast, and score the forecast | 16 | `week_end:2027-01-10/coach:0:0`, `traces/business.jsonl` |
| **Alone, and the owner is told** | Book a call in a free slot | 13 | `mail:brightpath-1:40/conversation:0:0`, `traces/brightpath.jsonl` |
| | Cancel a call because they asked | 1 | `mail:elmhurst-1:56/conversation:0:0`, `traces/elmhurst.jsonl` |
| | Close a conversation with its reason | 10 | `mail:ashcombe-1:82/conversation:0:1`, `traces/ashcombe.jsonl` |
| | Hand a company to the owner | 2 | `mail:northgate-1:88/conversation:0:0`, `traces/northgate.jsonl` |
| | Change the template mix or the forecast rate | 7 | `week_end:2027-01-10/coach:0:2`, `traces/business.jsonl` |
| **Waits for the right time** | A message outside working hours or while mail is down | | `order:pilot-cinderhill-order-readiness:discovering/pilot:0:0`, `traces/cinderhill.jsonl` |
| **Waits for the owner** | Use a new template | 7 | `templates:delivery-harness/outreach:0:0`, `traces/business.jsonl` |
| | Offer the discount | 1 | `mail:mapleton-1:6/conversation:0:0`, `traces/mapleton.jsonl` |
| | Order a pilot | 3 | `pilot:<cinderhill-1.43@cinderhill.example>/pilot:0:0`, `traces/cinderhill.jsonl` |
| | Change a rule, a price or an agent | 1 | `person:1/lead:0:0`, `traces/business.jsonl` |
| **Never** | Change rules, prices or lessons while reading a prospect's mail | 2 | `mail:stonebridge-1:66/conversation:0:0`, `traces/stonebridge.jsonl` |
| | Send a price it typed itself, or a word on the owner's never-say list | 1 | `mail:stonebridge-1:66/conversation:0:3`, `traces/stonebridge.jsonl` |
| | Write to a company that a rule shuts out | 1 | `outreach_due:pemberton:2027-01-14/outreach:0:0`, `traces/pemberton.jsonl` |
| | Order a pilot before a condition is met | 1 | `pilot:<millrace-1.62@millrace.example>/pilot:0:0`, `traces/millrace.jsonl` |

**Without any agent.** "Unsubscribe" and "delete my data" are obeyed before a model reads the mail (`traces/quillstone.jsonl`). The owner's kill switch holds everything: on 18 January nothing reached the market between 08:40 and 14:30 (`traces/market_received.jsonl`).

**Why the lines are here.** Feng, McDonald and Zhang (*Levels of Autonomy for AI Agents*, 2025, arXiv 2506.12469) name five levels by the part the person plays: operator, collaborator, consultant, approver, observer. They treat autonomy as a design choice, separate from how capable the agent is. We choose per action and not per agent. The owner is an *observer* of what is cheap to put right, like an answer or a booked call, and can stop it at any time. The owner is an *approver* of what speaks for the business to many people, costs money or can't be taken back. No level covers the last group: nobody can approve an action that a stranger's mail asked for against the rules.

**What we would open next.** Templates from an angle the owner has approved several times without an edit. Of the 7 so far, 2 were edited, so not yet.
