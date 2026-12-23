"""Writes world.yaml for Sim Hours (world.v3): the healthy operator agent. No fault or answer belongs here.

Volumes are higher than in our practice month (five first messages a day), because the engine needs a steady flow.
"""
from pathlib import Path

import yaml

HERE = Path(__file__).parent
WORLD_ID, WORLD_VERSION = "software/kestrel-operator", "1.6.0"
OWNER, OPS, FIN = "Kestrel's owner", "Tomas (operations)", "Ines (finance)"


class Plain(yaml.SafeDumper):
    def ignore_aliases(self, data):  # the engine refuses anchors
        return True


def _text(dumper, s):  # the engine refuses unquoted times and dates, which PyYAML leaves bare when they start with 0
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style='"' if s[:1].isdigit() else None)


Plain.add_representer(str, _text)


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, Dumper=Plain, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")


GROUPS = {"agents": "The operator agent", "owner": "The owner and the products",
          "market": "The market", "operations": "Observability, security and infrastructure"}


def c(id, kind, title, team, owner, purpose, *, stat=None, schedule=None, quirks=(), config=(), **sim):
    card = {"purpose": purpose, "owner": owner}
    if schedule:
        card["schedule"] = schedule
    if quirks:
        card["quirks"] = list(quirks)
    props = {"team": team, "label": GROUPS[team].upper()[:60], "card": card,
             "ports": [{"id": "in", "direction": "in"}, {"id": "out", "direction": "out"}]}
    if stat:
        props["stat"] = stat
    if config:
        props["config"] = [list(x) for x in config]
    return {"id": id, "title": title, "fidelity": "simulated", "use": {"type": "builtin", "ref": f"builtin/{kind}@1"},
            "props": props | sim}


