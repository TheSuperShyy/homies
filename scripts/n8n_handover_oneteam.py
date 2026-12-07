# -*- coding: utf-8 -*-
"""Service and collections as one team, "שירות וגבייה" (7 Dec, one team v1).

    python scripts/n8n_handover_oneteam.py                 # dry run: live's routing, and what the teams would become
    python scripts/n8n_handover_oneteam.py --sandbox       # the SANDBOX: its Hand to a person copy, then its teams
    python scripts/n8n_handover_oneteam.py --prove         # the SANDBOX: one hand-over per department, read back
    python scripts/n8n_handover_oneteam.py --apply --owner-approved   # live: the routing, then the teams merged
    python scripts/n8n_handover_oneteam.py --restore       # live's routing node from the snapshot (not a deleted team)

WHY. Homies' own list (7 Dec, forwarded by the owner) has one department for service and collections (Yonatan,
Gila, Or Ratbi), and Or asked for one team instead of two. Chatwoot had two, גבייה (1) and שירות (4), with the same
people, because "Hand to a person" sends money matters to `collections` and everything else to `service` by team
number (CONTEXT, 30 Nov). The owner: "ok go make it one team make sure nothing breaks before touching it and make
sure the redirection works ... without touching the prod until its proven".

WHAT CHANGES.
  "Decide the routing" (Homies — Hand to a person): `collections` gets the service team's number, both are named
  שירות וגבייה in the mention, and the every-team mention of a second escalation names each team once. The
  department keys stay: the bot, the reasons and the labels (handover-collections, handover-service) are untouched.
  Chatwoot: the service team is renamed שירות וגבייה; every conversation of the collections team moves to it; then
  the collections team is deleted. In that order, so no hand-over is ever sent to a team that is gone.
NOT CHANGED: the WhatsApp bot, its prompt and tools; operations, management and maintenance.
The sandbox copy and the sandbox account get the same change first (--sandbox, then --prove).
"""
import copy
import json
import os
import re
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

MARK = "one team v1"
LIVE_COLLECTIONS = 1  # live's collections team before the merge, for a re-run once the routing is already live
DECIDE = "Decide the routing"
KEYS = ("collections", "operations", "management", "service")
TEAMS_RE = re.compile(r"const TEAMS = \{ collections: (\d+), operations: (\d+), management: (\d+), service: (\d+) \};")
HEBREW_OLD = "const HEBREW = { collections: 'גבייה', operations: 'תפעול', management: 'הנהלה', service: 'שירות' };"
HEBREW_NEW = ("const HEBREW = { collections: 'שירות וגבייה', operations: 'תפעול', management: 'הנהלה', "
              "service: 'שירות וגבייה' };")
EVERY_OLD = "VALID.map(mention).join(' ')"
EVERY_NEW = "VALID.filter((d, i) => VALID.findIndex((x) => TEAMS[x] === TEAMS[d]) === i).map(mention).join(' ')"
NOTE = ("// one team v1 (7 Dec 2026, Homies' own list, and Or: one team for service and collections): collections and\n"
        "// service go to the same team, and a mention of every team names it once.\n")
NAME = "שירות וגבייה"
DESCRIPTION = "פניות כלליות של דיירים, חובות, תשלומים, העברות בנקאיות וקבלות"
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-handover-live-before-oneteam.json")
CLOCK = "2026-12-07T10:30:00"  # Israel, a Monday morning: in office hours, so the note is written at once


# ---------------------------------------------------------------------------
# The edit, on live or on the sandbox copy
# ---------------------------------------------------------------------------
def teams_of(code):
    m = TEAMS_RE.search(code)
    if not m:
        sys.exit("REFUSING: no TEAMS line in %s." % DECIDE)
    return dict(zip(KEYS, (int(x) for x in m.groups())))


def edit_decide(code):
    if MARK in code:
        return code
    if len(TEAMS_RE.findall(code)) != 1:
        sys.exit("REFUSING: %s has %d TEAMS lines. Read it first." % (DECIDE, len(TEAMS_RE.findall(code))))
    t = teams_of(code)
    old = TEAMS_RE.search(code).group(0)
    new = NOTE + "const TEAMS = { collections: %d, operations: %d, management: %d, service: %d };" % (
        t["service"], t["operations"], t["management"], t["service"])
    code = once(code, old, new)
    code = once(code, HEBREW_OLD, HEBREW_NEW)
    return once(code, EVERY_OLD, EVERY_NEW)


