# -*- coding: utf-8 -*-
"""Tenants of האלוף נחמיה תמרי 2 and 4 (Ramat Gan) are asked for their details, the way Homies answers them (1 Dec).

    python scripts/n8n_sandbox.py --apply --with n8n_whatsapp_newbuildings --fresh-memory
                                                          # into the SANDBOX copy only (the intake fix is live since
                                                          # 3 Dec, epoch 119, so it no longer rides along)
    python scripts/n8n_whatsapp_newbuildings.py           # dry run against live
    python scripts/n8n_whatsapp_newbuildings.py --doc     # write the prompt edit into prompt.md (at the live step)
    python scripts/n8n_whatsapp_newbuildings.py --dump F  # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_newbuildings.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_newbuildings.py --restore # put the live snapshot back

WHY. Homies, forwarded by the owner on 1 Dec with chat #128: a new tenant of האלוף נחמיה תמרי 4, flat 8, asked
about the parking in the building's app and how to pay. Michael said "on this street we manage 1-3 and 13" and
"the parking and the app are something I deal with less". Homies: *"הבוט לא מסונכרן עם מערכת האוקס לגבי בניינים
חדשים שנכנסו לניהולנו - האלוף נחמיה תמרי 2+4. בכל פניה של דיירים מהבניינים האלו, צריך לענות להם באופן דומה למה
שעניתי לדייר"*: the parking and the app go through us; the full names, a phone, an email and the flat's handover
date, so they update his details in the system, send him the building's app link and add him to the parking.
The owner: *"dont push anything live after editing it"*. So this goes into the sandbox copy first.

TWO CAUSES, ONE OF THEM HERE.
  1. Our `buildings` table, which the tools match an address against, is filled only by
     scripts/oxs_buildings_sync.py --apply, by hand. OXS has had 2 and 4 since 23 Nov (and 9 other buildings
     since our last run); their tenants are in `residents` (the twice-daily import), the tenant of #128 among
     them. So open_request answered "number_not_on_street" and get_payment_link "apartment_unknown". That is
     the sync's to fix, a live data write on the owner's go, and NOT papered over by a rule here.
  2. Michael did not know that, at these two buildings, the parking and the building's app are ours, nor what
     Homies asks a new tenant there for. That knowledge is this edit: one line in the prompt's list of facts.

THE WORDS. The sample is Homies' own reply, which the prompt does not quote (samples are for feel). Run through
live's Send and its "Reply usable?" guards on 1 Dec (no model): the sample's own way of saying what the details
are for passes in the singular ("ואני אדאג לעדכן את הפרטים במערכת, לשלוח לך קישור לאפליקציה של הבניין ולעדכן
אותך כמשתמש בחניה"), so the line describes it that way. "אעדכן אותך" is cut by Send's promise list, and "כדי
שאוכל" is sent back by the clerk guard; the line uses neither.
3 Dec (#140, n8n_whatsapp_recorded.py; Homies: the bot says it recorded the details, never that it updates
the system): what the details are for is said without Michael doing it ("כדי לעדכן", no longer "שתדאג לעדכן"),
and they are recorded in a request, not "in the system". The sample's plural (שלכם, אתכם) becomes "his and
whoever lives with him", the owner's address rule.

WHAT CHANGES (the same in the sandbox and on live):
  The prompt     one line in the facts list, after the line on what is recorded and not finished in the chat.
  Memory         one epoch up on live (from whatever live is on when it goes); a new memory round in the sandbox.
Not changed: every tool, Send and every guard; emergencies and gas; the other nine buildings missing from our
table (the sync's).

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py.
"""
import copy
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

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-newbuildings.json")
DOC = os.path.join(W.ROOT, "docs", "features", "11-whatsapp-bot", "prompt.md")
KEY_RE = re.compile(r"^=\{\{ \$json\.to \}\}-(\d+)$")

# 3 Dec: the bullet's body only, so the line lands after it whether the heading says "מה שנרשם במערכת" (live
# today) or "מה שנרשם כבקשה" (n8n_whatsapp_recorded.py): the two go live in either order.
ANCHOR = ("מסמכים, כניסה לדירה ויציאה ממנה והחלפת דיירים, חוזים, הצעות מחיר. הסדרי תשלום, ותשלום שלא יצא לו "
          "קישור, נרשמים גם כקריאת שירות וגם כהערה.")

