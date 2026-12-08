# -*- coding: utf-8 -*-
"""A phone call's hand-over note names the template that carries the team's words (8 Dec, update template v1).

    python scripts/n8n_handover_template.py                 # dry run against live "Homies — Hand to a person"
    python scripts/n8n_handover_template.py --sandbox       # patch the SANDBOX Hand to a person copy in place
    python scripts/n8n_handover_template.py --prove         # the SANDBOX: three hand-overs, their notes read back
    python scripts/n8n_sandbox.py --apply --with n8n_handover_template   # or with a sandbox rebuild
    python scripts/n8n_handover_template.py --apply --owner-approved     # live, only after the owner approved
    python scripts/n8n_handover_template.py --restore       # put the live snapshot back

WHY. Eden (Homies), 8 Dec, after her own test: a debt call where she asked to pay by bank transfer. The hand-over
went into her WhatsApp chat (#178), as it should since 3 Dec, and nobody sent the account details: Yonatan opened a
new chat (#179) with the document template and "ג" in its blank, which never left (no WhatsApp id), and Michael
then answered her and handed her over a second time. Her question: "אז בעצם כל מי שיבקש ממיכאל פרטי חשבון, הפנייה
תגיע לוואטסאפ ונצטרך קודם לשלוח תבנית ורק אז את הפרטי חשבון?". It is one message: homies_request_update_he
(UTILITY, approved 6 Dec for exactly this, a phone caller's bank details) carries the team's own words in its blank.
But the note still named homies_message_he, the 3 Dec choice, which is MARKETING and meets Meta's per-user limit
(131049: 9 of 9 staff sends failed on 6 Dec).

WHAT CHANGES. "Decide the routing" only: a phone call's note (channel `phone`) names homies_request_update_he, says
to write the account details (or the message) in it on one line, and that it is one message with no need to wait
for the tenant to answer first. WhatsApp and voice notes, escalations and added details are as they were; no
label, team, stamp or priority changes. scripts/n8n_handover.py's DECIDE carries the same text (a rebuild keeps
it); scripts/check_handover_template.test.ts runs it.
NOT CHANGED: the WhatsApp bot, its prompt and tools (no epoch); the phone agents; debt-tools; the templates.
"""
import copy
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_handover as H  # noqa: E402
from n8n_whatsapp_ionly import once  # noqa: E402
from n8n_sandbox import LIVE_HANDOVER  # noqa: E402
from n8n_handover_address import cw, changed_nodes, sandbox_ids  # noqa: E402

MARK = "update template v1"
DECIDE = "Decide the routing"
OLD_COMMENT = ("    // What the team does in the tenant's own chat. Outside WhatsApp's 24 hours\n"
               "    // only an approved template goes out; homies_message_he carries any text.\n")
NEW_COMMENT = ("    // What the team does in the tenant's own chat. Outside WhatsApp's 24 hours only an approved template goes out.\n"
               "    // update template v1 (8 Dec 2026, Eden on chats #178-#179: \"נצטרך קודם לשלוח תבנית ורק אז את הפרטי חשבון?\"):\n"
               "    // homies_request_update_he (UTILITY since 6 Dec) carries the team's own words, so the account details go in\n"
               "    // one message; homies_message_he, named here until then, is MARKETING and meets Meta's per-user limit (131049).\n")
OLD_LINE = "               + ' homies_message_he וכותבים בה את ההודעה.'\n"
NEW_LINE = ("               + ' homies_request_update_he וכותבים בה ' + (reason === 'bank_transfer' ? 'את פרטי החשבון' : 'את ההודעה')\n"
            "               + ', בשורה אחת. זאת הודעה אחת, ולא צריך לחכות שהוא יענה קודם.'\n")
# The repo's DECIDE and this edit are one text: a rebuild from scripts/n8n_handover.py keeps the change.
assert H.DECIDE.count(NEW_COMMENT) == 1 and H.DECIDE.count(NEW_LINE) == 1, \
    "scripts/n8n_handover.py's DECIDE does not carry update template v1 as written here"
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-handover-live-before-template.json")
CLOCK = "2026-12-08T10:30:00"  # Israel, a Tuesday morning: in office hours, so the note is written at once
BANK = ("בוחרים את התבנית homies_request_update_he וכותבים בה את פרטי החשבון, בשורה אחת."
        " זאת הודעה אחת, ולא צריך לחכות שהוא יענה קודם.")
OTHER = ("בוחרים את התבנית homies_request_update_he וכותבים בה את ההודעה, בשורה אחת."
         " זאת הודעה אחת, ולא צריך לחכות שהוא יענה קודם.")


def edit_decide(code):
    if MARK in code:
        return code
    return once(once(code, OLD_COMMENT, NEW_COMMENT), OLD_LINE, NEW_LINE)


def template(wf):
    """The workflow (live, or the sandbox copy) with the new template line in "Decide the routing". Nothing else."""
    out = copy.deepcopy(wf)
    node = {n["name"]: n for n in out["nodes"]}[DECIDE]
    node["parameters"]["jsCode"] = edit_decide(node["parameters"]["jsCode"])
    return out


def sandbox(bot):
    """scripts/n8n_sandbox.py --with calls this on the bot copy: nothing changes there."""
    return bot


def sandbox_handover(handover):
    """scripts/n8n_sandbox.py --with calls this on the Hand to a person copy."""
    return template(handover)


