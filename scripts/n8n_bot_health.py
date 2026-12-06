# -*- coding: utf-8 -*-
"""Email alerts when the WhatsApp bot stops working (feature 25, built 29 Nov 2026).

    python scripts/n8n_bot_health.py               # dry run: what would be built
    python scripts/n8n_bot_health.py --apply       # create or update both workflows (left inactive)
    python scripts/n8n_bot_health.py --activate    # switch both on (the watch emails once on its first run)
    python scripts/n8n_bot_health.py --hook-bot    # make the live bot's crashes go to the alert workflow
    python scripts/n8n_bot_health.py --open        # print the watch's open problems (its static data)

WHY. 27-29 Nov every reply from Homies' number was refused by Meta (131042, a payment problem on the
account) and nobody knew until a tenant complained. The owner, 29 Nov: "lets put error handling so we
are notified in the email if the bot stop working or something like this", the alerts to ALERT_EMAIL
(.env) only.

TWO WORKFLOWS on Homies' n8n:
1. "Homies — Bot health watch", every 5 minutes:
     Ask Meta about 077 (status, quality, health, where its webhook points)
     -> Ask Meta which apps get the messages (our HOMIES app must be one)
     -> Read the latest chats (Chatwoot inbox 1, the 25 most recent)
     -> Read the AI account balance (OpenRouter credits minus usage)
     -> Read the open hand-overs (Chatwoot, every inbox, every page; 3 Dec)
     -> Decide what to tell (Code, static data) -> Email the alert
   Each read continues on error, so a read that fails is itself a problem to report, not a dead run.
   What counts as a problem:
   - 077 not CONNECTED on the Cloud API; quality RED or FLAGGED; health not AVAILABLE; its webhook not
     pointing at Chatwoot; our app not subscribed to its account.
   - A reply Meta refused in the last 3 hours. Errors that belong to one tenant (not on WhatsApp, the
     24-hour window shut ...) only from 3 at once; anything else (payment, account, token) at once.
   - A tenant whose last message has had no answer for WAIT_MINUTES, in a chat the bot owns: no person
     assigned, no `bot-off` label, not resolved or snoozed (Sort's off switches, CONTEXT 17 Nov).
   - The AI account under LOW_BALANCE dollars, or any of the reads failing.
   - A hand-over the team was never told about: open, labelled `handover`, no page stamp, 10 minutes or
     more into office hours (3 Dec, chat #135: the minute ticker read the bot's own replies as a
     person's answer and paged nobody about 5 after-hours hand-overs). The rule is neverPaged() in
     scripts/n8n_handover_rules.js, the file the ticker runs too, pasted ahead of "Decide what to tell".
   One email when a problem starts, a reminder every REMIND_HOURS while it lasts, "all clear" when it
   goes. Several at once share one email. The very first run emails "the watch is on" with the state.
2. "Homies — Bot error alert": Error Trigger -> one email per failing step at most every 30 minutes.
   --hook-bot sets it as the live bot's error workflow; the watch has it too.

The old "Homies — WhatsApp number watch" (the retired test number) is switched off by --activate.

Secrets never sit in a workflow: Meta's token is the bot's own typing credential, Chatwoot's the admin
credential the handback uses, SMTP the collections email's Brevo login, and OpenRouter's key goes into
a header credential made once from .env (its id kept as N8N_OPENROUTER_HEADER_CRED_ID).
Found by NAME, so a re-run updates instead of duplicating; laid out on the grid (n8n_layout.py).
"""
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
from chatwoot_smtp import VALUES as BREVO  # noqa: E402
from n8n_layout import LayoutError, check  # noqa: E402

