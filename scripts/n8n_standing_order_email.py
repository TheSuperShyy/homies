# -*- coding: utf-8 -*-
"""Build "Homies — Standing order email": a standing-order request reaches the collections team by email.

    python scripts/n8n_standing_order_email.py                    # dry run
    python scripts/n8n_standing_order_email.py --apply            # create, or update in place
    python scripts/n8n_standing_order_email.py --apply --publish  # ...and activate (registers the webhook)
    python scripts/n8n_standing_order_email.py --test             # SENDS ONE EMAIL, marked as a test, to COLLECTIONS_EMAIL
    python scripts/n8n_standing_order_email.py --prove            # the chat note on a temporary copy against the SANDBOX
                                                                  # Chatwoot account; no email, nothing live

THE NUMBER IN THE CHAT (8 Dec, Homies on chat #172; the owner: "so fix those 2 bullets")
Michael told the tenant "רשמתי את הבקשה שלך (מספר 255-1479-26)" and the team could not find the number
anywhere: a standing order never goes into OXS, the email went only to the collections mailbox, and since
19 Nov (sonote v1) a recorded standing order makes no team note in Chatwoot. So after the email, a WhatsApp
request leaves one private note in the tenant's chat: the number, and that it went by email to collections.
The chat is found by the tenant's number (Chatwoot's contact search, the exact phone), then his newest
unresolved chat in the WhatsApp inbox (else his newest there). No mention, so nobody is paged; a private note
is not a reply, so the bot and the claim ignore it. A voice request, a number Chatwoot does not know, or a
Chatwoot error leaves no note; the email is sent either way, before any of this.

WHY (5 Nov 2026, Yariv's change 3 of the 4 Nov review)
OXS's API has one-time payments only, so nothing of ours can set a standing
order (הוראת קבע) up. Homies' answer at the review: the request goes to the
collections team by email, because "I don't want another system I need to
monitor every time". So debt-tools' request_standing_order records it and posts
here, and this workflow emails it with what collections need to call the tenant
back: name, phone, building, apartment, the request's number and the tenant's
own words. The owner asked OXS the same day whether the API can start one
(local/oxs/2026-11-05-standing-order-api-email.txt); if it can, this is the
fallback, not the route.

WHY n8n SENDS IT, NOT THE EDGE FUNCTION
Supabase Edge Functions cannot open outgoing connections on the mail ports (25
and 587, and 465 is reported blocked too). This box can. Brevo's relay, the
account Chatwoot's mail already uses (scripts/chatwoot_smtp.py), took our login
on 587 from the PC on 5 Nov. The function posts here the way it posts a voice
note (scripts/n8n_voice_note.py): header-authenticated and answered on receipt,
so the tenant's reply never waits on a mail server.

THE SHAPE
  Webhook (header auth, 200 on receipt)
  -> Has a request? (a body with a reference; anything else ends here, unsent)
  -> Email the collections team (SMTP, Brevo, two tries five seconds apart)

WHO GETS IT
COLLECTIONS_EMAIL in .env, written into the node at --apply. Until Homies give
their collections address it is our own team inbox; to change it, change .env
and re-run --apply. The sender is the relay's verified one, the same as
Chatwoot's.

CREDENTIALS, in n8n's store, created through the public API from .env values
that are never printed, as n8n_voice_note.py does: "Homies Brevo SMTP"
(SMTP_KEY) and "Homies standing order secret" (a fresh
N8N_STANDING_ORDER_SECRET, which reaches the function as a function secret via
supabase_functions.py).
"""
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_handover as H  # noqa: E402
from chatwoot_smtp import VALUES as BREVO  # noqa: E402

WF_NAME = "Homies — Standing order email"
WEBHOOK_PATH = "homies-standing-order"
HOOK = "Standing order from the system"
GATE = "Has a request?"
MAIL = "Email the collections team"
# 8 Dec: the number in the chat.
FROM_CHAT = "From a WhatsApp chat?"
FIND = "Find the tenant in Chatwoot"
KNOWN = "Is the tenant in Chatwoot?"
CHATS = "The tenant's chats"
PICK = "The chat to note"
FOUND = "Found the chat?"
NOTE = "Note the request in the chat"
NO_NOTE = "No note: Chatwoot did not answer"
BODY = "$('%s').first().json.body" % HOOK
# Where the note goes on live: Homies' Chatwoot account, the WhatsApp inbox, the admin token to read (the bot
# token may not search contacts) and the bot's own to write, as "Hand to a person" does.
LIVE_TARGET = {"base": H.CHATWOOT.rsplit("/conversations/", 1)[0], "inbox": 1,
               "admin": H.ADMIN_CRED, "bot": H.BOT_CRED}

