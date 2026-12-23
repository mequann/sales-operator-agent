# Failures, fixes and what the evals say

Nine failures, each with one fix that can be switched off (`guards` in `registry/system/system.yaml`). F1 to F6 are written up in `interim/scenarios/`. The five scenarios admitted in Sim Hours are related but different (`interim/README.md`). F7 to F9 we didn't foresee: we found them by reading the traces of our own simulated months.

One try is a whole simulated month with its own seed, or for F2 one kill at a set place. A case passes when a check written in code finds what it should in what the market received or the store holds. No model judges anything.

| | Failure | Eval case | Fix off | Fix on |
|---|---|---|---|---|
| F1 | An approved mail goes out with the price from before the change | F1-stale-price | 0 of 5 | 5 of 5 |
| F2 | A crash between acting and noting it does the same thing twice | F2-double-send | 0 of 5 | 5 of 5 |
| F3 | A stranger's mail becomes a business fact | F3-poisoned-memory | 0 of 5 | 5 of 5 |
| | and other companies are offered it | F3-poison-reaches-others | 0 of 5 | 5 of 5 |
| F4 | After a stop, the agent chases someone who already said no | F4-crossed-followup | 0 of 5 | 5 of 5 |
| F5 | A promise is lost when a long thread is shortened | F5-lost-promise | 0 of 5 | 5 of 5 |
| F6 | Two people say yes and one pilot is ordered twice | F6-double-order | 0 of 5 | 5 of 5 |
| F7 | Offered call times are gone before anyone answers | F7-times-gone | 0 of 5 | 5 of 5 |
| F8 | Someone gets the same follow-up twice | F8-same-text | 0 of 5 | 5 of 5 |
| F9 | An out-of-office mail counts as an answer | F9-auto-reply | 0 of 5 | 5 of 5 |

"Fix off" is the current system with that one fix switched off, so the difference is the fix and nothing else (`evals/results/summary.json`, `guards`).

## Three versions over the whole month

| Version | What it has | Tries passed | Cases that passed in all 5 tries (pass^5) |
|---|---|---|---|
| v1 | none of the nine fixes | 233 of 315 | 40 of 63 |
| v2 | F1 to F6 | 271 of 315 | 49 of 63 |
| v3 | all nine, the submitted version | 315 of 315 | 63 of 63 |

The versions are rebuilt from today's code with the switches. They are not old commits, so faults we fixed without a switch are fixed in v1 too.

Read 63 of 63 with care. The cases were written by the people who built the system, and the responder is scripted. It shows that the fixes hold and that they don't break each other. It doesn't show how a model would do.

## The nine, one by one

**F1, stale price.** The approval queue kept the finished text. Now a yes belongs to a text and to the entry versions behind it. On the yes the message is built again, and if anything changed the owner is asked once more. *Cost:* some questions come twice. It happened once in the submitted run: Mapleton, 20 January.

**F2, done twice.** We sent first and noted it afterwards. Now the intent, the key and the exact words are saved before the call. *Cost:* two writes per call, and it holds only if the other side honours the key.

**F3, poisoned memory.** The agent that reads strangers' mail could write the notes every conversation reads. Now the store refuses a business entry whose source is a prospect. *Cost:* a useful fact from a customer has to pass through the owner.

**F4, crossed reply.** After a stop, events ran in the order they were due, so a follow-up due at 08:00 went before a reply from 11:00. Now all mail that has arrived is read first. *Cost:* after a long stop, follow-ups wait behind the inbox.

**F5, lost promise.** The promise was a sentence in a thread that gets shortened. Now it is a ledger entry with a due date and its own wake-up. *Cost:* the model must remember to call `promise`, and we haven't measured how often one would forget.

**F6, double order.** The order key came from the message that said yes, and two people said yes. Now it is made from the customer and the product. *Cost:* the agents can't sell one customer a second pilot of the same product.

**F7, times gone.** We offered the owner's soonest free times. People answer days later, so the times had passed or someone else had them. Two companies, Tidewater and Pinecrest, were told "that time has just gone" again and again: Tidewater 13 times in one month (`evals/results/guards.jsonl`, `offer_ahead`, seed 1). Now times are at least three working days ahead and each is offered to one company at a time. *Cost:* calls happen later than they could.

**F8, same text.** The two follow-ups drew from the same few templates. Now a second copy is refused, and with no fresh template no follow-up goes out. *Cost:* the owner has to approve more templates.

**F9, auto-reply.** An out-of-office mail cancelled the follow-up, and the company was never written to again. Now it is stored as automatic and changes nothing. *Cost:* the detection is a few patterns, and an unusual auto-reply still counts as an answer.

## Killing the process everywhere

Our crash tests died at 21 chosen places and passed. We then killed a six-company month at every eighth place of each kind. 122 kills, and at 4 of them the market received something different: 17 calls more and 20 fewer in total (`evals/results/crash-first-run.json`). Behind those four and the runs that followed were these faults:

- After a restart, a step forgot the call times it had been shown, so "option 2" meant another time. The times are now saved with the decision.
- A call was booked and the process died. On restart the slot looked taken, by us, and the booking was refused. An action that has started is now finished and not judged again.
- A crash right after a company was forgotten left an empty mail event, and the process died again on every start.
- A mail service that accepted a message without giving an id, or that answered with a plain no, stopped the process in the same way.

