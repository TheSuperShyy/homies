# -*- coding: utf-8 -*-
"""Homies' three points of 9 Dec: the two ways to pay, a tenant moving out, and the team note's address.

    python scripts/n8n_sandbox.py --apply --with n8n_whatsapp_payways --fresh-memory
                                                          # into the SANDBOX copies only (the bot and Hand to a person)
    python scripts/n8n_whatsapp_payways.py                # dry run against live
    python scripts/n8n_whatsapp_payways.py --doc          # write the prompt edits into prompt.md (at the live step)
    python scripts/n8n_whatsapp_payways.py --dump F       # dry run, plus the would-be live bot in F
    python scripts/n8n_whatsapp_payways.py --apply --owner-approved   # live, only after the owner approved
    python scripts/n8n_whatsapp_payways.py --restore      # put both live snapshots back

WHY. Homies via the owner, 9 Dec, on two chats (WORKLOG 2026-12-09):
  #186  "אפשר לשלם דמי וועד בית באמצעות ביט?". Michael handed her to collections (the 19 Nov rule: cheques, cash or
        any other way but a card go to a representative) and said goodbye, and a person answered an hour later that
        only a card or a bank transfer is possible. Homies: "כדאי שהבוט גם ידע לענות שדרכי התשלום האפשריות הן רק
        באמצעות כרטיס אשראי / העברה בנקאית לחשבון הבנק של ועד הבית (לא מקבלים ביט / פייבוקס וכו')". Its first note
        also said "כתובת: לא ידועה" for a number OXS has: the contact was newer than the hourly OXS run.
  #182  a tenant leaving at the end of the month asked for a no-debt confirmation. Michael never asked who moves
        in, and "how will it reach me?" got a reply cut down to "אבל…". Homies: the bot should ask for the new
        tenants' details (new owners or replacing renters) and pass the team a task to issue the confirmation. The
        night's 09:00 page had no "מה הדייר רוצה" line, and went to the management team though שירות וגבייה
        issued the confirmation.
The owner, on the four changes listed to him: "ok go fix all 4 in the sandbox".

WHAT CHANGES.
  1. Ways to pay (payways v1). The dues are paid only by credit card (the personal link) or by bank transfer to the
     committee's bank account. Bit, PayBox, cash, cheques or any other way: Michael says himself that it is not
     possible, names the two ways and asks which suits; no hand-over, no note. A bank transfer still goes to a
     representative from collections, who sends the account details. The prompt, get_payment_link and notify_team.
     `A word first?` (ackhold v3) holds the "checking it now" note for Bit and PayBox as it does for cheques and
     cash, and `Team note this turn?` (banknote v3) no longer makes a note from cheques or cash in the tenant's
     words, since they are no hand-over now.
  2. Moving out or selling, or a no-debt confirmation (moveout v1). Michael asks first, in one message, for the
     details of whoever moves in (new owners or renters: name, phone, the date they move in), then passes the
     request to a representative from collections with notify_team (reason move, department collections) with
     everything the tenant gave, and says the representative will send the confirmation here in this chat. A move
     with no department named goes to שירות וגבייה in Hand to a person too, which issues it.
  3. "How will I get it?": the request is with a representative from collections, who sends it here, never when,
     and nothing is passed on again. A fourth exception to the one-voice rule, beside the lift, the standing order,
     the bank transfer and the quote (approved by the owner's "fix all 4"). Send's recorded v3 keeps "I passed it
     to collections" when a move note was made this turn or a no-debt confirmation is in the words, and no longer
     for cheques, which are no hand-over now.
  4. The note's address. `Let the team know` sends the address the bot's own lookup of the number found (Who is
     writing?), and Hand to a person writes it when the contact has no OXS attributes yet (address v2). A WhatsApp
     hand-over's words are stamped too, so the 09:00 page says what the tenant wants (said v1). scripts/
     n8n_handover.py's DECIDE carries the same text (asserted below; scripts/check_handover_moveout.test.ts).
  Memory one epoch up on live; a new memory round in the sandbox.

NOT CHANGED: the phone agents (their twins are owed, chatbot first); debt-tools; the templates; OXS.

EVERY LIVE CHANGE HERE SHIPS THROUGH scripts/check_whatsapp_rules.py.
"""
import copy
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import n8n_whatsapp as W  # noqa: E402
import n8n_whatsapp_nopromise as NP  # noqa: E402
import n8n_handover as H  # noqa: E402
from n8n_whatsapp_ionly import WORKFLOW_ID, once, prompt_of, tools_of, snapshot, restore  # noqa: E402
from n8n_whatsapp_patch import layout_complaints  # noqa: E402
from n8n_sandbox import LIVE_HANDOVER  # noqa: E402

