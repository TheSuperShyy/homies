# -*- coding: utf-8 -*-
"""A WhatsApp hand-over note names the tenant's building and flat from OXS (8 Dec, address v1).

    python scripts/n8n_handover_address.py                 # dry run against live "Homies — Hand to a person"
    python scripts/n8n_handover_address.py --sandbox       # patch the SANDBOX Hand to a person copy in place
    python scripts/n8n_handover_address.py --prove         # the SANDBOX: three hand-overs, their notes read back
    python scripts/n8n_sandbox.py --apply --with n8n_handover_address   # or with a sandbox rebuild
    python scripts/n8n_handover_address.py --apply --owner-approved     # live, only after the owner approved
    python scripts/n8n_handover_address.py --restore       # put the live snapshot back

WHY. Homies, 8 Dec, on chat #172 (a tenant asked to be called back, and Michael handed the chat to שירות וגבייה):
"כשהבוט בוואטסאפ הפנה את השיחה לצוות הוא לא כתב לנו את הכתובת ומספר הדירה של הפונה". The note had the reason,
the phone, what the tenant wants and his last messages, and no address: "Decide the routing" wrote a כתובת line
for phone calls only. Yet the conversation it reads carries the tenant's OXS building and flat on its contact
(meta.sender.custom_attributes oxs_building and oxs_unit, the contact panel's בניין and דירה, written every hour by
scripts/chatwoot_contact_details.py from `residents`): #172's run (execution 243145) had both.

WHAT CHANGES. "Decide the routing" only: a new or 09:00-paged WhatsApp note gets one line after the phone,
"כתובת לפי OXS: <building>, דירה <flat>", or "כתובת: לא ידועה, המספר לא מופיע ב-OXS." for a number OXS does not
know. Voice and phone-call notes keep their own כתובת line; escalations and added details are as they were; no
label, team, stamp or priority changes. scripts/n8n_handover.py's DECIDE carries the same lines (a rebuild keeps
them); scripts/check_handover_address.test.ts runs them.
NOT CHANGED: the WhatsApp bot, its prompt and tools (no epoch); the phone line; OXS.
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
from n8n_sandbox import LIVE_IDS, LIVE_HANDOVER  # noqa: E402

MARK = "address v1"
DECIDE = "Decide the routing"
ANCHOR = "  if ((voice || phoneCall) && where) lines.push('כתובת: ' + where);\n"
SNIPPET = (
    "  // address v1 (8 Dec 2026, Homies on chat #172: \"הוא לא כתב לנו את הכתובת ומספר הדירה של הפונה\"): a WhatsApp\n"
    "  // note carries the building and flat OXS holds for the tenant's number, the contact panel's בניין and דירה\n"
    "  // (scripts/chatwoot_contact_details.py writes them every hour), or says the number is not in OXS.\n"
    "  if (!voice && !phoneCall) {\n"
    "    const oxs = (meta.sender || {}).custom_attributes || {};\n"
    "    const unit = String(oxs.oxs_unit || '').trim();\n"
    "    const home = [String(oxs.oxs_building || '').trim(), unit ? 'דירה ' + unit : ''].filter(Boolean).join(', ');\n"
    "    lines.push(home ? 'כתובת לפי OXS: ' + home : 'כתובת: לא ידועה, המספר לא מופיע ב-OXS.');\n"
    "  }\n")
# The repo's DECIDE and this edit are one text: a rebuild from scripts/n8n_handover.py keeps the change.
assert H.DECIDE.count(ANCHOR + SNIPPET) == 1, "scripts/n8n_handover.py's DECIDE does not carry address v1 as written here"
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-handover-live-before-address.json")
CLOCK = "2026-12-08T10:30:00"  # Israel, a Tuesday morning: in office hours, so the note is written at once


def edit_decide(code):
    if MARK in code:
        return code
    return once(code, ANCHOR, ANCHOR + SNIPPET)


def address(wf):
    """The workflow (live, or the sandbox copy) with the address line in "Decide the routing". Nothing else."""
    out = copy.deepcopy(wf)
    node = {n["name"]: n for n in out["nodes"]}[DECIDE]
    node["parameters"]["jsCode"] = edit_decide(node["parameters"]["jsCode"])
    return out


def sandbox(bot):
    """scripts/n8n_sandbox.py --with calls this on the bot copy: nothing changes there."""
    return bot


def sandbox_handover(handover):
    """scripts/n8n_sandbox.py --with calls this on the Hand to a person copy."""
    return address(handover)


def sandbox_ids():
    e = W.env()
    sub = e.get("SANDBOX_N8N_HANDOVER_ID", "").strip()
    if not sub or sub in LIVE_IDS or sub == LIVE_HANDOVER:
        sys.exit("REFUSING: SANDBOX_N8N_HANDOVER_ID is missing or names a live workflow.")
    acct = e["SANDBOX_CW_ACCOUNT_ID"].strip()
    if acct == e["CHATWOOT_ACCOUNT_ID"].strip():
        sys.exit("REFUSING: the sandbox account is the live one.")
    return sub, acct, e["SANDBOX_CW_ADMIN_TOKEN"].strip()


def changed_nodes(new, old):
    return [n["name"] for n, o in zip(new["nodes"], old["nodes"]) if n != o]


def do_sandbox():
    sub, _, _ = sandbox_ids()
    wf = W.api("GET", "/api/v1/workflows/%s" % sub)
    if MARK in {n["name"]: n for n in wf["nodes"]}[DECIDE]["parameters"]["jsCode"]:
        print("Nothing to do: the sandbox copy (%s) already carries %s." % (sub, MARK))
        return
    new = address(wf)
    if changed_nodes(new, wf) != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change in the sandbox: %s" % changed_nodes(new, wf))
    W.api("PUT", "/api/v1/workflows/%s" % sub, {"name": wf["name"], "nodes": new["nodes"],
                                                "connections": wf["connections"], "settings": wf.get("settings", {})})
    back = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("sandbox copy %s: %s %s" % (sub, DECIDE, "as written" if MARK in back else "DIFFERS"))


def cw(account, token, method, path, body=None):
    base = W.env()["CHATWOOT_URL"].strip().rstrip("/")
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request("%s/api/v1/accounts/%s%s" % (base, account, path), data=data, method=method,
                                 headers={"api_access_token": token, "Content-Type": "application/json; charset=utf-8"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    return json.loads(raw) if raw else None


def prove():
    """Three WhatsApp hand-overs on fresh sandbox chats, through the sandbox copy, each note read back.
    Made-up tenants; no AI, no WhatsApp, nothing live."""
    from n8n_handover_test import harness
    sub, acct, tok = sandbox_ids()
    code = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    if MARK not in code:
        sys.exit("The sandbox copy does not carry %s yet: --sandbox first." % MARK)
    inbox = int(W.env()["SANDBOX_CW_INBOX_ID"])
    stamp = time.strftime("%H%M%S")
    cases = [("a tenant OXS knows", {"oxs_name": "ליאור גנדין", "oxs_building": "הרצל 112, רמת גן", "oxs_unit": "2"},
              "כתובת לפי OXS: הרצל 112, רמת גן, דירה 2"),
             ("a tenant OXS knows, no flat on file", {"oxs_building": "הרצל 112, רמת גן"},
              "כתובת לפי OXS: הרצל 112, רמת גן"),
             ("a number OXS does not know", {}, "כתובת: לא ידועה, המספר לא מופיע ב-OXS.")]
    wf, path = harness(sub)
    hid = W.api("POST", "/api/v1/workflows", wf)["id"]
    good = True
    try:
        W.api("POST", "/api/v1/workflows/%s/activate" % hid)
        time.sleep(2)
        url = W.env()["N8N_BASE_URL"].strip().rstrip("/") + "/webhook/" + path
        for i, (label, attrs, want) in enumerate(cases):
            made = cw(acct, tok, "POST", "/contacts", {"name": "Address test %s-%d" % (stamp, i), "inbox_id": inbox,
                                                       "identifier": "address-test-%s-%d" % (stamp, i),
                                                       "custom_attributes": attrs})["payload"]
            contact = made["contact"]["id"]
            source = ((made.get("contact_inbox") or {}).get("source_id")
                      or made["contact"]["contact_inboxes"][0]["source_id"])
            conv = cw(acct, tok, "POST", "/conversations", {"source_id": source, "inbox_id": inbox,
                                                            "contact_id": contact, "status": "open"})["id"]
            body = {"conv_id": conv, "phone": "+972500000000", "source": "tool", "mode": "new",
                    "now_override": CLOCK, "reason": "caller_request", "department": "service",
                    "description": "בדיקת מערכת: " + label, "channel": "whatsapp"}
            req = urllib.request.Request(url, method="POST", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=120).read()
            except urllib.error.HTTPError as ex:
                print("  harness answered HTTP %s" % ex.code)
            msgs = cw(acct, tok, "GET", "/conversations/%d/messages" % conv)["payload"]
            notes = [m for m in msgs if m.get("private") and m.get("message_type") == 1]
            lines = notes[-1]["content"].split("\n") if notes else []
            got = [l for l in lines if l.startswith("כתובת")]
            after_phone = bool(got) and lines.index(got[0]) == next(
                (j + 1 for j, l in enumerate(lines) if l.startswith("הטלפון של הדייר")), -1)
            ok = got == [want] and after_phone
            good = good and ok
            print("%s %s: chat %d, %s" % ("PASS" if ok else "FAIL", label, conv,
                                          ("note line: " + got[0]) if got else "NO address line (%d note(s))" % len(notes)))
            cw(acct, tok, "POST", "/conversations/%d/toggle_status" % conv, {"status": "resolved"})
    finally:
        W.api("DELETE", "/api/v1/workflows/%s" % hid)
    print("\nRESULT: %s" % ("every note names the address as it should" if good else "NOT as it should be, see FAIL"))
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
    new = address(live)
    if changed_nodes(new, live) != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed_nodes(new, live))
    nc = {n["name"]: n for n in new["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("workflow : %s (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : %s, the WhatsApp note's address line (%d -> %d characters)" % (DECIDE, len(code), len(nc)))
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