NEW_BUILDINGS_HE = (
    "- **האלוף נחמיה תמרי 2 ו-4, רמת גן:** שני בניינים חדשים שנכנסו לניהול שלנו בסוף נובמבר, והדיירים שלהם נכנסים "
    "עכשיו לדירות. גם החניה וגם האפליקציה של הבניין שם עוברות דרכנו. וזאת החלטה של ההנהלה: דייר משני הבניינים "
    "האלה, בכל פנייה חוץ ממקרה חירום וגז, מתבקש ממך פעם אחת בשיחה, בהודעה אחת, לשלוח את הפרטים המלאים: השמות "
    "המלאים שלו ושל מי שגר איתו בדירה, מספר טלפון, כתובת מייל ותאריך המסירה של הדירה. כאן, בשונה מפרט שחסר לך "
    "לקריאה, אתה כן אומר לו בשביל מה הם: כדי לעדכן את הפרטים שלו במערכת, לשלוח לו קישור לאפליקציה של הבניין "
    "ולעדכן אותו כמשתמש בחניה. עניין אחר שהוא כתב עליו, תקלה או תשלום, מטופל קודם, כמו אצל כל דייר, והבקשה הזאת "
    "באה אחריו. כשהפרטים מגיעים, אתה רושם אותם בבקשה עם הכלי שיש לך לזה, כמו כל כניסה לדירה, עם הבניין והדירה, "
    "ואומר לו שרשמת אותם.")

PROMPT_EDITS = ((ANCHOR, ANCHOR + "\n" + NEW_BUILDINGS_HE),)
CHANGED = ["Answer the resident"]


def edit_text(text, edits):
    for old, new in edits:
        text = once(text, old, new)
    return text


def newbuildings(wf):
    """The workflow (live, or a sandbox copy of it) with the facts line added. Not memory."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    opts = by["Answer the resident"]["parameters"]["options"]
    if NEW_BUILDINGS_HE not in opts["systemMessage"]:
        opts["systemMessage"] = edit_text(opts["systemMessage"], PROMPT_EDITS)
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_newbuildings: the same edit, on the SANDBOX copy."""
    return newbuildings(bot)


def doc():
    """Write PROMPT_EDITS into prompt.md, inside the System prompt section only (at the live step)."""
    raw = io.open(DOC, encoding="utf-8", newline="").read()
    head, sep, fence = raw.partition("## System prompt")
    if not sep:
        sys.exit("REFUSING: no '## System prompt' heading in prompt.md.")
    if NEW_BUILDINGS_HE in fence:
        print("prompt.md already carries the edit.")
        return
    io.open(DOC, "w", encoding="utf-8", newline="").write(head + sep + edit_text(fence, PROMPT_EDITS))
    print("prompt.md: %d edit written into the System prompt section." % len(PROMPT_EDITS))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--doc" in sys.argv:
        return doc()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (1 Dec: \"dont push "
                 "anything live after editing it\"). Test it with scripts/n8n_sandbox.py --apply --with "
                 "n8n_whatsapp_newbuildings first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    key = by["Conversation so far"]["parameters"].get("sessionKey") or ""
    m = KEY_RE.match(key)
    if not m:
        sys.exit("REFUSING: the memory key %r is not the epoch form. Read live first." % key)
    if NEW_BUILDINGS_HE in prompt_of(live):
        print("Nothing to do. Live already has the new buildings' line, epoch %s." % m.group(1))
        return
    old_epoch = int(m.group(1))
    epoch = old_epoch + 1
    new_key = "={{ $json.to }}-%d" % epoch

    new = newbuildings(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = [n["name"] for n in new["nodes"] if n != by[n["name"]]]
    if sorted(changed) != sorted(CHANGED):
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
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
    print("tools    : unchanged (%s)" % W.epoch_hash(tools_of(new)))
    print("memory   : %s -> %s (every buffer starts fresh)" % (key, new_key))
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
    for node in CHANGED + ["Conversation so far"]:
        print("  %s: %s" % (node, "as written" if bb[node]["parameters"] == nb[node]["parameters"] else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
