# -*- coding: utf-8 -*-
"""Chatwoot's labels in Hebrew, with the code that reads and writes them (6 Dec, the onboarding meeting).

    python scripts/n8n_labels_he.py                          # dry run against live: what would change
    python scripts/n8n_labels_he.py --dump F                 # the same, plus the would-be live bot in F, for
                                                             # check_whatsapp_rules.py --candidate F --replay
    python scripts/n8n_sandbox.py --apply --with n8n_labels_he --fresh-memory
                                                             # the sandbox copies of the bot and "Hand to a person"
    python scripts/n8n_labels_he.py --sandbox-labels         # dry: the sandbox account's labels (account 3)
    python scripts/n8n_labels_he.py --sandbox-labels --apply # rename them
    python scripts/n8n_labels_he.py --apply --owner-approved # live: the four workflows, then account 2's labels
    python scripts/n8n_labels_he.py --restore                # the four workflows back from their snapshots
    python scripts/n8n_labels_he.py --undo-labels --apply    # account 2's labels back to their English names

WHY. Homies' onboarding meeting, 6 Dec: Ido promised the office that "we'll change all the labels into Hebrew so
they're easier to understand", and his list at the end has "Translate all labels into Hebrew". The office also
agreed that the whole team uses them the same way.

WHY CODE, NOT ONLY A RENAME. The bot finds its labels by their English titles in four live workflows:
  "Homies — WhatsApp bot"         Sort: `bot-off` switches the bot off on a chat.
  "Homies — Hand to a person"     Decide the routing: writes `handover`, the department's label, `after-hours`,
                                  `escalated` and `bank-transfer`, and reads `handover` for its duplicate guard.
  "Homies — Chatwoot handback"    Quiet for 15 minutes? (`bot-off`, `handover`); Fetch waiting handovers asks
                                  Chatwoot for chats labelled `handover`; the shared rules read `handover`.
  "Homies — Bot health watch"     Read the open hand-overs (the same filter); Decide what to tell (`bot-off`).
A Chatwoot rename moves the label on every chat at once (Labels::UpdateService, read in 4.16.2's source), so a
rename alone would have made the bot blind to `bot-off` and every open hand-over.

WHAT CHANGES. The code keeps its English keys. Three functions, labelNames(), labelKey() and labelHe(), sit in
every Code node that reads or writes a label (the block between `// --- labels in Hebrew (6 Dec) ---` and
`// --- end labels ---` in n8n_handover_rules.js, pasted as is). A label is read through labelKey(), so the
Hebrew name and the old English one mean the same, and a label is written through labelHe(), so Chatwoot gets
the Hebrew name. The two Chatwoot filters ask for the Hebrew name of `handover`. Then the nine labels are
renamed in Chatwoot, with Hebrew descriptions; their colours and ids stay.

ORDER. Code first, then the rename, in one run: the new code reads both names, so a chat still carrying an
English label is read right. The filters ask for the Hebrew name only (n8n's query list holds one value per
name), so between the code and the rename, about a second, they find nothing, and the next minute's tick does.
Each rename makes Chatwoot re-save the chats with that label, and each re-save posts conversation_updated to
the bot, which Sort drops (it answers message_created only). 15 chats carried one of them on 6 Dec.

Not changed: the UChat copies (feature 21, not on any number) keep their English names.
EVERY LIVE CHANGE TO THE BOT SHIPS THROUGH scripts/check_whatsapp_rules.py (Sort is the bot's).
"""
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
from n8n_whatsapp_ionly import snapshot as bot_snapshot  # noqa: E402

BOT, HANDOVER, HANDBACK = "u2JjrbcNPYyyh3yl", "oB66atFlWwtkSGgN", "IVNR5iNn7bQS8JgP"
WATCH = "Homies — Bot health watch"
RULES_PATH = os.path.join(W.ROOT, "scripts", "n8n_handover_rules.js")
SNAP = {wid: os.path.join(W.ROOT, "local", "n8n-%s-before-labels-he.json" % tag)
        for wid, tag in ((BOT, "whatsapp-live"), (HANDOVER, "handover-live"), (HANDBACK, "handback-live"))}