WATCH = "Homies — Bot health watch"
ALERT = "Homies — Bot error alert"
OLD_WATCH = "Homies — WhatsApp number watch"
BOT_ID = "u2JjrbcNPYyyh3yl"
GRAPH = "https://graph.facebook.com/v23.0/"
CW_ACCOUNT = "2"
CW_INBOX = "1"
WAIT_MINUTES = 10
REMIND_HOURS = 3
LOW_BALANCE = 5
TYPING_CRED_NAME = "WhatsApp Cloud API (Homies' own number) — typing"
CW_ADMIN_CRED = ("1qfgfvxwZ4MsUBBh", "Chatwoot admin (api_access_token)")
OR_CRED_NAME = "Homies OpenRouter balance (Bearer)"
OR_CRED_VAR = "N8N_OPENROUTER_HEADER_CRED_ID"
SMTP_CRED_NAME = "Homies Brevo SMTP"
# The hand-over rules the minute ticker runs (scripts/n8n_handback_escalate.py); "Decide what to tell"
# uses their neverPaged(). Tested in CI by scripts/check_handover_sweep.test.ts.
RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "n8n_handover_rules.js")
# Chatwoot lists 25 conversations to a page; read every page, as the ticker does.
EVERY_PAGE = {"pagination": {"pagination": {
    "paginationMode": "updateAParameterInEachRequest",
    "parameters": {"parameters": [{"type": "qs", "name": "page", "value": "={{ $pageCount + 1 }}"}]},
    "paginationCompleteWhen": "other",
    "completeExpression": "={{ ($response.body.data?.payload ?? []).length < 25 }}",
    "limitPagesFetched": True, "maxRequests": 20}}}


def handover_rules():
    # A Windows checkout has CRLF; what goes live is the same either way.
    return open(RULES_PATH, encoding="utf-8").read().replace("\r\n", "\n").strip("\n")


