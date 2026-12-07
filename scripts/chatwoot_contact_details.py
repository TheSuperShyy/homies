# -*- coding: utf-8 -*-
"""Put each tenant's name, building and flat from our records on their Chatwoot contact.

    python scripts/chatwoot_contact_details.py                 # dry: counts of what would change
    python scripts/chatwoot_contact_details.py --apply         # write the three contact attributes
    python scripts/chatwoot_contact_details.py --only <phone>  # one contact (E.164), to try it first
    python scripts/chatwoot_contact_details.py --contact <id>  # one contact by its Chatwoot id
    python scripts/chatwoot_contact_details.py --zero          # list contacts saved as +9720... (dry)
    python scripts/chatwoot_contact_details.py --zero --apply  # fix them: drop the 0, or merge into the
                                                                 contact that already has the right number
    ... --quiet                                                  # counts only (for public CI logs)

WHY (Homies' office, the onboarding meeting of 6 Dec): "It's really important that we know which address
the tenant is writing from" -- staff copied a number into OXS to find a tenant's building. Our `residents`
table already holds name, building and flat per phone (from OXS, every hour), so Chatwoot's contact panel
shows them as three contact attributes: "שם ב-OXS", "בניין", "דירה". They are read-only facts from OXS;
what a tenant says in the chat still wins for a ticket.

A contact's number typed with the trunk 0 after +972 (+9720545..., 14 characters) delivers, but the
person's reply comes from the right number and lands in another chat (6 Dec, #155 and #153). `--zero`
finds those and, with --apply, fixes them: a plain number change, or Chatwoot's contact merge into the
contact that already has the right number (its conversations move with it).

THE LABEL (7 Dec, the owner: "go the label for unrecognized people, off when in OXS"). Every unresolved chat in
the WhatsApp inbox whose contact's number is not in `residents` gets the label לא-מזוהה, and it comes off the run
after the number is (the hourly OXS sync brings a tenant added in OXS into `residents`). What the tenant says in
the chat does not take it off; OXS does. The label is read fresh just before each write, because Chatwoot's
labels call sets the whole list and a hand-over may have labelled the chat since the contacts were read.

Writes only Chatwoot contacts (attributes, a phone fix, a merge) and that one label on chats. Never OXS, never
`residents`. Prints no names and no numbers with --quiet; without it, numbers are masked.
"""
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

WHATSAPP_INBOX = 1  # "WhatsApp — Homies"
LABEL = "לא-מזוהה"
LABEL_DESCRIPTION = "המספר לא נמצא ב-OXS. התווית יורדת לבד כשהדייר נכנס ל-OXS (מתעדכן כל שעה)."
LABEL_COLOR = "#E8590C"


def label_plan(known, labels):
    """The labels a chat should carry, or None when they are right already."""
    labels = list(labels or [])
    if not known and LABEL not in labels:
        return labels + [LABEL]
    if known and LABEL in labels:
        return [x for x in labels if x != LABEL]
    return None


ATTRS = [  # key, Hebrew display name, description
    ("oxs_name", "שם ב-OXS", "השם של הדייר ברשומות של OXS, לפי מספר הטלפון. מתעדכן כל שעה."),
    ("oxs_building", "בניין", "הבניין של הדייר ברשומות של OXS, לפי מספר הטלפון. מתעדכן כל שעה."),
    ("oxs_unit", "דירה", "הדירה של הדייר ברשומות של OXS, לפי מספר הטלפון. מתעדכן כל שעה."),
]


def env():
    out = {}
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):   # a checkout with no .env (the label's unit test): import, write nothing
        return out
    for line in io.open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


E = env()
CW = E.get("CHATWOOT_URL", "").rstrip("/") + "/api/v1/accounts/" + E.get("CHATWOOT_ACCOUNT_ID", "")
CWH = {"api_access_token": E.get("CHATWOOT_API_TOKEN", ""), "Content-Type": "application/json",
       "Accept": "application/json", "User-Agent": "homies-contacts/1.0"}


