# -*- coding: utf-8 -*-
"""Michael knows whether the person writing is the flat's renter or its owner (role v1, 10 Dec 2026).

    python scripts/n8n_sandbox.py --apply --with n8n_whatsapp_role     # into the SANDBOX bot copy only
    python scripts/n8n_whatsapp_role.py                  # dry run against live
    python scripts/n8n_whatsapp_role.py --dump F         # dry run, plus the would-be live bot in F
    python scripts/n8n_whatsapp_role.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_role.py --restore        # put the live snapshot back

WHY. The owner, 10 Dec, shown the Tenants page's new renter-or-owner column: "ok that is good but i mean the bot
should have the ability to identify a renter vs an apartment owner".

WHAT CHANGES. `Who is writing?` reads the sender's role too: residents.payer_role (migration 051), OXS's own
payerType on its tenants list (1 renter, 2 owner, 3 manager, checked against /debts' renters and owners lists on
10 Dec), copied every hour by scripts/oxs_api_import.py. `Add who` says it in the bracket the model already gets
under every message, in the words of the record: "[הפונה מזוהה במערכת: אסף, בר כוכבא 23, דירה 2, רשום כבעל
הדירה.]", "רשום כשוכר הדירה", "רשום כמנהל הנכס". A sender with no role on file gets the bracket exactly as before.

NOT CHANGED. The prompt and the tools: the bracket says it in words, and the askwho paragraph still has every
tenant asked who he is, his answer deciding; the role belongs to the record's flat, which the same bracket names.
The memory: the bracket is new on each message and the old ones in a buffer do not contradict it, so no epoch and
nobody's conversation starts over (check_memory_epoch() covers the prompt, the inject field and the tools, and none
of them changes). The phone agents: their twin is owed (chatbot first). debt-tools, OXS.

NEEDS 051 ON THE DATABASE FIRST. Without the column `Who is writing?` gets a 400 and goes on with an error item,
so `Add who` finds no row and the sender is not recognised at all. Both the sandbox step and the live step check
the column first and refuse without it.

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py (its role v1 cases run Add who's code).
"""
import copy
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
from n8n_whatsapp_ionly import WORKFLOW_ID, once, prompt_of, tools_of, snapshot, restore  # noqa: E402
from n8n_whatsapp_patch import layout_complaints  # noqa: E402

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-role.json")
WHO, ADD = "Who is writing?", "Add who"
CHANGED = sorted([WHO, ADD])
MARK = "role v1 (10 Dec 2026"

SELECT_OLD = "&select=full_name,building,unit"
SELECT_NEW = "&select=full_name,building,unit,payer_role"

# Add who's code as live has had it since section 6 (29 Oct). The new code is the old one plus the role.
ADD_WHO_OLD = (
    "// Feature 19 (Yariv's section 6): who is writing, from Homies' records, so the bot\n"
    "// does not ask again for what is known. Passes `Still the last word?` through and adds `who_text`.\n"
    "const base = $('Still the last word?').all();\n"
    "const rows = $input.all().map(i => i.json).filter(r => r && (r.full_name || r.building));\n"
    "const first = (s) => String(s || '').trim().split(/\\s+/)[0] || '';\n"
    "let who = '';\n"
    "if (rows.length === 1) {\n"
    "  const r = rows[0];\n"
    "  who = ' [הפונה מזוהה במערכת: ' + first(r.full_name) + ', ' + r.building + ', דירה ' + r.unit + '.]';\n"
    "} else if (rows.length > 1) {\n"
    "  who = ' [הפונה מזוהה במערכת: ' + first(rows[0].full_name) + ', עם כמה דירות: '\n"
    "      + rows.map(r => r.building + ' דירה ' + r.unit).join('; ') + '.]';\n"
    "}\n"
    "return base.map(b => ({ json: { ...b.json, who_text: who } }));")
ADD_WHO_NEW = (
    "// Feature 19 (Yariv's section 6): who is writing, from Homies' records, so the bot\n"
    "// does not ask again for what is known. Passes `Still the last word?` through and adds `who_text`.\n"
    "// " + MARK + ", the owner: \"the bot should have the ability to identify a renter vs an apartment owner\"):\n"
    "// the person's role in OXS (residents.payer_role, OXS's payerType, copied every hour) in the record's words.\n"
    "// A row with no role, or one OXS never gives, reads as before.\n"
    "const base = $('Still the last word?').all();\n"
    "const rows = $input.all().map(i => i.json).filter(r => r && (r.full_name || r.building));\n"
    "const first = (s) => String(s || '').trim().split(/\\s+/)[0] || '';\n"
    "const ROLE = { renter: 'רשום כשוכר הדירה', owner: 'רשום כבעל הדירה', manager: 'רשום כמנהל הנכס' };\n"
    "const role = (r) => ROLE[String(r.payer_role || '')] || '';\n"
    "let who = '';\n"
    "if (rows.length === 1) {\n"
    "  const r = rows[0];\n"
    "  who = ' [הפונה מזוהה במערכת: ' + first(r.full_name) + ', ' + r.building + ', דירה ' + r.unit\n"
    "      + (role(r) ? ', ' + role(r) : '') + '.]';\n"
    "} else if (rows.length > 1) {\n"
    "  who = ' [הפונה מזוהה במערכת: ' + first(rows[0].full_name) + ', עם כמה דירות: '\n"
    "      + rows.map(r => r.building + ' דירה ' + r.unit + (role(r) ? ' (' + role(r) + ')' : '')).join('; ') + '.]';\n"
    "}\n"
    "return base.map(b => ({ json: { ...b.json, who_text: who } }));")


