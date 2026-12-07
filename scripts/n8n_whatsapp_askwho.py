# -*- coding: utf-8 -*-
"""Every tenant is asked their name, address and flat, and the ticket opens on what they say (7 Dec).

    python scripts/n8n_sandbox.py --apply --with n8n_labels_he,n8n_whatsapp_askwho --fresh-memory
                                                          # into the SANDBOX copy only
    python scripts/n8n_whatsapp_askwho.py                 # dry run against live
    python scripts/n8n_whatsapp_askwho.py --doc           # write the prompt edits into prompt.md (at the live step)
    python scripts/n8n_whatsapp_askwho.py --dump F        # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_askwho.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_askwho.py --restore       # put the live snapshot back

WHY. Homies' onboarding meeting, 6 Dec (local/meetings/2026-12-06-chatbot-onboarding-session.md, item 2): OXS is
not always right about who writes from a number. A new tenant is not in it yet, a tenant moves, an owner has
several flats. So Michael should ask every tenant their name, address and flat, also when OXS knows the number (Or;
Yariv: "even though it knows it from OXS"). Proposed to Ido and Yariv on 7 Dec, and agreed: after the tenant says
what it is about, and before Michael opens a ticket or checks anything in their account, he asks every tenant, a
known one too, "מה השם שלך, ובאיזו כתובת ודירה מדובר?". When the answer is not what OXS has, the ticket opens on
what the tenant said, and the team sees the difference in a note.

WHAT CHANGES.
  The prompt. The paragraph that told Michael a tenant on file is never asked his name, building or flat
  ("מבחינתך הוא כבר אמר לך אותם") is replaced by the rule: one question, once in the conversation, right after the
  tenant says what it is about, before any other question and before any tool. A tenant on file is asked too, and
  his answer, not the record, goes to the tools. Not in an emergency, not about gas. What he already said is not
  asked again, and what he will not give is left out. A tool's answer about another flat is said to be that flat's.
  The question whether to open a ticket, which names the building and flat (3 Dec, epoch 119), is kept word for
  word. Five more sentences put the building and flat later ("רק כשכבר ברור שיש קריאה לפתוח", "שלב אחר, כשאתה כבר
  פותח את הקריאה", the payment link's "לא שם, לא טלפון ולא דירה", the status lookup's "גם בלי כתובת", the tap's
  "תבקש אחר כך"); each now says the new order. Nothing else is added.
  Four tools. open_request takes the name the tenant gave and the flat he gave over the brackets' (the service
  still names the ticket from the record when the given name is part of the record's). get_balance,
  get_payment_link and get_request_status are called once the one question is answered, and ask nothing else
  first. get_balance's `unit` stays empty although every tenant now names his flat: the lookup filters his charges
  by it, so a flat that is not his returns a zero balance, which would read as an all-clear.
  Four nodes, after the reply goes out (drawn below `Type for a moment`, so executionOrder v1 runs them after the
  send chain and a Code node never delays a reply):
    `Ticket opened now?`   finds a ticket open_request opened this turn, also in a first draft Try again threw away;
    `Read the new ticket`  reads its building, flat and name from Supabase, as the service stored them (the
                           building is the canonical address, the same string residents.building holds: 8,326 of
                           8,326 residents and every WhatsApp ticket with a building, checked 7 Dec);
    `Differs from OXS?`    holds them against what `Who is writing?` found for the number
                           (scripts/n8n_whatsapp_askwho_differs.js; scripts/check_askwho.test.ts);
    `Note the difference`  leaves a private note in the conversation, the way the hand-over's `Page the
                           department` does (the bot's token; Sort drops private notes, so it is no takeover).
  Nobody on file for the number: nothing to compare, no note. A ticket folded into one already open: no note.
  One gate. `A word first?` (askwho v1) holds the payment note, "one moment, I'm checking it now", until Michael has
  asked who is writing in this chat: not on a conversation's first message, and only when one of the chat's last
  twelve messages was him asking the name and the address or flat. Without it the phone read "checking it now", then
  the question (wa_qa known_pay, 7 Dec). A held note costs nothing; the answer and the link still come.
  Memory one epoch up on live; a new memory round in the sandbox.

NOT CHANGED: the service. It already opens the ticket on the building and flat it is given, links the resident who
lives at that flat (not the number's), and stores the name given unless it is part of the record's.

The incoming phone agent's twin is owed (chatbot first).

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py.
"""
import copy
import hashlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
from n8n_whatsapp_ionly import WORKFLOW_ID, once, prompt_of, tools_of, snapshot, restore  # noqa: E402
from n8n_whatsapp_patch import layout_complaints  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-askwho.json")
DOC = os.path.join(W.ROOT, "docs", "features", "11-whatsapp-bot", "prompt.md")
KEY_RE = re.compile(r"^=\{\{ \$json\.to \}\}-(\d+)$")

# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------
# The identity paragraph, whole (661 characters on 7 Dec, fingerprint 03ce9d09abbb). Found by its first and last
# words and checked by its fingerprint, so nothing else is ever cut with it.
WHO_START = "לפעמים כתוב לך בסוגריים שהפונה מזוהה במערכת"
WHO_END = "אם הוא מספר על בניין אחר, ממשיכים לפי מה שהוא אומר."
WHO_OLD_HASH = "03ce9d09abbb"
ASK_WHO = (
    "כל דייר שכותב לך על עניין משלו, תקלה, קריאה, בקשה, תשלום או יתרה, אתה שואל פעם אחת בשיחה מה השם שלו ובאיזו "
    "כתובת ודירה מדובר, וזאת החלטה של ההנהלה. אתה שואל את זה מיד אחרי שהוא סיפר לך במה מדובר, לפני כל שאלה אחרת "
    "ולפני שאתה עושה בשבילו משהו עם הכלים שלך, בשאלה אחת קצרה, כמו \"מה השם שלך, ובאיזו כתובת ודירה מדובר?\". גם "
    "כשכתוב לך בסוגריים שהפונה מזוהה במערכת, עם השם, הבניין והדירה שלו, אתה שואל: הרשומות לא תמיד מעודכנות, דייר "
    "חדש עוד לא מופיע בהן, ולחלק מהדיירים יש כמה דירות. מה שקובע זה מה שהוא עונה לך, ואת זה אתה מעביר לכלים. "
    "במקרה חירום ובגז אתה לא שואל את זה. מה שהוא כבר אמר לך מזה בשיחה אתה לא שואל שוב, ומה שהוא לא רוצה למסור "
    "אתה לא מבקש שוב, וממשיך בלעדיו. וכשכלי מחזיר לך משהו על בניין או דירה אחרים מאלה שהוא אמר לך, אתה אומר לו "
    "לאיזו דירה זה שייך, ולא מניח שזאת שלו. לפני שאתה פותח קריאה, אתה מוודא איתו את המקום באותה שאלה שבה אתה "
    "שואל אם לפתוח, כמו \"לפתוח קריאה על המעלית בהרצל 10, ולרשום אותה על דירה 4?\", וכשהקריאה נפתחת, אתה אומר לו "
    "באותה הודעה באיזה בניין פתחת אותה ועל איזו דירה רשמת אותה.")
MARK = "מה השם שלך, ובאיזו כתובת ודירה מדובר?"

PROMPT_EDITS = (
    # Owned by the fault paragraph since 13 Aug: the building and flat only once a ticket is sure. Now they come first.
    ("וממשיכים לפי התשובה. את הבניין והדירה מבקשים רק כשכבר ברור שיש קריאה לפתוח. נזילה",
     "וממשיכים לפי התשובה. נזילה"),
    ("אז כשהוא שואל מה קורה עם הקריאה שלו אתה קורא לכלי קודם, גם בלי מספר קריאה ובלי כתובת, ועונה ממה שחזר; מספר "
     "או כתובת אתה מבקש רק אם הכלי לא מצא כלום.",
     "אז כשהוא שואל מה קורה עם הקריאה שלו אתה קורא לכלי, גם בלי מספר קריאה, ועונה ממה שחזר; מספר קריאה אתה מבקש "
     "רק אם הכלי לא מצא כלום."),
    ("אז אין מה לשאול לפני כן, לא שם, לא טלפון ולא דירה.",
     "אז חוץ מהשאלה על השם, הכתובת והדירה, אין מה לשאול לפני כן."),
    ("שאלה אחת ולא שתיים: את הבניין ואת הדירה תבקש אחר כך, כשאתה כבר פותח את הקריאה.",
     "שאלה אחת ולא שתיים: את השם, הכתובת והדירה תשאל אחר כך, אחרי שהוא סיפר מה קרה."),
    ("באיזה בניין ואיזו דירה זה שלב אחר, כשאתה כבר פותח את הקריאה או מאמת כתובת, ולא באותה הודעה שבה שאלת מה קרה. "
     "בניין ודירה יחד, בשאלה אחת, וגם כשהתקלה ברכוש המשותף, בכל מקום בו:",
     "השם, הכתובת והדירה הם השאלה הבאה, אחרי שהוא סיפר מה קרה, ולא באותה הודעה שבה שאלת מה קרה, והם באים יחד, "
     "בשאלה אחת, וגם כשהתקלה ברכוש המשותף, בכל מקום בו:"),
)