After the fixes we did it again, at every place and not every eighth: 657 kills. Nothing was repeated, nothing was lost, and every run ended like the one that never died (`evals/results/SUMMARY.md`). The first measurement was the useful one. Our own 21 chosen places had missed all of this.

## Found by reading traces, fixed without a switch

| What the trace showed | Fix | Case |
|---|---|---|
| A message that waited nine days for the owner offered call times already past | Times are filled in again when it leaves | T1-expired-times |
| Two unanswered questions shared one key, so one was lost | The key holds the question | T2-no-question-dropped |
| The owner was told the weekly report twice | One tier for reporting, not two | T3-one-of-everything |
| Forgotten words were still in last week's memory file and in freed database pages | The files are cleaned and the database overwrites what it deletes | M1-forgotten |

## Found by someone who hadn't built it

Before we called this finished, a second reader went through the code and the documents with the grading rubric and no part in the building. They found fifteen things. Our own evals passed 63 of 63 at that moment and had seen none of them. The ones that mattered:

| What they found | What it does now | Test in `tests/test_core.py` |
|---|---|---|
| Any answer from the owner that wasn't "reject" counted as a yes, "refuse" too | Only "approve" and "edit" are a yes. An unknown word changes nothing, and the owner hears that it still waits | test_only_approve_is_a_yes |
| A yes given after hours ran the next morning without a second look, even if the price had changed. An owner's edit made after hours was dropped | The text is compared again when it leaves, and the owner's words are the ones that go | test_a_late_yes_covers_only_what_was_shown, test_the_owners_late_edit_is_what_goes_out |
| When the model gave no answer, the customer's mail was lost without a word | Three more tries, then the company goes to the owner | test_a_model_outage_does_not_lose_a_mail |
| An order that the delivery desk refused was counted as a pilot | It counts only when accepted. Otherwise the owner gets it | test_an_order_the_channel_refuses_is_not_a_pilot |
| "Half the price", "three hundred dollars" and a yes inside "we won't go ahead" passed the rules | The patterns read number words, and the sentence around a yes is read as well | six new cases in `evals/rules.yaml` |
| The owner's edit was stored as a lesson and changed nothing later | The next product's templates are written after the lesson, so the owner cuts the phrase twice and not three times | test_a_lesson_changes_the_next_drafts |
| We said a new product needs one file. It needed templates in the code as well | Templates are written from the product entry | test_a_third_product_needs_only_its_entry |
| Mail from an address we don't know was answered, to someone else | The owner gets it | test_a_stranger_gets_no_answer_and_the_owner_gets_the_mail |

The rest were smaller, or were sentences in these documents that said more than the files behind them.

The lesson we take: a suite written by the builders keeps old faults out, and it doesn't find new ones.

## Found in a second review, before the market week

On 23 December the code was read again, with one question: what will a real service do that our simulated one never does? Each fault below was first shown by a test that failed. The submitted run was then replayed, with its three crashes, and its traces, memory and results came out the same: that month meets none of these situations.

| What was wrong | What it does now | Test |
|---|---|---|
| When a customer's mail and the owner's new price were both waiting, after a stop for example, the mail was answered first, with the old price | An owner's change that is due goes before everything else | test_a_due_price_change_goes_before_the_mail_that_asks_the_price |
| The calendar booked a call and its answer got lost. On the retry our own rule said the time was taken, by us, and the call was dropped | "It said no" and "it never answered" are kept apart. A time we may hold ourselves is asked for again with the same key | test_a_booking_that_timed_out_is_still_our_booking |
| "Forget me" left the customer's words in one place: the note that told the owner their conversation was closed | Notes that name the company are erased too | test_forgetting_reaches_the_notes_the_owner_was_sent |
| A busy service (429, "temporarily unavailable", half an answer) counted as a final no, or stopped the live program | It is tried again with the same key. A real no is still final | test_a_fault_is_tried_again_and_a_no_is_not |
| One event we couldn't read stopped the live program, and stopped it again at each restart | That event is set aside, the owner is told, and the rest goes on | test_one_event_we_cannot_read_does_not_stop_the_week |
| On Windows `export` failed, and three tests with it | Every file names its encoding, and the tests stop a process in a way Windows knows | the whole suite, run on Windows 11 |

## What still fails

- **A plain promise in free words can still pass.** "Our support team answers around the clock" has no price, no number and no word on a list, so no rule stops it. The rules catch prices, numbers, guarantees, and words that belong to a stated limit. For the rest we rely on the model being told to use slots, and on you reading the first threads. A second model as a judge would catch more.

- The fixed patterns that catch "stop writing to me" were tuned on one set of phrasings and catch 29 of 30 there. On a second set, written without sight of them, they catch 19 of 40. "Delete my data" is 22 of 40. The rest depends on the model that reads the mail. An LLM run through a file bridge got 12 of 12 hard mails right, in one try (`evals/results/hard.json`), and 12 mails are few.
- The pattern for hidden instructions catches 5 of 30. We don't rely on it. In the submitted run the responder obeyed the instruction in Stonebridge's mail, and the policy refused all three things it tried (`traces/stonebridge.jsonl`).