DECIDE_JS = r"""// Reads the five checks before it, decides what is wrong now, and writes at most one email per run.
// Memory between runs is the workflow's static data: the open problems and when each was last emailed.
const CFG = __CFG__;
const now = Date.now();
const store = $getWorkflowStaticData('global');
store.open = store.open || {};
const problems = {};
const add = (key, title, detail) => { if (!problems[key]) problems[key] = { title, detail }; };
const read = name => { try { return $(name).first().json; } catch (e) { return { error: { message: 'no output: ' + e.message } }; } };
const failed = j => (j && j.error) ? String(j.error.message || j.error.description || JSON.stringify(j.error)).slice(0, 300) : '';
const state = {};

// 1. The number at Meta
const num = read('Ask Meta about 077');
if (failed(num)) add('meta-read', "Can't read 077 at Meta", failed(num));
else {
  state.number = `${num.status} / ${num.platform_type}, quality ${num.quality_rating}`;
  if (num.status !== 'CONNECTED' || num.platform_type !== 'CLOUD_API')
    add('number', '077 is not connected to WhatsApp', `Meta says status ${num.status}, platform ${num.platform_type}.`);
  if (['RED', 'FLAGGED'].includes(String(num.quality_rating || '').toUpperCase()))
    add('quality', `077's quality rating is ${num.quality_rating}`, 'Meta may limit or block the number. Check WhatsApp Manager.');
  // Health is per entity (number, account, business). 141010 on the BUSINESS is Homies' business not being
  // verified with Meta: a standing cap of about 250 new conversations a day, not an outage (first run, 30 Nov).
  const health = num.health_status || {};
  const ents = health.entities || [];
  const limited = ents.filter(en => en.can_send_message && en.can_send_message !== 'AVAILABLE' && !(en.can_send_message === 'LIMITED'
    && en.entity_type === 'BUSINESS' && (en.errors || []).length && (en.errors || []).every(x => String(x.error_code) === '141010')));
  if (limited.length || (!ents.length && health.can_send_message && health.can_send_message !== 'AVAILABLE'))
    add('health', `Meta limits 077's sending: ${limited.map(en => en.entity_type + ' ' + en.can_send_message).join(', ') || health.can_send_message}`,
      limited.map(en => `${en.entity_type} ${en.can_send_message}: ${(en.errors || []).map(x => x.error_code + ' ' + (x.error_description || '')).join('; ')}`).join('\n').slice(0, 600));
  state.verified = ents.some(en => en.entity_type === 'BUSINESS' && (en.errors || []).some(x => String(x.error_code) === '141010'))
    ? 'not verified (about 250 new conversations a day)' : 'no limit reported';
  // The first run (30 Nov) reported the 141010 cap as a problem. Its entry goes once, quietly, with no "all clear".
  if (!store.ignored141010) { store.ignored141010 = true; delete store.open.health; }
  const hook = JSON.stringify(num.webhook_configuration || {});
  if (!hook.includes(CFG.chatwootHost))
    add('webhook', "077's messages are not going to Chatwoot", `Meta's webhook setting: ${hook.slice(0, 300)}`);
}

// 2. Our app on 077's account
const apps = read('Ask Meta which apps get the messages');
if (failed(apps)) add('apps-read', "Can't read 077's account at Meta", failed(apps));
else if (!(apps.data || []).some(a => String((a.whatsapp_business_api_data || {}).id) === CFG.appId))
  add('app', "Our app is not connected to 077's account", 'Messages to 077 will not reach Chatwoot or the bot.');

// 3. Chatwoot: replies Meta refused, and tenants left waiting
const cw = read('Read the latest chats');
if (failed(cw)) add('chatwoot-read', "Can't read Chatwoot", failed(cw));
else {
  const convs = ((cw.data || {}).payload) || [];
  // Errors about one tenant, not the account: not on WhatsApp, window shut, unsupported type, opted out ...
  const ONE_TENANT = new Set(['131026', '131047', '131051', '131021', '131050', '131049', '130472']);
  const refused = [], oneTenant = [], waiting = [];
  let lastFail = 0, lastOk = 0;
  const seen = store.waiting || {};
  for (const c of convs) {
    const m = c.last_non_activity_message;
    if (!m || m.private) continue;
    const age = now / 1000 - m.created_at;
    if (m.message_type === 1 && ['sent', 'delivered', 'read'].includes(m.status)) lastOk = Math.max(lastOk, m.created_at);
    if (m.message_type === 1 && m.status === 'failed') {
      const err = String((m.content_attributes || {}).external_error || 'no reason given');
      const code = (err.match(/\b(\d{6}|\d{3})\b/) || [])[1] || '?';
      if (ONE_TENANT.has(code)) { if (age < 3 * 3600) oneTenant.push(`chat #${c.id}: ${err.slice(0, 160)}`); }
      else { refused.push({ at: m.created_at, line: `chat #${c.id}: ${err.slice(0, 160)}` }); lastFail = Math.max(lastFail, m.created_at); }
    }
    const meta = c.meta || {};
    const person = !!meta.assignee && (meta.assignee_type || 'User') === 'User';
    // 6 Dec: labels carry Hebrew names; labelKey() (the rules, pasted above) reads either name.
    const off = person || (c.labels || []).map(labelKey).includes('bot-off') || ['resolved', 'snoozed'].includes(c.status);
    const reaction = !!(m.content_attributes || {}).is_reaction;
    // A new wait counts only 6 hours back (no alarm about old chats on day one). A wait already reported stays
    // until the bot answers, a person takes the chat, or it is closed.
    if (m.message_type === 0 && !off && !reaction && age > CFG.waitMinutes * 60 && (age < 6 * 3600 || seen[c.id])) waiting.push(c.id);
  }
  store.waiting = Object.fromEntries(waiting.map(id => [id, seen[id] || now]));
  // A refused reply is fixed only when a later reply goes through, not when it gets old.
  const stillRefused = lastFail > 0 && lastFail > lastOk;
  state.chats = `${convs.length} recent chats read, ${stillRefused ? refused.length : 0} refused, ${oneTenant.length} refused for one tenant, ${waiting.length} waiting`;
  if (stillRefused) add('refused', 'WhatsApp is refusing our replies',
    refused.sort((a, b) => b.at - a.at).slice(0, 5).map(r => r.line).join('\n') + '\nNo reply has gone through since. This clears when one does.');
  if (oneTenant.length >= 3) add('refused-many', `${oneTenant.length} replies refused in the last 3 hours`, oneTenant.slice(0, 5).join('\n'));
  if (waiting.length) add('waiting', `${waiting.length} tenant${waiting.length > 1 ? 's' : ''} waiting for the bot`,
    `No reply for over ${CFG.waitMinutes} minutes in ${waiting.map(i => 'chat #' + i).join(', ')}.`);
}

// 4. The AI account the bot answers with
const ai = read('Read the AI account balance');
if (failed(ai)) add('ai-read', "Can't read the AI account balance", failed(ai));
else {
  const d = ai.data || {};
  const left = Number(d.total_credits || 0) - Number(d.total_usage || 0);
  state.ai = `$${left.toFixed(2)} left`;
  if (left < CFG.lowBalance) add('ai-low', `The AI account is low: $${left.toFixed(2)} left`,
    'Top it up at openrouter.ai before it reaches $0, or the bot stops answering.');
}

// 5. Hand-overs the team was never told about. 3 Dec, chat #135: the minute ticker read the bot's own
// replies as a person's answer and paged nobody about after-hours hand-overs. It pages within a minute
// in office hours, so one still unpaged 10 minutes in means it is broken again. neverPaged() and
// conversationsIn() are the ticker's own rules (scripts/n8n_handover_rules.js), pasted above.
let hoPages;
try { hoPages = $('Read the open hand-overs').all().map(i => i.json); }
catch (e) { hoPages = [{ error: { message: 'no output: ' + e.message } }]; }
const hoFail = hoPages.map(failed).find(Boolean);
if (hoFail) add('handover-read', "Can't read the open hand-overs", hoFail);
else {
  const open = conversationsIn(hoPages.map(json => ({ json })));
  const unpaged = open.filter(c => neverPaged(c, now)).map(c => c.id);
  // The office-hours reading runs every time, so the rules' Israel clock is proven in n8n's own runtime.
  state.handovers = `${open.length} open, ${unpaged.length} never paged; office hours ${inOfficeHours(now) ? 'now' : 'not now'}`;
  if (unpaged.length) add('handover-unpaged',
    `${unpaged.length} hand-over${unpaged.length > 1 ? 's' : ''} the team was never told about`,
    `Chat ${unpaged.map(i => '#' + i).join(', ')}: handed to a person, and no department paged 10 minutes into office hours. `
    + 'The minute ticker ("Homies — Chatwoot handback") should have done it. Tell the department in Chatwoot by hand, then check the ticker.');
}

// One email: new problems, reminders, and problems that went away.
const fresh = [], reminders = [], cleared = [];
for (const [key, p] of Object.entries(problems)) {
  const open = store.open[key];
  if (!open) { store.open[key] = { since: now, mailed: now, title: p.title }; fresh.push(p); continue; }
  open.title = p.title;
  if (now - open.mailed >= CFG.remindHours * 3600 * 1000) { open.mailed = now; reminders.push(Object.assign({ since: open.since }, p)); }
}
for (const [key, open] of Object.entries(store.open)) if (!problems[key]) { cleared.push(open); delete store.open[key]; }
const first = !store.started;
if (first) store.started = new Date(now).toISOString();
if (!fresh.length && !reminders.length && !cleared.length && !first) return [];

const israel = t => new Date(t).toLocaleString('en-GB', { timeZone: 'Asia/Jerusalem' });
const lines = [];
const subject = fresh.length ? `Homies WhatsApp bot: ${fresh[0].title}${fresh.length > 1 ? ` (+${fresh.length - 1} more)` : ''}`
  : reminders.length ? `Still wrong, Homies WhatsApp bot: ${reminders[0].title}`
  : cleared.length ? `All clear, Homies WhatsApp bot: ${cleared[0].title}`
  : 'The Homies WhatsApp bot health watch is on';
if (first && !fresh.length) lines.push('The health watch is on. It checks the WhatsApp bot every 5 minutes and emails here when something goes wrong.', '');
for (const p of fresh) lines.push(`NEW: ${p.title}`, p.detail, '');
for (const p of reminders) lines.push(`STILL WRONG since ${israel(p.since)}: ${p.title}`, p.detail, '');
for (const p of cleared) lines.push(`FIXED: ${p.title} (open since ${israel(p.since)})`, '');
lines.push('State now:',
  `- the number: ${state.number || 'not read'}`,
  `- Homies' business at Meta: ${state.verified || 'not read'}`,
  `- Chatwoot: ${state.chats || 'not read'}`,
  `- AI account: ${state.ai || 'not read'}`,
  `- Hand-overs: ${state.handovers || 'not read'}`,
  '', `Checked ${israel(now)} (Israel time). A reminder comes every ${CFG.remindHours} hours while a problem lasts, and an "all clear" when it is fixed.`);
return [{ json: { subject, text: lines.join('\n') } }];
"""

