# -*- coding: utf-8 -*-
"""Before a ticket, Michael gets the picture: what and where, when or how often when it matters, a photo, and the place confirmed (29 Nov).

    python scripts/n8n_sandbox.py --apply --with n8n_whatsapp_intake --fresh-memory   # into the SANDBOX copy only
    python scripts/n8n_whatsapp_intake.py                     # dry run against live
    python scripts/n8n_whatsapp_intake.py --doc               # write the prompt edits into prompt.md (at the live step)
    python scripts/n8n_whatsapp_intake.py --dump F            # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_intake.py --apply --owner-approved   # live, only after the owner approved the sandbox run
    python scripts/n8n_whatsapp_intake.py --restore           # put the live snapshot back

WHY. Yariv, forwarded by the owner on 29 Nov, after the noise ticket 255-1452-26 (26 Nov, Bar Kochba 23): Michael
asked one question ("where does the noise come from, what kind?"), then "should I open a ticket?", and opened it on
"yes", with nothing in it but "loud noise all night from the pump room". *"He needs to ask questions: do you know
where the noise is coming from? Do you maybe have a photo? ... Let's verify your address, let's verify which apartment
you're in ... he has to dig all the details out of them a bit."* The owner: *"fix it so he asks those before opening,
the when or how often only when applicable"*, then: *"i want to create a sandbox first so we dont touch the prod with
something that is not proven"*. So this edit goes into the sandbox copy first (`sandbox()`), and reaches live only
with `--owner-approved`.

WHAT CHANGES (the same in the sandbox and on live):
  The prompt     before any ticket, short questions, one at a time: what exactly and where (the flat or the common
                 parts, which spot); when it happens, since when or how often only when that matters (noise, a leak
                 that comes back), never for what is plain (a dead bulb); a photo, sent here, if they have one, never
                 a condition; nothing asked twice. Then the place is confirmed in the question whether to open (the
                 building and flat to be recorded). A recognised sender's place is confirmed that way too, where it
                 used to be named only after the ticket opened. A lift's details come before the ticket, not after.
  open_request   called once the picture is there, the place confirmed and the yes given, not "as soon as" what
                 and where are known; the recognised sender's apartment is confirmed, never asked for.
  get_payment_link (3 Dec, Yariv on #135: "אני צריך בקשה שהבוט ישאל מה הכתובת של הבניין"; the owner: "the bot
                 should always ask for the address") with no link: the payment ticket goes through the same
                 question, naming the building and flat even when the tenant already gave them, and opens only on
                 the yes. It used to say "if you do not yet have their building and apartment, ask ...; then open
                 the payment ticket", so #135 (address in its first line) was never asked, and on 1 Dec the sandbox
                 opened one with no yes. The function's note says the same (sandbox_function.py PAY_ROUTE_NEW).
  Memory         epoch 118 -> 119 on live; a new memory round in the sandbox.
Not changed: emergencies and gas (no ticket at all), the lift company's line, Send and every guard.

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py.
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
from n8n_whatsapp_ionly import WORKFLOW_ID, once, prompt_of, tools_of, snapshot, restore  # noqa: E402

EPOCH = 119
OLD_KEY = "={{ $json.to }}-118"
NEW_KEY = "={{ $json.to }}-%d" % EPOCH
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-intake.json")
DOC = os.path.join(W.ROOT, "docs", "features", "11-whatsapp-bot", "prompt.md")

# 29 Nov, round 1 in the sandbox: "since when, how often" sat in one clause beside the rest, "only when it matters",
# and was asked in neither case where it applied (the pump-room noise after "כל הלילה", an intercom that works only
# sometimes). The owner: "go fix the when question and rerun". It is now a question of its own, with its trigger
# and the one thing that does not answer it.
INTAKE_HE = (
    "לפני כל קריאה אתה מבין ממנו את התמונה, כמו שבן אדם במוקד היה עושה, וזאת החלטה של ההנהלה, בשאלות קצרות, "
    "שאלה אחת בכל פעם. קודם מה בדיוק קורה ואיפה, אצלו בדירה או ברכוש המשותף, ובאיזה מקום בבניין. תקלה שחוזרת "
    "או שבאה והולכת, כמו רעש, נזילה שחוזרת או משהו שעובד רק לפעמים, מקבלת אחר כך שאלה משלה: ממתי זה קורה וכמה "
    "פעמים, גם כשהוא כבר אמר משהו על הזמן, כי \"כל הלילה\" עוד לא אומר ממתי זה התחיל וכמה פעמים זה קרה. תקלה "
    "שברורה מעצמה, כמו נורה שרופה, לא צריכה את השאלה הזאת. ואם יש לו תמונה של זה, שישלח אותה לכאן. מה שכבר "
    "סיפר אתה לא שואל שוב, ומי שאין לו תמונה מקבל קריאה גם בלעדיה. כשיש לך את התמונה, אתה שואל אותו בקצרה אם "
    "לפתוח קריאה, ובאותה שאלה מוודא איתו את המקום: את הבניין ואת הדירה שאתה עומד לרשום, ואם חסרים לך, אתה מבקש "
    "אותם באותה שאלה.")

PROMPT_EDITS = (
    ("לפני כל קריאה אתה שואל אותו בקצרה אם לפתוח אותה, ואם חסרים לך הבניין והדירה, באותה שאלה. "
     "מי שכבר ביקש במפורש שתפתח קריאה כבר אמר כן.",
     INTAKE_HE + " מי שכבר ביקש במפורש שתפתח קריאה כבר אמר כן, וגם אז אתה קודם מבין את התמונה ומוודא את המקום."),
    ("מה שהוא עוד לא אמר לך מזה אתה שואל באותה שאלה שבה אתה מבקש בניין ודירה, או מיד אחרי שפתחת את הקריאה, "
     "ומוסיף לקריאה את מה שיענה.",
     "מה שהוא עוד לא אמר לך מזה אתה שואל לפני שאתה פותח את הקריאה, כמו כל פרט אחר."),
    ("כשאתה פותח לו קריאה, אתה לא שואל אם זה המקום. אתה אומר לו באותה הודעה באיזה בניין פתחת אותה ועל איזו דירה "
     "רשמת אותה, כמו \"פתחתי קריאה על המעלית בהרצל 10, ורשמתי אותה על דירה 4\", כדי שיוכל לתקן אותך אם משהו לא נכון.",
     # 29 Nov, round 2: the unknown number got "since when, how often", the recognised one went from "what and where"
     # straight to this question: knowing who he is read as knowing everything. So it says what recognition saves.
     "מה שהזיהוי חוסך זה רק את השאלות על מי הוא ואיפה הוא גר: את התמונה של התקלה אתה מבין ממנו כמו מכל דייר, עם "
     "אותן שאלות, ורק אחריהן, לפני שאתה פותח לו קריאה, אתה מוודא איתו את המקום באותה שאלה שבה אתה שואל אם לפתוח, "
     "כמו \"לפתוח קריאה על המעלית בהרצל 10, ולרשום אותה על דירה 4?\", וכשהקריאה נפתחת, אתה אומר לו באותה הודעה "
     "באיזה בניין פתחת אותה ועל איזו דירה רשמת אותה."),
)

OPEN_EDITS = (
    ("Never without the resident's yes: before opening a ticket, ask them briefly whether to open it, and call this "
     "only once they say yes.",
     "Never without the picture and the resident's yes: before opening a ticket, find out what exactly is wrong and "
     "where; for a fault that comes back or comes and goes, since when and how often, as a question of its own; and "
     "ask for a photo if they have one (the prompt says how). Then ask them briefly whether to open it, confirming in "
     "the same question the building and apartment you will record, and call this only once they say yes."),
    ("Call it as soon as you know WHAT is wrong and WHERE and they have said yes",
     "Call it once you have that picture, the place is confirmed and they have said yes"),
)

OPEN_JSON_EDITS = (
    ("When the message says in brackets that the sender is identified in the system, the apartment written there is "
     "the answer: send it without asking.",
     "When the message says in brackets that the sender is identified in the system, the apartment written there is "
     "the answer: confirm it with them in the question whether to open, never ask for it as if unknown, and send it."),
)

PAYLINK_EDITS = (
    ("The ticket route is unchanged: if you do not yet have their building and apartment, ask for them the way you "
     "would for any ticket; then open the payment ticket (open_request, type payment) and leave a note (notify_team, "
     "reason payment).",
     "The route is a payment ticket, through the question every ticket gets: ask them in one short question whether "
     "to open it, and name in that same question the building and apartment you will record, even if they told you "
     "already; if you do not have them yet, ask for them in it. Only on their yes, open it (open_request, type "
     "payment) and leave a note (notify_team, reason payment)."),
)

CHANGED = ["Answer the resident", "open_request", "get_payment_link"]


def edit_text(text, edits):
    for old, new in edits:
        text = once(text, old, new)
    return text


def intake(wf):
    """The workflow (live, or a sandbox copy of it) with the prompt and open_request changed. Not memory."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    opts = by["Answer the resident"]["parameters"]["options"]
    opts["systemMessage"] = edit_text(opts["systemMessage"], PROMPT_EDITS)
    p = by["open_request"]["parameters"]
    p["toolDescription"] = edit_text(p["toolDescription"], OPEN_EDITS)
    p["jsonBody"] = edit_text(p["jsonBody"], OPEN_JSON_EDITS)
    pay = by["get_payment_link"]["parameters"]
    pay["toolDescription"] = edit_text(pay["toolDescription"], PAYLINK_EDITS)
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with n8n_whatsapp_intake: the same edit, on the SANDBOX copy."""
    return intake(bot)


def doc():
    """Write PROMPT_EDITS into prompt.md, inside the System prompt section only (at the live step)."""
    raw = io.open(DOC, encoding="utf-8", newline="").read()
    head, sep, fence = raw.partition("## System prompt")
    if not sep:
        sys.exit("REFUSING: no '## System prompt' heading in prompt.md.")
    if INTAKE_HE in fence:
        print("prompt.md already carries the edit.")
        return
    io.open(DOC, "w", encoding="utf-8", newline="").write(head + sep + edit_text(fence, PROMPT_EDITS))
    print("prompt.md: %d edits written into the System prompt section." % len(PROMPT_EDITS))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--doc" in sys.argv:
        return doc()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov). "
                 "Test it with scripts/n8n_sandbox.py --apply --with n8n_whatsapp_intake first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    key = by["Conversation so far"]["parameters"].get("sessionKey")
    if key == NEW_KEY and INTAKE_HE in prompt_of(live):
        print("Nothing to do. Live already gets the picture before a ticket, epoch %d." % EPOCH)
        return
    if key != OLD_KEY:
        sys.exit("REFUSING: the memory key is %r, not epoch 118's. Read live first." % key)

    new = intake(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = [n["name"] for n in new["nodes"] if n != by[n["name"]]]
    if sorted(changed) != sorted(CHANGED):
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    if W.MEMORY_EPOCH != EPOCH:
        print("note     : n8n_whatsapp.MEMORY_EPOCH is %d; the live step moves it to %d with the new fingerprints."
              % (W.MEMORY_EPOCH, EPOCH))
        if apply:
            sys.exit("REFUSING: move the repo's epoch first.")
    elif prompt_of(new) != W.system_prompt():
        sys.exit("REFUSING: the would-be prompt is not docs/features/11-whatsapp-bot/prompt.md's. Run --doc first.")
    else:
        W.check_memory_epoch(prompt=prompt_of(new), tools=tools_of(new))
    nb["Conversation so far"]["parameters"]["sessionKey"] = NEW_KEY
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("prompt   : %s -> %s (%d -> %d characters)" % (W.epoch_hash(prompt_of(live)), W.epoch_hash(prompt_of(new)),
                                                        len(prompt_of(live)), len(prompt_of(new))))
    print("tools    : %s -> %s" % (W.epoch_hash(tools_of(live)), W.epoch_hash(tools_of(new))))
    print("memory   : %s -> %s (every buffer starts fresh)" % (OLD_KEY, NEW_KEY))
    print("changed  : %s" % ", ".join(changed + ["Conversation so far"]))
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new["nodes"], new["connections"], path)
        print("dumped   : %s (the would-be workflow, secret replaced)" % path)
    if not apply:
        print("\nDry run. The live step is --apply --owner-approved, after the sandbox run.")
        return

    if snapshot(live, SNAPSHOT):
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {
        "name": live["name"], "nodes": new["nodes"], "connections": new["connections"],
        "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    bb = {n["name"]: n for n in back["nodes"]}
    print("\nwritten  : %d nodes, active=%s" % (len(back["nodes"]), back.get("active")))
    for node in CHANGED:
        print("  %s: %s" % (node, "as written" if bb[node]["parameters"] == nb[node]["parameters"] else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