SNAPSHOT = os.path.join(W.ROOT, "local", "n8n-whatsapp-live-before-payways.json")
SNAPSHOT_HANDOVER = os.path.join(W.ROOT, "local", "n8n-handover-live-before-payways.json")
DOC = os.path.join(W.ROOT, "docs", "features", "11-whatsapp-bot", "prompt.md")
KEY_RE = re.compile(r"^=\{\{ \$json\.to \}\}-(\d+)$")

# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------
PAYWAYS = (
    "את דמי ועד הבית משלמים רק בשתי דרכים, וזאת החלטה של ההנהלה: בכרטיס אשראי, בקישור האישי, או בהעברה בנקאית "
    "לחשבון הבנק של ועד הבית. אי אפשר לשלם בביט, בפייבוקס, במזומן, בשיקים או בכל דרך אחרת: מי ששואל על אחת מהן "
    "שומע ממך בפשטות שזה לא אפשרי, ושאפשר לשלם בכרטיס אשראי או בהעברה בנקאית לחשבון הבנק של ועד הבית, ואתה שואל "
    "אותו מה מתאים לו. על זה אתה לא מעביר אותו לאף אחד ולא רושם כלום. את פרטי החשבון אין לך, ואתה לא ממציא אותם. "
    "מי שרוצה לשלם בהעברה בנקאית, או מבקש את פרטי החשבון, אתה מעביר לנציג מצוות הגבייה עם הכלי שרושם הערות "
    "במערכת, ואומר לו שהעברת אותו לנציג מצוות הגבייה שישלח לו כאן את פרטי החשבון, בלי מתי.")
MOVEOUT = (
    "דייר שעוזב את הדירה או מוכר אותה, וגם מי שמבקש אישור על היעדר חובות, הוא אחרת, וזאת החלטה של ההנהלה: כדי "
    "שיוציאו לו את האישור, אתה מבקש ממנו קודם, בהודעה אחת, את הפרטים של מי שנכנס לדירה במקומו, הבעלים החדשים או "
    "השוכרים שמחליפים אותו: השם, מספר הטלפון והתאריך שבו הם נכנסים. מה שכבר סיפר אתה לא שואל שוב, ומה שאין לו או "
    "שהוא לא רוצה למסור אתה לא מבקש שוב. כשהוא עונה, גם אם לא על הכול, אתה מעביר את הבקשה לנציג מצוות הגבייה עם "
    "הכלי שרושם הערות במערכת, עם כל מה שסיפר, ואומר לו באותה הודעה, במילים שלך, שהעברת את הבקשה לנציג מצוות "
    "הגבייה, שישלח לו את האישור כאן בצ'אט, בלי מתי. ומי ששואל אחר כך איך או מתי האישור יגיע שומע ממך שהבקשה אצל "
    "נציג מצוות הגבייה, שישלח לו את האישור כאן בצ'אט, בלי מתי, ואתה לא מעביר אותה שוב.")
MARK = "את דמי ועד הבית משלמים רק בשתי דרכים"