def oneteam(wf):
    out = copy.deepcopy(wf)
    node = {n["name"]: n for n in out["nodes"]}[DECIDE]
    node["parameters"]["jsCode"] = edit_decide(node["parameters"]["jsCode"])
    return out


def sandbox(bot):
    """scripts/n8n_sandbox.py --with calls this on the bot copy: nothing changes there."""
    return bot


def sandbox_handover(handover):
    """scripts/n8n_sandbox.py --with calls this on the Hand to a person copy."""
    return oneteam(handover)


# ---------------------------------------------------------------------------
# Chatwoot
# ---------------------------------------------------------------------------
def cw(account, token, method, path, body=None):
    base = W.env()["CHATWOOT_URL"].strip().rstrip("/")
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request("%s/api/v1/accounts/%s%s" % (base, account, path), data=data, method=method,
                                 headers={"api_access_token": token, "Content-Type": "application/json; charset=utf-8"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    return json.loads(raw) if raw else None


def team_conversations(account, token, team):
    out, page = [], 1
    while True:
        p = cw(account, token, "GET", "/conversations?team_id=%d&status=all&assignee_type=all&page=%d"
               % (team, page))["data"]["payload"]
        out += [c for c in p if ((c.get("meta") or {}).get("team") or {}).get("id") == team]
        if len(p) < 25:
            return out
        page += 1


def merge_teams(account, token, keep, drop, apply):
    """Rename `keep` to שירות וגבייה, move every conversation of `drop` to it, then delete `drop`."""
    teams = {t["id"]: t for t in cw(account, token, "GET", "/teams")}
    if keep not in teams:
        sys.exit("REFUSING: team %d is not in account %s." % (keep, account))
    convs = team_conversations(account, token, drop) if drop in teams else []
    print("account %s: team %d %r -> %r; team %d %s; %d conversation(s) to move"
          % (account, keep, teams[keep]["name"], NAME, drop,
             repr(teams[drop]["name"]) + " to delete" if drop in teams else "already gone", len(convs)))
    if not apply:
        return
    cw(account, token, "PATCH", "/teams/%d" % keep, {"name": NAME, "description": DESCRIPTION})
    for c in convs:
        cw(account, token, "POST", "/conversations/%d/assignments" % c["id"], {"team_id": keep})
    if drop in teams:
        left = team_conversations(account, token, drop)
        if left:
            sys.exit("REFUSING to delete team %d: %d conversation(s) still on it." % (drop, len(left)))
        cw(account, token, "DELETE", "/teams/%d" % drop)
    after = {t["id"]: t["name"] for t in cw(account, token, "GET", "/teams")}
    print("  read back: team %d is %r; team %d %s" % (keep, after.get(keep), drop,
                                                       "still there" if drop in after else "deleted"))


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------
def sandbox_ids():
    e = W.env()
    sub = e.get("SANDBOX_N8N_HANDOVER_ID", "").strip()
    if not sub or sub in LIVE_IDS:
        sys.exit("REFUSING: SANDBOX_N8N_HANDOVER_ID is missing or names a live workflow.")
    acct = e["SANDBOX_CW_ACCOUNT_ID"].strip()
    if acct == e["CHATWOOT_ACCOUNT_ID"].strip():
        sys.exit("REFUSING: the sandbox account is the live one.")
    return sub, acct, e["SANDBOX_CW_ADMIN_TOKEN"].strip()


def do_sandbox():
    sub, acct, tok = sandbox_ids()
    wf = W.api("GET", "/api/v1/workflows/%s" % sub)
    before = {n["name"]: n for n in wf["nodes"]}[DECIDE]["parameters"]["jsCode"]
    t = teams_of(before)
    new = oneteam(wf)
    W.api("PUT", "/api/v1/workflows/%s" % sub, {"name": wf["name"], "nodes": new["nodes"],
                                                "connections": wf["connections"], "settings": wf.get("settings", {})})
    back = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("sandbox copy %s: TEAMS %s -> %s (%s)" % (sub, t, teams_of(back), "as written" if MARK in back else "DIFFERS"))
    merge_teams(acct, tok, t["service"], t["collections"], True)
    cfg = json.loads(W.env()["SANDBOX_CW_TEAMS"])
    if cfg.get("collections") != t["service"]:
        cfg["collections"] = t["service"]
        W.set_env("SANDBOX_CW_TEAMS", json.dumps(cfg))
        print("  .env SANDBOX_CW_TEAMS: collections -> %d, so a sandbox rebuild routes it there too" % t["service"])


def prove():
    """One hand-over per department on fresh sandbox conversations, through the sandbox copy, read back."""
    from n8n_handover_test import harness
    sub, acct, tok = sandbox_ids()
    code = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % sub)["nodes"]}[DECIDE]["parameters"]["jsCode"]
    if MARK not in code:
        sys.exit("The sandbox copy does not carry %s yet: --sandbox first." % MARK)
    t = teams_of(code)
    inbox = int(W.env()["SANDBOX_CW_INBOX_ID"])
    stamp = time.strftime("%H%M%S")
    made = cw(acct, tok, "POST", "/contacts", {"name": "Oneteam test %s" % stamp, "inbox_id": inbox,
                                               "identifier": "oneteam-test-%s" % stamp})["payload"]
    contact = made["contact"]["id"]
    source = (made.get("contact_inbox") or {}).get("source_id") or made["contact"]["contact_inboxes"][0]["source_id"]
    cases = [("a disputed charge, the department left to the reason", "billing", "", "collections"),
             ("a request for a person, to service", "caller_request", "service", "service"),
             ("a request for a person, to operations", "caller_request", "operations", "operations"),
             ("a request for a person, to management", "caller_request", "management", "management")]
    wf, path = harness(sub)
    hid = W.api("POST", "/api/v1/workflows", wf)["id"]
    good = True
    try:
        W.api("POST", "/api/v1/workflows/%s/activate" % hid)
        time.sleep(2)
        url = W.env()["N8N_BASE_URL"].strip().rstrip("/") + "/webhook/" + path
        for label, reason, dept, want in cases:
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
            ok = (team.get("id") == t[want] and ("mention://team/%d/" % t[want]) in text)
            good = good and ok
            print("%s %s: chat %d -> team %s %r, mention of team %d %s" % (
                "PASS" if ok else "FAIL", label, conv, team.get("id"), team.get("name"), t[want],
                "in the note" if ("mention://team/%d/" % t[want]) in text else "MISSING (%s)" % json.dumps(r)[:120]))
            cw(acct, tok, "POST", "/conversations/%d/toggle_status" % conv, {"status": "resolved"})
    finally:
        W.api("DELETE", "/api/v1/workflows/%s" % hid)
    print("\nRESULT: %s" % ("every department lands where it should" if good else "NOT as it should be, see FAIL"))
    if not good:
        raise SystemExit(1)