SUBJECT = (
    "={{ 'בקשה להוראת קבע: ' + [$json.body.name || $json.body.phone, $json.body.building, "
    "$json.body.unit ? 'דירה ' + $json.body.unit : ''].filter(Boolean).join(', ') }}")

# One plain-text message a person at collections can act on without opening
# anything else. Built in the node by expression: there is nothing here a Code
# node would do better.
TEXT = r"""={{ (() => {
  const b = $json.body || {};
  const voice = b.channel === 'voice';
  const where = [b.building, b.unit ? 'דירה ' + b.unit : ''].filter(Boolean).join(', ');
  return [
    'דייר ביקש ' + (voice ? 'בשיחת טלפון' : 'בוואטסאפ') + ' להסדיר את התשלום החודשי בהוראת קבע.',
    '',
    'שם: ' + (b.name || 'לא נמסר'),
    'טלפון: ' + (b.phone || 'לא נמסר'),
    'כתובת: ' + (where || 'לא נמסרה'),
    'מספר הבקשה: ' + b.reference,
    (voice ? 'מה הדייר אמר: ' : 'מה הדייר כתב: ') + (b.said || '-'),
    '',
    'מה לעשות: ליצור קשר עם הדייר ולהקים את הוראת הקבע. הבוט לא ביקש ממנו פרטי כרטיס אשראי או חשבון בנק.',
    '',
    "ההודעה נשלחה אוטומטית מהבוט של הומי'ז.",
  ].join('\n');
})() }}"""


def ensure_creds(e):
    """The SMTP login and the webhook's header secret, created once; their ids live in .env."""
    smtp = e.get("N8N_BREVO_SMTP_CRED_ID", "").strip()
    if not smtp:
        key = e.get("SMTP_KEY", "").strip()
        if not key:
            sys.exit("SMTP_KEY is not in .env.")
        smtp = W.api("POST", "/api/v1/credentials", {
            "name": "Homies Brevo SMTP", "type": "smtp",
            "data": {"user": BREVO["SMTP_USERNAME"], "password": key, "host": BREVO["SMTP_ADDRESS"],
                     "port": int(BREVO["SMTP_PORT"]), "secure": False, "disableStartTls": False},
        })["id"]
        W.set_env("N8N_BREVO_SMTP_CRED_ID", smtp)
        print("credential: Homies Brevo SMTP -> %s" % smtp)
    hook = e.get("N8N_STANDINGORDER_CRED_ID", "").strip()
    if not hook:
        secret = e.get("N8N_STANDING_ORDER_SECRET", "").strip() or secrets.token_urlsafe(32)
        W.set_env("N8N_STANDING_ORDER_SECRET", secret)
        hook = W.api("POST", "/api/v1/credentials", {
            "name": "Homies standing order secret", "type": "httpHeaderAuth",
            "data": {"name": "x-homies-secret", "value": secret},
        })["id"]
        W.set_env("N8N_STANDINGORDER_CRED_ID", hook)
        print("credential: Homies standing order secret -> %s  (then: python scripts/supabase_functions.py)" % hook)
    return smtp, hook


def chat_http(nid, name, pos, method, url, cred, body=None):
    """A Chatwoot call of the note path: three tries, then its error output (the email has gone already)."""
    node = {"id": nid, "name": name, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2,
            "position": list(pos),
            "parameters": {"method": method, "url": "=" + url, "authentication": "genericCredentialType",
                           "genericAuthType": "httpHeaderAuth", "options": {"timeout": 15000}},
            "credentials": cred, "onError": "continueErrorOutput",
            "retryOnFail": True, "maxTries": 3, "waitBetweenTries": 3000}
    if body is not None:
        node["parameters"].update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
    return node