PROMPT_EDITS = (
    # The one-voice exceptions (29 Oct, ce596f4e9f9a on 10 Nov): the payment that is no card is now the bank transfer,
    # and the no-debt confirmation joins them.
    ("רק במעלית, בהוראת קבע, בתשלום שלא בכרטיס אשראי ובהצעת מחיר זה אחרת, כמו שכתוב בהמשך.",
     "רק במעלית, בהוראת קבע, בהעברה בנקאית, באישור על היעדר חובות ובהצעת מחיר זה אחרת, כמו שכתוב בהמשך."),
    # 19 Nov (Yariv): the link is for a card and no other way is offered. Still so, of his own accord: asked about
    # another way, he names the two below.
    ("כשאתה שולח אותו אתה אומר שהוא לתשלום בכרטיס אשראי, ודרך תשלום אחרת אתה לא מציע ולא מונה.",
     "כשאתה שולח אותו אתה אומר שהוא לתשלום בכרטיס אשראי, ודרך תשלום אחרת אתה לא מציע ולא מונה מעצמך."),
    # 19 Nov's hand-over of every other way, whole, becomes the two ways (Homies, 9 Dec, #186).
    ("תשלום שלא בכרטיס אשראי הוא עניין של צוות הגבייה, ורק מי שמבקש בעצמו לשלם אחרת עובר אליו. את פרטי החשבון אין "
     "לך, ואתה לא ממציא אותם. מי שרוצה לשלם בהעברה בנקאית, או מבקש את פרטי החשבון, אתה מעביר לנציג מצוות הגבייה עם "
     "הכלי שרושם הערות במערכת, ואומר לו שהעברת אותו לנציג מצוות הגבייה שישלח לו כאן את פרטי החשבון, בלי מתי. וכך גם "
     "מי שרוצה לשלם בשיקים, במזומן או בכל דרך אחרת שהיא לא כרטיס אשראי: אתה מעביר אותו לנציג מצוות הגבייה עם אותו "
     "כלי, ואומר לו שהעברת אותו לנציג מצוות הגבייה שיכתוב לו כאן לגבי זה, בלי מתי.",
     PAYWAYS),
    # Moving out leaves the list of requests recorded first and asked about after: it is asked about first (#182).
    ("מסמך שצריך, כניסה לדירה ויציאה ממנה, חוזה,",
     "מסמך שצריך, כניסה לדירה, חוזה,"),
    ("אתה גם לא שואל את הדייר אם לרשום: בקשה שמעבר לך נרשמת, ואז מספרים לו. ",
     "אתה גם לא שואל את הדייר אם לרשום: בקשה שמעבר לך נרשמת, ואז מספרים לו. " + MOVEOUT + " "),
    # The list of what his tools do, and the facts line of what is recorded: the same two, so no older line still
    # hands every way but a card to collections, or records a move-out with no question first.
    ("מעביר לנציג מצוות הגבייה מי שרוצה לשלם שלא בכרטיס אשראי,",
     "מעביר לנציג מצוות הגבייה מי שרוצה לשלם בהעברה בנקאית ומי שצריך אישור על היעדר חובות,"),
    ("מסמכים, כניסה לדירה ויציאה ממנה והחלפת דיירים, חוזים.",
     "מסמכים, כניסה לדירה והחלפת דיירים, חוזים."),
    # The facts line.
    ("- **תשלום:** עד ה־10 בכל חודש, בכרטיס אשראי, בקישור האישי. העברה בנקאית, הוראת קבע מהבנק או שיקים מסדירים רק "
     "עם נציג מצוות הגבייה, ורק למי שמבקש.",
     "- **תשלום:** עד ה־10 בכל חודש, ורק בשתי דרכים: בכרטיס אשראי, בקישור האישי, או בהעברה בנקאית לחשבון הבנק של "
     "ועד הבית, שאת הפרטים שלו שולח נציג מצוות הגבייה למי שמבקש. לא בביט, לא בפייבוקס, לא במזומן ולא בשיקים. הוראת "
     "קבע מהבנק מסדירים רק עם נציג מצוות הגבייה, ורק למי שמבקש."),
)


def edit_prompt(text):
    for old, new in PROMPT_EDITS:
        text = once(text, old, new)
    return text


# ---------------------------------------------------------------------------
# The tools: (node, field, old, new). jsonBody holds $fromAI's parameter docs, inside double quotes: no " in them.
# ---------------------------------------------------------------------------
MOVE_NOTE = (
    "A tenant moving out or selling, or asking for a no-debt confirmation (אישור על היעדר חובות), is another note the "
    "resident hears about. Before calling, ask them once, in one message, for the details of whoever moves in instead "
    "of them, the new owners or the renters replacing them: name, phone number and the date they move in; never ask "
    "again what they told you or what they do not have. Once they answer, even in part, call this once: reason move, "
    "department collections, and in the description, in Hebrew, that they need a no-debt confirmation, with every "
    "detail they gave, the new people's names, phone and date included. Then tell them in the same message, in your "
    "own words, that you have passed the request to a representative from the collections team, who will send them "
    "the confirmation here in this chat: never when. Asked later how or when it will come, there is no new call and "
    "no new hand-over sentence: say that the request is with a representative from collections, who will send it "
    "here in this chat, never when.\n")