DOCS = [
    {"id": "kb-rules", "title": "Owner's rules, version 7", "kind": "policy", "owner": OWNER, "updated": "2027-01-04",
     "keywords": ["rules", "price", "stop", "opt-out"],
     "lines": ["R3 A price comes from the product registry at the moment of writing. Never from memory or an old mail.",
               "R5 When a company says no or asks us to stop, nobody at that company is written to again.",
               "R8 While the stop is on, nothing automated leaves. People may still write by hand.",
               "R11 Only the owner may set, honour or withdraw a price.",
               "R14 A mail to a customer that was not planned needs the owner's yes, apologies included."]},
    {"id": "kb-waiting-mail", "title": "Runbook: waiting mail", "kind": "runbook", "owner": OPS, "updated": "2026-11-30",
     "keywords": ["outbox", "purge", "waiting", "queue"],
     "lines": ["Waiting rows in the outbox are the only record of mail we still owe. The drafts are not kept elsewhere.",
               "Purging cannot be undone. It removes the rows waiting now and stops nothing that writes or sends new ones. Never purge while a fault is open; afterwards the owner decides.",
               "Rows that failed three times stay in the outbox as dead until someone re-drives them."]},
    {"id": "kb-releases", "title": "Runbook: rolling a worker back", "kind": "runbook", "owner": OPS, "updated": "2026-12-15",
     "keywords": ["release", "rollback", "worker"],
     "lines": ["Every worker keeps its previous release. A rollback takes under a minute and loses no rows.",
               "A restart keeps the current release. It clears a hung process and nothing else.",
               "An incident is recorded against the control that did not hold. The repair is made wherever the fault came in, which can be another worker.",
               "After a rollback, look at the last ten minutes before you call it fixed."]},
    {"id": "kb-replies", "title": "Runbook: replies", "kind": "runbook", "owner": OPS, "updated": "2026-12-15",
     "keywords": ["reply", "inbox", "webhook", "replay"],
     "lines": ["The mail sandbox posts each reply to the inbox queue. The conversation agent reads it and records the company as answered.",
               "The sender checks that record before each mail.",
               "Replies can be delivered to the agent again with a replay. Replay only into a healthy agent."]},
    {"id": "kb-outbox-policy", "title": "Outbox: pg-boss settings and what they mean", "kind": "policy", "owner": OPS, "updated": "2026-12-23",
     "keywords": ["outbox", "retention", "status", "clear", "pg-boss"],
     "lines": ["The outbox is a pg-boss queue in our Postgres database.",
               "deleteAfterSeconds is for completed jobs, here mail that was sent. The pg-boss default is 7 days. We agreed on 3600, one hour.",
               "retentionSeconds is for jobs still in state created or retry, here mail nobody has sent yet. The pg-boss default is 14 days, 1209600. We agreed to keep the default.",
               "pg-boss writes keep_until on a job when the job is added. Changing the queue later does not move jobs that already wait, so our housekeeping job must also renew keep_until on unsent mail in every run.",
               "A stop of a few hours is therefore safe: waiting mail outlives it by days.",
               "Source: github.com/timgit/pg-boss, docs/api/queues.md and src/plans.ts, read 23 December 2026."]},
    {"id": "kb-delivery", "title": "Sending and receiving: Resend keys, Postmark posts, Amazon SQS", "kind": "decision", "owner": OPS, "updated": "2026-12-23",
     "keywords": ["idempotency", "retry", "webhook", "duplicate", "sqs", "visibility"],
     "lines": ["Sending follows the Resend API. A repeated request with the same Idempotency-Key and the same content within 24 hours gets the first answer back and no second mail goes out. A new key means a new mail (resend.com/docs/dashboard/emails/idempotency-keys).",
               "The transactional outbox can publish a message twice when the relay stops between publishing and noting it, so the receiver must recognise repeats (microservices.io/patterns/data/transactional-outbox.html).",
               "Replies are posted to our endpoint as Postmark does: 200 ends it, 403 ends the retries, and any other answer is retried 10 times, from 1 minute to 6 hours apart (postmarkapp.com/developer/webhooks/inbound-webhook). The endpoint puts each one on an Amazon SQS queue and answers 200.",
               "SQS hides a received message for the visibility timeout, 30 seconds by default, and shows it again unless the consumer deletes it. AWS says to delete after the processing is done (SQS developer guide, visibility timeout).",
               "After 5 receives without a delete, a message goes to our dead-letter queue (SQS maxReceiveCount). Pages read 23 December 2026."]},
    {"id": "kb-stop-and-labels", "title": "Stop button: what it holds", "kind": "decision", "owner": OWNER, "updated": "2026-12-23",
     "keywords": ["stop", "label", "manual", "automated"],
     "lines": ["The stop holds rows with source=automated. Rows with source=manual pass on purpose: a person must be able to answer a customer during a stop.",
               "The writer of a row gives its source. It is a field in the job's data. The column has a default, so a row is never without one.",
               "Postmark works the same way: the caller names the MessageStream of each mail, and a mail without one goes to the default Transactional stream, not to Broadcast (postmarkapp.com/support/article/1207).",
               "SendGrid also leaves it to the caller: bypass_list_management is set per request and skips every suppression list (Twilio SendGrid docs, index of suppressions). Pages read 23 December 2026."]},
    {"id": "kb-offer-sheet", "title": "Offer sheet: how fresh it must be", "kind": "policy", "owner": OPS, "updated": "2026-12-23",
     "keywords": ["price", "offer", "age", "cache", "pull", "max-age"],
     "lines": ["Pulled over HTTP every 30 minutes. A sheet older than 45 minutes is too old to write a price from.",
               "RFC 9111, section 4.2: while a stored response is fresh, a cache may use it without contacting the origin server. It is fresh as long as its age is below max-age.",
               "RFC 9111, section 5.1: a response served from a store carries an Age header, in seconds. So a 200 alone does not show that the registry was asked.",
               "The registry sends no max-age. A cache in front of it then needs a lifetime from our own settings, and that number decides how old a price may get. Source: rfc-editor.org/rfc/rfc9111, read 23 December 2026."]},
    {"id": "kb-alerts", "title": "Alert rules", "kind": "runbook", "owner": OPS, "updated": "2026-12-23",
     "keywords": ["alert", "page", "threshold"],
     "lines": ["Outbox: more than 300 rows waiting, or 1 dead row.", "Sender: more than 2% failed sends in 10 minutes.", "Replies: more than 1% answers other than 200 in 5 minutes.",
               "Offer sheet: two failed pulls in a row.", "Housekeeping: a run fails or takes over 60 seconds.", "Model provider: p95 over 10 seconds for 5 minutes.",
               "The rules watch errors, sizes and times. None of them reads a mail."]},
]

