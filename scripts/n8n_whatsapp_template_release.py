# -*- coding: utf-8 -*-
"""A staff template hands the chat to Michael; a typed reply still takes it over (7 Dec, template release v1).

    python scripts/n8n_whatsapp_template_release.py               # dry run against live
    python scripts/n8n_whatsapp_template_release.py --dump F      # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_template_release.py --sandbox     # patch the CURRENT sandbox bot copy in place
    python scripts/n8n_sandbox.py --apply --with ...,n8n_whatsapp_template_release   # or with a rebuild
    python scripts/n8n_whatsapp_template_release.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_template_release.py --restore     # put the live snapshot back

WHY. 7 Dec, 10:57-10:59 UTC: Or sent the follow-up template (homies_request_followup_he) to her own number
and answered "כן", then "ההודעות שאני עונה לכם לא נשלחות". The owner: "when i click yes the bot is not
responding fix this pls". Both answers reached Chatwoot. They landed in #162 (Chatwoot gives an incoming
message to the newest unresolved chat of the contact's inbox entry, not to #159 where the template went), and
#162 was pending and assigned to Yonatan by his own template on 6 Dec. Sort's switch ("assigned to somebody")
said a person had it, and the bot stayed quiet (_handedOver at 10:58:37 and 10:59:07). The 15-minute handback
reads open chats only, so a pending one is never given back. Nine more pending chats from the 6 Dec meeting
were held the same way, each by its sender's template alone. They were released by hand on 7 Dec.

WHAT CHANGES. Sort's claim branch ("A human replied: that IS the takeover"). Before: every public message a
person sent assigned them the chat, templates included. Now claimFor() (scripts/n8n_whatsapp_template_release.js,
tested by scripts/check_template_release.test.ts) decides:
  - a typed reply: the sender is assigned, as before;
  - a template on a chat nobody holds: nobody is assigned;
  - a template on a chat its sender holds (Chatwoot's new-conversation flow assigns the sender): the sender
    comes off (claim_user null, which "Assign to the replier" posts as assignee_id null);
  - a template on a chat someone else holds: left alone.
Nothing else in Sort, no prompt, no tool, no memory: the epoch stays.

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
from n8n_whatsapp_ionly import WORKFLOW_ID, once, snapshot, restore  # noqa: E402
from n8n_sandbox import LIVE_IDS  # noqa: E402

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-template-release.json")
JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "n8n_whatsapp_template_release.js")
SNIPPET = io.open(JS, encoding="utf-8").read().strip()
MARK = "template release v1"
assert SNIPPET.startswith("// " + MARK)

CLAIM_OLD = """if (body.message_type === 'outgoing'
    && body.private !== true
    && (body.sender || {}).type === 'user') {
  return [{ json: { _reply: '', _work: false, _claim: true,
                    conv_id: (body.conversation || {}).id,
                    claim_user: (body.sender || {}).id } }];
}"""
CLAIM_NEW = SNIPPET + "\n{ const claim = claimFor(body); if (claim) return [{ json: claim }]; }"
CHANGED = ["Sort"]


def release(wf):
    """The workflow (live, or a sandbox copy of it) with Sort's claim branch replaced. Nothing else."""
    out = copy.deepcopy(wf)
    sort = {n["name"]: n for n in out["nodes"]}["Sort"]["parameters"]
    if MARK not in sort["jsCode"]:
        sort["jsCode"] = once(sort["jsCode"], CLAIM_OLD, CLAIM_NEW)
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_template_release: the same edit, on the SANDBOX copy."""
    return release(bot)


def patch_sandbox_in_place():
    """The sandbox bot copy as it stands (other modules' edits kept), with this edit; never a live id."""
    wid = W.env().get("SANDBOX_N8N_BOT_ID", "").strip()
    if not wid or wid in LIVE_IDS or wid == WORKFLOW_ID:
        sys.exit("REFUSING: SANDBOX_N8N_BOT_ID is missing or names a live workflow.")
    bot = W.api("GET", "/api/v1/workflows/%s" % wid)
    if MARK in {n["name"]: n for n in bot["nodes"]}["Sort"]["parameters"]["jsCode"]:
        print("Nothing to do: the sandbox bot (%s) already carries %s." % (wid, MARK))
        return
    new = release(bot)
    changed = [n["name"] for n, o in zip(new["nodes"], bot["nodes"]) if n != o]
    if changed != CHANGED:
        sys.exit("REFUSING: unexpected nodes would change in the sandbox: %s" % changed)
    W.api("PUT", "/api/v1/workflows/%s" % wid, {"name": bot["name"], "nodes": new["nodes"],
                                                "connections": bot["connections"], "settings": bot.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % wid)
    ok = MARK in {n["name"]: n for n in back["nodes"]}["Sort"]["parameters"]["jsCode"]
    print("sandbox  : %s (%s, active=%s): Sort %s" % (back["name"], wid, back.get("active"), "as written" if ok else "DIFFERS"))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--sandbox" in sys.argv:
        return patch_sandbox_in_place()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov: sandbox "
                 "first). Test it with --sandbox first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    if MARK in by["Sort"]["parameters"]["jsCode"]:
        print("Nothing to do. Live already carries %s." % MARK)
        return
    new = release(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = [n["name"] for n in new["nodes"] if n != by[n["name"]]]
    if changed != CHANGED:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : Sort's claim branch (%d -> %d characters); prompt, tools and memory unchanged"
          % (len(by["Sort"]["parameters"]["jsCode"]), len(nb["Sort"]["parameters"]["jsCode"])))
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
    print("  Sort: %s" % ("as written" if bb["Sort"]["parameters"] == nb["Sort"]["parameters"] else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
