# -*- coding: utf-8 -*-
"""A request only a person can finish is recorded as a request, not "in the system" (3 Dec, #140).

    python scripts/n8n_sandbox.py --apply --with n8n_whatsapp_newbuildings,n8n_whatsapp_recorded --fresh-memory
                                                          # into the SANDBOX copy only
    python scripts/n8n_whatsapp_recorded.py               # dry run against live
    python scripts/n8n_whatsapp_recorded.py --doc         # write the prompt edits into prompt.md (at the live step)
    python scripts/n8n_whatsapp_recorded.py --dump F      # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_recorded.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_recorded.py --restore     # put the live snapshot back

WHY. Chat #140, 3 Dec 11:20-11:35 UTC: a new tenant wrote that she had moved in and needed to register with
the house committee and sort out the parking. Michael recorded it (notify_team, move) and wrote "רשמתי את
הבקשה שלך והעברתי אותה להנהלה, שמעדכנת את הפרטים במערכת", asked for her flat, phone and name "כדי שאוכל
להכניס אותך כמו שצריך", and, when she asked what he meant, "התכוונתי לעדכון הפרטים שלך במערכת שלנו כדיירת
החדשה בדירה". A staff member then noted in the chat that Michael had not updated her details, and did it by
hand. Homies, through the owner, 3 Dec: the bot says it recorded the details, and never that it updates the
system (the one-voice rule too: nothing "passed on"). The owner: "go ahead and fix all of them".

WHERE IT CAME FROM. Nothing the model reads says that anyone updates a tenant's details, and the note's
answer is only {ok, reason}. But the three sentences that tell the model what to do with a matter only a
person can finish all say it is recorded "in the system" (במערכת), and the facts list puts moving in, moving
out and a change of tenant under "מה שנרשם במערכת" (29 Oct, n8n_whatsapp_ionly.py, took "לצוות" out and put
"במערכת" in). For a move, recorded in the system reads as the tenant entered into the system, so the model
said it was entering her, and who updates what. The quote's own sentence beside it ("שרשמת אותה והעברת אותה
לצוות ההנהלה") is an owner's exception and stays.

WHAT CHANGES. Those three places say what is recorded: a request. One word or two in each, nothing added:
  - the past-you sentence: "אתה רושם במערכת" -> "אתה רושם עליו בקשה";
  - the closing sentence of that paragraph: "אתה רושם במערכת" -> "אתה רושם כבקשה";
  - the facts list's heading: "מה שנרשם במערכת" -> "מה שנרשם כבקשה";
  - and quotes out of that bullet, where they stood beside moving in (the owner's sandbox try #129 copied the
    quote's "passed to the management team" into a move). Quotes keep their own bullet.
"במערכת" stays wherever the bot really reads the system (a balance, a ticket, a tenant on file) and in the
notes the bot leaves on a fee or a caretaker. Memory one epoch up on live; a new memory round in the sandbox.
Not changed: every tool and every guard.

AND IN CODE (3 Dec, night; Send's recorded v1, scripts/n8n_whatsapp_recorded_send.js). Three wording tries did
not hold Gemini to it: 8 sandbox tries of #140's first line on v2 slipped in 3 (and 2 near it), 8 on v3 in 5.
Almost every slip was a clause hung on "רשמתי את הבקשה" or on the question that follows it. So Send, the step
every reply goes out through, takes out of the reply (the way voice v4 takes "כדי שידעו" out):
  - a purpose clause in which Michael, "we" or "they" update, enter or register the tenant or their details
    ("כדי שאוכל לעדכן את הפרטים", "כדי שאוכל להכניס אותך", "כדי שאוכל להשלים את הרישום / להתקדם עם העדכון",
    "כדי שנסדיר / שנסדר", "כדי שהם יוכלו"), and "כדי לעדכן אותך" when it hangs on "רשמתי" (his own act);
  - a sentence's part in which someone updates or enters them ("שמעדכנת את הפרטים במערכת", "הכנסתי אותך",
    "לעדכון הפרטים שלך במערכת");
  - "(ו)העברתי אותה לצוות ההנהלה / להנהלה" and the like, with what hangs on it.
Never cut: the bank-transfer hand-over to collections and the quote's "רשמתי אותה והעברתי אותה לצוות ההנהלה"
(a notify_team of quote or bank_transfer this turn, or a quote or collections in the reply or the last four
messages); "כדי לעדכן את הפרטים שלך במערכת" said as what the details are for (the new-buildings line); "כדי
שאוכל לבדוק"; "מעדכן אותך ש…" (letting him know); "עדכנתי את הפרטים בקריאה"; a ticket number, a link, our line.
A sentence left with under two words, or only a lead-in, goes whole; a reply that would be left empty is sent as
written. Tested on all 16 sandbox replies, #129 and #140 (every slip gone, the rest of each reply kept word for
word) and on 20 sentences that must not change; check_whatsapp_rules.py carries them as cases.

The sandbox carries n8n_whatsapp_newbuildings too (1 Dec, not live). Its line told the bot to say that it
would see to the tenant's details being updated in the system; it now says what the details are for without
Michael doing it (scripts/n8n_whatsapp_newbuildings.py, 3 Dec), and its anchor no longer depends on the
heading this script changes, so the two go live in either order.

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

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-recorded.json")
DOC = os.path.join(W.ROOT, "docs", "features", "11-whatsapp-bot", "prompt.md")
KEY_RE = re.compile(r"^=\{\{ \$json\.to \}\}-(\d+)$")

PROMPT_EDITS = (
    ("וכל דבר אחר שאתה לא יכול לגמור בעצמך, אתה רושם במערכת עם הכלי שיש לך לזה, ואז אומר לדייר",
     "וכל דבר אחר שאתה לא יכול לגמור בעצמך, אתה רושם עליו בקשה עם הכלי שיש לך לזה, ואז אומר לדייר"),
    # 3 Dec, 16:26-16:27 UTC, 8 sandbox tries of #140's first line on v2: none passed it on, but 3 asked for the flat
    # "כדי שאוכל לעדכן את הפרטים" / "להתקדם עם העדכון". v3 (16:29 UTC) gave the true reason in the sentence that
    # tells him to ask ("מה עוד חסר בה כדי שתהיה שלמה"), and 8 tries on it were worse: 5 of 8, four "כדי (שאוכל)
    # לעדכן אותך / את הפרטים" and one "העברתי אותה לצוות ההנהלה" back. Taken out again; the rest goes to code.
    ("מה שרק בן אדם בהומי'ז יכול לסיים אתה רושם במערכת, עם הפרטים, ואז אתה אומר לו שרשמת את זה.",
     "מה שרק בן אדם בהומי'ז יכול לסיים אתה רושם כבקשה, עם הפרטים, ואז אתה אומר לו שרשמת את זה."),
    ("- **מה שנרשם במערכת, ולא נגמר בצ'אט:**",
     "- **מה שנרשם כבקשה, ולא נגמר בצ'אט:**"),
    # 3 Dec, 16:19 UTC, the owner's first sandbox try (#129) on the three edits above: "רשמתי את הבקשה שלך
    # והעברתי אותה לצוות ההנהלה, שמעדכן את הפרטים של הדיירים" (the second try, #131, was clean). That is the
    # quote's own sentence ("שרשמת אותה והעברת אותה לצוות ההנהלה, שיחזור אליו"), and this bullet was the one
    # place a quote stood beside moving in. Quotes keep their own bullet ("- **הצעת מחיר:**"); here they go.
    ("מסמכים, כניסה לדירה ויציאה ממנה והחלפת דיירים, חוזים, הצעות מחיר. הסדרי תשלום",
     "מסמכים, כניסה לדירה ויציאה ממנה והחלפת דיירים, חוזים. הסדרי תשלום"),
)
MARK = PROMPT_EDITS[-1][1]

# Send's recorded v1: one line of JavaScript, inserted just before slang v1, so after voice v4 (which has already
# made "כדי שנוכל" into "כדי שאוכל") and manager v2. No "}}" in it: n8n would read that as the expression's end.
SEND_JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "n8n_whatsapp_recorded_send.js")
SEND_BLOCK = io.open(SEND_JS, encoding="utf-8").read().strip()
SEND_ANCHOR = "body.content = (() => { const sv = 'slang v1';"
SEND_MARK = "const rcv = 'recorded v1'"
assert "}}" not in SEND_BLOCK and "\n" not in SEND_BLOCK and SEND_BLOCK.startswith("body.content = (() => { " + SEND_MARK)
CHANGED = ["Answer the resident", "Send"]


def edit_text(text, edits):
    for old, new in edits:
        text = once(text, old, new)
    return text


def recorded(wf):
    """The workflow (live, or a sandbox copy of it) with the prompt edits and Send's recorded v1. Not memory."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    opts = by["Answer the resident"]["parameters"]["options"]
    if MARK not in opts["systemMessage"]:
        opts["systemMessage"] = edit_text(opts["systemMessage"], PROMPT_EDITS)
    send = by["Send"]["parameters"]
    # Any version (8 Dec): recorded v2 (n8n_whatsapp_passon.py) edits this block in place, so a Send that carries
    # v2 already has it, and pasting v1 before it again would run the step twice.
    if "const rcv = 'recorded v" not in send["jsonBody"]:
        send["jsonBody"] = once(send["jsonBody"], SEND_ANCHOR, SEND_BLOCK + " " + SEND_ANCHOR)
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_recorded: the same edits, on the SANDBOX copy."""
    return recorded(bot)


def doc():
    """Write PROMPT_EDITS into prompt.md, inside the System prompt section only (at the live step)."""
    raw = io.open(DOC, encoding="utf-8", newline="").read()
    head, sep, fence = raw.partition("## System prompt")
    if not sep:
        sys.exit("REFUSING: no '## System prompt' heading in prompt.md.")
    if MARK in fence:
        print("prompt.md already carries the edits.")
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
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov: sandbox "
                 "first). Test it with scripts/n8n_sandbox.py --apply --with n8n_whatsapp_recorded first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    key = by["Conversation so far"]["parameters"].get("sessionKey") or ""
    m = KEY_RE.match(key)
    if not m:
        sys.exit("REFUSING: the memory key %r is not the epoch form. Read live first." % key)
    if MARK in prompt_of(live):
        print("Nothing to do. Live already says a request is recorded as a request, epoch %s." % m.group(1))
        return
    epoch = int(m.group(1)) + 1
    new_key = "={{ $json.to }}-%d" % epoch

    new = recorded(live)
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