SNAP_WATCH = os.path.join(W.ROOT, "local", "n8n-health-watch-before-labels-he.json")
PICK_CALL = "return handoversToCheck($input.all(), Date.now());"
WAITING_CALL = "return waitingActions($('Fetch waiting handovers').all(), $input.all(), Date.now());"

# What each label means, as the office reads it in Chatwoot's settings. "מיכאל" is the bot's name to the office.
DESCRIPTIONS = {
    "handover": "דייר ביקש נציג, או שמיכאל העביר את השיחה. המחלקה קיבלה התראה",
    "handover-collections": "הפנייה הועברה לגבייה",
    "handover-operations": "הפנייה הועברה לתפעול",
    "handover-management": "הפנייה הועברה להנהלה",
    "handover-service": "הפנייה הועברה לשירות",
    "after-hours": "הגיע מחוץ לשעות המשרד. ההתראה יוצאת ב-09:00 ביום העבודה הבא",
    "escalated": "אף אחד לא ענה בזמן, ולכן נשלחה התראה גם להנהלה",
    "bank-transfer": "הדייר רוצה לשלם בהעברה בנקאית. הגבייה שולחת לו את פרטי החשבון בצ'אט",
    "bot-off": "מיכאל לא עונה בשיחה הזו. כדי שיחזור לענות, מורידים את התווית",
}


def rules():
    return io.open(RULES_PATH, encoding="utf-8").read().replace("\r\n", "\n").strip("\n")


def block():
    """The three functions, with their markers, exactly as n8n_handover_rules.js has them."""
    m = re.search(r"// --- labels in Hebrew \(6 Dec\) ---\n.*?// --- end labels ---\n", rules(), re.S)
    assert m, "the labels block is missing from n8n_handover_rules.js"
    return m.group(0)


def names():
    """{key: Hebrew name}, read out of the block, so the JS is the only list."""
    m = re.search(r"function labelNames\(\) \{\s*return \{(.*?)\};", block(), re.S)
    pairs = dict(re.findall(r"'([a-z-]+)': '([^']+)'", m.group(1)))
    assert len(pairs) == 9 and set(pairs) == set(DESCRIPTIONS), pairs
    for he in pairs.values():
        # Chatwoot's rule for a label title (app/models/label.rb): letters, digits, _ and -; stored lower-case.
        assert re.fullmatch(r"[\w-]+", he) and he == he.lower(), he
    return pairs


def once(text, old, new):
    assert text.count(old) == 1, "anchor not found exactly once (%d): %r" % (text.count(old), old[:80])
    return text.replace(old, new)


# --------------------------------------------------------------------------
# The edits, one per node. Each returns the new code, or the same code when it is there already.
# --------------------------------------------------------------------------
def edit_sort(code):
    if "function labelKey(" in code:
        return code
    return once(code, "const labels   = conv.labels || [];\n",
                block() + "const labels   = (conv.labels || []).map(labelKey);\n")


def edit_decide(code):
    if "function labelKey(" in code:
        return code
    code = once(code, "const labels = Array.isArray(conv.labels) ? conv.labels : [];\n",
                block() + "const labels = (Array.isArray(conv.labels) ? conv.labels : []).map(labelKey);\n")
    return once(code, "  in_hours: inHours, page, labels: want, note, stamp,",
                "  in_hours: inHours, page, labels: want.map(labelHe), note, stamp,")


def edit_quiet(code):
    if "function labelKey(" in code:
        return code
    code = once(code, "const LIMIT = 15 * 60;\n", block() + "const LIMIT = 15 * 60;\n")
    code = once(code, "  const labels = c.labels ?? [];\n", "  const labels = (c.labels ?? []).map(labelKey);\n")
    return once(code, "&& !l.startsWith('handover')),\n", "&& !l.startsWith('handover')).map(labelHe),\n")


