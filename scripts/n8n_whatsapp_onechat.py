# -*- coding: utf-8 -*-
"""One open chat after a staff template: the tenant's answer comes back under the template (7 Dec, one chat v1).

    python scripts/n8n_whatsapp_onechat.py                 # dry run against live
    python scripts/n8n_whatsapp_onechat.py --dump F        # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_onechat.py --sandbox       # add it to the CURRENT sandbox bot copy in place
    python scripts/n8n_sandbox.py --apply --with n8n_labels_he,n8n_whatsapp_onechat   # or with a rebuild
    python scripts/n8n_whatsapp_onechat.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_onechat.py --restore       # put the live snapshot back

WHY. 7 Dec, 12:17-12:20 UTC, Or in the Homies group: "my messages don't show on the computer", then "it opened a
new conversation with me, it didn't continue the existing one". Her phone's messages went into chat #162, where
Michael answered and WhatsApp delivered, while she watched #159, where her template went at 10:57. Chatwoot puts a
tenant's incoming message in the newest unresolved chat of the contact's inbox entry, and her contact had five
unresolved chats from the 6 Dec meeting's tests. The owner: "ok go do both" (her four extra chats were closed by hand
at 12:27 UTC; this is the lasting half).

WHAT CHANGES. A sixth branch off Sort, drawn below the other five so executionOrder v1 runs it last:
    `Staff template?`       Sort said a person sent a template (`_template`, template release v1's claimFor());
    `The tenant's chats`    GET the contact's conversations (the admin token, as Assign to the replier);
    `Others to close`       scripts/n8n_whatsapp_onechat.js (scripts/check_onechat.test.ts): the tenant's other
                            unresolved chats in this inbox that nobody handles, i.e. no person, no team and no
                            label. A person's chat, a team's hand-over and a labelled chat (after hours, the bot
                            off) stay open; the template's own chat is never touched;
    `Close the other chat`  resolve each (the bot's token, as Show it in Open), so the activity line reads
                            "resolved by Homies bot".
Resolving sends the tenant nothing: the inbox's CSAT survey is off, and Sort drops every event but message_created.
v2 (7 Dec, with the unrecognised label): לא-מזוהה (scripts/chatwoot_contact_details.py) says who wrote, not that
anybody handles the chat, so it does not keep a chat open. Live v1 is upgraded in place: that node's code only.
No prompt, tool or memory change: the epoch stays. A typed staff reply is not a template and closes nothing.

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py (--candidate F --replay before --apply).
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
from n8n_whatsapp_ionly import WORKFLOW_ID, snapshot, restore  # noqa: E402
from n8n_whatsapp_patch import layout_complaints  # noqa: E402
from n8n_sandbox import LIVE_IDS  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-onechat.json")
MARK = "one chat v2"   # v2 (7 Dec): the unrecognised label לא-מזוהה does not keep a chat open
OLD_MARKS = ("one chat v1",)
JS = io.open(os.path.join(HERE, "n8n_whatsapp_onechat.js"), encoding="utf-8").read().replace("\r\n", "\n")
assert JS.startswith("// " + MARK)

STAFF, CHATS, OTHERS, CLOSE, STICKY = ("Staff template?", "The tenant's chats", "Others to close",
                                       "Close the other chat", "One open chat after a template")
ADDED = (STAFF, CHATS, OTHERS, CLOSE, STICKY)
WIRES = ["Sort", STAFF, CHATS, OTHERS]
# The contact of the chat the template went from. The webhook answers on two outputs, GET first and POST second,
# and Chatwoot's event arrives on the second (as Show typing reads it). 0 when it cannot be read: the GET then fails,
# Others to close gets no payload, and nothing is closed.
CONTACT = ("{{ (() => { for (const b of [1, 0]) { try { const c = $('WhatsApp').first(b).json.body.conversation || {}; "
           "const id = (c.contact_inbox || {}).contact_id || ((c.meta || {}).sender || {}).id; if (id) return id; } "
           "catch (e) { } } return 0; })() }}")
assert "}}" not in CONTACT[3:-3] and "{{" not in CONTACT[3:-3]
STICKY_TEXT = (
    "## One open chat after a template (7 Dec)\n"
    "Chatwoot puts a tenant's answer in the newest open chat of that tenant, not in the chat a template went from "
    "(Or, 7 Dec: her answer landed in #162 while she watched #159). When a person sends a template, Staff template? "
    "sends it here: The tenant's chats reads the tenant's chats, Others to close keeps the other open ones in this "
    "inbox that nobody handles (no person, no team, no label), and Close the other chat resolves them, so the answer "
    "comes back under the template. Owned by scripts/n8n_whatsapp_onechat.py.")


def new_nodes(by):
    """Built from their neighbours in the workflow given, so a sandbox copy (its account and tokens already swapped
    by scripts/n8n_sandbox.py) gets its own URL and credentials."""
    human, assign, shown = by["Human replied?"], by["Assign to the replier"], by["Show it in Open"]
    a_url, s_url = assign["parameters"]["url"], shown["parameters"]["url"]
    assert a_url.startswith("=https://") and a_url.endswith("/conversations/{{ $json.conv_id }}/assignments"), a_url
    assert s_url.endswith("/conversations/{{ $('Sort').first().json.conv_id }}/toggle_status"), s_url
    account = a_url.split("/conversations/")[0]
    assert s_url.split("/conversations/")[0] == account, (s_url, account)
    cond = copy.deepcopy(human["parameters"])
    rule = cond["conditions"]["conditions"]
    assert len(rule) == 1 and rule[0]["leftValue"] == "={{ $json._claim }}", rule
    rule[0]["id"], rule[0]["leftValue"] = "t", "={{ !!$json._template }}"
    retry = {"onError": "continueRegularOutput", "retryOnFail": True, "maxTries": 3, "waitBetweenTries": 3000}
    x, y = 480, 1320  # on the 240 x 60 grid (n8n_layout.py), below Sort's other branches and every node there
    return [
        {"id": "onechat-staff", "name": STAFF, "type": human["type"], "typeVersion": human["typeVersion"],
         "position": [x, y], "parameters": cond},
        dict({"id": "onechat-chats", "name": CHATS, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
              "position": [x + 240, y],
              "parameters": {"method": "GET", "url": account + "/contacts/" + CONTACT + "/conversations",
                             "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
                             "options": {"timeout": 15000}},
              "credentials": copy.deepcopy(assign["credentials"])}, **retry),
        {"id": "onechat-others", "name": OTHERS, "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [x + 480, y], "parameters": {"jsCode": JS}},
        dict({"id": "onechat-close", "name": CLOSE, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
              "position": [x + 720, y],
              "parameters": {"method": "POST", "url": account + "/conversations/{{ $json.id }}/toggle_status",
                             "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
                             "sendBody": True, "specifyBody": "json",
                             "jsonBody": "={{ JSON.stringify({ status: 'resolved' }) }}",
                             "options": {"timeout": 15000}},
              "credentials": copy.deepcopy(shown["credentials"])}, **retry),
        {"id": "onechat-sticky", "name": STICKY, "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
         "position": [x, y - 180], "parameters": {"width": 960, "height": 320, "color": 4,
                                                  "content": STICKY_TEXT}},
    ]


def onechat(wf):
    """The workflow (live, or a sandbox copy of it) with the four nodes and the note. Nothing else."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    if OTHERS in by:
        code = by[OTHERS]["parameters"]["jsCode"]
        if MARK not in code:
            assert any(m in code for m in OLD_MARKS), "Others to close is there, but neither %s nor an older one" % MARK
            by[OTHERS]["parameters"]["jsCode"] = JS   # the upgrade: that node's code, nothing else
        return out
    assert not any(name in by for name in ADDED), "a node of this change is already there"
    out["nodes"] += new_nodes(by)
    c = out["connections"]
    c["Sort"]["main"][0].append({"node": STAFF, "type": "main", "index": 0})
    c[STAFF] = {"main": [[{"node": CHATS, "type": "main", "index": 0}], []]}
    c[CHATS] = {"main": [[{"node": OTHERS, "type": "main", "index": 0}]]}
    c[OTHERS] = {"main": [[{"node": CLOSE, "type": "main", "index": 0}]]}
    return out