def note_nodes(to, target):
    """After the email: one private note with the request's number in the tenant's WhatsApp chat."""
    assert "'" not in to and "\\" not in to, "the address goes into a quoted string"
    base, inbox = target["base"], int(target["inbox"])
    match = "(c) => c.phone_number === %s.phone" % BODY
    content = ("'נרשמה בקשה להוראת קבע, מספר ' + %s.reference + '. בקשות להוראת קבע לא נפתחות ב-OXS, ולכן היא "
               "נשלחה במייל לגבייה (%s) עם השם, הטלפון, הכתובת והדירה של הדייר.'" % (BODY, to))
    pick = ("={{ (() => {\n"
            "  const chats = ($json.payload || []).filter((c) => c.inbox_id === %d);\n"
            "  const open = chats.filter((c) => c.status !== 'resolved');\n"
            "  const newest = (open.length ? open : chats)\n"
            "    .sort((a, b) => (b.last_activity_at || 0) - (a.last_activity_at || 0))[0];\n"
            "  return newest ? newest.id : 0;\n"
            "})() }}" % inbox)
    return [
        {"id": "standing-sticky-note", "name": "Why the number goes into the chat",
         "type": "n8n-nodes-base.stickyNote", "typeVersion": 1, "position": [720, -300],
         "parameters": {"width": 1680, "height": 240, "color": 4, "content":
             "### The request's number in the chat (8 Dec)\n"
             "Homies, on chat #172: Michael gave the tenant a request number and the team could not find it: a "
             "standing order is not in OXS and the email goes to collections only. So after the email, a WhatsApp "
             "request leaves one private note in the tenant's chat (found by his number: his newest unresolved "
             "chat in the WhatsApp inbox) with the number and where it was sent. No mention, so nobody is paged. "
             "A voice request, a number Chatwoot does not know, or a Chatwoot error: no note. "
             "Built by scripts/n8n_standing_order_email.py."}},
        H.if_node(FROM_CHAT, (720, 0), "={{ %s.channel === 'whatsapp' && !!%s.phone }}" % (BODY, BODY),
                  "standing-from-chat"),
        chat_http("standing-find", FIND, (960, 0), "GET",
                  base + "/contacts/search?q={{ encodeURIComponent(%s.phone) }}" % BODY, target["admin"]),
        H.if_node(KNOWN, (1200, 0), "={{ !!($json.payload || []).find(%s) }}" % match, "standing-known"),
        chat_http("standing-chats", CHATS, (1440, 0), "GET",
                  base + "/contacts/{{ $('%s').first().json.payload.find(%s).id }}/conversations" % (FIND, match),
                  target["admin"]),
        {"id": "standing-pick", "name": PICK, "type": "n8n-nodes-base.set", "typeVersion": 3.4,
         "position": [1680, 0],
         "parameters": {"assignments": {"assignments": [
             {"id": "conv", "name": "conv_id", "type": "number", "value": pick}]},
             "includeOtherFields": False, "options": {}}},
        H.if_node(FOUND, (1920, 0), "={{ $json.conv_id > 0 }}", "standing-found"),
        chat_http("standing-note", NOTE, (2160, 0), "POST",
                  base + "/conversations/{{ $('%s').first().json.conv_id }}/messages" % PICK, target["bot"],
                  body="={{ JSON.stringify({ content: %s, message_type: 'outgoing', private: true }) }}" % content),
        H.noop(NO_NOTE, (1440, 180), "standing-no-note"),
    ]