def edit_rules(code):
    """A Code node that starts with the pasted rules: the same two edits the file got."""
    if "function labelKey(" in code:
        return code
    code = once(code, "// Israel's clock at a moment: day ('Sun'..'Sat'), hour 0-23, minute.\n",
                block() + "\n// Israel's clock at a moment: day ('Sun'..'Sat'), hour 0-23, minute.\n")
    code = once(code, "// An open conversation carrying the `handover` label.\n",
                "// An open conversation carrying the `handover` label (הועבר-לנציג).\n")
    return once(code, "c.labels.includes('handover');", "c.labels.map(labelKey).includes('handover');")


def edit_tell(code):
    code = edit_rules(code)
    if "(c.labels || []).map(labelKey).includes('bot-off')" in code:
        return code
    return once(code, "    const off = person || (c.labels || []).includes('bot-off') || ",
                "    // 6 Dec: labels carry Hebrew names; labelKey() (the rules, pasted above) reads either name.\n"
                "    const off = person || (c.labels || []).map(labelKey).includes('bot-off') || ")


def edit_filter(params):
    """A Chatwoot conversations read filtered by `handover`: the Hebrew name instead."""
    rows = params["queryParameters"]["parameters"]
    hit = [r for r in rows if r["name"] == "labels[]"]
    assert len(hit) == 1 and hit[0]["value"] in ("handover", names()["handover"]), rows
    hit[0]["value"] = names()["handover"]
    return params


def node(wf, name):
    found = [n for n in wf["nodes"] if n["name"] == name]
    assert len(found) == 1, "%s: %d nodes named %r" % (wf.get("name"), len(found), name)
    return found[0]


def code_edit(wf, name, fn):
    n = node(wf, name)
    n["parameters"]["jsCode"] = fn(n["parameters"]["jsCode"])


def edited(wid, wf):
    """The workflow with this change in it (a deep copy)."""
    new = json.loads(json.dumps(wf))
    if wid == BOT:
        code_edit(new, "Sort", edit_sort)
    elif wid == HANDOVER:
        code_edit(new, "Decide the routing", edit_decide)
    elif wid == HANDBACK:
        code_edit(new, "Quiet for 15 minutes?", edit_quiet)
        code_edit(new, "Handovers to check", edit_rules)
        code_edit(new, "Waiting for a person?", edit_rules)
        edit_filter(node(new, "Fetch waiting handovers")["parameters"])
        # The two rules nodes are exactly what n8n_handback_escalate.py builds from the file.
        for name, call in (("Handovers to check", PICK_CALL), ("Waiting for a person?", WAITING_CALL)):
            assert node(new, name)["parameters"]["jsCode"] == rules() + "\n\n" + call, name
    else:
        code_edit(new, "Decide what to tell", edit_tell)
        edit_filter(node(new, "Read the open hand-overs")["parameters"])
        assert node(new, "Decide what to tell")["parameters"]["jsCode"].startswith(rules() + "\n\n")
    return new


# --------------------------------------------------------------------------
# The sandbox (scripts/n8n_sandbox.py --with n8n_labels_he): the same edits on its two copies.
# --------------------------------------------------------------------------
def sandbox(bot):
    return edited(BOT, bot)


def sandbox_handover(handover):
    return edited(HANDOVER, handover)


