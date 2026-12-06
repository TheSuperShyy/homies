# The chat shortcut — context

## Why this exists

The onboarding meeting of 6 Dec. The office sends WhatsApp messages from OXS all day (reminders, payment
demands, receipts, invoices), and OXS's WhatsApp icon opens the office's own WhatsApp Web, on a different
number from 077. OXS will not integrate ("they'd need to be verified partners, and they don't do it", Ido).
Ido's idea was "a small tool that sits on your computer, so you can jump from OXS in one click". Yariv: "Say
100 people a day: find the number, add a contact, send a template. It's cumbersome." And collections need
the payment demand attached: "Hi, how are you? Attached is a payment demand" (Yariv).

## Decisions

**The browser redirects OXS's own WhatsApp links; the OXS page is not read or changed.** A declarativeNetRequest
rule, limited to links a page on `oxs.co.il` opens, sends `web.whatsapp.com/send`, `api.whatsapp.com/send` and
`wa.me` to the extension. Rejected: a content script that finds the icon in OXS's page, which breaks whenever
OXS changes its markup and means reading a client system's pages.

**The staff member's own Chatwoot token, not a shared one.** Contacts are created as that person, a token that
stops working is theirs to replace, and no secret of ours sits on an office computer. Rejected: a server
endpoint with our admin token, which would need its own protection and make every contact the admin's.

**A new contact is created only after a person types a name and presses the button.** A misclick on OXS must
not leave junk contacts in Chatwoot, and the name is what staff search by.

**The document is a link from our private storage.** Chatwoot's template box takes a link and a file name, no
upload. On 6 Dec Meta would not fetch Chatwoot's own attachment links: the redirecting link (what a person
can copy in Chatwoot) got its 302 twice and Meta stopped there; the direct proxy link was never fetched; both
ended 131053 "Your server hosting media content did not respond back in time". A signed link from Supabase
storage was delivered in 7 seconds. Chatwoot's ordinary attachments are not affected: it sends those with the
storage's own direct link (`file.blob.url`, which expires in 5 minutes), and the 3 sent in the 40 days before
6 Dec were all delivered or read.

**Only a member of Homies' Chatwoot account may make a link,** checked against Chatwoot's `/profile` with
the token the extension already holds. PDF only, 16 MB, 7 days: a payment demand, a receipt or an invoice.

## Constraints

- Meta fetches a template's document when the message goes out, and does not follow a redirect.
- Chrome 137 and later ignore `--load-extension` (tests use Playwright's Chromium). Staff load the folder by
  hand with Developer mode on, which Chrome allows.
- WhatsApp's 24 hours: outside them only a template can be sent, which is why a contact page (with "New
  message") opens when there is no chat.

## Known failure modes

- **OXS opens WhatsApp some other way** (the desktop app's `whatsapp://`, or a page not on `oxs.co.il`): the
  click goes to WhatsApp as before. Right-clicking the icon offers "פתיחה בצ'אט של הומי'ז" on OXS pages; a
  marked number works anywhere.
- **The token stops working** (a password reset can renew it): the page says so and links to the settings.
- **A link older than 7 days**: Meta cannot fetch it; make a new one.

## Open questions

- Which address OXS's web app runs on, and which link its WhatsApp icon opens. The rules cover every
  `oxs.co.il` address and the three WhatsApp link forms; one click on a staff computer settles it.
- Old files in `template-docs` are not deleted. A clean-up after 30 days would do; the volume is small.

## Related

- [feature.md](feature.md)
- `docs/features/11-whatsapp-bot/templates.md`: `homies_document_he` and the other UTILITY templates of 6 Dec.
- `scripts/chatwoot_contact_details.py`: the contact panel (שם ב-OXS, בניין, דירה) the shortcut lands on.