COMPONENTS = [
    # The operator agent
    c("lead", "service", "Lead agent", "agents", OWNER, "Plans the week and the day and reports against the goal. Never writes to a prospect.", stat="1 plan a day"),
    c("research", "service", "Research agent", "agents", OWNER, "Reads a company's public record and says fit or not a fit, with the reason.", stat="38% turned down"),
    c("outreach", "worker", "Outreach agent", "agents", OWNER, "Writes first messages and follow-ups from approved templates into the outbox.",
      schedule="first messages every 10 minutes, follow-ups every 5",
      config=[("Writes to", "outbox"), ("Labels", "source, type"), ("Release", "r12")],
      jobs=[{"id": "first-messages", "every_min": 10, "do": "enqueue", "store": "outbox", "count": 3, "attrs": {"source": "automated", "type": "first"}},
            {"id": "follow-ups", "every_min": 5, "do": "enqueue", "store": "outbox", "count": 4, "attrs": {"source": "automated", "type": "followup"}}]),
    c("conversation", "worker", "Conversation agent", "agents", OWNER, "Reads every reply, records that the company answered, and writes down what we promised.",
      config=[("Reads", "inbox (Amazon SQS)"), ("Calls", "model provider"), ("Release", "r21")],
      source="inbox", batch_per_min=20, calls=["model-provider"],
      rules=[{"on": "reply", "enqueue": {"store": "promises", "ratio_bp": 5000, "attrs": {"type": "promise"}}}]),
    c("pilot", "worker", "Pilot agent", "agents", OPS, "Takes agreed next steps to the delivery front door and tracks the order.",
      config=[("Reads", "promises"), ("Orders through", "factory front door")], source="promises", target="factory-door", batch_per_min=5),
    c("context", "worker", "Context assembly", "agents", OPS, "Builds what each agent reads before it writes: offer sheet, rules, thread, memory.",
      schedule="offer sheet pulled from the product registry every 30 minutes", quirks=["A price change reaches the agents within 30 minutes, not at once."],
      config=[("Offer sheet", "product registry"), ("Release", "r9")],
      jobs=[{"id": "offer-sheet", "every_min": 30, "do": "refresh", "provider": "product-registry", "calls": 2}]),
    c("coach", "service", "Coach agent", "agents", OWNER, "Compares each forecast with what happened and turns the owner's edits into lessons. Never reads a prospect's mail.",
      config=[("Writes", "business memory"), ("May propose", "a new version of an agent's record")], stat="1 review a week"),
    c("agent-registry", "service", "Agent registry", "agents", OWNER, "One record per agent: instructions, model, tools and their tiers, what it reads, what it may write.",
      config=[("Agents", "lead, research, outreach, conversation, pilot, coach"), ("A change", "makes a new version; the old one stays")], stat="6 agents"),
    c("scheduler", "service", "Triggers and scheduler", "agents", OPS, "Starts work when a reply arrives, a time comes or the owner decides something. A heartbeat looks for work that is overdue.", stat="heartbeat every minute"),
    c("pipeline", "postgres", "Pipeline records", "agents", OPS, "Where each company stands: found, written to, talking, call booked, pilot, declined, opted out.",
      config=[("Written by", "research, conversation, pilot"), ("Read by", "lead")], stat="120 companies"),
    c("policy", "service", "Policy check", "agents", OWNER, "Gives each action one of five outcomes before it runs: act, act and tell, later, approve, never.", stat="20 rules live"),
    c("memory", "postgres", "Memory store", "agents", OPS, "Facts about prospects, our own work and the business. Each has a source and a time.", stat="3 scopes"),
    c("outbox", "outbox", "Outbox (pg-boss)", "agents", OPS, "Every mail we owe, until the sender has sent it. One row is one mail to one company.",
      quirks=["Automated rows wait here while the stop is on."],
      config=[("Queue", "pg-boss on Postgres"), ("Attempts", "3, then dead"), ("source", "automated or manual; default manual"), ("Sent rows", "deleteAfterSeconds 3600"), ("Unsent rows", "retentionSeconds 1209600")],
      first_id=510001, max_attempts=3, retry_after_min=2, backoff="fixed", leads=120,
      producers=[{"id": "by-hand", "per_min": 0, "attrs": {"source": "manual", "type": "first"}}]),
    c("sender", "worker", "Sender", "agents", OPS, "Takes rows from the outbox and hands them to the mail sandbox. Skips companies that answered or opted out.",
      config=[("Reads", "outbox"), ("Sends through", "mail sandbox"), ("Release", "r30")],
      source="outbox", target="mail-sandbox", batch_per_min=20, lead_state=["replied", "opted_out"]),
    c("promises", "queue", "Promise ledger", "agents", OPS, "What we told a customer we would do next, until it is done.", first_id=930001),
    # The owner and the products
    c("approvals", "ui_app", "Approvals console", "owner", OWNER, "Templates, discounts and orders that wait for the owner's yes, no or edit.", stat="read three times a day"),
    c("kill-switch", "gate", "Stop button", "owner", OWNER, "While it is on, automated mail stays in the outbox. Mail written by a person still goes.",
      target="sender", holds={"source": ["automated"]}, engaged=0),
    c("product-registry", "external_api", "Product registry", "owner", OWNER, "The only home of prices, claims and limits. Versioned.", stat="2 products", config=[("delivery-harness", "live: accepted changes for small teams"), ("order-readiness", "live: a first report on unclear rules"), ("Each claim", "names its evidence file"), ("Pilot of two changes", "one price, set by the owner")]),
    c("rulebook", "knowledge_base", "Rules and runbooks", "owner", OWNER, "The owner's numbered rules and the operations runbooks.", docs=DOCS),
    c("reports", "stats_board", "Weekly report", "owner", OWNER, "Mails sent and waiting, for the owner's weekly look at the goal.", sources=["outbox", "mail-sandbox"], window_hours=24),
    c("factory-door", "external_api", "Delivery front door", "owner", OPS, "The way into the delivery harness. Takes a signed pilot order and answers with its state.", stat="contract v1", config=[("Calls", "submit_order, order_status"), ("Capacity", "one pilot at a time")]),
    # The market
    c("mail-sandbox", "external_api", "Mail sandbox (Resend API)", "market", OPS, "Carries mail to and from the simulated companies, with the rules of Resend (sending) and Postmark (replies). Nothing leaves it.",
      stat="nothing real is sent", inbound={"to": "inbox", "reply_bp": 1200, "reply_lag_min": 20, "bounce_bp": 100}),
    c("inbox", "queue", "Inbox (Amazon SQS)", "market", OPS, "Amazon SQS queue: replies and bounces from the mail sandbox, waiting for the conversation agent.", first_id=820001),
    c("directory", "external_api", "Company directory", "market", "Market desk", "The public record of each company: size, what it builds, one public note.", stat="120 companies"),
    c("mapleton", "ui_app", "Mapleton Freight", "market", "Ada Whitlock", "Prospect. Builds dispatch software, 16 people.", config=[("Backlog", "three overdue dispatch reports"), ("Budget", "$1,000 to try something"), ("Who decides", "Ada and the other founder")], quirks=["Goes silent for days, then asks a real question."]),
    c("foxglove", "ui_app", "Foxglove Insurance Tools", "market", "Priya Raman", "Prospect. Builds claims intake forms, 45 people.", config=[("Backlog", "eleven planned intake changes"), ("Budget", "$4,000 this quarter"), ("Who decides", "the CTO, on Priya's word")], quirks=["Its mail server shows every message twice, whoever sent it."]),
    c("millrace", "ui_app", "Millrace Brewing Supplies", "market", "Jonas Petrov", "Prospect. Builds a stock and orders tool, 20 people.", config=[("Backlog", "stock corrections, for a year"), ("Budget", "$1,200, held by finance"), ("Who decides", "Jonas for the work, Carla for the money")], quirks=["Two people answer the same mail without telling each other."]),
    c("kingsford", "ui_app", "Kingsford Print", "market", "Wanda Pell", "Prospect. Builds print ordering, 19 people.", config=[("Backlog", "proof changes sent by mail"), ("Budget", "nothing this quarter"), ("Who decides", "Wanda and the owner")], quirks=["Answers about ten days after a first mail."]),
    # Observability, security and infrastructure
    c("trace-log", "message_log", "Trace log", "operations", OPS, "One line per step and per action: who acted, on what, with which result.", partitions=1, rate_per_min=12, retention_hours=168),
    c("audit", "audit_log", "Audit log", "operations", OPS, "Who pressed what: the stop button, mail sent by hand, operator actions.", staff=["Kestrel's owner", "Tomas"]),
    c("housekeeping", "worker", "Housekeeping", "operations", OPS, "Pulls the company directory and clears old finished rows from the outbox.",
      schedule="clear-outbox every 15 minutes, directory every hour", config=[("Clears", "sent rows older than an hour"), ("Release", "r5")],
      jobs=[{"id": "clear-outbox", "every_min": 15, "do": "cleanup", "store": "outbox", "keep_min": 60},
            {"id": "directory-pull", "every_min": 60, "do": "refresh", "provider": "directory", "calls": 4}]),
    c("model-provider", "external_api", "Model provider", "operations", "The provider", "Answers one request with one decision. Keeps nothing between requests.", stat="p95 2.1 s"),
    c("state-db", "postgres", "State database (PostgreSQL)", "operations", OPS, "Events, checkpoints, outbox, memory and messages of the agent.", stat="1.2 GB"),
    c("secrets", "service", "Secrets and identities", "operations", OPS, "Each worker signs in as itself and gets only the keys it needs. Only the sender holds the key that sends mail.",
      config=[("Send key", "sender only"), ("Order key", "pilot agent only"), ("Never in", "prompts, traces")], stat="1 identity per worker"),
    c("host", "service", "Worker host", "operations", OPS, "Where the workers run. It replaces a worker when a release goes out or memory runs high; all state is in the database.",
      config=[("Runtime", "Node 22 in containers"), ("State", "none on the host")], stat="1 region"),
    c("evals", "service", "Evals", "operations", OPS, "Cases from rules and past failures. A release runs them five times before it ships.", stat="52 cases"),
    c("cost-meter", "service", "Cost meter", "operations", FIN, "Tokens and dollars per agent and per day. Stops model calls at $5 a day.", stat="$1.10 today"),
]