# --------------------------------------------------------------------------
# Chatwoot
# --------------------------------------------------------------------------
def cw(account, token, method, path, body=None):
    e = W.env()
    url = e["CHATWOOT_URL"].rstrip("/") + "/api/v1/accounts/%s%s" % (account, path)
    req = urllib.request.Request(url, method=method,
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
                                 headers={"api_access_token": token, "Content-Type": "application/json",
                                          "Accept": "application/json", "User-Agent": "homies/1.0"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"null")
    except urllib.error.HTTPError as ex:
        sys.exit("Chatwoot answered HTTP %s on %s %s\n%s" % (ex.code, method, path, ex.read().decode()[:300]))


def tagged(account, token, title):
    """How many conversations, any status, carry a label."""
    q = urllib.parse.urlencode([("status", "all"), ("labels[]", title)])
    r = cw(account, token, "GET", "/conversations/meta?" + q) or {}
    return (r.get("meta") or {}).get("all_count", 0)


def chats_with(account, token, title):
    """The ids of the conversations, any status, that carry a label: every page."""
    ids, page = [], 1
    while True:
        q = urllib.parse.urlencode([("status", "all"), ("labels[]", title), ("page", page)])
        payload = (((cw(account, token, "GET", "/conversations?" + q) or {}).get("data") or {}).get("payload") or [])
        ids += [c["id"] for c in payload]
        if len(payload) < 25 or page >= 40:
            return ids
        page += 1


def sweep(account, token, apply, back=False):
    """Any chat still carrying an old name gets the new one, one chat at a time.

    6 Dec, the sandbox: the nine renames' background jobs ran side by side, and on a chat with two of the labels
    one job's save put the other's old name back (13 of 69 hand-overs kept `handover` beside הועבר-לשירות or
    הועבר-לגבייה). The renames now wait for each other; this catches whatever is left, and the bot writing a
    label at the same moment."""
    to = {he: key for key, he in names().items()} if back else names()
    ids = sorted({cid for old in to for cid in chats_with(account, token, old)})
    for cid in ids:
        have = (cw(account, token, "GET", "/conversations/%d/labels" % cid) or {}).get("payload") or []
        want = []
        for l in have:
            if to.get(l, l) not in want:
                want.append(to.get(l, l))
        if want != have:
            print("  chat %-6d %s -> %s" % (cid, ",".join(have), ",".join(want)))
            if apply:
                cw(account, token, "POST", "/conversations/%d/labels" % cid, {"labels": want})
    return ids


def rename_labels(account, token, apply, back=False):
    """Each label from its English title to its Hebrew one (back: the reverse). Ids, colours stay."""
    have = {l["title"]: l for l in (cw(account, token, "GET", "/labels") or {}).get("payload", [])}
    plan = []
    for key, he in names().items():
        old, new = (he, key) if back else (key, he)
        desc = "" if back else DESCRIPTIONS[key]
        if new in have and old not in have:
            continue
        if old in have and new in have:
            sys.exit("Both %r and %r exist in account %s: merge them by hand first." % (old, new, account))
        if old in have:
            plan.append(("rename", have[old], new, desc, tagged(account, token, old)))
        else:
            plan.append(("create", None, new, desc, 0))
    if not plan:
        print("labels   : account %s already has the %s names" % (account, "English" if back else "Hebrew"))
        left = sweep(account, token, apply, back)
        print("labels   : %d chats carried an old name%s" % (len(left), "" if apply or not left else " (dry run)"))
        return
    for what, lab, new, desc, n in plan:
        print("labels   : %s %s -> %s (%d chats)" % (what, lab["title"] if lab else "-", new, n))
    if not apply:
        return
    for what, lab, new, desc, n in plan:
        if what == "rename":
            body = {"title": new}
            if desc:
                body["description"] = desc
            cw(account, token, "PATCH", "/labels/%d" % lab["id"], body)
            # One at a time: Chatwoot moves the label on each chat in a background job, and two such jobs on
            # one chat can undo each other (sweep() says how). Wait until the old name is on no chat.
            deadline = time.time() + 120
            while tagged(account, token, lab["title"]) and time.time() < deadline:
                time.sleep(2)
        else:
            cw(account, token, "POST", "/labels", {"title": new, "description": desc, "color": "#2E86C1",
                                                   "show_on_sidebar": True})
    sweep(account, token, True, back)
    now = {l["title"]: l for l in (cw(account, token, "GET", "/labels") or {}).get("payload", [])}
    bad = []
    for what, lab, new, desc, n in plan:
        got = tagged(account, token, new)
        left = tagged(account, token, lab["title"]) if lab else 0
        print("  %-24s %s, %d chats (was %d), %d left on the old name"
              % (new, "there" if new in now else "MISSING", got, n, left))
        if new not in now or got < n or left:
            bad.append(new)
    if bad:
        sys.exit("NOT CLEAN: %s. Read the labels in Chatwoot before anything else." % ", ".join(bad))


# --------------------------------------------------------------------------
# Live
# --------------------------------------------------------------------------
def watch_id():
    found = [w for w in W.api("GET", "/api/v1/workflows?limit=200").get("data", []) if w["name"] == WATCH]
    assert len(found) == 1, "%d workflows named %r" % (len(found), WATCH)
    return found[0]["id"]


def save_snapshot(wid, live):
    if wid == BOT:
        return bot_snapshot(live, SNAP[BOT])
    path = SNAP.get(wid, SNAP_WATCH)
    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(dict(live, staticData="<stripped>"), ensure_ascii=False, indent=1))
    return True