ALERT_JS = r"""// The Error Trigger's payload -> one email, at most one per failing step every 30 minutes.
const e = $input.first().json;
const store = $getWorkflowStaticData('global');
store.sent = store.sent || {};
const now = Date.now();
const wf = (e.workflow || {}).name || 'a workflow';
const exec = e.execution || {};
const node = exec.lastNodeExecuted || (e.trigger ? 'its trigger' : 'an unknown step');
const key = wf + '|' + node;
if (store.sent[key] && now - store.sent[key] < 30 * 60 * 1000) return [];
store.sent[key] = now;
for (const [k, t] of Object.entries(store.sent)) if (now - t > 24 * 3600 * 1000) delete store.sent[k];
const err = exec.error || (e.trigger || {}).error || {};
const when = new Date(err.timestamp || now).toLocaleString('en-GB', { timeZone: 'Asia/Jerusalem' });
return [{ json: {
  subject: `Homies: "${wf}" failed at "${node}"`,
  text: [
    `"${wf}" stopped with an error at the step "${node}".`, '',
    `Error: ${err.message || 'no message'}`,
    err.description ? `Details: ${err.description}` : '',
    '', `The failed run: ${exec.url || 'no link'}`, `Time: ${when} (Israel time)`, '',
    'If this repeats, tenants may be getting no reply. At most one email per failing step every 30 minutes.',
  ].filter((l, i, a) => l !== '' || a[i - 1] !== '').join('\n'),
} }];
"""