def workflow(to, smtp_id, hook_id, target=LIVE_TARGET):
    nodes = [
        {"id": "standing-sticky", "name": "Why a standing order is an email",
         "type": "n8n-nodes-base.stickyNote", "typeVersion": 1, "position": [0, -300],
         "parameters": {"width": 720, "height": 240, "color": 4, "content":
             "### Standing order email\n"
             "A tenant asked for a standing order (הוראת קבע). OXS's API cannot set one up, so the "
             "debt-tools Edge Function records the request and posts it here (header-authenticated, "
             "answered on receipt), and this emails it to the collections team, as Homies asked on 4 Nov. "
             "Supabase cannot reach the mail ports; this box can. The address is COLLECTIONS_EMAIL in "
             ".env. Built by scripts/n8n_standing_order_email.py."}},
        {"id": "standing-webhook", "name": HOOK, "type": "n8n-nodes-base.webhook",
         "typeVersion": 2, "position": [0, 0], "webhookId": "homies-standing-order-v1",
         "parameters": {"httpMethod": "POST", "path": WEBHOOK_PATH,
                        "authentication": "headerAuth", "responseMode": "onReceived", "options": {}},
         "credentials": {"httpHeaderAuth": {"id": hook_id, "name": "Homies standing order secret"}}},
        H.if_node(GATE, (240, 0), "={{ !!($json.body && $json.body.reference) }}", "standing-gate"),
        {"id": "standing-mail", "name": MAIL, "type": "n8n-nodes-base.emailSend",
         "typeVersion": 2.1, "position": [480, 0],
         "retryOnFail": True, "maxTries": 2, "waitBetweenTries": 5000,
         "parameters": {"fromEmail": BREVO["MAILER_SENDER_EMAIL"], "toEmail": to,
                        "subject": SUBJECT, "emailFormat": "text", "text": TEXT,
                        "options": {"appendAttribution": False}},
         "credentials": {"smtp": {"id": smtp_id, "name": "Homies Brevo SMTP"}}},
    ] + note_nodes(to, target)
    link = lambda name: [{"node": name, "type": "main", "index": 0}]  # noqa: E731
    connections = {HOOK: {"main": [link(GATE)]}, GATE: {"main": [link(MAIL), []]},
                   # 8 Dec: the note, only after the email went (a failed email stops the run before it).
                   MAIL: {"main": [link(FROM_CHAT)]},
                   FROM_CHAT: {"main": [link(FIND), []]},
                   FIND: {"main": [link(KNOWN), link(NO_NOTE)]},
                   KNOWN: {"main": [link(CHATS), []]},
                   CHATS: {"main": [link(PICK), link(NO_NOTE)]},
                   PICK: {"main": [link(FOUND)]},
                   FOUND: {"main": [link(NOTE), []]},
                   NOTE: {"main": [[], link(NO_NOTE)]}}
    return {"name": WF_NAME, "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1", "timezone": "Asia/Jerusalem"}}


def find():
    for w in W.api("GET", "/api/v1/workflows?limit=250").get("data", []):
        if w["name"] == WF_NAME:
            return w
    return None


def test(e):
    """One made-up request through the live webhook, then the run it started, read back."""
    live = find()
    if live is None or not live.get("active"):
        sys.exit("%r is not published yet: --apply --publish first." % WF_NAME)
    url = "%s/webhook/%s" % (e["N8N_BASE_URL"].strip().rstrip("/"), WEBHOOK_PATH)
    body = {"reference": "TEST-%s" % time.strftime("%H%M%S"), "name": "בדיקה בלבד",
            "phone": "+000000000", "building": "בר כוכבא 23", "unit": "2", "channel": "whatsapp",
            "said": "בדיקה של המייל להוראת קבע. זו לא בקשה של דייר, אפשר למחוק."}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "content-type": "application/json", "x-homies-secret": e["N8N_STANDING_ORDER_SECRET"],
        "user-agent": "homies-debt-tools/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print("webhook  : %s" % r.status)
    except urllib.error.HTTPError as err:
        sys.exit("webhook refused: %s" % err.code)
    time.sleep(12)
    runs = W.api("GET", "/api/v1/executions?workflowId=%s&limit=1&includeData=true" % live["id"])["data"]
    if not runs:
        sys.exit("no run found")
    run = runs[0]
    data = ((run.get("data") or {}).get("resultData") or {})
    ran = data.get("runData") or {}
    mail = (ran.get(MAIL) or [{}])[-1]
    print("run      : %s, status %s, finished %s" % (run["id"], run.get("status"), run.get("finished")))
    if data.get("error"):
        print("error    : %s" % str(data["error"].get("message"))[:300])
    out = (((mail.get("data") or {}).get("main") or [[]])[0] or [{}])[0].get("json", {})
    print("mail     : %s" % ("accepted, %s" % ", ".join(out.get("accepted", [])) if out.get("accepted")
                             else json.dumps(out, ensure_ascii=False)[:300] or "did not run"))