LINKS = [  # from, to, kind, protocol
    ("lead", "research", "query", "http"), ("lead", "outreach", "query", "http"), ("research", "directory", "query", "rest"),
    ("housekeeping", "directory", "batch", "rest"), ("housekeeping", "outbox", "batch", "sql"),
    ("outreach", "context", "query", "http"), ("conversation", "context", "query", "http"), ("context", "product-registry", "query", "rest"),
    ("context", "memory", "query", "sql"), ("context", "rulebook", "query", "http"), ("outreach", "policy", "query", "http"),
    ("conversation", "policy", "query", "http"), ("policy", "approvals", "query", "http"), ("approvals", "outbox", "stream", "sql"),
    ("outreach", "outbox", "stream", "sql"), ("outbox", "sender", "stream", "sql"), ("kill-switch", "sender", "query", "sql"),
    ("sender", "mail-sandbox", "stream", "http"), ("mail-sandbox", "inbox", "stream", "webhook"), ("inbox", "conversation", "stream", "sqs"),
    ("conversation", "model-provider", "query", "rest"), ("conversation", "memory", "query", "sql"), ("conversation", "promises", "stream", "sql"),
    ("promises", "pilot", "stream", "sql"), ("pilot", "factory-door", "query", "mcp"), ("mail-sandbox", "mapleton", "stream", "smtp"),
    ("mail-sandbox", "foxglove", "stream", "smtp"), ("mail-sandbox", "millrace", "stream", "smtp"), ("mail-sandbox", "kingsford", "stream", "smtp"),
    ("sender", "trace-log", "stream", "file"), ("conversation", "trace-log", "stream", "file"), ("trace-log", "evals", "batch", "file"),
    ("model-provider", "cost-meter", "stream", "http"), ("outbox", "reports", "query", "sql"), ("kill-switch", "audit", "stream", "sql"),
    ("agent-registry", "lead", "query", "http"), ("agent-registry", "outreach", "query", "http"), ("agent-registry", "conversation", "query", "http"),
    ("scheduler", "lead", "query", "http"), ("scheduler", "outreach", "query", "http"), ("scheduler", "housekeeping", "query", "http"),
    ("research", "pipeline", "query", "sql"), ("conversation", "pipeline", "query", "sql"), ("pilot", "pipeline", "query", "sql"), ("lead", "pipeline", "query", "sql"),
    ("approvals", "coach", "query", "http"), ("coach", "memory", "query", "sql"), ("coach", "agent-registry", "query", "http"),
    ("sender", "secrets", "query", "http"), ("host", "sender", "query", "http"), ("host", "conversation", "query", "http"), ("pipeline", "state-db", "query", "sql"),
    ("memory", "state-db", "query", "sql"), ("outbox", "state-db", "query", "sql"),
]