def cw(method, path, body=None):
    req = urllib.request.Request(CW + path, method=method, headers=CWH,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as ex:
        return {"__http": ex.code, "__body": ex.read().decode("utf-8", "replace")[:300]}


def sb_all(path):
    """Every row: Supabase answers at most 1,000 a request whatever `limit` says (CONTEXT, 2 Nov)."""
    key = E.get("SUPABASE_SERVICE_ROLE_KEY") or E["SUPABASE_ANON_KEY"]
    rows, off = [], 0
    while True:
        req = urllib.request.Request(
            E["SUPABASE_URL"] + "/rest/v1/" + path + "&limit=1000&offset=%d" % off,
            headers={"apikey": key, "Authorization": "Bearer " + key, "User-Agent": "homies-contacts/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            batch = json.loads(r.read())
        rows += batch
        if len(batch) < 1000:
            return rows
        off += 1000


def phone_of(value):
    """identity.ts phoneOf(): an Israeli number in E.164, or None. +9720545... becomes +972545...
    A number with another country code (the owner's +63 test line) is kept as it is."""
    s = str(value or "").strip()
    d = re.sub(r"\D+", "", s)
    if s.startswith("+") and not d.startswith("972"):
        return "+" + d if 8 <= len(d) <= 15 else None
    if d.startswith("00972"):
        d = d[5:]
    elif d.startswith("972"):
        d = d[3:]
    d = d.lstrip("0")
    if re.fullmatch(r"\d{8,9}", d):
        return "+972" + d
    return None


def mask(p):
    return (p[:4] + "…" + p[-2:]) if p else "-"


def contacts():
    out, page = [], 1
    while page < 400:
        r = cw("GET", "/contacts?page=%d&sort=-last_activity_at" % page)
        batch = r.get("payload") or []
        if not batch:
            break
        out += batch
        page += 1
    return out


def ensure_attribute_definitions(apply, say):
    have = {d.get("attribute_key") for d in (cw("GET", "/custom_attribute_definitions?attribute_model=1") or [])
            if isinstance(d, dict)}
    for key, name, desc in ATTRS:
        if key in have:
            continue
        say("attribute %s: missing%s" % (key, ", creating" if apply else " (dry)"))
        if apply:
            r = cw("POST", "/custom_attribute_definitions", {
                "attribute_display_name": name, "attribute_display_type": 0, "attribute_description": desc,
                "attribute_key": key, "attribute_model": 1})
            if "__http" in r:
                sys.exit("could not create attribute %s: %s" % (key, r))


def ensure_label(apply, say):
    """The label exists in the account, so Chatwoot shows it in the sidebar with its colour."""
    have = {x.get("title") for x in ((cw("GET", "/labels") or {}).get("payload") or []) if isinstance(x, dict)}
    if LABEL in have:
        return
    say("  label %s: %s" % (LABEL, "creating" if apply else "would create"))
    if apply:
        cw("POST", "/labels", {"title": LABEL, "description": LABEL_DESCRIPTION, "color": LABEL_COLOR,
                               "show_on_sidebar": True})


def label_chats(allc, res, apply, say, only=None, only_id=None):
    """The label on every unresolved WhatsApp chat whose number is not in `residents`; off when it is."""
    on = off = refused = 0
    for c in allc:
        p = phone_of(c.get("phone_number"))
        if not p or (only and p != only) or (only_id and c["id"] != only_id):
            continue
        known = p in res
        convs = (cw("GET", "/contacts/%s/conversations" % c["id"]) or {}).get("payload") or []
        for v in convs:
            if v.get("inbox_id") != WHATSAPP_INBOX or v.get("status") == "resolved":
                continue
            if label_plan(known, v.get("labels")) is None:
                continue
            # Read again just before the write: Chatwoot's labels call sets the whole list.
            cur = (cw("GET", "/conversations/%s/labels" % v["id"]) or {}).get("payload") or []
            want = label_plan(known, cur)
            if want is None:
                continue
            say("  chat %s (%s): label %s" % (v["id"], mask(c.get("phone_number")), "off" if known else "on"))
            if apply:
                out = cw("POST", "/conversations/%s/labels" % v["id"], {"labels": want})
                if isinstance(out, dict) and "__http" in out:
                    refused += 1
                    continue
            if known:
                off += 1
            else:
                on += 1
    print("chats not in OXS (%s): label on %d, off %d%s" % (
        "unrecognised", on, off, "; refused %d" % refused if apply else " (dry)"))


def main():
    args = sys.argv[1:]
    apply, quiet, zero = "--apply" in args, "--quiet" in args, "--zero" in args
    only = phone_of(args[args.index("--only") + 1]) if "--only" in args else None
    only_id = int(args[args.index("--contact") + 1]) if "--contact" in args else None
    say = (lambda *a: None) if quiet else print

    allc = contacts()
    print("contacts in Chatwoot: %d" % len(allc))

    if zero:
        by_phone = {}
        for c in allc:
            if c.get("phone_number"):
                by_phone.setdefault(c["phone_number"], []).append(c)
        bad = [c for c in allc if re.fullmatch(r"\+9720\d{8,9}", c.get("phone_number") or "")]
        fixed = merged = failed = 0
        for c in bad:
            right = phone_of(c["phone_number"])
            twin = [x for x in by_phone.get(right, []) if x["id"] != c["id"]]
            say("  contact %s %s -> %s: %s" % (c["id"], mask(c["phone_number"]), mask(right),
                                              "merge into %s" % twin[0]["id"] if twin else "change the number"))
            if not apply:
                continue
            if twin:
                r = cw("POST", "/actions/contact_merge", {"base_contact_id": twin[0]["id"], "mergee_contact_id": c["id"]})
                merged += "__http" not in r
            else:
                r = cw("PATCH", "/contacts/%s" % c["id"], {"phone_number": right})
                fixed += "__http" not in r
            if "__http" in r:
                failed += 1
                say("    refused: HTTP %s %s" % (r["__http"], r["__body"][:160]))
        print("+9720 contacts: %d%s" % (len(bad), "; numbers fixed %d, merged %d, refused %d" % (fixed, merged, failed) if apply else " (dry)"))
        return

    ensure_attribute_definitions(apply, say)
    res = {r["phone"]: r for r in sb_all("residents?select=phone,full_name,building,unit&order=id")
           if r.get("phone")}
    print("residents with a phone: %d" % len(res))

    matched = changed = written = refused = 0
    for c in allc:
        p = phone_of(c.get("phone_number"))
        if not p or (only and p != only) or (only_id and c["id"] != only_id):
            continue
        r = res.get(p)
        if not r:
            continue
        matched += 1
        want = {"oxs_name": (r.get("full_name") or "").strip(), "oxs_building": (r.get("building") or "").strip(),
                "oxs_unit": str(r.get("unit") or "").strip()}
        cur = c.get("custom_attributes") or {}
        if all(cur.get(k) == v for k, v in want.items()):
            continue
        changed += 1
        say("  contact %s %s: %s" % (c["id"], mask(c.get("phone_number")),
                                     "writing" if apply else "would write"))
        if apply:
            out = cw("PATCH", "/contacts/%s" % c["id"], {"custom_attributes": dict(cur, **want)})
            if "__http" in out:
                refused += 1
                say("    refused: HTTP %s %s" % (out["__http"], out["__body"][:160]))
            else:
                written += 1
    print("contacts matched to a tenant: %d; needing an update: %d%s" % (
        matched, changed, "; written %d, refused %d" % (written, refused) if apply else " (dry)"))
    ensure_label(apply, say)
    label_chats(allc, res, apply, say, only, only_id)


if __name__ == "__main__":
    main()