def edit_prompt(text):
    """The identity paragraph replaced, then PROMPT_EDITS, each exactly once."""
    assert text.count(WHO_START) == 1 and text.count(WHO_END) == 1, "the identity paragraph is not there once"
    a = text.index(WHO_START)
    b = text.index(WHO_END) + len(WHO_END)
    old = text[a:b]
    got = hashlib.sha256(old.encode("utf-8")).hexdigest()[:12]
    assert got == WHO_OLD_HASH, "the identity paragraph changed since 7 Dec (%s): read it first" % got
    text = text[:a] + ASK_WHO + text[b:]
    for old, new in PROMPT_EDITS:
        text = once(text, old, new)
    return text


# ---------------------------------------------------------------------------
# The tools: (node, field, old, new). jsonBody holds $fromAI's parameter docs, inside double quotes: no " in them.
# ---------------------------------------------------------------------------
TOOL_EDITS = (
    ("open_request", "toolDescription",
     "It also needs who is reporting. A tenant on file for the number they write from is named from the record, so "
     "you send no name and never ask them for one. When it opens nothing and answers need_name, nobody is on file "
     "for that number:",
     "It also needs who is reporting: send as reporter_name the name they gave you when you asked who they are, as "
     "every tenant is asked, a tenant on file for the number they write from too. When it opens nothing and answers "
     "need_name, they gave no name and nobody is on file for that number:"),
    ("open_request", "jsonBody",
     "When the message says in brackets that the sender is identified in the system, the apartment written there is "
     "the answer: confirm it with them in the question whether to open, never ask for it as if unknown, and send it. "
     "Send it whenever they gave it.",
     "Send the apartment they told you when you asked them: the one in brackets is what our records say, and when "
     "they told you another, theirs goes. Send it whenever they gave it."),
    ("open_request", "jsonBody",
     "The name of the person reporting, as they wrote it in this chat. Leave it empty rather than guess: a tenant on "
     "file for their number is named from the record.",
     "The name of the person reporting, as they wrote it in this chat when you asked who they are. Leave it empty "
     "rather than guess: only then is a tenant on file for their number named from the record."),
    ("get_balance", "toolDescription",
     "It knows who is writing from the number the message comes from: call it straight away, before asking anything.",
     "It knows who is writing from the number the message comes from, so it needs nothing from them: call it once "
     "they have replied to the one question every tenant gets, their name and which address and apartment, and ask "
     "nothing else first."),
    ("get_balance", "toolDescription",
     "The lookup finds the resident's own apartment by itself: never ask which apartment or whether they mean a "
     "specific one.",
     "The lookup finds the resident's own apartment by itself: never ask again which apartment or whether they mean "
     "a specific one."),
    ("get_balance", "jsonBody",
     "Almost always empty: the lookup finds the resident's own apartment by itself. Fill it only when the resident "
     "has already named a specific apartment on their own. NEVER ask which apartment or whether they mean a specific "
     "one — call without it.",
     "Almost always empty: the lookup finds the resident's own apartment by itself, also after they told you their "
     "address and apartment. Fill it only when they asked about one specific apartment out of several they own. "
     "NEVER ask again which apartment or whether they mean a specific one — call without it."),
    ("get_payment_link", "toolDescription",
     "Call the moment a resident wants to pay,",
     "Call it when a resident wants to pay,"),
    ("get_payment_link", "toolDescription",
     "It needs NOTHING from them: the number they are writing from is matched to their apartment on our side. Do "
     "not ask for a name, a phone number, a building or an apartment first, do not call get_balance first, and do "
     "not ask whether they want the link; call this, then answer.",
     "It needs nothing from them: the number they are writing from is matched to their apartment on our side. Ask "
     "nothing first beyond the one question every tenant gets, their name and which address and apartment: no "
     "phone number, do not call get_balance first, and do not ask whether they want the link; call this, then "
     "answer."),
    ("get_request_status", "toolDescription",
     "Call it at once, with whatever they gave, even nothing: the number they write from finds their own tickets, "
     "so you never ask for a reference, a building or an apartment before calling.",
     "Call it once they have replied to the one question every tenant gets, their name and which address and "
     "apartment, with whatever they gave: the number they write from finds their own tickets, so you never ask for "
     "a reference before calling."),
    ("get_request_status", "toolDescription",
     "only then do you ask for the reference or the building;",
     "only then do you ask for the reference;"),
)
for _node, _field, _old, _new in TOOL_EDITS:
    if _field == "jsonBody":
        assert '"' not in _new and "}}" not in _new, _new