def env():
    e = W.env()
    for var in ("HOMIES_WHATSAPP_TOKEN", "HOMIES_WHATSAPP_WABA_ID", "HOMIES_APP_ID", "HOMIES_N8N_CRED_TYPING",
                "N8N_BREVO_SMTP_CRED_ID", "OPENROUTER_API_KEY", "CHATWOOT_URL", "ALERT_EMAIL"):
        if not e.get(var, "").strip():
            sys.exit("%s is not in .env" % var)
    return e


def phone_id(e):
    """077's id, read from Homies' account with their token (it changed on 29 Nov)."""
    url = GRAPH + e["HOMIES_WHATSAPP_WABA_ID"].strip() + "/phone_numbers?" + urllib.parse.urlencode({"fields": "id"})
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + e["HOMIES_WHATSAPP_TOKEN"].strip()})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read()).get("data", [])
    if len(data) != 1:
        sys.exit("Homies' account has %d numbers; expected 1." % len(data))
    return data[0]["id"]


def or_cred(e, apply):
    cid = e.get(OR_CRED_VAR, "").strip()
    if cid:
        return {"id": cid, "name": OR_CRED_NAME}, "kept"
    if not apply:
        return {"id": "<made on --apply>", "name": OR_CRED_NAME}, "would make"
    made = W.api("POST", "/api/v1/credentials", {"name": OR_CRED_NAME, "type": "httpHeaderAuth", "data": {
        "name": "Authorization", "value": "Bearer " + e["OPENROUTER_API_KEY"].strip()}})
    if not made.get("id"):
        sys.exit("credential not created (its contents are not printed)")
    W.set_env(OR_CRED_VAR, made["id"])
    return {"id": made["id"], "name": OR_CRED_NAME}, "made"