def column_ready():
    """Whether residents.payer_role exists (051), asked of the live database through its REST API; read only."""
    e = W.env()
    url = e["SUPABASE_URL"].rstrip("/") + "/rest/v1/residents?select=payer_role&limit=1"
    key = e["SUPABASE_SERVICE_ROLE_KEY"].strip()
    req = urllib.request.Request(url, headers={"apikey": key, "Authorization": "Bearer " + key})
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except urllib.error.HTTPError as err:
        if err.code == 400:
            return False
        raise


def need_column():
    if not column_ready():
        sys.exit("REFUSING: residents.payer_role is not on the database yet. Apply supabase/051_residents_payer_role.sql "
                 "first (PR #61), or the sender stops being recognised at all.")


def role(wf):
    """The workflow (live, or a sandbox copy of it) with the role in the bracket. Not memory, not the prompt."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    code = by[ADD]["parameters"]["jsCode"]
    if MARK in code:
        assert SELECT_NEW in by[WHO]["parameters"]["url"], "Add who has the role but Who is writing? does not read it"
        return out
    if code != ADD_WHO_OLD:
        sys.exit("REFUSING: Add who is not the code this patch knows (section 6's). Read it first.")
    by[ADD]["parameters"]["jsCode"] = ADD_WHO_NEW
    p = by[WHO]["parameters"]
    p["url"] = once(p["url"], SELECT_OLD, SELECT_NEW)
    assert p["url"].endswith(SELECT_NEW), "Who is writing?'s select is not where this patch expects it"
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with n8n_whatsapp_role: the same change, on the SANDBOX bot copy."""
    if "--apply" in sys.argv:
        need_column()
    return role(bot)


def changed_nodes(new, old):
    ob = {n["name"]: n for n in old["nodes"]}
    return sorted(n["name"] for n in new["nodes"] if n["name"] in ob and n != ob[n["name"]])


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov: sandbox "
                 "first). Test it with scripts/n8n_sandbox.py --apply --with n8n_whatsapp_role first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    if MARK in by[ADD]["parameters"]["jsCode"]:
        print("Nothing to do. Live already says the sender's role.")
        return
    new = role(live)
    changed = changed_nodes(new, live)
    if changed != CHANGED or len(new["nodes"]) != len(live["nodes"]):
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    if new["connections"] != live["connections"]:
        sys.exit("REFUSING: the wires would change.")
    worse = sorted(layout_complaints(new["nodes"]) - layout_complaints(live["nodes"]))
    if worse:
        sys.exit("REFUSING:\n  " + "\n  ".join(worse))
    if prompt_of(new) != prompt_of(live) or tools_of(new) != tools_of(live):
        sys.exit("REFUSING: the prompt or the tools would change; this patch changes neither.")
    key = by["Conversation so far"]["parameters"].get("sessionKey")
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : %s" % ", ".join(changed))
    print("prompt   : unchanged (%s), tools unchanged (%s)" % (W.epoch_hash(prompt_of(live)), W.epoch_hash(tools_of(live))))
    print("memory   : unchanged (%s): the bracket is new on each message" % key)
    print("column   : residents.payer_role %s" % ("is there" if column_ready() else "is NOT there yet (051)"))
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new["nodes"], new["connections"], path)
        print("dumped   : %s (the would-be bot, secret replaced)" % path)
    if not apply:
        print("\nDry run. Live is --apply --owner-approved, after 051 and the sandbox run.")
        return
    need_column()
    if snapshot(live, SNAPSHOT):
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {
        "name": live["name"], "nodes": new["nodes"], "connections": new["connections"],
        "settings": live.get("settings", {})})
    back = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % live["id"])["nodes"]}
    nb = {n["name"]: n for n in new["nodes"]}
    print("\nwritten  :")
    for node in CHANGED:
        print("  %s: %s" % (node, "as written" if back[node]["parameters"] == nb[node]["parameters"] else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