def do_sandbox():
    sub, _, _ = sandbox_ids()
    wf = W.api("GET", "/api/v1/workflows/%s" % sub)
    if MARK in {n["name"]: n for n in wf["nodes"]}[DECIDE]["parameters"]["jsCode"]:
        print("Nothing to do: the sandbox copy (%s) already carries %s." % (sub, MARK))
        return
    new = template(wf)
    if changed_nodes(new, wf) != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change in the sandbox: %s" % changed_nodes(new, wf))
    W.api("PUT", "/api/v1/workflows/%s" % sub, {"name": wf["name"], "nodes": new["nodes"],
                                                "connections": wf["connections"], "settings": wf.get("settings", {})})
    back = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("sandbox copy %s: %s %s" % (sub, DECIDE, "as written" if MARK in back else "DIFFERS"))


def prove():
    """Three hand-overs on fresh sandbox chats, through the sandbox copy, each note's last line read back.
    Made-up tenants; no AI, no WhatsApp, nothing live."""
    from n8n_handover_test import harness
    sub, acct, tok = sandbox_ids()
    code = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    if MARK not in code:
        sys.exit("The sandbox copy does not carry %s yet: --sandbox first." % MARK)
    inbox = int(W.env()["SANDBOX_CW_INBOX_ID"])
    stamp = time.strftime("%H%M%S")
    # label, channel, reason, what the note's "מה לעשות" line must hold
    cases = [("a phone call, bank transfer", "phone", "bank_transfer", BANK),
             ("a phone call, call me back", "phone", "caller_request", OTHER),
             ("WhatsApp, bank transfer (unchanged)", "whatsapp", "bank_transfer",
              "מה לעשות: לשלוח לדייר כאן, בשיחה הזאת, את פרטי החשבון של הבניין שלו.")]
    wf, path = harness(sub)
    hid = W.api("POST", "/api/v1/workflows", wf)["id"]
    good = True
    try:
        W.api("POST", "/api/v1/workflows/%s/activate" % hid)
        time.sleep(2)
        url = W.env()["N8N_BASE_URL"].strip().rstrip("/") + "/webhook/" + path
        for i, (label, channel, reason, want) in enumerate(cases):
            made = cw(acct, tok, "POST", "/contacts", {"name": "Template test %s-%d" % (stamp, i), "inbox_id": inbox,
                                                       "identifier": "template-test-%s-%d" % (stamp, i)})["payload"]
            contact = made["contact"]["id"]
            source = ((made.get("contact_inbox") or {}).get("source_id")
                      or made["contact"]["contact_inboxes"][0]["source_id"])
            conv = cw(acct, tok, "POST", "/conversations", {"source_id": source, "inbox_id": inbox,
                                                            "contact_id": contact, "status": "open"})["id"]
            body = {"conv_id": conv, "phone": "+972500000000", "source": "tool", "mode": "new",
                    "now_override": CLOCK, "reason": reason, "department": "collections",
                    "description": "בדיקת מערכת: " + label, "channel": channel}
            req = urllib.request.Request(url, method="POST", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=120).read()
            except urllib.error.HTTPError as ex:
                print("  harness answered HTTP %s" % ex.code)
            msgs = cw(acct, tok, "GET", "/conversations/%d/messages" % conv)["payload"]
            notes = [m for m in msgs if m.get("private") and m.get("message_type") == 1]
            text = notes[-1]["content"] if notes else ""
            todo = next((l for l in text.split("\n") if l.startswith("מה לעשות")), "")
            ok = want in todo and "homies_message_he" not in text and (channel == "phone") == ("homies_" in text)
            good = good and ok
            print("%s %s: chat %d\n     %s" % ("PASS" if ok else "FAIL", label, conv,
                                               todo or "NO 'מה לעשות' line (%d note(s))" % len(notes)))
            cw(acct, tok, "POST", "/conversations/%d/toggle_status" % conv, {"status": "resolved"})
    finally:
        W.api("DELETE", "/api/v1/workflows/%s" % hid)
    print("\nRESULT: %s" % ("every note names the right template, or none" if good else "NOT as it should be, see FAIL"))
    if not good:
        raise SystemExit(1)


def restore():
    snap = json.load(open(SNAPSHOT, encoding="utf-8"))
    W.api("PUT", "/api/v1/workflows/%s" % snap["id"], {"name": snap["name"], "nodes": snap["nodes"],
                                                       "connections": snap["connections"],
                                                       "settings": snap.get("settings", {})})
    print("restored %s from %s" % (snap["id"], SNAPSHOT))


def main():
    if "--restore" in sys.argv:
        return restore()
    if "--sandbox" in sys.argv:
        return do_sandbox()
    if "--prove" in sys.argv:
        return prove()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: live only after the owner approves the sandbox proof (--sandbox, then --prove).")
    found = H.find()
    if found is None or found["id"] != LIVE_HANDOVER:
        sys.exit("REFUSING: %r is not the live Hand to a person (%s)." % (found and found["id"], LIVE_HANDOVER))
    live = W.api("GET", "/api/v1/workflows/%s" % found["id"])
    code = {n["name"]: n for n in live["nodes"]}[DECIDE]["parameters"]["jsCode"]
    if MARK in code:
        print("Nothing to do. Live already carries %s." % MARK)
        return
    new = template(live)
    if changed_nodes(new, live) != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed_nodes(new, live))
    nc = {n["name"]: n for n in new["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("workflow : %s (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : %s, the phone note's template line (%d -> %d characters)" % (DECIDE, len(code), len(nc)))
    if not apply:
        print("\nDry run. The live step is --apply --owner-approved, after --sandbox and --prove.")
        return
    if not os.path.exists(SNAPSHOT):
        json.dump(live, open(SNAPSHOT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {"name": live["name"], "nodes": new["nodes"],
                                                       "connections": live["connections"],
                                                       "settings": live.get("settings", {})})
    back = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % live["id"])["nodes"]}[DECIDE]
    print("written  : %s" % ("as written" if back["parameters"]["jsCode"] == nc else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
