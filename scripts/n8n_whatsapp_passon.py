# -*- coding: utf-8 -*-
"""Send's recorded v2: "I passed it to collections" goes unless it is a real hand-over (8 Dec).

    python scripts/n8n_whatsapp_passon.py                 # dry run against live
    python scripts/n8n_whatsapp_passon.py --dump F        # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_passon.py --sandbox       # the CURRENT sandbox bot copy, in place
    python scripts/n8n_whatsapp_passon.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_passon.py --restore       # put the live snapshot back

WHY. 8 Dec, the watch on real chats (243316, 08:54 UTC): a committee member asked for help collecting from the
tenants and the total of their debts; Michael noted it for collections (notify_team, reason other) and answered
"רשמתי את הבקשה שלך והעברתי אותה לנציג מצוות הגבייה שיטפל בזה". One voice (29 Oct) and #140 (3 Dec): nothing is
passed on, and no team handles anything in a reply; after a request only a person can finish, Michael says he
recorded it. The owner: "go fix the promise the filter missed".

ROOT CAUSE. recorded v1 (scripts/n8n_whatsapp_recorded_send.js) cuts "(ו)העברתי ... לנציג / לצוות ..." unless
`passOk`: a note for a quote or a bank transfer this turn, OR the word גבייה (or a quote, or a bank transfer) in
the reply or the last four messages. The word stood for the hand-overs that really go to a collections person
(a bank transfer, cheques), but Michael's own "מצוות הגבייה" is in every such slip, so it let them all through.

WHAT CHANGES (recorded v2, three substitutions in Send's recorded block, nothing else):
  - `handed` also counts a note with reason `payment` (the cheques hand-over, "העברתי אותך לנציג מצוות הגבייה
    שיכתוב לך כאן לגבי תשלום בשיקים", is a payment note);
  - the word check loses גבייה and gains cheques (שיק / שיקים / צ'ק / צ'קים), for a retry, which keeps no tool
    input; a quote and a bank transfer stay in it.
  - a clause right after the cut whose subject is the team ("והם", "והצוות", "הנציג") hangs on the hand-over and
    goes with it (the replay: ", והם יבדקו איך אפשר להסדיר את התשלום" would have been left with no "they").
A collections note for anything else (reason other, billing) now says "רשמתי" without the hand-over, and a
disputed charge never says it was passed on (money answers come from the system, 29 Oct).

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py (--candidate F --replay before --apply).
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
from n8n_whatsapp_ionly import WORKFLOW_ID, once, snapshot, restore  # noqa: E402
from n8n_sandbox import LIVE_IDS  # noqa: E402

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-passon.json")
MARK_OLD, MARK = "const rcv = 'recorded v1'", "const rcv = 'recorded v2'"
EDITS = [
    (MARK_OLD, MARK),
    ("/quote|bank_transfer/.test(reasonOf(x))", "/quote|bank_transfer|payment/.test(reasonOf(x))"),
    ("/גבי(?:י)?ה|הצע(?:ת|ות|ה)|העברה בנקאית|העברה לבנק/",
     "/הצע(?:ת|ות|ה)|העברה בנקאית|העברה לבנק|(?:^|[^א-ת])(?:ב|ו|וב)?(?:שיקים|שיק|צ['׳]קים|צ['׳]ק)(?=[^א-ת]|$)/"),
    # A clause after the cut whose subject is the team just removed hangs on it and goes with it: in the replay,
    # "רשמתי את הבקשה שלך והעברתי אותה לצוות הגבייה, והם יבדקו איך…" would have kept ", והם יבדקו…" with no "they".
    (r"if ((ch === ',' || ch === ';') && !/^(?:ש|כדי|על מנת)/.test(p.slice(i + 1).replace(/^\s+/, ''))) return i;",
     r"if ((ch === ',' || ch === ';') && !/^(?:ש|כדי|על מנת|ו?(?:הם|הן|הצוות|הנציג|הנציגה)(?=\s))/.test(p.slice(i + 1).replace(/^\s+/, ''))) return i;"),
]
for _, new in EDITS:
    assert "}}" not in new


def passon(wf):
    """The workflow (live, or a sandbox copy of it) with Send's recorded block at v2. Nothing else."""
    out = copy.deepcopy(wf)
    send = {n["name"]: n for n in out["nodes"]}["Send"]["parameters"]
    if MARK in send["jsonBody"]:
        return out
    if MARK_OLD not in send["jsonBody"]:
        sys.exit("REFUSING: Send has no recorded v1 to move on from.")
    body = send["jsonBody"]
    for old, new in EDITS:
        body = once(body, old, new)
    send["jsonBody"] = body
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_passon: the same edit, on the SANDBOX copy."""
    return passon(bot)


def patch_sandbox_in_place():
    wid = W.env().get("SANDBOX_N8N_BOT_ID", "").strip()
    if not wid or wid in LIVE_IDS or wid == WORKFLOW_ID:
        sys.exit("REFUSING: SANDBOX_N8N_BOT_ID is missing or names a live workflow.")
    bot = W.api("GET", "/api/v1/workflows/%s" % wid)
    if MARK in {n["name"]: n for n in bot["nodes"]}["Send"]["parameters"]["jsonBody"]:
        print("Nothing to do: the sandbox bot (%s) already carries recorded v2." % wid)
        return
    new = passon(bot)
    W.api("PUT", "/api/v1/workflows/%s" % wid, {"name": bot["name"], "nodes": new["nodes"],
                                                "connections": bot["connections"], "settings": bot.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % wid)
    ok = MARK in {n["name"]: n for n in back["nodes"]}["Send"]["parameters"]["jsonBody"]
    print("sandbox  : %s (%s, active=%s): Send %s" % (back["name"], wid, back.get("active"),
                                                      "as written" if ok else "DIFFERS"))


def main():
    if "--restore" in sys.argv:
        return restore(SNAPSHOT)
    if "--sandbox" in sys.argv:
        return patch_sandbox_in_place()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: live only after the owner approves (29 Nov: sandbox first).")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    if MARK in by["Send"]["parameters"]["jsonBody"]:
        print("Nothing to do. Live already carries recorded v2.")
        return
    new = passon(live)
    changed = [n["name"] for n, o in zip(new["nodes"], live["nodes"]) if n != o]
    if changed != ["Send"]:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : Send's recorded block, v1 -> v2 (%d substitutions); prompt, tools and memory unchanged"
          % len(EDITS))
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new["nodes"], new["connections"], path)
        print("dumped   : %s (the would-be workflow, secret replaced)" % path)
    if not apply:
        print("\nDry run. The live step is --apply --owner-approved, after the gate.")
        return
    if snapshot(live, SNAPSHOT):
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {
        "name": live["name"], "nodes": new["nodes"], "connections": live["connections"],
        "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    ok = {n["name"]: n for n in back["nodes"]}["Send"]["parameters"] == {n["name"]: n for n in new["nodes"]}["Send"]["parameters"]
    print("\nwritten  : %d nodes, active=%s; Send %s" % (len(back["nodes"]), back.get("active"),
                                                        "as written" if ok else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