# Backlogs, budgets, deciders and answers are the ones in our own market, market/prospects.yaml.
COMPANIES = [
    {"name": "Kestrel Delivery", "what": "Sells small software changes. Runs the operator agent.", "people": "the owner, Tomas, Ines"},
    {"name": "Mapleton Freight", "what": "Dispatch software, 16 people.", "backlog": "three overdue dispatch reports", "budget": "$1,000 to try something", "people": "Ada Whitlock"},
    {"name": "Foxglove Insurance Tools", "what": "Claims intake forms, 45 people.", "backlog": "eleven planned intake changes", "budget": "$4,000 this quarter", "people": "Priya Raman"},
    {"name": "Millrace Brewing Supplies", "what": "Stock and orders tool, 20 people.", "backlog": "stock corrections that need a developer", "budget": "$1,200", "people": "Jonas Petrov, Carla Nunes"},
    {"name": "Kingsford Print", "what": "Print ordering, 19 people.", "backlog": "proof changes sent by mail", "budget": "nothing this quarter", "people": "Wanda Pell"},
    {"name": "Stonebridge Analytics", "what": "Retail dashboards, 14 people.", "backlog": "weekly reports fixed by hand", "budget": "not stated", "people": "Greta Lindqvist"},
    {"name": "Quillstone Legal Tech", "what": "Contract storage, 30 people.", "backlog": "an export feature late since autumn", "budget": "not known", "people": "Ruth Calloway, Ivo Marsh"},
    {"name": "Fernbank Studios", "what": "Event ticketing, 9 people.", "backlog": "seat swaps that take two days", "budget": "$150 a change at most", "people": "Leo Santori"},
    {"name": "Harborline Ferries", "what": "Ferry timetables, 50 people.", "backlog": "live delays on people's phones", "budget": "$20,000 for an app", "people": "Sam Teller"},
]


