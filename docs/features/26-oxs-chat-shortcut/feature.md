# The chat shortcut: from OXS to the tenant's chat in one click

**Estimate:** 1d
**Depends on:** 11-whatsapp-bot (the 077 inbox in Chatwoot), 22-ci-cd (the function deploys from `main`)
**Status:** built 6 Dec; the document link goes live with its pull request; on staff computers once installed

## Purpose

Homies' office works in OXS. Its WhatsApp icon opens WhatsApp Web on the office's own number, not on 077, so
starting a chat in the chatbot meant copying the number, adding a contact in Chatwoot by hand and sending a
template: "find the number, add a contact, send a template. It's cumbersome" (Yariv, about 100 tenants a
day, 3,500 flats). And the collections template carries the payment demand as a document, which Chatwoot
takes only as a link. Without this, the bot's inbox stays a place staff answer in but never start from.

## Behaviour

A Chrome extension, `chat-shortcut/`, installed on each staff computer:

1. **OXS's WhatsApp icon opens the tenant's chat in Chatwoot.** A link to `web.whatsapp.com/send`,
   `api.whatsapp.com/send` or `wa.me` opened by a page on `oxs.co.il` goes to the extension's `open.html`
   instead. Links opened anywhere else, or typed, are left alone. A tick in the toolbar window turns this
   off, and OXS's icon opens WhatsApp Web again.
2. **`open.html` finds the person by number** (E.164; the trunk 0 after +972 dropped, so the reply lands in
   the same chat): their latest chat in the WhatsApp inbox opens. With none, their contact page opens, where
   "New message" offers 077's templates. An unknown number shows a short form ("עוד אין איש קשר עם המספר
   …"), and the contact is created with the name typed there and linked to the WhatsApp inbox.
3. **The same from anywhere:** right-click a number marked with the mouse, right-click a WhatsApp or phone
   link on OXS, or type a number in the toolbar window.
4. **"קישור למסמך לתבנית"** (a document link): a PDF chosen on the computer is stored privately and a 7-day
   link is copied, to paste into the `homies_document_he` template in Chatwoot, with the file name the
   tenant sees and what is attached.

Nothing is sent to a tenant by the extension. It opens a chat or a contact page, or makes a link; the person
writes or picks the template.

**The setup, once per computer:** load the folder (Chrome, Extensions, Developer mode, Load unpacked), then
paste the person's own Chatwoot token ("אסימון", under "הגדרות פרופיל") into the extension's settings. It is
checked against Chatwoot and kept in that browser only.

## Interface

**`POST .../functions/v1/debt-tools/doc-link`** (`supabase/functions/debt-tools/doclink.ts`)

| Field | Where | Notes |
|---|---|---|
| `x-chatwoot-token` | header | the staff member's own Chatwoot token; must belong to account 2 (Homies) |
| body | raw bytes | a PDF (`%PDF-`), up to 16 MB |

Returns `{"ok": true, "url": "<signed link>", "expires_at": "<ISO time>"}`; 401 without a valid token, 403
for another account, 413 too big, 415 not a PDF. The tool secret is neither needed nor accepted on this path.

## Data

- Writes Chatwoot contacts (a new contact: name, `phone_number`, inbox 1) as the staff member.
- Storage bucket `template-docs` (private, PDF only, 16 MB): `<yyyy-mm>/<random uuid>.pdf`. Created 6 Dec by
  API; to recreate it, `POST /storage/v1/bucket` with `{"id":"template-docs","public":false,
  "file_size_limit":16777216,"allowed_mime_types":["application/pdf"]}`.
- Reads nothing from OXS and writes nothing to it.

## Acceptance

Checked 6 Dec in Playwright's Chromium with the extension loaded and a fake OXS page on `app.oxs.co.il`:

1. OXS's WhatsApp link (new tab and same tab) opens the tenant's latest WhatsApp chat in Chatwoot, and
   WhatsApp Web is never loaded.
2. An unknown number shows the form; the contact is created with the number in E.164 and the typed name, and
   the same number afterwards opens that contact (in the sandbox account; the test contact removed).
3. A PDF gives back a link that serves the same file with its length; a file that is not a PDF is refused.
4. Switched off, OXS's WhatsApp link opens WhatsApp Web; a WhatsApp link typed or from another site is never
   redirected.
5. `homies_document_he` with a link from storage was delivered to the owner's test number in 7 seconds.

`node --test scripts/check_chat_shortcut.test.ts scripts/check_doclink.test.ts` holds the rules in CI.

## Out of scope

- Writing anything to OXS (feature policy: OXS is read-only).
- Sending messages in bulk. Chatwoot's own campaigns can send one template to many contacts; a payment demand
  is one document per tenant, sent one chat at a time.
- The Chrome Web Store. Five or so computers load the folder; publishing would need a developer account and
  a review for each version.
