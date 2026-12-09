# Message a tenant from the dashboard — context

## Why this exists

The onboarding meeting of 6 Dec: the office sends WhatsApp messages from OXS all day, and starting a chat in
Chatwoot took three manual steps. The chat shortcut (feature 26, a Chrome extension) turned OXS's WhatsApp icon
into the tenant's Chatwoot chat. Told what it was, the owner said on 7 Dec: "no i want that in the voice agent
dashboard". The extension stays built and unused.

## Decisions

**The button opens Chatwoot; it does not send.** Chatwoot already has the chat, the 24-hour rule and the
template picker, so the dashboard gets the person there in one click and stops. Rejected: a message box and a
template picker in the dashboard, which would rebuild what Chatwoot does and send as a bot rather than as the
person.

**With no chat, the contact page opens; no conversation is created.** An empty conversation would sit in the
inbox with nothing in it, and a misclick would leave one behind. The contact page's new message offers the
WhatsApp inbox and its templates (the chat shortcut's rule).

**Our admin token, behind the dashboard's sign-in, not each person's own token.** The extension held each staff
member's Chatwoot token in their browser because it had no login of its own. The dashboard has one, so the
system's token stays server side (debt-tools already holds it), and the browser sends only which row was
pressed: the number and name are read again through the person's session, so nothing can open a chat for a
number OXS does not list. A contact the button creates is the admin's in Chatwoot's eyes; what gets written in
the chat is still the person's.

**A tenant with no contact is added at the press.** The extension asked for a typed name first, because OXS's
icon gave only a number and a misclick there would leave a nameless contact. Here every row is a tenant with
an OXS name, building and flat, so the contact is made with those, as the hourly contact panel writes them.

**Its own page, not the old search.** The search page also lists tickets, chats, calls and debts, which the owner
took out of the dashboard on 25 Nov ("only the dialer and call related"). The Tenants page lists tenants only.

**A short number is the flat, or a whole number in the building's name.** The database filter is loose (`2`
matches `בר כוכבא 23`), so the page keeps only the rows where every word really matches.

## Constraints

- WhatsApp's 24 hours: outside them only an approved template can start a chat (Chatwoot enforces it).
- `residents.phone` is unique and E.164, so one row is one number.
- Staff must be signed in to Chatwoot in that browser; the link otherwise lands on Chatwoot's login.

## Known failure modes

- **Chatwoot is slow or down:** the notice says so with the status; nothing opens.
- **The number in OXS is wrong:** a template sent from Chatwoot fails at Meta, and Chatwoot marks it failed.

## Related

- [feature.md](feature.md)
- `docs/features/26-oxs-chat-shortcut/`: the extension this replaces for the office.
- `scripts/chatwoot_contact_details.py`: the contact panel's three OXS fields.