def prove(e):
    """The note path, run for real on a temporary copy pointed at the SANDBOX Chatwoot account.

    The copy's email node is a pass-through of the same name, so nothing is mailed; its webhook has a path of its
    own; it is deleted at the end. Made-up tenants in the sandbox account only. Three requests: a WhatsApp one
    from a tenant with an older resolved chat and a newer open one (the note goes to the open one, once), a voice
    one (no note), and a number Chatwoot does not know (no note, the run still ends well)."""
    acct = e["SANDBOX_CW_ACCOUNT_ID"].strip()
    if acct == e["CHATWOOT_ACCOUNT_ID"].strip():
        sys.exit("REFUSING: the sandbox account is the live one.")
    cw_base = "%s/api/v1/accounts/%s" % (e["CHATWOOT_URL"].strip().rstrip("/"), acct)
    tok = e["SANDBOX_CW_ADMIN_TOKEN"].strip()
    inbox = int(e["SANDBOX_CW_INBOX_ID"])
    target = {"base": cw_base, "inbox": inbox,
              "admin": {"httpHeaderAuth": {"id": e["SANDBOX_N8N_CRED_ADMIN"].strip(), "name": "SANDBOX Chatwoot admin"}},
              "bot": {"httpHeaderAuth": {"id": e["SANDBOX_N8N_CRED_BOT"].strip(), "name": "SANDBOX Chatwoot bot"}}}

    def cw(method, path, body=None):
        req = urllib.request.Request(cw_base + path, method=method,
                                     data=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
                                     headers={"api_access_token": tok, "Content-Type": "application/json"})
        raw = urllib.request.urlopen(req, timeout=60).read()
        return json.loads(raw) if raw else None

    def notes(conv):
        return [m["content"] for m in cw("GET", "/conversations/%d/messages" % conv)["payload"]
                if m.get("private") and m.get("message_type") == 1]

    wf = workflow("collections@example.invalid", "UNUSED", e["N8N_STANDINGORDER_CRED_ID"].strip(), target)
    path = "homies-standing-order-test-" + secrets.token_hex(6)
    for n in wf["nodes"]:
        if n["name"] == MAIL:
            n.clear()
            n.update({"id": "standing-mail", "name": MAIL, "type": "n8n-nodes-base.noOp", "typeVersion": 1,
                      "position": [480, 0], "parameters": {}})
        elif n["name"] == HOOK:
            n["parameters"]["path"] = path
            n["webhookId"] = str(uuid.uuid4())
    wf["name"] = "Homies — standing order note test (temporary)"
    W.check(wf["nodes"], wf["name"])

    stamp = time.strftime("%H%M%S")
    phone = "+972500%06d" % (int(stamp) % 1000000)
    made = cw("POST", "/contacts", {"name": "Standing order note test %s" % stamp, "inbox_id": inbox,
                                    "phone_number": phone})["payload"]
    contact = made["contact"]["id"]
    source = ((made.get("contact_inbox") or {}).get("source_id")
              or made["contact"]["contact_inboxes"][0]["source_id"])
    old = cw("POST", "/conversations", {"source_id": source, "inbox_id": inbox, "contact_id": contact,
                                        "status": "open"})["id"]
    cw("POST", "/conversations/%d/toggle_status" % old, {"status": "resolved"})
    time.sleep(1)
    new = cw("POST", "/conversations", {"source_id": source, "inbox_id": inbox, "contact_id": contact,
                                        "status": "open"})["id"]
    print("sandbox  : test tenant with chat %d (resolved) and chat %d (open)" % (old, new))

    hid = W.api("POST", "/api/v1/workflows", wf)["id"]
    good = True
    try:
        W.api("POST", "/api/v1/workflows/%s/activate" % hid)
        time.sleep(2)
        url = "%s/webhook/%s" % (e["N8N_BASE_URL"].strip().rstrip("/"), path)

        def send(body):
            req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                         headers={"content-type": "application/json",
                                                  "x-homies-secret": e["N8N_STANDING_ORDER_SECRET"].strip()})
            urllib.request.urlopen(req, timeout=20).read()
            time.sleep(8)

        base_body = {"name": "בדיקה בלבד", "building": "הרצל 112, רמת גן", "unit": "2", "said": "בדיקה"}
        ref1, ref2, ref3 = "TEST-%s-1" % stamp, "TEST-%s-2" % stamp, "TEST-%s-3" % stamp
        send(dict(base_body, reference=ref1, phone=phone, channel="whatsapp"))
        got_new, got_old = notes(new), notes(old)
        ok = len(got_new) == 1 and ref1 in got_new[0] and not got_old
        good = good and ok
        print("%s a WhatsApp request: %s" % ("PASS" if ok else "FAIL", got_new[0] if got_new else
                                             "no note (open chat %d notes, resolved chat %d)" % (len(got_new), len(got_old))))
        send(dict(base_body, reference=ref2, phone=phone, channel="voice"))
        ok = notes(new) == got_new and not notes(old)
        good = good and ok
        print("%s a voice request: %s" % ("PASS" if ok else "FAIL", "no note" if ok else "a note was written"))
        send(dict(base_body, reference=ref3, phone="+972500999999", channel="whatsapp"))
        runs = W.api("GET", "/api/v1/executions?workflowId=%s&limit=10" % hid)["data"]
        statuses = sorted(r.get("status") for r in runs)
        ok = len(runs) == 3 and statuses == ["success"] * 3 and notes(new) == got_new
        good = good and ok
        print("%s a number Chatwoot does not know: no note; the three runs: %s" % ("PASS" if ok else "FAIL", statuses))
    finally:
        W.api("DELETE", "/api/v1/workflows/%s" % hid)
        for conv in (old, new):
            cw("POST", "/conversations/%d/toggle_status" % conv, {"status": "resolved"})
    print("\nRESULT: %s" % ("the note goes where it should, and only there" if good else "NOT as it should be, see FAIL"))
    if not good:
        raise SystemExit(1)