# ---------------------------------------------------------------------------
# The payment note waits for the question (askwho v1)
# ---------------------------------------------------------------------------
# `Worth a word?` writes "one moment, I'm checking it now" before a payment link, and `A word first?` decides in code
# whether it goes out (1 Oct: a gatekeeper model's NONE is no guard). Now that every tenant is asked who he is before
# anything is checked, the answer to a first payment ask is that question, and the phone read "checking it now", then
# "what's your name?" (wa_qa known_pay, 7 Dec). So the note goes out only mid-conversation, and only when one of the
# chat's last twelve messages (`Anything newer?`, read before the note) was Michael asking the name and the address or
# flat. Held, it costs nothing: the answer still comes, and a link still comes in two parts. When the rows cannot be
# read the note goes as before.
WORD_END = "; })() }}"
ASKED_WHO = (
    " && (() => { const awv = 'askwho v1'; let mid = false; try { mid = $('Still the last word?').first().json.greeted "
    "=== true; } catch (e) { mid = false; } if (!mid) return false; let rows = null; try { rows = $('Anything newer?')"
    ".all().map((i) => (i && i.json) || {}); } catch (e) { rows = null; } if (!rows || !rows.length) return true; "
    "return rows.some((r) => { const b = r.direction === 'outbound' ? String(r.body || '') : ''; return /[?]/.test(b) "
    "&& /השם שלך|השם המלא|שמך|איך קוראים לך|שם מלא/.test(b) && /כתובת|בניין|דירה/.test(b); }); })()")
assert "}}" not in ASKED_WHO and '"' not in ASKED_WHO


def hold_word(left):
    """`A word first?`'s condition with the question's check added after the transfer and cheque hold."""
    if not left.endswith(WORD_END) or "ackhold v2" not in left or "askwho v" in left:
        sys.exit("REFUSING: `A word first?` does not end the way it did on 7 Dec (ackhold v2), or already waits.")
    return left[:-len(WORD_END)] + ASKED_WHO + WORD_END

# ---------------------------------------------------------------------------
# The four nodes, and a note on the canvas over them
# ---------------------------------------------------------------------------
OPENED, READ, DIFFERS, NOTE, STICKY = ("Ticket opened now?", "Read the new ticket", "Differs from OXS?",
                                       "Note the difference", "Details differ from OXS")
ADDED = (OPENED, READ, DIFFERS, NOTE, STICKY)
CHANGED = ["Answer the resident", "open_request", "get_balance", "get_payment_link", "get_request_status",
           "A word first?"]
TICKET_JS = io.open(os.path.join(HERE, "n8n_whatsapp_askwho_ticket.js"), encoding="utf-8").read().replace("\r\n", "\n")
DIFFERS_JS = io.open(os.path.join(HERE, "n8n_whatsapp_askwho_differs.js"), encoding="utf-8").read().replace("\r\n", "\n")
STICKY_TEXT = (
    "## Details differ from OXS (7 Dec)\n"
    "Every tenant is asked their name, address and flat, and a ticket opens on what they say (Ido and Yariv). "
    "These run after the reply goes out (drawn below Type for a moment). Ticket opened now? finds a ticket "
    "open_request opened this turn, Read the new ticket reads its building, flat and name, and Differs from OXS? "
    "holds them against what Who is writing? found for the number. When they differ, Note the difference leaves a "
    "private note in the conversation for the team. Owned by scripts/n8n_whatsapp_askwho.py.")


