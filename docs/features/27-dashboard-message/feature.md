# Message a tenant from the dashboard

**Estimate:** 0.5d
**Depends on:** 13-dashboard, 12-chatwoot (the 077 inbox), 22-ci-cd (the function and the dashboard deploy from `main`)
**Status:** built 9 Dec; live with its pull request

## Purpose

Homies' office starts WhatsApp chats with tenants all day: reminders, payment demands, receipts. Doing it in
Chatwoot meant finding the number, adding a contact by hand and then sending a template ("It's cumbersome",
Yariv, 6 Dec, about 100 tenants a day). The chat shortcut (feature 26) did it from OXS's WhatsApp icon, and the
owner wants it in the Homies Voice dashboard instead (7 Dec: "no i want that in the voice agent dashboard").

## Behaviour

A **Tenants** page in the dashboard's menu (דיירים, `/tenants`), beside the Dialer and Calls:

1. **Search** the tenants OXS knows (the `residents` copy, refreshed from OXS every hour) by name, phone, building
   or flat. Each word narrows the list: `כהן הרצל` is a Cohen on a Herzl street, `בר כוכבא 23 2` is flat 2 of
   that building, and a phone matches in any form (`050-1234567`, `0501234567`, the last four digits). At most
   30 rows show, by building, then flat, then name.
2. **"שלח הודעה" (Message)** on a row opens Chatwoot in a new tab:
   - the tenant's current chat in the WhatsApp inbox: their newest chat that is not resolved, else their newest (where Chatwoot puts their next message);
   - with no chat, their contact page, where a new message offers 077's templates;
   - a tenant Chatwoot does not know is added first: the OXS name, the number in E.164 (no 0 after +972), linked
     to the WhatsApp inbox, with the contact panel's שם ב-OXS, בניין and דירה filled in.
3. A landline (02, 03, 04, 08, 09) has no button; its row says "קווי, בלי וואטסאפ".
4. **"שוכר או בעלים" (Renter or owner)** on each row (10 Dec; the owner: "ok show renter or owner on the tenants
   page of course"): שוכר, בעלים, or מנהל נכס for OXS's third kind of payer, as OXS lists the person in that flat.
   A dash when OXS gives none.

Nothing is sent to anybody from the dashboard. The person writes, or picks a template, in Chatwoot, as
themselves. Outside WhatsApp's 24 hours from the tenant's last message only a template can start a chat, and
Chatwoot offers only templates there.

## Interface

**`POST /tenants/chat`** (dashboard, `app/(app)/tenants/chat/route.ts`): a form field `id`, the tenant's row.
The tenant is read through the signed-in person's own session, then the system is asked which page to open,
and the tab is sent there (303). A failure comes back to `/tenants` with `e=` `notfound`, `number`, `chatwoot`
or `setup`, shown as a notice.

**`chat-open`** (debt-tools, `chatopen.ts`, with the tool secret; server side only):

| Field | Type | Notes |
|---|---|---|
| `type` | `"chat-open"` | in `message`, as `oxs-debts-phone` |
| `phone` | string | the tenant's number; any form, made E.164 |
| `name`, `building`, `unit` | string | from OXS; used only for a contact that does not exist yet |

Returns `{"ok": true, "url": "<Chatwoot page>", "kind": "conversation" | "contact", "created": bool}`, or
`{"ok": false, "error": "number" | "unavailable" | "chatwoot", "status"?: n}`. The dashboard sends the browser only
to a page under Homies' account in Chatwoot.

## Data

- Reads `residents` (id, name, phone, building, flat, role) through the staff member's session. The role is
  `payer_role` (migration 051): OXS's `payerType` on `/buildings/:id/tenants`, 1 renter, 2 owner, 3 manager,
  written every hour by `scripts/oxs_api_import.py`. A phone listed twice in OXS keeps its first row, so the
  role is always the one for the flat the row shows.
- Writes a Chatwoot contact when the tenant has none (admin token). Never a conversation, never a message.
- Nothing to OXS.

## Acceptance

1. A search for a name, a phone in any form, or a building and flat lists the right tenants.
2. "Message" on a tenant with a chat opens that chat in Chatwoot; with no chat, their contact page.
3. A tenant with no Chatwoot contact gets one, with the OXS name and the three panel fields, and its page opens.
4. A landline has no button. A failure shows a notice on the page; nothing opens outside Homies' Chatwoot.
5. Nothing is sent to the tenant.
6. Each row says renter, owner or property manager, the same as OXS has the person.

`node --test scripts/check_tenants.test.ts scripts/check_chatopen.test.ts scripts/check_sections.test.ts` holds
the rules in CI.

## Out of scope

- Writing or sending the message from the dashboard: Chatwoot already does it, with its template picker.
- Sending to many tenants at once (Chatwoot's campaigns do that).
- The document link for the payment-demand template: the chat shortcut's `/doc-link` stays where it is.