def restore():
    snap = json.load(open(SNAPSHOT, encoding="utf-8"))
    W.api("PUT", "/api/v1/workflows/%s" % snap["id"], {"name": snap["name"], "nodes": snap["nodes"],
                                                       "connections": snap["connections"],
                                                       "settings": snap.get("settings", {})})
    print("restored %s from %s. A deleted team is not restored: make it again in Chatwoot, and put its number "
          "back into TEAMS." % (snap["id"], SNAPSHOT))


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
        print("Routing: live already carries %s (TEAMS %s)." % (MARK, t))
        merge_teams(acct, tok, t["service"], LIVE_COLLECTIONS, apply)
        return
    new = oneteam(live)
    changed = [n["name"] for n, o in zip(new["nodes"], live["nodes"]) if n != o]
    if changed != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    nt = teams_of({n["name"]: n for n in new["nodes"]}[DECIDE]["parameters"]["jsCode"])
    print("workflow : %s (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("routing  : TEAMS %s -> %s; the mention name שירות וגבייה; every-team mention once per team" % (t, nt))
    merge_teams(acct, tok, t["service"], t["collections"], False)
    if not apply:
        print("\nDry run. The live step is --apply --owner-approved, after --sandbox and --prove.")
        return
    if not os.path.exists(SNAPSHOT):
        json.dump(live, open(SNAPSHOT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {"name": live["name"], "nodes": new["nodes"],
                                                       "connections": live["connections"],
                                                       "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    bc = {n["name"]: n for n in back["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("written  : %s, active=%s, TEAMS %s" % ("as written" if MARK in bc else "DIFFERS", back.get("active"),
                                                   teams_of(bc)))
    if MARK not in bc:
        sys.exit("The routing did not land; the teams were not touched.")
    merge_teams(acct, tok, t["service"], t["collections"], True)


if __name__ == "__main__":
    main()