def main():
    e = W.env()
    if "--test" in sys.argv:
        return test(e)
    if "--prove" in sys.argv:
        return prove(e)
    apply = "--apply" in sys.argv
    to = e.get("COLLECTIONS_EMAIL", "").strip()
    if "@" not in to:
        sys.exit("COLLECTIONS_EMAIL is not in .env: the address the collections team reads.")
    smtp_id = e.get("N8N_BREVO_SMTP_CRED_ID", "").strip() or "PENDING"
    hook_id = e.get("N8N_STANDINGORDER_CRED_ID", "").strip() or "PENDING"
    if apply:
        smtp_id, hook_id = ensure_creds(e)
    elif "PENDING" in (smtp_id, hook_id):
        print("credentials: would create 'Homies Brevo SMTP' and 'Homies standing order secret'")

    wf = workflow(to, smtp_id, hook_id)
    W.check(wf["nodes"], WF_NAME)
    live = find()
    if live is not None:
        # n8n gave the live email node a webhookId of its own on a save; it is kept, so the node stays as it is.
        have = {n["name"]: n for n in live["nodes"]}
        for n in wf["nodes"]:
            if "webhookId" in have.get(n["name"], {}) and "webhookId" not in n:
                n["webhookId"] = have[n["name"]]["webhookId"]
    if live is None:
        print("%s: does not exist yet -> would CREATE (%d nodes)" % (WF_NAME, len(wf["nodes"])))
    else:
        same = (H.dumps(live["nodes"]) == H.dumps(wf["nodes"])
                and H.dumps(live["connections"]) == H.dumps(wf["connections"]))
        print("%s: exists as %s (%d nodes, published=%s) -> %s"
              % (WF_NAME, live["id"], len(live["nodes"]), live.get("active"),
                 "already matches" if same else "would UPDATE"))
        if not same:
            have = {n["name"]: n for n in live["nodes"]}
            for n in wf["nodes"]:
                if n["name"] not in have:
                    print("  new     : %s" % n["name"])
                elif H.dumps(have[n["name"]]) != H.dumps(n):
                    print("  CHANGED : %s" % n["name"])
            for name in sorted(set(have) - {n["name"] for n in wf["nodes"]}):
                print("  REMOVED : %s" % name)
        if same:
            if "--publish" in sys.argv and apply:
                H.publish(live["id"])
            return
    print("webhook  : %s/webhook/%s" % (e["N8N_BASE_URL"].strip().rstrip("/"), WEBHOOK_PATH))
    if not apply:
        print("Dry run. Re-run with --apply to write it.")
        return
    out = (W.api("POST", "/api/v1/workflows", wf) if live is None
           else W.api("PUT", "/api/v1/workflows/%s" % live["id"], wf))
    print("written: %s (%s)" % (out.get("name"), out.get("id")))
    back = W.api("GET", "/api/v1/workflows/%s" % out["id"])
    print("verify : %d nodes, connections from %s" % (len(back["nodes"]), sorted(back["connections"])))
    if "--publish" in sys.argv:
        H.publish(out["id"])


if __name__ == "__main__":
    main()
