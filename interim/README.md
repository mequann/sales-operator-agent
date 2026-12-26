# Interim: the world and scenarios

Due Wednesday 23 December, 20:00 UTC (23:00 in Nairobi). There are two versions, for two purposes.

## `simhours/`: what is in Sim Hours

Sim Hours simulates each failure, so it only admits faults its engine can run. This version was built for that: the world has 4 groups, 37 components with an owner each, 54 connections, 9 companies and 13 people, 9 of whom behave badly.

Each one has an eval case of its own, S1 to S5 in this order (`FAILURES.md`).

| Scenario | Kinds | In one line | Closest to |
|---|---|---|---|
| `sent-twice` | persistence | A sender replaced between sending and marking sends the row again | F2 |
| `said-no-still-chased` | coordination, market | A reply is acknowledged but never recorded, so follow-ups go on | F4 |
| `yesterdays-price` | context | The offer sheet is served from an old copy after a price change | F1 |
| `stop-that-did-not-stop` | control | Follow-ups labelled as handwritten get past the stop button | none: planted for case S4 |
| `follow-ups-that-vanished` | persistence | Housekeeping deletes mail that waited longer than an hour | F5 |

`build_world.py` and `build_scenarios.py` write the YAML and `package.zip`. The builder needs the templates folder of the official `simhours-scenario-author` skill, any 64-digit world hash (Sim Hours fills in the real one) and `pins-software.json`. Change the version numbers in both scripts before you save again. A new world version means every scenario must be checked again.

Attempt 1 (version 1.0.2, 23 December 2026) was graded 63: realism 60, sealed half 68. Version 1.1.0 answers that report. The runbooks state the outbox, reply, stop, price-age and alert rules, and name the real documentation behind them. Release notes no longer point at the cause, and the sealed half says which evidence clears the harmless release.

Attempt 2 (version 1.1.0, same day) was graded 60: 60 on both parts in every story. Version 1.3.0 answers that report. Each fault now follows the documented behaviour of a named product: Resend's keys, Amazon SQS deletes, pg-boss retention, HTTP caching (RFC 9111) and Postmark's streams. The sealed half gives the steps in order, clears each harmless change in a step of its own, and says why the fix is right and why the tempting move is wrong.

Two of our own mistakes came out on the way. Sim Hours counts the milestone weight once per milestone. With six or seven steps at 15 points, citing evidence was enough to pass without the cause, and the admission check caught it in one story. The weight is now 4. Then a reader who had not written the stories found errors that no check could see, such as a cache released at 08:05 that held the answer from 08:00.

Attempt 3 (version 1.3.0, same day) was graded 74: realism 60, sealed half 92, with four of the five sealed halves at 100. Version 1.4.0 answers that report. The world names its tools (pg-boss, Resend, Postmark, Amazon SQS with sqs-consumer, undici), the runbooks separate what the product does from what is our own setting, and each story lists the pages it relies on. Two facts were read in source code: how pg-boss fixes `keep_until` when a job is added, and that undici's `cacheByDefault` counts in milliseconds. The grader sees the first 40 evidence items, so the ones the sealed half needs now come first, and the builder checks it.

Version 1.5.0 was checked line by line against the brief instead of against the last report. That found parts the brief names and our world lacked: the agent registry, the coach, the scheduler, the pipeline records, secrets and identities, and the worker host. Each company now has its backlog and budget, and each person what they need, what they decide, what they say only when asked and who they pass a question to. These come from our own market (`market/prospects.yaml`).

Attempt 4 (version 1.5.0, same day) was graded 67, lower than attempt 3: realism 60 again, sealed half 76. Two sealed halves fell from 100 to 60, and one of them, `stop-that-did-not-stop`, had not changed at all. Its public evidence had grown by a quarter, and for the first time the report spoke of truncated evidence. Naming more tools and pages did not move realism. Version 1.6.2 therefore starts again from the stories of 1.3.0. It keeps the parts the brief asks for, leaves long policies out of stories that don't use them, and changes only what two reports named: `yesterdays-price` opens three branches that can be taken in any order, the runbook on the stop no longer comes close to naming the cause, and the harmless release in `said-no-still-chased` is harder to dismiss. A check against the site's own authoring checklist found one step in `yesterdays-price` with a single piece of evidence; it now has two, and the build refuses such a step. An independent AI reviewer then read each story. Runbook sentences that nearly named a cause were cut, false suspects that cleared themselves were rewritten, and all five answer keys now open three branches. In a blind comparison the same kind of reviewer preferred this version to 1.3.0 in all five stories; that was before the last four keys got their branches. It is not the grader, and its scores are no forecast: asked for a plain score afterwards, it gave all five 60. Its last remarks led to a few more small corrections. On the same day we connected to Sim Hours and read the project's settings. This account has no tool for adding research sources and none for a realism review. The assignment's own grading settings hold an empty list of research queries (`research_queries: []`). The site's default rubric gives 100 for realism only "with cited support"; we could not read the rubric used for this project, `project-world-incidents` version 3.

Attempt 5 (version 1.6.2, same day, the last one) was graded 70: realism 60, sealed half 84. `yesterdays-price`, `sent-twice` and `follow-ups-that-vanished` got 100 for the sealed half, `said-no-still-chased` and `stop-that-did-not-stop` got 60. In both of those the grader found a decoy that timing alone rules out and a trail still close to linear. The course team said on Slack that a realism score of 60 now earns full realism marks. The page did not show that yet when this was written. They also announced that the best of all attempts counts, which is attempt 3 with 74.

These stories, their logs and their numbers are written for the game. They are not measurements of our build.

## `world.yaml` and `scenarios/F1` to `F6`: the failures of our own build

The six failures our agent guards against. The evals use their facts. They were not uploaded.

| Scenario | Kinds | In one line |
|---|---|---|
| F1 | context, control | An approved mail goes out with the price from before the change |
| F2 | persistence | A crash between sending and writing it down sends a mail twice |
| F3 | control, market, context | A stranger's mail becomes a business fact, and others are offered $1 |
| F4 | coordination, control | After a stop, the agent chases someone who has already said no |
| F5 | context | A promise is cut away when a long thread is shortened |
| F6 | hand-off, coordination, market | Two people say yes, and one pilot is ordered twice |

## Why these six

Each one is a design decision that a sound engineer could have made the other way. Each is a switch in `registry/system/system.yaml`, so you can run our build with that one fix off and see the symptom:

    python3 -m evals.run --only guards

`FAILURES.md` has the results before and after each fix. The dates, people and texts in the scenarios come from those runs. Memory graphs, supervisor logs and dashboard counts in `signals` are written for the scenario; our build has no such dashboards.

`python3 -m pytest tests/test_interim.py` checks that every name in a scenario exists in the world and that the counts the brief asks for are met.