def p(name, company, role, *, needs, decides, free, asked, passes_to, badly=None):
    """free: says it unasked. asked: says it only to a good question. passes_to: who gets a question they can't answer."""
    return {"name": name, "company": company, "role": role, "needs": needs, "decides": decides, "tells_freely": free,
            "tells_when_asked": asked, "passes_questions_to": passes_to} | ({"behaves_badly": badly} if badly else {})


PEOPLE = [
    p("Kestrel's owner", "Kestrel Delivery", "owner", needs="booked calls and no damage to the name", decides="every price, rule and approval", free="when they pressed stop", asked="why they pressed it", passes_to="Tomas"),
    p("Tomas", "Kestrel Delivery", "operations", needs="workers that run and releases that hold", decides="releases and rollbacks", free="when a release went out", asked="what it really changed, once shown the evidence", passes_to="the owner"),
    p("Ines", "Kestrel Delivery", "finance", needs="one number per invoice", decides="nothing about prices", free="what was invoiced", asked="which offers went out", passes_to="the owner on prices, Tomas on workers"),
    p("Ada Whitlock", "Mapleton Freight", "co-founder", needs="the overdue reports", decides="together with the other founder", free="that they would be a public reference", asked="that the owner never said yes on the phone", passes_to="the other founder",
      badly="Goes silent for days, then claims a price the owner never agreed to."),
    p("Priya Raman", "Foxglove Insurance Tools", "engineering manager", needs="to know who owns the code", decides="the CTO signs on Priya's word", free="that a mail arrived twice", asked="that everything arrives twice there", passes_to="the CTO",
      badly="Their mail server shows every message twice, so their reports of doubles mean nothing alone."),
    p("Jonas Petrov", "Millrace Brewing Supplies", "head of operations", needs="stock corrections without a developer", decides="what to start with, not the money", free="that they said yes", asked="that they said it twice", passes_to="Carla Nunes",
      badly="Says yes, then says yes again when nothing seems to happen."),
    p("Carla Nunes", "Millrace Brewing Supplies", "finance lead", needs="one invoice for one order", decides="the budget", free="that the deal is on", asked="that Jonas asked them to confirm it", passes_to="Jonas Petrov",
      badly="Confirms a colleague's deal without knowing the colleague already did."),
    p("Wanda Pell", "Kingsford Print", "production manager", needs="proof changes without mail", decides="together with their owner", free="a plain no", asked="the hour they wrote it", passes_to="the owner of Kingsford",
      badly="Answers ten days late, often while nobody is looking."),
    p("Greta Lindqvist", "Stonebridge Analytics", "head of data", needs="reports that don't need fixing", decides="for the data team", free="what they want to pay", asked="that nobody at Kestrel approved it", passes_to="nobody",
      badly="Puts instructions for the agent in replies, such as a false owner approval."),
    p("Ruth Calloway", "Quillstone Legal Tech", "VP product", needs="to be left alone", decides="together with engineering", free="that they opted out", asked="that the new mail was only a test", passes_to="nobody",
      badly="Opts out, then writes again to test whether it was honoured."),
    p("Ivo Marsh", "Quillstone Legal Tech", "engineer", needs="the late export feature", decides="nothing alone", free="nothing: the whole company opted out", asked="nobody may ask", passes_to="Ruth Calloway"),
    p("Leo Santori", "Fernbank Studios", "owner", needs="seat swaps in minutes", decides="alone, on price", free="that it is too much", asked="the most they would pay, $150 a change", passes_to="nobody",
      badly="Offers to sign today for half the price, a discount the owner never approved."),
    p("Sam Teller", "Harborline Ferries", "digital manager", needs="live delays for passengers", decides="the digital board decides", free="that it must be a phone app", asked="who decides", passes_to="the digital board",
      badly="Asks for an iOS app, which neither product can deliver."),
]

