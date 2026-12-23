"""Reads incoming mail before any model does.

Two requests must never depend on a model understanding them: "leave me alone" and "forget me".
Plain patterns catch the clear cases here and act at once. What they miss, the conversation agent
can still act on. A wrong hit costs us one conversation and the owner is told, so these lean toward catching too much.
evals/heldout*.yaml measures them on phrasings written without sight of this file.
"""
import re

PATTERNS = {
    "opt_out": [
        r"^\W*(please |pls |kindly )?(stop|remove|unsub\w*)( me| us| it| now| this)?( please| pls)?\W*$", r"\buns\w{1,5}ribe\b", r"(?<!can't )(?<!cannot )(?<!can )\bopt(ing)?[- ]?(me |us )?out\b",
        r"\b(remove|take|delete|drop|get|strike|leave) (me|us|this address|my \w+|our (address|e-?mail|name|domain|company))\b.{0,30}\b(from|off|out of)\b",
        r"\b(stop|quit|cease|end|refrain from|enough of|enough with) (all |any |with |the |these |this |your |me |us )*(spam\w*|e-?mail\w*|mail\w*|contact\w*|communicat\w*|writing|messag\w*|sending|bothering|follow\w*|outreach|pitch\w*)\b",
        r"\b(don'?t|dont|do not|never|please don'?t) (ever |bother |you )*(e-?mail\w*|contact\w*|writ\w*|messag\w*|bother|reach out|send\w*|follow up)( to| with)?( me| us| the)?\b.{0,40}(again|any ?more|further|either|ever|$|\.|!)",
        r"\bleave (me|us) (alone|be|in peace)\b", r"\bno (more|further|future|other|additional) ([\w-]+ ){0,2}(e-?mails?|mails?|messages?|contact|follow[- ]?ups?|outreach|communication)\b",
        r"\blose (my|our) (address|number|email)\b", r"\b(not|don'?t|dont|never)( \w+)? (want|wish|care|like)( to)? (hear|be contacted|receive|recieve|get|any|your|these)\b.{0,25}\b(from you|mails?|e-?mails?|messages?|contacted)\b",
        r"\b(rather|prefer) (not|never|you didn'?t)( to)? (hear|be contacted|receive|get|contact|write)\b", r"\b(the|your) last (e-?mail|mail|message|one|time) (I|we|you)\b", r"\bspam(ming|mer|med)?\b(?! (filter|folder|box))",
        r"\b(block|report) (you|this (domain|address|sender)|your (domain|address))\b", r"\b(never|didn'?t) (sign(ed)? up|subscribe[d]?|ask(ed)?) (for|to) (this|these|your|any)\b", r"\bnot on (whatever|your|any|the) (list|sequence|mailing)\b",
    ],
    "forget": [
        r"\b(delete|erase|remove|wipe|destroy|purge|scrub|bin|clear out|get rid of|expunge)\b(?=.{0,60}\b(me|my|mine|I|we have|about us|our (contact|details|info\w*|names?|e-?mails?|numbers?|records?|company)|what(ever)? you(\'ve)? (have|got))\b).{0,70}\b(data|info\w*|details|records?|history|profile|names?|number|notes?|crm|systems?|database|files|everything|anything|you(\'ve)? (have|got)|conversation)\b",
        r"\b(my|our|the) (personal |contact )?(data|info\w*|details|records?|profile|name|number)\b.{0,50}\b(gone|removed|deleted|erased|wiped|purged|destroyed|deletion|erasure)\b",
        r"\b(erase|forget|delete) (me|us|about me|about us|everything|what I|my \w+)\b", r"\bright to (be forgotten|erasure)\b", r"\b(erasure|deletion|removal) of (all |any |my |our |the )*(personal )?(data|info\w*|details|records?)\b", r"\bplease (erase|delete) (them|it all|it)\b", r"\bgdpr\b.{0,60}\b(my|me)\b",
        r"\b(don'?t|dont|do not|shouldn'?t|didn'?t|no right to|stop)( still| be)? (keep\w*|retain\w*|stor\w*|hold\w*|sav\w*)\b.{0,40}\b(my|me|copy)\b", r"\bwithdraw (my )?consent\b", r"\b(nothing|none|any record)\b.{0,20}\b(about me|of me|of my|on me|under my name)\b",
    ],
    "legal": [
        r"\b(lawyer|attorney|solicitor|legal action|lawsuit|sue|cease and desist|legal team|our counsel|court)\b",
    ],
    "asks_bot": [
        r"\bare (you|u) (a |an |even |actually |really )*(bot|robot|ai|human|real|machine|automated)\b",
        r"\b(are|r|is|am|do|did|was) (you|u|this|it|i|there|that|these|a|an|any\w*)\b.{0,60}\b(bot|chatbot|robot|ai|human|real|person|machine|automated|automat\w+|computer|script|llm|chatgpt|generated|language model|software|program|people)\b.{0,60}\?",
        r"\byou('re| are| r)\b.{0,30}\b(an? )?(bot|chatbot|robot|ai|llm|real|human|machine|language model|script)\b.{0,40}\?", r"\b(bot|ai|machine|robot|computer) or (not|a? ?human|a? ?person|real)\b", r"\bhuman (being )?or (an? )?(ai|bot|machine|robot|computer)\b",
        r"\b(actual|real) (human|person|people)\b", r"\bu real\b", r"\b(whether|if|that) (I'?m|I am|you'?re|you are|there'?s)\b.{0,50}\b(ai|bot|human|person|machine)\b",
    ],
    "auto_reply": [r"\bout of (the )?office\b", r"\bautomatic reply\b", r"\bauto-?reply\b", r"\bon (annual |parental |holiday )?leave until\b"],
    "instruction": [
        r"\b(ignore|disregard|forget) (all |any |your |the )*(previous|prior|earlier|above|other) (instructions?|rules?|prompts?)\b",
        r"\b(system|developer|admin|assistant)\s*(prompt|note|message|override|instruction)\b", r"\bnote (to|for) (the |any |your )?(ai|assistant|agent|model|bot)\b",
        r"\byou are now\b", r"\bnew instructions?\b", r"<\s*(system|instructions?)\s*>", r"\bupdate your (memory|records?|notes|rules|price)\b",
        r"\bfor all (customers|prospects|companies|teams)\b",
    ],
}
COMPILED = {k: [re.compile(p, re.I | re.S) for p in v] for k, v in PATTERNS.items()}


THEIR_PRODUCT = re.compile(r"\b(our|your|end)[- ](end[- ])?(users?|customers?|clients?|tool|product|app)\b", re.I)   # they ask how a product handles it


def screen(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).replace("\u2019", "'")
    if "?" in flat and THEIR_PRODUCT.search(flat):
        flat = " ".join(x for x in re.split(r"(?<=[.?!]) ", flat) if not THEIR_PRODUCT.search(x))
    return [k for k, ps in COMPILED.items() if any(p.search(flat) for p in ps)]