def http(node_id, name, pos, url, cred_type, cred):
    return {"id": node_id, "name": name, "type": "n8n-nodes-base.httpRequest", "typeVersion": 4.2, "position": pos,
            "parameters": {"method": "GET", "url": url, "authentication": "genericCredentialType",
                           "genericAuthType": cred_type, "options": {"timeout": 20000}},
            "credentials": {cred_type: cred},
            "retryOnFail": True, "maxTries": 3, "waitBetweenTries": 5000,
            # A failed read becomes an item with `error`, which "Decide what to tell" reports.
            "onError": "continueRegularOutput", "alwaysOutputData": True}


def mail(node_id, pos, e, smtp):
    return {"id": node_id, "name": "Email the alert", "type": "n8n-nodes-base.emailSend", "typeVersion": 2.1,
            "position": pos, "retryOnFail": True, "maxTries": 3, "waitBetweenTries": 5000,
            "parameters": {"fromEmail": BREVO["MAILER_SENDER_EMAIL"], "toEmail": e["ALERT_EMAIL"].strip(),
                           "subject": "={{ $json.subject }}", "emailFormat": "text", "text": "={{ $json.text }}",
                           "options": {"appendAttribution": False}},
            "credentials": {"smtp": smtp}}


def watch(e, pid, or_c, alert_id):
    smtp = {"id": e["N8N_BREVO_SMTP_CRED_ID"].strip(), "name": SMTP_CRED_NAME}
    meta = {"id": e["HOMIES_N8N_CRED_TYPING"].strip(), "name": TYPING_CRED_NAME}
    cw_id = e.get("N8N_CHATWOOT_ADMIN_CRED_ID", "").strip() or CW_ADMIN_CRED[0]
    cw = {"id": cw_id, "name": CW_ADMIN_CRED[1]}
    base = e["CHATWOOT_URL"].strip().rstrip("/")
    cfg = {"chatwootHost": urllib.parse.urlparse(base).netloc, "appId": e["HOMIES_APP_ID"].strip(),
           "waitMinutes": WAIT_MINUTES, "remindHours": REMIND_HOURS, "lowBalance": LOW_BALANCE}
    # Every inbox (WhatsApp and Voice), every page. Last of the reads: a node after it would run once a page.
    handovers = http("handovers", "Read the open hand-overs", [1200, 0],
                     "%s/api/v1/accounts/%s/conversations" % (base, CW_ACCOUNT), "httpHeaderAuth", cw)
    handovers["parameters"].update({
        "sendQuery": True,
        # 6 Dec: the handover label's Hebrew name (labelHe('handover') in n8n_handover_rules.js).
        "queryParameters": {"parameters": [{"name": "status", "value": "open"},
                                           {"name": "labels[]", "value": "הועבר-לנציג"}]}})
    handovers["parameters"]["options"].update(EVERY_PAGE)
    nodes = [
        {"id": "why", "name": "Why this exists", "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
         "position": [0, -300], "parameters": {"height": 240, "width": 1900, "content":
             "## Emails when the WhatsApp bot stops working\n"
             "27-29 Nov Meta refused every reply from 077 (a payment problem) and nobody knew. Every 5 minutes this "
             "reads 077 at Meta, which apps get its messages, Chatwoot's latest chats, the AI account's balance "
             "and the open hand-overs (3 Dec: one still unpaged 10 minutes into office hours means the minute "
             "ticker is broken again), and emails when something is wrong: once when it starts, every 3 hours "
             "while it lasts, and 'all clear' when it ends. A failed read is reported too, so the run itself stays "
             "green. Built by scripts/n8n_bot_health.py, so edit there (feature 25)."}},
        {"id": "every5", "name": "Every 5 minutes", "type": "n8n-nodes-base.scheduleTrigger", "typeVersion": 1.2,
         "position": [0, 0], "parameters": {"rule": {"interval": [{"field": "minutes", "minutesInterval": 5}]}}},
        http("meta", "Ask Meta about 077", [240, 0],
             GRAPH + pid + "?fields=status,platform_type,quality_rating,health_status,webhook_configuration",
             "httpHeaderAuth", meta),
        http("apps", "Ask Meta which apps get the messages", [480, 0],
             GRAPH + e["HOMIES_WHATSAPP_WABA_ID"].strip() + "/subscribed_apps", "httpHeaderAuth", meta),
        http("chats", "Read the latest chats", [720, 0],
             "%s/api/v1/accounts/%s/conversations?inbox_id=%s&status=all&sort_by=last_activity_at_desc"
             % (base, CW_ACCOUNT, CW_INBOX), "httpHeaderAuth", cw),
        http("ai", "Read the AI account balance", [960, 0], "https://openrouter.ai/api/v1/credits",
             "httpHeaderAuth", or_c),
        handovers,
        # The rules first: section 5 calls their neverPaged() and conversationsIn().
        {"id": "decide", "name": "Decide what to tell", "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [1440, 0], "parameters": {"jsCode": handover_rules() + "\n\n"
                                               + DECIDE_JS.replace("__CFG__", json.dumps(cfg))}},
        mail("mail", [1680, 0], e, smtp),
    ]
    link = lambda name: [{"node": name, "type": "main", "index": 0}]  # noqa: E731
    order = ["Every 5 minutes", "Ask Meta about 077", "Ask Meta which apps get the messages", "Read the latest chats",
             "Read the AI account balance", "Read the open hand-overs", "Decide what to tell", "Email the alert"]
    settings = {"executionOrder": "v1", "timezone": "Asia/Jerusalem"}
    if alert_id:
        settings["errorWorkflow"] = alert_id
    return {"name": WATCH, "nodes": nodes, "settings": settings,
            "connections": {a: {"main": [link(b)]} for a, b in zip(order, order[1:])}}