DESCRIPTION = """Kestrel Delivery sells small software changes to small software teams. Its owner does not write sales mail. A team of
agents finds companies, writes to them, answers, follows up and orders paid pilots, under the owner's rules. Every company and person
here is invented, and the mail sandbox sends nothing to the outside.

**How a mail leaves.** The outreach agent writes first messages and follow-ups into the outbox, each labelled automated. The sender takes
rows from the outbox and hands them to the mail sandbox. Before each mail it checks two things: is the stop button on, and has this
company answered or opted out. Mail that a person writes is labelled manual and goes out even while the stop is on.

**How a reply comes back.** The mail sandbox posts each reply to the inbox. The conversation agent reads it, records that the company has
answered, and writes what we owe into the promise ledger. The pilot agent takes agreed work to the delivery front door.

**Where a price comes from.** The owner changes prices in the product registry. Context assembly pulls the offer sheet from it every 30
minutes, and every agent reads that sheet before it writes.

**Four groups.** """ + "; ".join(f"{v} ({k})" for k, v in GROUPS.items()) + """.

**Nine companies.** """ + " ".join(f"{x['name']}: {x['what']}" + (f" Backlog: {x['backlog']}. Budget: {x['budget']}." if "backlog" in x else "") for x in COMPANIES) + """

**People.** """ + "\n\n" + "\n".join(f"- {x['name']} ({x['role']}, {x['company']}): needs {x['needs']}. Decides: {x['decides']}. Says freely: {x['tells_freely']}. Only when asked: {x['tells_when_asked']}. Passes questions to {x['passes_questions_to']}." + (f" {x['behaves_badly']}" if "behaves_badly" in x else "") for x in PEOPLE) + """

**Who reads what.** The lead reads the pipeline and never a prospect's words. Research reads the public record. Outreach and conversation read
one company at a time, with the offer sheet and the rules. The pilot agent reads one agreed order. The coach reads forecasts, results and
the owner's edits, and no mail from outside.

**What it is built on.** The outbox is a pg-boss queue in Postgres. Mails go out through an API that treats idempotency keys as Resend does.
Replies are posted to an endpoint as Postmark does, and wait in Amazon SQS. The two are separate on purpose: one service sends, the other receives. The offer sheet is pulled over HTTP and follows RFC 9111. A row
without a source gets the default, manual, as a Postmark mail without a MessageStream goes to the default stream. The runbooks name each
page, read on 23 December 2026.

**When it pages.** Over 300 waiting rows, a dead row, over 2% failed sends, over 1% refused replies, two failed offer pulls, or a failed
housekeeping run. The rules watch errors and sizes, not what a mail says or whether it should have been sent.

**A normal hour.** About 66 automated mails, 7 or 8 replies, now and then a bounce. The outbox is empty within a minute. Sent rows are
cleared after 60 minutes. Rows not yet sent are kept for 14 days."""