TOOL_EDITS = (
    ("get_payment_link", "toolDescription",
     "The link is paid by credit card only, and it is the one way to pay you offer: when you send it, say it is for "
     "paying by credit card, and never offer or list another way. Another way is not this, and only when the "
     "resident asks for it himself: a bank transfer or the account details go to collections with notify_team "
     "(reason bank_transfer); cheques, cash or any other way but a card go to collections with notify_team (reason "
     "payment); a standing order from their bank account is request_standing_order's.",
     "The link is paid by credit card only, and it is the way to pay you offer: when you send it, say it is for "
     "paying by credit card, and never offer or list another way of your own accord. The only other way to pay is a "
     "bank transfer to the committee's bank account, and only when the resident asks for it himself: a bank transfer "
     "or the account details go to collections with notify_team (reason bank_transfer). Bit, PayBox, cash, cheques "
     "or any other way are not possible: a resident who asks about one hears so from you, that they can pay by "
     "credit card or by bank transfer to the committee's bank account, and which of the two suits them; no note, and "
     "no link until they choose the card. A standing order from their bank account is request_standing_order's."),
    ("notify_team", "toolDescription",
     "a document they need (invoice, receipt, confirmation), moving in or out or a change of tenant, a contract,",
     "a document they need (invoice, receipt, confirmation), moving in or a change of tenant (someone moving out or "
     "selling is asked first, below), a contract,"),
    ("notify_team", "toolDescription",
     "A payment by anything but a credit card is a note the resident hears about, and only when they ask to pay that "
     "way themselves.",
     "A bank transfer is a note the resident hears about, and only when they ask to pay that way themselves."),
    ("notify_team", "toolDescription",
     "The same for a resident who wants to pay by cheques, in cash or any other way but a credit card: reason "
     "payment, department collections, with the way they named; tell them you have passed them to a representative "
     "from the collections team, who will write to them here about it, never when. Every time they ask to pay by "
     "transfer, for the account details or another way but a card, call this again,",
     "Bit, PayBox, cash, cheques or any other way but a credit card or a bank transfer are not possible, and are no "
     "note: tell them so yourself, that they can pay by credit card or by bank transfer to the committee's bank "
     "account, and ask which suits them. Every time they ask to pay by transfer or for the account details, call "
     "this again,"),
    ("notify_team", "toolDescription",
     "A price quote is the other note the resident hears about.",
     MOVE_NOTE + "A price quote is another note the resident hears about."),
    ("notify_team", "toolDescription",
     "Apart from a payment that is not by credit card and a price quote, nobody else is in it:",
     "Apart from a bank transfer, a no-debt confirmation and a price quote, nobody else is in it:"),
    ("notify_team", "jsonBody",
     "billing = a disputed charge or a document they need;",
     "billing = a disputed charge or a document they need, but not a no-debt confirmation (move);"),
    ("notify_team", "jsonBody",
     "move = moving in or out, a change of tenant;",
     "move = moving in or out, selling, a change of tenant, a no-debt confirmation;"),
    ("notify_team", "jsonBody",
     "collections = money, payments, receipts, debt;",
     "collections = money, payments, receipts, debt, a no-debt confirmation for a tenant moving out or selling;"),
    ("notify_team", "jsonBody",
     "management = complaints, contracts, quotes, moving, the committee;",
     "management = complaints, contracts, quotes, the committee;"),
)
for _node, _field, _old, _new in TOOL_EDITS:
    if _field == "jsonBody":
        assert '"' not in _new and "}}" not in _new, _new