def new_nodes(by):
    """Built from their neighbours in the workflow given, so a sandbox copy (its account and token already swapped
    by scripts/n8n_sandbox.py) gets its own URL and credential."""
    who = by["Who is writing?"]
    rest = who["parameters"]["url"].split("/rest/v1/")[0]
    assert rest.startswith("=https://") and rest.endswith(".supabase.co"), rest
    shown = by["Show it in Open"]
    url = shown["parameters"]["url"]
    assert url.endswith("/toggle_status") and "/conversations/{{ $('Sort').first().json.conv_id }}" in url, url
    retry = {"onError": "continueRegularOutput", "retryOnFail": True, "maxTries": 3, "waitBetweenTries": 3000}
    return [
        {"id": "askwho-opened", "name": OPENED, "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [1920, 240], "parameters": {"jsCode": TICKET_JS}},
        dict({"id": "askwho-read", "name": READ, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
              "position": [2160, 240],
              "parameters": {
                  "method": "GET",
                  "url": rest + "/rest/v1/requests?reference=eq.{{ encodeURIComponent($json.reference) }}"
                                "&select=reference,building,reported_unit,reported_by_name",
                  "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
                  "options": {"timeout": 5000}},
              "credentials": copy.deepcopy(who["credentials"])}, **retry),
        {"id": "askwho-differs", "name": DIFFERS, "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [2400, 240], "parameters": {"jsCode": DIFFERS_JS}},
        dict({"id": "askwho-note", "name": NOTE, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
              "position": [2640, 240],
              "parameters": {
                  "method": "POST",
                  "url": url[:-len("/toggle_status")] + "/messages",
                  "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
                  "sendBody": True, "specifyBody": "json",
                  "jsonBody": "={{ JSON.stringify({ content: $json.note, message_type: 'outgoing', private: true }) }}",
                  "options": {"timeout": 15000}},
              "credentials": copy.deepcopy(shown["credentials"])}, **retry),
        {"id": "askwho-sticky", "name": STICKY, "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
         "position": [1920, 60], "parameters": {"width": 960, "height": 340, "color": 4, "content": STICKY_TEXT}},
    ]


def askwho(wf):
    """The workflow (live, or a sandbox copy of it) with the prompt, the four tools and the four nodes. Not memory."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    opts = by["Answer the resident"]["parameters"]["options"]
    word = by["A word first?"]["parameters"]["conditions"]["conditions"]
    if MARK in opts["systemMessage"]:
        assert OPENED in by, "the prompt has the question but the nodes are missing"
        assert "askwho v1" in word[0]["leftValue"], "the prompt has the question but the payment note does not wait"
        return out
    opts["systemMessage"] = edit_prompt(opts["systemMessage"])
    for node, field, old, new in TOOL_EDITS:
        p = by[node]["parameters"]
        p[field] = once(p[field], old, new)
    if len(word) != 1 or word[0].get("id") != "word":
        sys.exit("REFUSING: `A word first?` has %d conditions. Read it first." % len(word))
    word[0]["leftValue"] = hold_word(word[0]["leftValue"])
    assert not any(name in by for name in ADDED), "a node of this change is already there"
    out["nodes"] += new_nodes(by)
    c = out["connections"]
    # The reply branch: its first output already goes to Type for a moment, Log reply and Team note this turn?.
    c["Reply usable?"]["main"][0].append({"node": OPENED, "type": "main", "index": 0})
    c[OPENED] = {"main": [[{"node": READ, "type": "main", "index": 0}]]}
    c[READ] = {"main": [[{"node": DIFFERS, "type": "main", "index": 0}]]}
    c[DIFFERS] = {"main": [[{"node": NOTE, "type": "main", "index": 0}]]}
    return out


def problems(wf):
    """What would make the four nodes run in the wrong place or at the wrong time."""
    by = {n["name"]: n for n in wf["nodes"]}
    out = []
    targets = [t["node"] for t in wf["connections"]["Reply usable?"]["main"][0]]
    if OPENED not in targets:
        out.append("%s does not hang from Reply usable?'s reply branch" % OPENED)
    elif by[OPENED]["position"][1] <= by["Type for a moment"]["position"][1]:
        out.append("%s is drawn above Type for a moment, so it would run before the reply goes out" % OPENED)
    for a, b in ((OPENED, READ), (READ, DIFFERS), (DIFFERS, NOTE)):
        if [t["node"] for t in wf["connections"].get(a, {}).get("main", [[]])[0]] != [b]:
            out.append("%s does not lead to %s alone" % (a, b))
    if wf["connections"].get(NOTE):
        out.append("%s leads somewhere" % NOTE)
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_askwho: the same change, on the SANDBOX copy."""
    out = askwho(bot)
    bad = problems(out)
    assert not bad, bad
    return out


def doc():
    """Write the prompt edits into prompt.md, inside the System prompt section only (at the live step)."""
    raw = io.open(DOC, encoding="utf-8", newline="").read()
    head, sep, fence = raw.partition("## System prompt")
    if not sep:
        sys.exit("REFUSING: no '## System prompt' heading in prompt.md.")
    if MARK in fence:
        print("prompt.md already carries the edits.")
        return
    io.open(DOC, "w", encoding="utf-8", newline="").write(head + sep + edit_prompt(fence))
    print("prompt.md: the identity paragraph and %d sentences rewritten in the System prompt section."
          % len(PROMPT_EDITS))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--doc" in sys.argv:
        return doc()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov: sandbox "
                 "first). Test it with scripts/n8n_sandbox.py --apply --with n8n_labels_he,n8n_whatsapp_askwho first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    key = by["Conversation so far"]["parameters"].get("sessionKey") or ""
    m = KEY_RE.match(key)
    if not m:
        sys.exit("REFUSING: the memory key %r is not the epoch form. Read live first." % key)
    if MARK in prompt_of(live):
        print("Nothing to do. Live already asks every tenant their name, address and flat, epoch %s." % m.group(1))
        return
    epoch = int(m.group(1)) + 1
    new_key = "={{ $json.to }}-%d" % epoch

    new = askwho(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = sorted(n["name"] for n in new["nodes"] if n["name"] in by and n != by[n["name"]])
    added = sorted(n["name"] for n in new["nodes"] if n["name"] not in by)
    if changed != sorted(CHANGED) or added != sorted(ADDED) or len(new["nodes"]) != len(live["nodes"]) + len(ADDED):
        sys.exit("REFUSING: unexpected nodes would change: %s, added %s" % (changed, added))
    wires = sorted(k for k in set(new["connections"]) | set(live["connections"])
                   if new["connections"].get(k) != live["connections"].get(k))
    if wires != sorted(["Reply usable?", OPENED, READ, DIFFERS]):
        sys.exit("REFUSING: unexpected wires would change: %s" % wires)
    bad = problems(new)
    worse = sorted(layout_complaints(new["nodes"]) - layout_complaints(live["nodes"]))
    if bad or worse:
        sys.exit("REFUSING:\n  " + "\n  ".join(bad + worse))
    if W.MEMORY_EPOCH != epoch:
        print("note     : n8n_whatsapp.MEMORY_EPOCH is %d; the live step moves it to %d with the new fingerprints."
              % (W.MEMORY_EPOCH, epoch))
        if apply:
            sys.exit("REFUSING: move the repo's epoch first.")
    elif prompt_of(new) != W.system_prompt():
        sys.exit("REFUSING: the would-be prompt is not docs/features/11-whatsapp-bot/prompt.md's. Run --doc first.")
    else:
        W.check_memory_epoch(prompt=prompt_of(new), tools=tools_of(new))
    nb["Conversation so far"]["parameters"]["sessionKey"] = new_key
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("prompt   : %s -> %s (%d -> %d characters)" % (W.epoch_hash(prompt_of(live)), W.epoch_hash(prompt_of(new)),
                                                        len(prompt_of(live)), len(prompt_of(new))))
    print("tools    : %s -> %s" % (W.epoch_hash(tools_of(live)), W.epoch_hash(tools_of(new))))
    print("memory   : %s -> %s (every buffer starts fresh)" % (key, new_key))
    print("changed  : %s" % ", ".join(changed + ["Conversation so far"]))
    print("added    : %s" % ", ".join(added))
    print("wires    : %s" % ", ".join(wires))
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new["nodes"], new["connections"], path)
        print("dumped   : %s (the would-be workflow, secret replaced)" % path)
    if not apply:
        print("\nDry run. The live step is --doc, the epoch and pins, then --apply --owner-approved, after the "
              "sandbox run.")
        return

    if snapshot(live, SNAPSHOT):
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {
        "name": live["name"], "nodes": new["nodes"], "connections": new["connections"],
        "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    bb = {n["name"]: n for n in back["nodes"]}
    print("\nwritten  : %d nodes, active=%s" % (len(back["nodes"]), back.get("active")))
    for node in CHANGED + list(ADDED) + ["Conversation so far"]:
        print("  %s: %s" % (node, "as written" if node in bb and bb[node]["parameters"] == nb[node]["parameters"]
                            else "DIFFERS"))
    print("  wires: %s" % ("as written" if all(back["connections"].get(k) == new["connections"].get(k)
                                              for k in wires) else "DIFFER"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