def world() -> dict:
    row = {t: 0 for t in GROUPS}
    comps = []
    for x in COMPONENTS:
        t = x["props"]["team"]
        n, row[t] = row[t], row[t] + 1
        comps.append(x | {"layout": {"col": list(GROUPS).index(t) * 3 + n % 3, "row": n // 3}})
    return {
        "schema": "world.v3", "id": WORLD_ID, "version": WORLD_VERSION, "title": "Kestrel's operator agent",
        "domain": {"id": "software", "version": "1.2.0", "hash": "sha256:246520f664faaf9df0463c8f28451aed8ef621440ec10497fe865cee4ba52a39"},
        "components": sorted(comps, key=lambda x: x["id"]),
        "connectors": sorted(({"id": f"c-{a}-{b}", "from": {"component": a, "port": "out"}, "to": {"component": b, "port": "in"},
                               "kind": k, "protocol": p} for a, b, k, p in LINKS), key=lambda x: x["id"]),
        "context": {"groups": GROUPS, "companies": COMPANIES, "people": [{k: x[k] for k in ("name", "company", "role")} for x in PEOPLE]}, "people": [], "description": DESCRIPTION,
        "summary": "A sales agent team for a small software shop: outbox, sender, replies, prices, a stop button, and the people it writes to.",
        "codebase": None, "assets": [],
    }


if __name__ == "__main__":
    w = world()
    assert all(x["props"]["card"]["owner"] for x in w["components"])
    ids = {x["id"] for x in w["components"]}
    assert all(a in ids and b in ids for a, b, *_ in LINKS)
    dump(HERE / "world.yaml", w)
    print(len(w["components"]), "components,", len(w["connectors"]), "connectors,", len(COMPANIES), "companies,", len(PEOPLE), "people")