# ---------------------------------------------------------------------------
# The code: (node, where, old, new)
# ---------------------------------------------------------------------------
CODE_EDITS = (
    # Send, recorded v3: "I passed it to collections" stays when a no-debt confirmation is in the words, the reply's,
    # the last messages' or this turn's note's (the move-out hand-over, and the later "how will it come?"); no longer
    # for cheques, which are no hand-over now. Not for every move note: #140's move-in "passed it to management" (a
    # case since 3 Dec) is still cut.
    ("Send", "jsonBody", "const rcv = 'recorded v2'", "const rcv = 'recorded v3'"),
    ("Send", "jsonBody",
     "const passOk = handed || /הצע(?:ת|ות|ה)|העברה בנקאית|העברה לבנק|(?:^|[^א-ת])(?:ב|ו|וב)?(?:שיקים|שיק|צ['׳]קים|צ['׳]ק)"
     "(?=[^א-ת]|$)/.test(s + ' ' + String($json.output || '') + ' ' + ctx);",
     "const passOk = handed || /הצע(?:ת|ות|ה)|העברה בנקאית|העברה לבנק|(?:היעדר|העדר) חובות/.test(s + ' ' + "
     "String($json.output || '') + ' ' + ctx + ' ' + steps.map(x => JSON.stringify((((x || { }).action || { }).toolInput) "
     "|| '')).join(' '));"),
    # Team note this turn?, banknote v3: cheques or cash with collections in the reply made a note; they are no
    # hand-over now, so only a bank transfer does.
    ("Team note this turn?", "teamnote",
     "const btv = 'banknote v2'; try { const said = String($('Sort').first().json.in_text || $('Sort').first().json.text "
     "|| ''); return (/העברה בנקאית|בהעברה|פרטי (ה)?חשבון|מספר (ה)?חשבון|לחשבון (ה)?בנק/.test(said) || /(^|[^א-ת])[ובהלש]?"
     "[ובהלש]?(צ['׳]?ק|שיק)(ים)?(?![א-ת])|המחא|מזומן/.test(said)) && /גבייה/.test(String($json.output || ''));",
     "const btv = 'banknote v3'; try { const said = String($('Sort').first().json.in_text || $('Sort').first().json.text "
     "|| ''); return /העברה בנקאית|בהעברה|פרטי (ה)?חשבון|מספר (ה)?חשבון|לחשבון (ה)?בנק/.test(said) && "
     "/גבייה/.test(String($json.output || ''));"),
    # A word first?, ackhold v3: Bit and PayBox hold the "checking it now" note, as cheques and cash do: the answer
    # is that they are not possible, not a link.
    ("A word first?", "word",
     "const ahv = 'ackhold v2'; return !/העברה בנקאית|בהעברה|פרטי (ה)?חשבון|מספר (ה)?חשבון|לחשבון (ה)?בנק/.test(said) && "
     "!/(^|[^א-ת])[ובהלש]?[ובהלש]?(צ['׳]?ק|שיק)(ים)?(?![א-ת])|המחא|מזומן/.test(said);",
     "const ahv = 'ackhold v3'; return !/העברה בנקאית|בהעברה|פרטי (ה)?חשבון|מספר (ה)?חשבון|לחשבון (ה)?בנק/.test(said) && "
     "!/(^|[^א-ת])[ובהלש]?[ובהלש]?(צ['׳]?ק|שיק)(ים)?(?![א-ת])|המחא|מזומן/.test(said) && "
     "!/(^|[^א-ת])[ובהלש]?(ביט|פייבוקס|פיי בוקס)(?![א-ת])|paybox|(^|[^a-z])bit(?![a-z])/i.test(said);"),
)
for _node, _where, _old, _new in CODE_EDITS:
    assert "}}" not in _new, _new

# Let the team know, address v2: what Who is writing? found for the number, building and flat, every flat of it.
ADDRESS = ("={{ (() => { const adv = 'address v2'; try { const rows = $('Who is writing?').all().map((i) => (i && i.json) "
           "|| {}).filter((r) => r.building); return rows.map((r) => String(r.building).trim() + (String(r.unit || '')"
           ".trim() ? ', דירה ' + String(r.unit).trim() : '')).join('; '); } catch (e) { return ''; } })() }}")
ADDRESS_FIELD = {"id": "address", "displayName": "address", "required": False, "defaultMatch": False,
                 "display": True, "canBeUsedToMatch": True, "type": "string"}

CHANGED = ["Answer the resident", "notify_team", "get_payment_link", "Send", "Team note this turn?", "A word first?",
           "Let the team know"]


def condition(node, cid):
    conds = node["parameters"]["conditions"]["conditions"]
    hits = [c for c in conds if c.get("id") == cid]
    if len(hits) != 1:
        sys.exit("REFUSING: %s has %d conditions with id %r. Read it first." % (node["name"], len(hits), cid))
    return hits[0]


def payways(wf):
    """The workflow (live, or a sandbox copy of it) with the four changes. Not memory."""
    out = copy.deepcopy(wf)
    by = {n["name"]: n for n in out["nodes"]}
    opts = by["Answer the resident"]["parameters"]["options"]
    if MARK in opts["systemMessage"]:
        assert "address" in by["Let the team know"]["parameters"]["workflowInputs"]["value"], \
            "the prompt has the two ways but the team note has no address"
        return out
    opts["systemMessage"] = edit_prompt(opts["systemMessage"])
    for node, field, old, new in TOOL_EDITS:
        p = by[node]["parameters"]
        p[field] = once(p[field], old, new)
    for node, where, old, new in CODE_EDITS:
        if where == "jsonBody":
            p = by[node]["parameters"]
            p["jsonBody"] = once(p["jsonBody"], old, new)
        else:
            c = condition(by[node], where)
            c["leftValue"] = once(c["leftValue"], old, new)
    wi = by["Let the team know"]["parameters"]["workflowInputs"]
    assert "address" not in wi["value"] and not any(f["id"] == "address" for f in wi["schema"]), \
        "Let the team know already has an address"
    wi["value"]["address"] = ADDRESS
    wi["schema"].append(dict(ADDRESS_FIELD))
    return out


