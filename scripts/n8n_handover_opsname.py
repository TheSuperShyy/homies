# -*- coding: utf-8 -*-
"""The operations team named "תפעול וספקים" (9 Dec, ops name v1).

    python scripts/n8n_handover_opsname.py                 # dry run: live's mention name and the team's name now
    python scripts/n8n_handover_opsname.py --sandbox       # the SANDBOX: its Hand to a person copy, then its team
    python scripts/n8n_handover_opsname.py --prove         # the SANDBOX: one operations hand-over, its note read back
    python scripts/n8n_handover_opsname.py --apply --owner-approved   # live: the mention name, then the team renamed
    python scripts/n8n_handover_opsname.py --restore       # live's routing node from the snapshot, the team named back

WHY. Yariv's department list (7 Dec, again in the group on 9 Dec) names it "מחלקת תפעול וספקים" (Or Eli, Meril).
Chatwoot's team 2 is still "תפעול": on 7 Dec it was renamed in Chatwoot alone and put back, because the hand-over
note writes the team's name into its @mention ("Decide the routing", HEBREW) and scripts/chatwoot_teams.py refuses a
team whose name differs from the workflow's. A rename belongs with the workflow. The owner, 9 Dec: "ok fix those not
done yet" (this was one of the three).

WHAT CHANGES.
  "Decide the routing" (Homies — Hand to a person): HEBREW names operations 'תפעול וספקים'. The mention reaches the
  team by its number (mention://team/2/operations), so only the name shown in the note changes.
  Chatwoot: team 2 is renamed תפעול וספקים, its description says suppliers too. Workflow first, then the team.
NOT CHANGED: the routing (TEAMS), the department keys, the reasons, the labels (הועבר-לתפעול stays), the bot.
The sandbox copy and the sandbox account get the same change first (--sandbox, then --prove).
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
from n8n_handover_oneteam import teams_of, cw, sandbox_ids, CLOCK  # noqa: E402

MARK = "ops name v1"
DECIDE = "Decide the routing"
OLD_NAME = "תפעול"
NAME = "תפעול וספקים"
DESCRIPTION = "תקלות ובקשות תחזוקה בבניין, וספקים"
HEBREW_OLD = ("const HEBREW = { collections: 'שירות וגבייה', operations: 'תפעול', management: 'הנהלה', "
              "service: 'שירות וגבייה' };")
HEBREW_NEW = ("// ops name v1 (9 Dec 2026, Yariv's list: מחלקת תפעול וספקים): the operations team's name in the mention.\n"
              "const HEBREW = { collections: 'שירות וגבייה', operations: 'תפעול וספקים', management: 'הנהלה', "
              "service: 'שירות וגבייה' };")
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-handover-live-before-opsname.json")
assert HEBREW_NEW in H.DECIDE, "n8n_handover.py's DECIDE must carry the same ops name v1 lines"


# ---------------------------------------------------------------------------
# The edit, on live or on the sandbox copy
# ---------------------------------------------------------------------------
def edit_decide(code):
    if MARK in code:
        return code
    return once(code, HEBREW_OLD, HEBREW_NEW)


def opsname(wf):
    out = copy.deepcopy(wf)
    node = {n["name"]: n for n in out["nodes"]}[DECIDE]
    node["parameters"]["jsCode"] = edit_decide(node["parameters"]["jsCode"])
    return out


def sandbox(bot):
    """scripts/n8n_sandbox.py --with calls this on the bot copy: nothing changes there."""
    return bot


def sandbox_handover(handover):
    """scripts/n8n_sandbox.py --with calls this on the Hand to a person copy."""
    return opsname(handover)


def rename_team(account, token, team, name, description, apply):
    teams = {t["id"]: t for t in cw(account, token, "GET", "/teams")}
    if team not in teams:
        sys.exit("REFUSING: team %d is not in account %s." % (team, account))
    print("account %s: team %d %r -> %r" % (account, team, teams[team]["name"], name))
    if not apply or teams[team]["name"] == name:
        return
    body = {"name": name}
    if description:
        body["description"] = description
    cw(account, token, "PATCH", "/teams/%d" % team, body)
    after = {t["id"]: t for t in cw(account, token, "GET", "/teams")}[team]
    print("  read back: team %d is %r (%s)" % (team, after["name"], after.get("description") or ""))
    if after["name"] != name:
        sys.exit("The team's name did not land.")


def put(wf_id, wf, nodes):
    W.api("PUT", "/api/v1/workflows/%s" % wf_id, {"name": wf["name"], "nodes": nodes,
                                                  "connections": wf["connections"], "settings": wf.get("settings", {})})


def decide_code(wf_id):
    return {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % wf_id)["nodes"]}[DECIDE]["parameters"]["jsCode"]


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------
def do_sandbox():
    sub, acct, tok = sandbox_ids()
    wf = W.api("GET", "/api/v1/workflows/%s" % sub)
    t = teams_of({n["name"]: n for n in wf["nodes"]}[DECIDE]["parameters"]["jsCode"])
    put(sub, wf, opsname(wf)["nodes"])
    print("sandbox copy %s: %s" % (sub, "as written" if MARK in decide_code(sub) else "DIFFERS"))
    rename_team(acct, tok, t["operations"], NAME, DESCRIPTION, True)


def prove():
    """One operations hand-over on a fresh sandbox conversation, through the sandbox copy, read back."""
    from n8n_handover_test import harness
    sub, acct, tok = sandbox_ids()
    code = decide_code(sub)
    if MARK not in code:
        sys.exit("The sandbox copy does not carry %s yet: --sandbox first." % MARK)
    t = teams_of(code)
    inbox = int(W.env()["SANDBOX_CW_INBOX_ID"])
    stamp = time.strftime("%H%M%S")
    made = cw(acct, tok, "POST", "/contacts", {"name": "Opsname test %s" % stamp, "inbox_id": inbox,
                                               "identifier": "opsname-test-%s" % stamp})["payload"]
    contact = made["contact"]["id"]
    source = (made.get("contact_inbox") or {}).get("source_id") or made["contact"]["contact_inboxes"][0]["source_id"]
    cases = [("a request for a person, to operations", "caller_request", "operations", "operations", NAME),
             ("a request for a person, to service and collections", "caller_request", "service", "service",
              "שירות וגבייה")]
    wf, path = harness(sub)
    hid = W.api("POST", "/api/v1/workflows", wf)["id"]
    good = True
    try:
        W.api("POST", "/api/v1/workflows/%s/activate" % hid)
        time.sleep(2)
        url = W.env()["N8N_BASE_URL"].strip().rstrip("/") + "/webhook/" + path
        for label, reason, dept, want, shown in cases:
            conv = cw(acct, tok, "POST", "/conversations", {"source_id": source, "inbox_id": inbox,
                                                            "contact_id": contact, "status": "open"})["id"]
            body = {"conv_id": conv, "phone": "+972500000000", "source": "tool", "mode": "new",
                    "now_override": CLOCK, "reason": reason, "department": dept,
                    "description": "בדיקת מערכת: " + label}
            req = urllib.request.Request(url, method="POST", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            try:
                r = json.loads(urllib.request.urlopen(req, timeout=120).read() or b"null")
            except urllib.error.HTTPError as ex:
                r = {"_http": ex.code}
            c = cw(acct, tok, "GET", "/conversations/%d" % conv)
            team = ((c.get("meta") or {}).get("team") or {})
            msgs = cw(acct, tok, "GET", "/conversations/%d/messages" % conv)["payload"]
            notes = [m for m in msgs if m.get("private") and m.get("message_type") == 1]
            text = notes[-1]["content"] if notes else ""
            tag = "[@%s](mention://team/%d/%s)" % (shown, t[want], want)
            ok = team.get("id") == t[want] and tag in text
            good = good and ok
            print("%s %s: chat %d -> team %s %r; note %s" % (
                "PASS" if ok else "FAIL", label, conv, team.get("id"), team.get("name"),
                "starts with " + tag if tag in text else "MISSING %s (%s)" % (tag, json.dumps(r)[:120])))
            cw(acct, tok, "POST", "/conversations/%d/toggle_status" % conv, {"status": "resolved"})
    finally:
        W.api("DELETE", "/api/v1/workflows/%s" % hid)
    print("\nRESULT: %s" % ("the note names the team as Chatwoot does" if good else "NOT as it should be, see FAIL"))
    if not good:
        raise SystemExit(1)


def restore():
    snap = json.load(open(SNAPSHOT, encoding="utf-8"))
    put(snap["id"], snap, snap["nodes"])
    e = W.env()
    rename_team(e["CHATWOOT_ACCOUNT_ID"].strip(), e["CHATWOOT_API_TOKEN"].strip(),
                teams_of({n["name"]: n for n in snap["nodes"]}[DECIDE]["parameters"]["jsCode"])["operations"],
                OLD_NAME, None, True)
    print("restored %s from %s, and the team named %s again." % (snap["id"], SNAPSHOT, OLD_NAME))


def main():
    if "--restore" in sys.argv:
        return restore()
    if "--sandbox" in sys.argv:
        return do_sandbox()
    if "--prove" in sys.argv:
        return prove()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: live only after the owner's go and the sandbox proof (--sandbox, then --prove).")
    found = H.find()
    if found is None:
        sys.exit("No workflow named %r." % H.WF_NAME)
    sub, _, _ = sandbox_ids()
    if found["id"] == sub or found["id"] != LIVE_HANDOVER:
        sys.exit("REFUSING: %s is not the live Hand to a person (%s)." % (found["id"], LIVE_HANDOVER))
    live = W.api("GET", "/api/v1/workflows/%s" % found["id"])
    code = {n["name"]: n for n in live["nodes"]}[DECIDE]["parameters"]["jsCode"]
    t = teams_of(code)
    e = W.env()
    acct, tok = e["CHATWOOT_ACCOUNT_ID"].strip(), e["CHATWOOT_API_TOKEN"].strip()
    if MARK in code:
        print("Routing: live already carries %s." % MARK)
        rename_team(acct, tok, t["operations"], NAME, DESCRIPTION, apply)
        return
    new = opsname(live)
    changed = [n["name"] for n, o in zip(new["nodes"], live["nodes"]) if n != o]
    if changed != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    print("workflow : %s (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("mention  : operations %r -> %r (team %d, by number, unchanged)" % (OLD_NAME, NAME, t["operations"]))
    rename_team(acct, tok, t["operations"], NAME, DESCRIPTION, False)
    if not apply:
        print("\nDry run. The live step is --apply --owner-approved, after --sandbox and --prove.")
        return
    if not os.path.exists(SNAPSHOT):
        json.dump(live, open(SNAPSHOT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    put(live["id"], live, new["nodes"])
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    bc = {n["name"]: n for n in back["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("written  : %s, active=%s" % ("as written" if MARK in bc else "DIFFERS", back.get("active")))
    if MARK not in bc:
        sys.exit("The mention did not land; the team was not touched.")
    rename_team(acct, tok, t["operations"], NAME, DESCRIPTION, True)


if __name__ == "__main__":
    main()