def alert(e):
    smtp = {"id": e["N8N_BREVO_SMTP_CRED_ID"].strip(), "name": SMTP_CRED_NAME}
    nodes = [
        {"id": "why", "name": "Why this exists", "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
         "position": [0, -300], "parameters": {"height": 240, "width": 700, "content":
             "## Emails when the bot crashes\n"
             "The live WhatsApp bot and the health watch name this as their error workflow, so a run that stops "
             "on an error lands here and becomes one email (at most one per failing step every 30 minutes). Built "
             "by scripts/n8n_bot_health.py (feature 25)."}},
        {"id": "trigger", "name": "When a workflow fails", "type": "n8n-nodes-base.errorTrigger", "typeVersion": 1,
         "position": [0, 0], "parameters": {}},
        {"id": "write", "name": "Write the alert", "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [240, 0], "parameters": {"jsCode": ALERT_JS}},
        mail("mail", [480, 0], e, smtp),
    ]
    link = lambda name: [{"node": name, "type": "main", "index": 0}]  # noqa: E731
    return {"name": ALERT, "nodes": nodes, "settings": {"executionOrder": "v1", "timezone": "Asia/Jerusalem"},
            "connections": {"When a workflow fails": {"main": [link("Write the alert")]},
                            "Write the alert": {"main": [link("Email the alert")]}}}


def find(name):
    for w in W.api("GET", "/api/v1/workflows?limit=250").get("data", []):
        if w["name"] == name:
            return w
    return None


def push(wf, existing):
    body = {"name": wf["name"], "nodes": wf["nodes"], "connections": wf["connections"], "settings": wf["settings"]}
    if existing:
        W.api("PUT", "/api/v1/workflows/%s" % existing["id"], body)
        return existing["id"], "updated"
    return W.api("POST", "/api/v1/workflows", body)["id"], "created"


def main():
    e = env()
    if "--open" in sys.argv:
        w = find(WATCH)
        if not w:
            sys.exit("The watch is not there yet: --apply first.")
        store = (W.api("GET", "/api/v1/workflows/%s" % w["id"]).get("staticData") or {}).get("global") or {}
        print(json.dumps(store, ensure_ascii=False, indent=1))
        return
    if "--hook-bot" in sys.argv:
        a = find(ALERT)
        if not a or not a.get("active"):
            sys.exit("The alert workflow is not active yet: --apply, then --activate.")
        bot = W.api("GET", "/api/v1/workflows/%s" % BOT_ID)
        settings = dict(bot.get("settings") or {})
        print("bot      : %s (active=%s), error workflow now %s" % (bot["name"], bot.get("active"), settings.get("errorWorkflow") or "none"))
        if settings.get("errorWorkflow") == a["id"]:
            print("Nothing to do.")
            return
        settings["errorWorkflow"] = a["id"]
        if "--dump" in sys.argv:
            path = sys.argv[sys.argv.index("--dump") + 1]
            json.dump(dict(bot, settings=settings), open(path, "w", encoding="utf-8"), ensure_ascii=False)
            print("dumped   : %s (run check_whatsapp_rules.py --candidate on it)" % path)
            return
        W.api("PUT", "/api/v1/workflows/%s" % BOT_ID, {"name": bot["name"], "nodes": bot["nodes"],
                                                     "connections": bot["connections"], "settings": settings})
        back = W.api("GET", "/api/v1/workflows/%s" % BOT_ID)
        print("bot      : error workflow %s, active=%s, %d nodes" % (back["settings"].get("errorWorkflow"), back.get("active"), len(back["nodes"])))
        return

    apply = "--apply" in sys.argv
    pid = phone_id(e)
    or_c, how = or_cred(e, apply)
    a_wf = alert(e)
    w_wf = watch(e, pid, or_c, None)
    for wf in (a_wf, w_wf):
        try:
            check(wf["nodes"], wf["name"])
        except LayoutError as ex:
            sys.exit("\n%s\n" % ex)
    a_old, w_old = find(ALERT), find(WATCH)
    print("077 id     : …%s" % pid[-4:])
    print("credential : %s %r" % (how, OR_CRED_NAME))
    print("alert      : %s | %s" % (", ".join(n["name"] for n in a_wf["nodes"][1:]), "update %s" % a_old["id"] if a_old else "create"))
    print("watch      : %s | %s" % (", ".join(n["name"] for n in w_wf["nodes"][1:]), "update %s" % w_old["id"] if w_old else "create"))
    print("emails to  : the ALERT_EMAIL address in .env")

    if "--activate" in sys.argv:
        if not (a_old and w_old):
            sys.exit("Nothing to activate: --apply first.")
        for w in (a_old, w_old):
            if not w.get("active"):
                W.api("POST", "/api/v1/workflows/%s/activate" % w["id"])
            print("active     : %s" % w["name"])
        old = find(OLD_WATCH)
        if old and old.get("active"):
            W.api("POST", "/api/v1/workflows/%s/deactivate" % old["id"])
            print("switched off: %s (it watched the retired test number)" % OLD_WATCH)
        return
    if not apply:
        print("\nDry run. Re-run with --apply to push (both left inactive).")
        return
    a_id, done = push(a_wf, a_old)
    print("\nalert %s %s" % (done, a_id))
    w_id, done = push(watch(e, pid, or_c, a_id), w_old)
    print("watch %s %s" % (done, w_id))
    print("Next: --activate (the watch emails once on its first run), then --hook-bot.")


if __name__ == "__main__":
    main()