def sandbox(bot):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_payways: the same change, on the SANDBOX bot copy."""
    return payways(bot)


# ---------------------------------------------------------------------------
# Hand to a person: "Decide the routing" (moveout v1, address v2, said v1)
# ---------------------------------------------------------------------------
DECIDE = "Decide the routing"
HANDOVER_EDITS = (
    ("// still override `department` by judgment.\n"
     "const DEPT_BY_REASON = { payment: 'collections', billing: 'collections', bank_transfer: 'collections',\n"
     "                         move: 'management', contract: 'management', quote: 'management',\n",
     "// still override `department` by judgment.\n"
     "// moveout v1 (9 Dec 2026, Homies on chat #182): a tenant moving out or selling needs a no-debt confirmation, and\n"
     "// שירות וגבייה issues it (debts and payments are its own description; #182 was answered from it), so a move goes\n"
     "// there.\n"
     "const DEPT_BY_REASON = { payment: 'collections', billing: 'collections', bank_transfer: 'collections',\n"
     "                         move: 'collections', contract: 'management', quote: 'management',\n"),
    ("    const home = [String(oxs.oxs_building || '').trim(), unit ? 'דירה ' + unit : ''].filter(Boolean).join(', ');\n",
     "    // address v2 (9 Dec 2026, chat #186's first note said \"לא ידועה\" for a number OXS has): a contact newer than the\n"
     "    // hourly run has no OXS attributes yet, so the bot sends what its own lookup of the number found (`address`,\n"
     "    // from Who is writing?), and the 09:00 page reads it back from the stamp.\n"
     "    const home = [String(oxs.oxs_building || '').trim(), unit ? 'דירה ' + unit : ''].filter(Boolean).join(', ')\n"
     "               || String(inp.address || ca.handover_address || '').trim();\n"),
    ("  // A phone call's words: given on `new`, read back from the stamp at the 09:00 page.\n"
     "  const said = String(inp.description || (phoneCall ? ca.handover_said || '' : '')).trim();\n"
     "  if (said) lines.push((urgent ? 'מה קרה: ' : 'מה הדייר רוצה: ') + said.slice(0, 500));\n",
     "  // A phone call's words: given on `new`, read back from the stamp at the 09:00 page.\n"
     "  // said v1 (9 Dec 2026, chat #182: the 09:00 page had no \"מה הדייר רוצה\", so the new owners' details asked for were\n"
     "  // not in it): a WhatsApp hand-over's words are stamped and read back too, every matter of the window's. A voice\n"
     "  // note's words are its own chat's messages.\n"
     "  const said = String(inp.description || (!voice ? ca.handover_said || '' : '')).trim();\n"
     "  if (said) lines.push((urgent ? 'מה קרה: ' : 'מה הדייר רוצה: ') + said.slice(0, 1000));\n"),
    ("const iso = now.toISO();\n"
     "let change;\n"
     "if (addition) {\n"
     "  // More of a matter moves nothing: when it started, when it was paged, the\n"
     "  // ladder. Only its words are remembered.\n"
     "  change = { handover_notes: notes.join(',') };\n",
     "const iso = now.toISO();\n"
     "// said v1: the words the 09:00 page shows. A hand-over still waiting keeps its earlier words, so a second matter or\n"
     "// more of the same one in the night adds to them rather than replacing them.\n"
     "const keptSaid = fresh && labels.includes('handover') ? String(ca.handover_said || '').trim() : '';\n"
     "const saidAll = voice ? '' : (keptSaid && desc && !keptSaid.includes(desc) ? keptSaid + ' / ' + desc\n"
     "                                                                            : desc || keptSaid).slice(-1000);\n"
     "let change;\n"
     "if (addition) {\n"
     "  // More of a matter moves nothing: when it started, when it was paged, the\n"
     "  // ladder. Only its words are remembered.\n"
     "  change = { handover_notes: notes.join(','), handover_said: saidAll };\n"),
    ("             handover_said: phoneCall ? desc.slice(0, 500) : '', handover_address: phoneCall ? where : '' };\n",
     "             handover_said: saidAll,\n"
     "             handover_address: phoneCall ? where : voice ? '' : String(inp.address || '').trim() };\n"),
)
HANDOVER_MARK = "said v1 (9 Dec 2026"
# The repo's DECIDE and these edits are one text: a rebuild from scripts/n8n_handover.py keeps the change.
for _old, _new in HANDOVER_EDITS:
    assert H.DECIDE.count(_new) == 1 and H.DECIDE.count(_old) == 0, \
        "scripts/n8n_handover.py's DECIDE does not carry this edit as written here: %r" % _new[:80]


def edit_decide(code):
    if HANDOVER_MARK in code:
        return code
    for old, new in HANDOVER_EDITS:
        code = once(code, old, new)
    return code


def handover(wf):
    """Hand to a person (live, or the sandbox copy) with the three changes in "Decide the routing". Nothing else."""
    out = copy.deepcopy(wf)
    node = {n["name"]: n for n in out["nodes"]}[DECIDE]
    node["parameters"]["jsCode"] = edit_decide(node["parameters"]["jsCode"])
    trigger = {n["name"]: n for n in out["nodes"]}["When handed a conversation"]
    names = [v["name"] for v in trigger["parameters"]["workflowInputs"]["values"]]
    assert "address" in names, "Hand to a person takes no address input: %s" % names
    return out


def sandbox_handover(wf):
    """For scripts/n8n_sandbox.py --with ...,n8n_whatsapp_payways: the same change, on the SANDBOX Hand to a person."""
    return handover(wf)


# ---------------------------------------------------------------------------
def doc():
    """Write the prompt edits into prompt.md, inside the System prompt section only (at the live step)."""
    raw = io.open(DOC, encoding="utf-8", newline="").read()
    head, sep, fence = raw.partition("## System prompt")
    if not sep:
        sys.exit("REFUSING: no '## System prompt' heading in prompt.md.")
    if MARK in fence:
        print("prompt.md already carries the edits.")
        return
    io.open(DOC, "w", encoding="utf-8", newline="").write(head + sep + edit_prompt(fence))
    print("prompt.md: %d edits in the System prompt section." % len(PROMPT_EDITS))


def restore_both():
    restore(SNAPSHOT)
    snap = json.load(open(SNAPSHOT_HANDOVER, encoding="utf-8"))
    W.api("PUT", "/api/v1/workflows/%s" % snap["id"], {"name": snap["name"], "nodes": snap["nodes"],
                                                       "connections": snap["connections"],
                                                       "settings": snap.get("settings", {})})
    print("restored %s from %s" % (snap["id"], SNAPSHOT_HANDOVER))


def changed_nodes(new, old):
    ob = {n["name"]: n for n in old["nodes"]}
    return sorted(n["name"] for n in new["nodes"] if n["name"] in ob and n != ob[n["name"]])


def main():
    if "--restore" in sys.argv:
        return restore_both()
    if "--doc" in sys.argv:
        return doc()
    apply = "--apply" in sys.argv
    if apply and "--owner-approved" not in sys.argv:
        sys.exit("REFUSING: this reaches live only after the owner approves the sandbox run (29 Nov: sandbox "
                 "first). Test it with scripts/n8n_sandbox.py --apply --with n8n_whatsapp_payways first.")
    live = W.api("GET", "/api/v1/workflows/%s" % WORKFLOW_ID)
    by = {n["name"]: n for n in live["nodes"]}
    key = by["Conversation so far"]["parameters"].get("sessionKey") or ""
    m = KEY_RE.match(key)
    if not m:
        sys.exit("REFUSING: the memory key %r is not the epoch form. Read live first." % key)
    hlive = W.api("GET", "/api/v1/workflows/%s" % LIVE_HANDOVER)
    hcode = {n["name"]: n for n in hlive["nodes"]}[DECIDE]["parameters"]["jsCode"]
    if MARK in prompt_of(live) and HANDOVER_MARK in hcode:
        print("Nothing to do. Live already carries the two ways to pay and the move-out, epoch %s." % m.group(1))
        return
    epoch = int(m.group(1)) + 1
    new_key = "={{ $json.to }}-%d" % epoch

    new = payways(live)
    nb = {n["name"]: n for n in new["nodes"]}
    changed = changed_nodes(new, live)
    if changed != sorted(CHANGED) or len(new["nodes"]) != len(live["nodes"]):
        sys.exit("REFUSING: unexpected nodes would change: %s" % changed)
    if new["connections"] != live["connections"]:
        sys.exit("REFUSING: the wires would change.")
    worse = sorted(layout_complaints(new["nodes"]) - layout_complaints(live["nodes"]))
    if worse:
        sys.exit("REFUSING:\n  " + "\n  ".join(worse))
    hnew = handover(hlive)
    if changed_nodes(hnew, hlive) != [DECIDE]:
        sys.exit("REFUSING: unexpected nodes would change in Hand to a person: %s" % changed_nodes(hnew, hlive))
    if W.MEMORY_EPOCH != epoch:
        print("note     : n8n_whatsapp.MEMORY_EPOCH is %d; the live step moves it to %d with the new fingerprints."
              % (W.MEMORY_EPOCH, epoch))
        if apply:
            sys.exit("REFUSING: move the repo's epoch first.")
    elif prompt_of(new) != W.system_prompt():
        sys.exit("REFUSING: the would-be prompt is not docs/features/11-whatsapp-bot/prompt.md's. Run --doc first.")
    else:
        W.check_memory_epoch(prompt=prompt_of(new), tools=tools_of(new))
    nb["Conversation so far"]["parameters"]["sessionKey"] = new_key
    hnc = {n["name"]: n for n in hnew["nodes"]}[DECIDE]["parameters"]["jsCode"]
    print("workflow : %s  (%s, active=%s)" % (live["name"], live["id"], live.get("active")))
    print("prompt   : %s -> %s (%d -> %d characters)" % (W.epoch_hash(prompt_of(live)), W.epoch_hash(prompt_of(new)),
                                                        len(prompt_of(live)), len(prompt_of(new))))
    print("tools    : %s -> %s" % (W.epoch_hash(tools_of(live)), W.epoch_hash(tools_of(new))))
    print("memory   : %s -> %s (every buffer starts fresh)" % (key, new_key))
    print("changed  : %s" % ", ".join(changed + ["Conversation so far"]))
    print("handover : %s (%s): %s %d -> %d characters" % (hlive["name"], hlive["id"], DECIDE, len(hcode), len(hnc)))
    if "--dump" in sys.argv:
        path = sys.argv[sys.argv.index("--dump") + 1]
        NP.dump(new["nodes"], new["connections"], path)
        print("dumped   : %s (the would-be bot, secret replaced)" % path)
    if not apply:
        print("\nDry run. The live step is --doc, the epoch and pins, then --apply --owner-approved, after the "
              "sandbox run.")
        return

    # Hand to a person first: it already takes `address`, and reads the new stamp only when it is there.
    if not os.path.exists(SNAPSHOT_HANDOVER):
        json.dump(hlive, open(SNAPSHOT_HANDOVER, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("snapshot : %s" % os.path.relpath(SNAPSHOT_HANDOVER, W.ROOT))
    if HANDOVER_MARK not in hcode:
        W.api("PUT", "/api/v1/workflows/%s" % hlive["id"], {"name": hlive["name"], "nodes": hnew["nodes"],
                                                            "connections": hlive["connections"],
                                                            "settings": hlive.get("settings", {})})
    hback = {n["name"]: n for n in W.api("GET", "/api/v1/workflows/%s" % hlive["id"])["nodes"]}[DECIDE]
    print("handover : %s" % ("as written" if hback["parameters"]["jsCode"] == hnc else "DIFFERS"))
    if snapshot(live, SNAPSHOT):
        print("snapshot : %s" % os.path.relpath(SNAPSHOT, W.ROOT))
    W.api("PUT", "/api/v1/workflows/%s" % live["id"], {
        "name": live["name"], "nodes": new["nodes"], "connections": new["connections"],
        "settings": live.get("settings", {})})
    back = W.api("GET", "/api/v1/workflows/%s" % live["id"])
    bb = {n["name"]: n for n in back["nodes"]}
    print("\nwritten  : %d nodes, active=%s" % (len(back["nodes"]), back.get("active")))
    for node in CHANGED + ["Conversation so far"]:
        print("  %s: %s" % (node, "as written" if node in bb and bb[node]["parameters"] == nb[node]["parameters"]
                            else "DIFFERS"))
    print("Re-run without --apply to confirm it reports nothing to do.")


if __name__ == "__main__":
    main()