def problems(wf):
    """What would make the branch run at the wrong time, from the wrong place, or go on somewhere."""
    by = {n["name"]: n for n in wf["nodes"]}
    out = []
    kids = [t["node"] for t in wf["connections"]["Sort"]["main"][0]]
    if STAFF not in kids:
        out.append("%s does not hang from Sort" % STAFF)
    elif any(by[k]["position"][1] >= by[STAFF]["position"][1] for k in kids if k != STAFF):
        out.append("%s is not drawn below Sort's other branches, so it would not run last" % STAFF)
    staff = wf["connections"].get(STAFF, {}).get("main", [])
    if not staff or [t["node"] for t in staff[0]] != [CHATS]:
        out.append("%s's yes does not lead to %s alone" % (STAFF, CHATS))
    if len(staff) > 1 and staff[1]:
        out.append("%s's no leads somewhere" % STAFF)
    for a, b in ((CHATS, OTHERS), (OTHERS, CLOSE)):
        if [t["node"] for t in wf["connections"].get(a, {}).get("main", [[]])[0]] != [b]:
            out.append("%s does not lead to %s alone" % (a, b))
    if wf["connections"].get(CLOSE):
        out.append("%s leads somewhere" % CLOSE)
    if MARK not in by.get(OTHERS, {}).get("parameters", {}).get("jsCode", ""):
        out.append("%s does not carry %s" % (OTHERS, MARK))
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_onechat: the same nodes, on the SANDBOX copy."""
    out = onechat(bot)
    bad = problems(out)
    assert not bad, bad
    return out


def patch_sandbox_in_place():
    """The sandbox bot copy as it stands (other modules' edits kept), with this change; never a live id."""
    wid = W.env().get("SANDBOX_N8N_BOT_ID", "").strip()
    if not wid or wid in LIVE_IDS or wid == WORKFLOW_ID:
        sys.exit("REFUSING: SANDBOX_N8N_BOT_ID is missing or names a live workflow.")
    bot = W.api("GET", "/api/v1/workflows/%s" % wid)
    have = {n["name"]: n for n in bot["nodes"]}
    if OTHERS in have and MARK in have[OTHERS]["parameters"]["jsCode"]:
        print("Nothing to do: the sandbox bot (%s) already carries %s." % (wid, MARK))
        return
    new = sandbox(bot)
    W.api("PUT", "/api/v1/workflows/%s" % wid, {"name": bot["name"], "nodes": new["nodes"],
                                                "connections": new["connections"], "settings": bot.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % wid)
    ok = not problems(back) and all(n in {x["name"] for x in back["nodes"]} for n in ADDED)
    print("sandbox  : %s (%s, active=%s): %s" % (back["name"], wid, back.get("active"),
                                                 "the branch as written" if ok else "DIFFERS"))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--sandbox" in sys.argv:
        return patch_sandbox_in_place()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves (29 Nov: sandbox first). "
                 "Test it with --sandbox first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    if OTHERS in by and MARK in by[OTHERS]["parameters"]["jsCode"]:
        print("Nothing to do. Live already carries %s." % MARK)
        return
    upgrade = OTHERS in by
    new = onechat(live)
    changed = sorted(n["name"] for n in new["nodes"] if n["name"] in by and n != by[n["name"]])
    added = sorted(n["name"] for n in new["nodes"] if n["name"] not in by)
    want_changed, want_added = ([OTHERS], []) if upgrade else ([], sorted(ADDED))
    if changed != want_changed or added != want_added:
        sys.exit("REFUSING: unexpected nodes would change: %s, added %s" % (changed, added))
    wires = sorted(k for k in set(new["connections"]) | set(live["connections"])
                   if new["connections"].get(k) != live["connections"].get(k))
    if wires != ([] if upgrade else sorted(WIRES)):
        sys.exit("REFUSING: unexpected wires would change: %s" % wires)
    bad = problems(new)
    worse = sorted(layout_complaints(new["nodes"]) - layout_complaints(live["nodes"]))
    if bad or worse:
        sys.exit("REFUSING:\n  " + "\n  ".join(bad + worse))
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    if upgrade:
        print("changed  : %s's code only, to %s" % (OTHERS, MARK))
    else:
        print("added    : %s" % ", ".join(added))
        print("wires    : %s" % ", ".join(wires))
    print("unchanged: %s; prompt, tools and memory" % ("every other node" if upgrade else "every existing node"))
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
    nb = {n["name"]: n for n in new["nodes"]}
    print("\nwritten  : %d nodes, active=%s" % (len(back["nodes"]), back.get("active")))
    for name in ADDED:
        print("  %s: %s" % (name, "as written" if name in bb and bb[name]["parameters"] == nb[name]["parameters"]
                            else "DIFFERS"))
    print("  wires: %s" % ("as written" if all(back["connections"].get(k) == new["connections"].get(k)
                                              for k in wires) else "DIFFER"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
