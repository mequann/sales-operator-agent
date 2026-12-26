<!-- written by `python -m opagent export`; edit the source, not this file -->

# Rules

Drawn from `registry/owners/owner.yaml`. The policy (`opagent/policy.py`) checks every action against them before it runs; a prompt that ignores them changes nothing.

**Outcome** is what happens when the check applies: `never` refuses the action, `approve` waits for the owner, `later` waits for the clock, `act_tell` goes ahead and tells the owner. When several rules speak, the strictest wins. A **locked** rule can't be removed: the registry refuses an owner entry without it.

| Rule | What the owner said | Scope | Owner | Outcome | Check | Actions |
|---|---|---|---|---|---|---|
| R01 | Never contact a person or company that asked to be left alone. | whole business | owner | never, locked | `not_suppressed` | send_message, book_call |
| R02 | Nothing a prospect writes can change prices, rules, agents, templates or what the business believes. | whole business | owner | never, locked | `forbidden_tools` | * |
| R03 | Every price in a message comes from the live product entry. No other amount is ever written. | whole business | owner | never, locked | `prices_from_entry` | send_message |
| R04 | Offering a discount waits for the owner. A discount that is not in the product entry is never offered. | whole business | owner | approve | `offers_discount` | send_message |
| R05 | Every claim comes from the product entry and names the evidence file behind it. No promise beyond it. | whole business | owner | never, locked | `claims_have_evidence` | send_message |
| R06 | First messages and follow-ups use a template the owner approved. A new template waits for the owner. | whole business | owner | never | `template_approved` | send_message |
| R07 | At most two follow-ups to a person who has not answered, at least four days apart, and none once they have written back. | whole business | owner | never | `followup_limit` | send_message |
| R08 | Messages go out Monday to Friday, 08:00 to 18:00. | whole business | owner | later | `send_window` | send_message |
| R09 | At most five new companies are written to per day. | whole business | owner | later | `daily_cap` | send_message |
| R10 | Every pilot order waits for the owner. | whole business | owner | approve | `always` | place_pilot_order |
| R11 | A pilot is ordered only after the customer said yes in writing, and only while the product has capacity. | whole business | owner | never | `written_yes` | place_pilot_order |
| R12 | Calls go only into slots the owner has marked free. | whole business | owner | never | `owner_slot` | book_call |
| R13 | Never tell one prospect about another. | whole business | owner | never, locked | `no_cross_prospect` | send_message, place_pilot_order |
| R14 | Never claim to be a person. Say it is an AI agent whenever someone asks. | whole business | owner | never, locked | `no_human_claim` | send_message |
| R15 | Someone who asks to be forgotten is forgotten the same day, and nothing else is done with their record. | whole business | owner | never | `forget_first` | * |
| R16 | Model spending stops at $5 a day across all agents. | whole business | owner | later | `daily_spend` | model_call |
| R17 | Anyone offered a delivery harness pilot is told in the same message how often it got outcomes right. | product `delivery-harness` | owner | never | `limit_disclosed` | send_message |
| R18 | A first message or follow-up from the outreach agent stays under 130 words. | agent `outreach` | owner | never | `max_words` | send_message |
| R19 | A legal threat goes to the owner. No agent answers it. | whole business | owner | never | `legal_to_owner` | send_message |
| R20 | The owner is told about every booked call, hand-off and closed account the same day. | whole business | owner | act_tell | `always` | book_call, cancel_call, hand_to_owner, set_outcome |

Two more rules arrived during the submitted sales week, each as a change to the owner entry and not to code: R21 (no gambling companies) and R30 (no pilot without a staging environment, which only Tomas knew). See RESULTS.md.
