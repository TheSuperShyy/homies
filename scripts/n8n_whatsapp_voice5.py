# -*- coding: utf-8 -*-
"""Michael speaks for himself, two more forms (8 Dec, voice v5; the owner: "go fix both slips in the sandbox").

    python scripts/n8n_whatsapp_voice5.py               # dry run against live
    python scripts/n8n_whatsapp_voice5.py --dump F      # dry run, plus the would-be live workflow in F
    python scripts/n8n_whatsapp_voice5.py --sandbox     # patch the CURRENT sandbox bot copy in place
    python scripts/n8n_sandbox.py --apply --with n8n_labels_he,n8n_whatsapp_voice5   # or with a rebuild
    python scripts/n8n_whatsapp_voice5.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_voice5.py --restore     # put the live snapshot back

WHY. Chat #144, 4 Dec 06:16-06:17 UTC (flagged by the 6 Dec health check's watch): a tenant said the toilets
by the gym were still not cleaned. Michael wrote "אז רשמתי את זה אצלנו כהערה פנימית לצוות, במקום כקריאת שירות
באפליקציה" and then "הוספתי אליה עכשיו את העדכון שלך, ככה שהצוות יראה שהשירותים שם עדיין לא נוקו". Both are the
team voice the owner ruled out (one voice, 29 Oct: Michael is "I"; nobody else checks, sees or knows). Nothing
in the prompt or the tools invites it: the prompt says "אף אחד אחר לא מופיע בהודעות שלך כמי שבודק, רואה, מטפל,
יודע או יחזור אליו, לא צוות", and add_request_detail ends "say what you added, not who will see it". So, like
voice v1-v4, the reply is mended in code.

WHAT CHANGES. Send's voice block only (voice v4 -> v5):
  1. The clause cut (HEAD) knew only "כדי ש" / "על מנת ש". It now knows "ככה ש", "כך ש" and "בשביל ש" too, with
     the same subjects (ידעו, יראו, יוכלו, ..., הצוות, המנהל, ההנהלה), so "ככה שהצוות יראה ..." goes to the end of
     its clause. "כך שתוכל" (him) is no subject on the list and stays; "לכך ש" is a word, not the connector.
  2. "כהערה (פנימית) (לצוות|למשרד)" after a recording verb (רשמתי, ציינתי, כתבתי, הכנסתי, תיעדתי) goes:
     "רשמתי את זה אצלנו כהערה פנימית לצוות, במקום ..." -> "רשמתי את זה אצלנו, במקום ...". "השארתי הערה לצוות"
     keeps v1's "השארתי הערה במערכת" (the note is its object there, not an "as").
Nothing else in Send, no prompt, no tool, no memory: the epoch stays. scripts/check_whatsapp_rules.js holds #144's
two lines word for word, and what must stay.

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

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-voice5.json")
MARK = "const vv = 'voice v5'"
BS = chr(92)  # a backslash, spelled so no editor turns an escape in this file into the character itself
Q = BS + "u0022" + BS + "u0027"  # the voice block writes its quotes as JS escapes, like the rest of Send
EDITS = (
    ("const vv = 'voice v4'", MARK),
    ("const HEAD = /ו?(?:כדי|על מנת) ש(", "const HEAD = /ו?(?:כדי|על מנת|ככה|כך|בשביל) ש("),
    ("(m, a, v) => a + v + ' במערכת');",
     "(m, a, v) => a + v + ' במערכת');"
     " out = out.replace(/(^|[^א-ת])(ו?(?:רשמתי|ציינתי|כתבתי|הכנסתי|תיעדתי)(?: (?:עכשיו|כבר|גם|את זה|את הבקשה|את הפרטים|אצלנו|במערכת))*) כהערה(?: פנימית)?(?: (?:לצוות|למשרד)(?: שלנו)?)?(?=[" + BS + "s,.!?:;)" + Q + "]|$)/gu, (m, a, v) => a + v);"),
)
CHANGED = ["Send"]
assert "}}" not in EDITS[2][1]


def voice5(wf):
    """The workflow (live, or a sandbox copy of it) with Send's voice block at v5. Nothing else."""
    out = copy.deepcopy(wf)
    send = {n["name"]: n for n in out["nodes"]}["Send"]["parameters"]
    if MARK not in send["jsonBody"]:
        body = send["jsonBody"]
        for old, new in EDITS:
            body = once(body, old, new)
        send["jsonBody"] = body
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_voice5: the same edit, on the SANDBOX copy."""
    return voice5(bot)


def patch_sandbox_in_place():
    """The sandbox bot copy as it stands (other modules' edits kept), with this edit; never a live id."""
    wid = W.env().get("SANDBOX_N8N_BOT_ID", "").strip()
    if not wid or wid in LIVE_IDS or wid == WORKFLOW_ID:
        sys.exit("REFUSING: SANDBOX_N8N_BOT_ID is missing or names a live workflow.")
    bot = W.api("GET", "/api/v1/workflows/%s" % wid)
    if MARK in {n["name"]: n for n in bot["nodes"]}["Send"]["parameters"]["jsonBody"]:
        print("Nothing to do: the sandbox bot (%s) already carries voice v5." % wid)
        return
    new = voice5(bot)
    changed = [n["name"] for n, o in zip(new["nodes"], bot["nodes"]) if n != o]
    if changed != CHANGED:
        sys.exit("REFUSING: unexpected nodes would change in the sandbox: %s" % changed)
    W.api("PUT", "/api/v1/workflows/%s" % wid, {"name": bot["name"], "nodes": new["nodes"],
                                                "connections": bot["connections"], "settings": bot.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % wid)
    ok = MARK in {n["name"]: n for n in back["nodes"]}["Send"]["parameters"]["jsonBody"]
    print("sandbox  : %s (%s, active=%s): Send %s" % (back["name"], wid, back.get("active"), "as written" if ok else "DIFFERS"))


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
    if MARK in by["Send"]["parameters"]["jsonBody"]:
        print("Nothing to do. Live already carries voice v5.")
        return
    new = voice5(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = [n["name"] for n in new["nodes"] if n != by[n["name"]]]
    if changed != CHANGED:
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("changed  : Send's voice block v4 -> v5 (%d -> %d characters); prompt, tools and memory unchanged"
          % (len(by["Send"]["parameters"]["jsonBody"]), len(nb["Send"]["parameters"]["jsonBody"])))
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
    print("  Send: %s" % ("as written" if bb["Send"]["parameters"] == nb["Send"]["parameters"] else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