def put(wid, wf):
    W.api("PUT", "/api/v1/workflows/%s" % wid, {"name": wf["name"], "nodes": wf["nodes"],
                                                 "connections": wf["connections"], "settings": wf.get("settings", {})})


def restore():
    secret = W.env().get("N8N_WEBHOOK_SECRET", "").strip()
    for wid, path in list(SNAP.items()) + [(watch_id(), SNAP_WATCH)]:
        if not os.path.exists(path):
            print("no snapshot for %s (%s): left as it is" % (wid, os.path.relpath(path, W.ROOT)))
            continue
        text = open(path, encoding="utf-8").read()
        if wid == BOT:
            if not secret:
                sys.exit("N8N_WEBHOOK_SECRET is not in .env; Sort would go live with a placeholder. Refusing.")
            text = text.replace(NP.PLACEHOLDER, secret)
        put(wid, json.loads(text))
        print("restored %s from %s" % (wid, os.path.relpath(path, W.ROOT)))
    print("Then: python scripts/n8n_labels_he.py --undo-labels --apply, so the names match the old code again.")


def main():
    if "--restore" in sys.argv:
        return restore()
    apply = "--apply" in sys.argv
    e = W.env()
    if "--sandbox-labels" in sys.argv:
        return rename_labels(e["SANDBOX_CW_ACCOUNT_ID"], e["SANDBOX_CW_ADMIN_TOKEN"], apply)
    if "--undo-labels" in sys.argv:
        return rename_labels(e["CHATWOOT_ACCOUNT_ID"], e["CHATWOOT_API_TOKEN"], apply, back=True)
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: live only after the owner approved the sandbox (add --owner-approved).")

    ids = [BOT, HANDOVER, HANDBACK, watch_id()]
    live = {wid: W.api("GET", "/api/v1/workflows/%s" % wid) for wid in ids}
    new = {wid: edited(wid, live[wid]) for wid in ids}
    todo = []
    for wid in ids:
        changed = [n["name"] for n, o in zip(new[wid]["nodes"], live[wid]["nodes"]) if n != o]
        print("workflow : %-34s %s active=%s  %s"
              % (live[wid]["name"], wid, live[wid].get("active"), ", ".join(changed) or "nothing to do"))
        if changed:
            todo.append(wid)
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new[BOT]["nodes"], new[BOT]["connections"], path)
        print("dumped   : %s (the would-be bot, secret replaced)" % path)
    rename_labels(e["CHATWOOT_ACCOUNT_ID"], e["CHATWOOT_API_TOKEN"], False)
    if not apply:
        print("\nDry run. Live only with --apply --owner-approved.")
        return

    for wid in todo:
        if save_snapshot(wid, live[wid]):
            print("snapshot : %s" % os.path.relpath(SNAP.get(wid, SNAP_WATCH), W.ROOT))
    for wid in todo:
        put(wid, new[wid])
        back = W.api("GET", "/api/v1/workflows/%s" % wid)
        same = all(node(back, n["name"])["parameters"] == n["parameters"] for n in new[wid]["nodes"])
        print("written  : %-34s active=%s, read back %s" % (back["name"], back.get("active"),
                                                            "equal" if same else "DIFFERENT"))
        if not same or back.get("active") != live[wid].get("active"):
            sys.exit("STOP: %s did not take the change as written. --restore, then look." % wid)
    rename_labels(e["CHATWOOT_ACCOUNT_ID"], e["CHATWOOT_API_TOKEN"], True)
    print("Next: check_whatsapp_rules.py on live, then --watch from now.")


if __name__ == "__main__":
    main()
