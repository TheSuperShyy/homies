# -*- coding: utf-8 -*-
"""A phone call handed over in the caller's WhatsApp chat, and more words on a matter added, not dropped (3 Dec).

    python scripts/n8n_handover_phone.py              # dry run against live "Homies — Hand to a person"
    python scripts/n8n_handover_phone.py --apply      # write it (a snapshot of live first)
    python scripts/n8n_handover_phone.py --restore    # put the snapshot back

WHY. Homies' report on a test debt call (#142), then the owner, 3 Dec: "go ahead and fix all of them".
  1. The tenant asked to pay by bank transfer; the debt agent told her a representative from collections
     would contact her with the account details, and the hand-over went into the Voice inbox, where nothing
     the team types reaches the caller. A phone call is now handed over in the caller's own WhatsApp chat
     when there is one (or one can be opened: an Israeli mobile), channel `phone`: the note says this was a
     phone call, that what the team writes there reaches the tenant, and that outside WhatsApp's 24 hours they
     send the approved template homies_message_he with their text. The call's words and address are not in
     the chat, so the note carries them, and the 09:00 page reads them back from the stamp. The chat is found
     (or opened) by the debt-tools function, which sends its id as `wa_conv_id`; the voice-note workflow
     (scripts/n8n_voice_note.py) takes this path when it has one, and the Voice inbox otherwise.
  2. Chat #140: the tenant's second message about the move carried details the first did not, and the guard
     dropped it as a same-reason repeat within 24 hours. Now a tool call with words not noted yet is added to
     the open hand-over as its own note ("הדייר הוסיף פרטים לפנייה שכבר רשומה כאן"), with the mention in
     office hours only; its department, priority, labels and times stay. The same words again, the backstop
     and a tap still skip, and so does a hand-over opened before this (it has no fingerprints).

WHAT CHANGES on live (17 nodes, the quote email's three included), four nodes and nothing else:
  Decide the routing                  scripts/n8n_handover.py's DECIDE
  When handed a conversation          one optional input more, `address` (TRIGGER_INPUTS)
  How a handover pages a department   the sticky's text
  A quote to email?                   not for `phone`, and not for added words (a quote is still emailed once)
The callers' nodes (the WhatsApp bot's, the ticker's) are not touched: they never pass `address`.
Tested before writing: scratchpad decide_cases.py ran the old and the new Decide on 15 cases with Luxon; every
path that should not change came out the same.
"""
import copy
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_handover as H  # noqa: E402
import n8n_handover_quote as Q  # noqa: E402
from n8n_layout import check  # noqa: E402

WF_ID = "oB66atFlWwtkSGgN"
SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-handover-live-03dec-before-phone.json")
DECIDE = "Decide the routing"
TRIGGER = "When handed a conversation"
STICKY = "How a handover pages a department"
# Live's Decide before this change (sha256 of its jsCode, first 16), read 3 Dec.
BASE = "4743fb238faf6bdb"
CHANGED = sorted([DECIDE, TRIGGER, STICKY, Q.GATE])


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def built():
    """The four nodes as scripts/n8n_handover.py and n8n_handover_quote.py build them now."""
    want = {n["name"]: n for n in H.workflow()["nodes"]}
    return want[DECIDE], want[TRIGGER], want[STICKY]


def phone(live):
    """Live with the four nodes changed and every other node as it is."""
    out = copy.deepcopy(live)
    by = {n["name"]: n for n in out["nodes"]}
    decide, trigger, sticky = built()
    by[DECIDE]["parameters"]["jsCode"] = decide["parameters"]["jsCode"]
    by[TRIGGER]["parameters"] = copy.deepcopy(trigger["parameters"])
    by[STICKY]["parameters"] = copy.deepcopy(sticky["parameters"])
    by[STICKY]["position"] = list(sticky["position"])
    cond = by[Q.GATE]["parameters"]["conditions"]["conditions"]
    if len(cond) != 1:
        sys.exit("REFUSING: %r has %d conditions on live, not one." % (Q.GATE, len(cond)))
    cond[0]["leftValue"] = Q.GATE_EXPR
    return out


def main():
    if "--restore" in sys.argv:
        snap = json.load(open(SNAPSHOT, encoding="utf-8"))
        W.api("PUT", "/api/v1/workflows/%s" % WF_ID, {"name": snap["name"], "nodes": snap["nodes"],
                                                     "connections": snap["connections"],
                                                     "settings": snap.get("settings", {})})
        print("restored from %s" % os.path.relpath(SNAPSHOT, W.ROOT))
        return
    live = W.api("GET", "/api/v1/workflows/%s" % WF_ID)
    by = {n["name"]: n for n in live["nodes"]}
    code = by[DECIDE]["parameters"]["jsCode"]
    new = phone(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = sorted(n["name"] for n in new["nodes"] if H.dumps(n) != H.dumps(by[n["name"]]))
    if not changed:
        print("Nothing to do. %r already hands phone calls over in WhatsApp and adds new words." % live["name"])
        return
    if sha(code) != BASE:
        sys.exit("REFUSING: live's %r is not the 3 Dec base (%s, expected %s). Read live first." % (DECIDE, sha(code), BASE))
    if changed != CHANGED:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    if H.dumps(new["connections"]) != H.dumps(live["connections"]):
        sys.exit("REFUSING: the wiring would change.")
    check(new["nodes"], live["name"])
    print("workflow : %s  (%s, %d nodes, active=%s)" % (live["name"], live["id"], len(live["nodes"]), live.get("active")))
    print("decide   : %s -> %s (%d -> %d characters)" % (sha(code), sha(nb[DECIDE]["parameters"]["jsCode"]),
                                                       len(code), len(nb[DECIDE]["parameters"]["jsCode"])))
    print("inputs   : %s" % ", ".join(v["name"] for v in nb[TRIGGER]["parameters"]["workflowInputs"]["values"]))
    print("changed  : %s" % ", ".join(changed))
    if "--apply" not in sys.argv:
        print("\nDry run. Re-run with --apply to write it.")
        return
    if not os.path.exists(SNAPSHOT):
        json.dump(live, open(SNAPSHOT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % WF_ID, {"name": live["name"], "nodes": new["nodes"],
                                                 "connections": new["connections"],
                                                 "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % WF_ID)
    same = (H.dumps(back["connections"]) == H.dumps(new["connections"])
            and H.dumps({n["name"]: n["parameters"] for n in back["nodes"]})
            == H.dumps({n["name"]: n["parameters"] for n in new["nodes"]}))
    print("\nwritten  : %d nodes, active=%s, %s" % (len(back["nodes"]), back.get("active"),
                                                   "read back as written" if same else "DIFFERS on read-back"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
