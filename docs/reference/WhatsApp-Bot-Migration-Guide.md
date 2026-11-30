title: Moving a WhatsApp Number
title2: off an Old Bot
subtitle: How to take a client's live WhatsApp number from a platform like ManyChat onto our bot: what to settle first, the steps in order, and what went wrong on Homies.
byline: Written by Clix from the Homies move, 22 to 30 November 2026. It goes with "Connecting WhatsApp to a Chatbot: the Meta Setup Guide" (23 November), which covers access, the system user, the token and templates in full.
footer: Moving a WhatsApp Number off an Old Bot
intro: **How to use this guide.** Read chapter 1 first: every row cost us hours or days on Homies. Chapter 3 is the list to go through with the client in the first week. Chapters 4 and 5 are the move itself. Chapter 6 is the way out when a number gets stuck, and chapter 7 is for when sends fail afterwards. The one lesson to keep if you keep nothing else: **settle the old platform's billing before you remove it.**

## What went wrong on Homies, and what to do instead

Homies' WhatsApp number was run by ManyChat, the old bot. On 26 November we moved it onto our bot (n8n, Chatwoot and Meta's Cloud API). The switch itself took one minute. What followed took four days, and almost all of it was billing.

| What happened | Why it happened | Next time |
|---|---|---|
| On switch day every reply was refused: "You do not have the necessary permissions to send messages on behalf of this WhatsApp Business Account" (code 10, subcode 2593181). | ManyChat was still a partner on the client's WhatsApp account, with full control and its app subscribed. | Remove the old platform as a partner before the switch, and pass a send test with the client's key first (4.4, 4.5). |
| The old bot answered next to ours. | Closing ManyChat's chats does not turn off its Default Reply or its keyword triggers, and Meta delivers each message to every subscribed app. | Turn the old bot's automations off, and check that only our app is subscribed (4.3, 4.4). |
| The first switch failed with "(#100) Before override the current callback uri, your app must be subscribed to receive messages" and rolled itself back, with about 3 minutes of no bot. | The order: the number's callback needs the app's messages subscription first, and Meta checks the callback at once. | Chatwoot inbox first, then the app's webhook, then the number's callback (4.6). `switch_to_homies.py` now does it in this order. |
| A day after the switch, every send failed with 131042, "Business eligibility payment issue", replies included, for about two days. | ManyChat's credit line was still allocated to the client's WhatsApp billing ("Allocated from: Manychat", "access removed"). Meta kept billing through it and ignored the client's own cards. Meta never confirmed it, but nothing else fitted. | Before the old platform is removed or cancelled, open Billing, Credit lines, and have any line allocated from it released. Put the client's own card on first (4.1). |
| The number could not be deleted: "unsettled credit". | Meta keeps an allocated credit line until its charges are settled. | Settle with the old platform (the client pays any open usage) and ask its support to release the line. Plan in days, not hours (chapter 6). |
| The number could not be moved to another WhatsApp account. | Meta's new account model: "Phone number migration isn't supported for accounts on the new WhatsApp account model." | The way out was to delete the number and add it again under a fresh, empty account (chapter 6). It gets a new phone number id. |
| Meta's health check read AVAILABLE all through the outage. | `health_status` does not show billing blocks. | Watch failed sends (Chatwoot's error on each message) and WhatsApp Manager's banner. Our alert watch does this now (4.9). |
| Before the switch we said "no card is owed". | The credit line looked like the client's own payment method: the payment step was ticked and a currency was set. | Read Credit lines yourself, on the client's screen, and ask whose line pays for WhatsApp (chapter 3, row 4). |
| We counted on replies being free, so billing could not stop them. | Wrong: 131042 blocks replies inside the 24-hour window too. | Treat a working payment setup as a launch condition, not only a templates matter. |

> **Trap.** "Access removed" next to a credit line does not mean the line is gone. On Homies it still carried the account's billing two days after ManyChat lost every other kind of access.

## Who receives a message, and who pays for it

The move touches five things in the client's Meta. Know which is which before you start.

- **The business portfolio** (Business Manager): the client's space in Meta. Everything below belongs to it.
- **The WhatsApp account** (WhatsApp Business Account). Since Meta's new account model (2026), WhatsApp Manager shows it as a *Messaging account*. It holds the numbers, the templates and the billing. Templates never move between accounts.
- **The number**: its display name, its phone number id (a new id whenever the number is added again), its two-step PIN.
- **The apps subscribed to the account**: the old platform's and ours. Meta delivers every incoming message to every subscribed app. Where a message goes is decided in this order: the number's own callback (override), then the account's, then the app's.
- **The billing**: a payment method (the client's card) and *credit lines*. A credit line "allocated from" a partner pays the account's WhatsApp bill through the partner, who bills the client. When the partner leaves, the line can stay behind, marked "access removed", and Meta may go on billing through it.

A **partner** is another business with access to the client's WhatsApp account, here the old bot platform. As long as it is a partner with its app subscribed, it can block our sends (chapter 1, row 1).

> **Note.** On Homies the interface was in Hebrew. Credit lines is **קווי אשראי**, and "access removed" is **הגישה הוסרה**.

## Before you start: what to ask and check

Go through this with the client in the first week. Every row blocked us at least once.

| # | What we need | Why | Who |
|---|---|---|---|
| 1 | A client admin on a screen share, and a second admin who can approve our token. | A permanent token waits for "another admin", and the request lapses after 7 days. | Client |
| 2 | Our system user with the app and the WhatsApp account on full control, token expiry Never. | Our scripts and Chatwoot use it. Setup guide, 4.4 to 4.6. | Client, with us |
| 3 | The client's own app, published, and its app secret. | An unpublished app receives test webhooks only, and the app's webhook can be set only with the secret. | Client |
| 4 | **Billing, read on the client's screen:** Billing, Credit lines. Any line "Allocated from" the old platform is released before the old platform goes. The client's own card on the account that bills, with the currency chosen. | Chapter 1, rows 4 and 5. A card can only be changed between the 5th and the 25th of the month. | Client, with the old platform |
| 5 | Templates submitted and APPROVED on the client's account. | They belong to the account. Approval took 20 to 40 minutes on Homies. | Us |
| 6 | The number on the Cloud API (not the WhatsApp Business app), its two-step PIN known or turned off, and someone who can take Meta's code. | A switchboard number cannot take Meta's voice code behind a phone menu: forward it to a mobile. | Client |
| 7 | Who turns off the old bot's automations, who removes the old platform as a partner, who cancels its plan, and when. | The order matters (chapter 4). | Client |
| 8 | What the old platform fed: Make, Monday or other integrations that stop when it goes. | Homies had four Make scenarios behind ManyChat, and two had no replacement. | Client decides |
| 9 | Staff for each department in Chatwoot, and a switch time after hours. | Old chats stay in the old platform; staff must know where new ones arrive. | Client |
| 10 | Business verification. | Until it is done, about 250 conversations a day that we start. | Client |

> **Watch out.** The client will tell you the payment method is set up, and on screen it looks set up. On Homies it was the old platform's credit line. Check row 4 yourself.

## The move, step by step

### 4.1 Settle the old platform's billing first

1. In the client's Meta, open Billing and the Credit lines tab. Note every line, who it is allocated from, and what it covers.
2. If one is allocated from the old platform, the client asks the old platform to settle it and release it, and pays any open usage.
3. Put the client's own card on the WhatsApp account, and choose the currency.
4. Read Credit lines again: the old platform's line is gone.

> **Trap.** Do not remove the old platform as a partner, and do not cancel its plan, while its credit line is still on the account. Once it has no access, only its support can release the line, and the number can neither send nor be deleted meanwhile.

### 4.2 Templates on the client's account, then in Chatwoot

Submit every template on the client's account (`wa_templates.py --account homies create <name>`, a dry run, then `--apply`), wait for APPROVED, then sync them into the Chatwoot inbox. Our system sends only templates that Chatwoot's synced list shows as APPROVED. Chatwoot refreshes the list on its own within 3 hours, and `sync_templates` does it at once.

### 4.3 Turn the old bot off

In the old platform, switch off the Default Reply and every keyword trigger. Closing its conversations is not enough: on Homies its call-router menu still answered during our first switch.

### 4.4 Remove the old platform as a partner

In Business Settings, WhatsApp accounts, the account's Partners: remove the old platform. Then read the account's `subscribed_apps`: only our app may be listed. On Homies the old app was gone from the list within about 10 minutes.

### 4.5 The send test

With the client's key, send something harmless that needs send permission (a mark-as-read). It must answer `success`. If it is refused, stop: switching now leaves tenants without replies.

### 4.6 The switch

One sitting, in this order:

1. The Chatwoot inbox takes the number.
2. The client's app gets its own webhook on Chatwoot, subscribed to `messages`, set with the app secret.
3. The number's callback goes to Chatwoot, and the templates sync.
4. The n8n bot's typing nodes move to the new number, behind the `check_whatsapp_rules.py` gate.

On Homies this is `switch_to_homies.py --apply --app-is-published`, then `n8n_whatsapp_tohomies.py`. Read back: the app's webhook on `messages`, the number's override on Chatwoot, only our app subscribed.

### 4.7 Prove it on a real phone

Send "hi" from a real phone. The reply must show as delivered and read. A WhatsApp message id (a *wamid*) only means Meta accepted the message, not that it arrived.

### 4.8 The day after, then cancel

The next day, check Chatwoot for failed sends and WhatsApp Manager for a banner, and send one template to a real phone. Only when all three are clean does the client cancel the old platform's plan.

> **Watch out.** Once the old platform is cancelled there is no rollback. Before that, a rollback takes about 2 minutes.

### 4.9 Keep watching

Our alert watch (feature 25) reads failed sends and Meta's health, and emails the team. Delivered and read show in Chatwoot only when our app is subscribed to the account, so a quiet inbox can mean a broken subscription as well as a quiet night.

## Cutover day

### The day before

- Credit lines clear, the client's card on, the currency chosen (4.1).
- Templates APPROVED and synced (4.2).
- The app published, the app secret in hand.
- The old bot's automations off, the old platform removed as a partner, the send test passing (4.3 to 4.5).

### The switch

- One sitting after hours, about 15 minutes. On Homies the switch itself ran from 14:09:48 to 14:10:48 UTC.
- **Expected downtime:** 1 to 2 minutes. Our failed first try left about 3 minutes with no bot.
- **Rollback:** `n8n_whatsapp_tohomies.py --restore`, then `switch_to_homies.py --restore`, then the old bot's replies back on. About 2 minutes, and only while the old platform is still there.
- Phone calls to the same number are not affected. Only WhatsApp moves.
- Tell the staff: old conversations stay in the old platform, and new ones arrive in Chatwoot.

## When the number is stuck: delete it and add it back

Use this only when the old billing cannot be detached and the account cannot be fixed. Meta's new account model refuses to move a number between accounts, so deleting and adding it back is the one way out. This is what got Homies sending again on 30 November.

1. **In the old platform, remove the WhatsApp account.** For ManyChat: Settings, WhatsApp, Remove WhatsApp Account from Manychat. Its support gave this order: remove it there, then delete the number in Meta, then connect it under a new account.
2. **Ask the old platform's support to settle and release the credit line.** The client pays any open usage.
3. **Turn off the number's two-step PIN** in WhatsApp Manager (Meta confirms by email), or be ready to register it with a new PIN.
4. **Delete the number** in WhatsApp Manager. If it answers "unsettled credit", stop and go back to step 2. From here the number is off WhatsApp, incoming messages too.
5. **Add it under an empty WhatsApp account in the same portfolio:** WhatsApp Manager, that account, Account tools, Phone numbers, Add phone number. Use the old display name, and take Meta's code by SMS or voice call. A switchboard number needs forwarding to a mobile for the call.
6. **Register it through the API** with a PIN we keep. It should read CONNECTED, on the Cloud API.
7. **Repoint everything that names the phone number id or the account:** the Chatwoot inbox, the number's callback, our app's subscription, the template sync, the n8n nodes, and any setting of ours that holds the id.
8. **Submit the templates again** on the new account (they do not move), and sync them into Chatwoot.
9. **Put the card and currency on the new account.** Replies work without it; templates and notices need it.
10. **Prove it:** a "hi" from a real phone, read, and a staff reply, read.

> **Note.** Pick an account that has no number and whose Add phone number button works. Another empty account refused the add ("Cannot add phone number to WhatsApp Business Account").

On Homies the number was off WhatsApp for about 16 and a half hours, from its deletion on 29 November to about 09:16 UTC on 30 November. Replies were read again from 09:17, and 7 of the 8 templates were approved again within about 23 minutes.

> **Watch out.** The old account keeps the old platform's credit line. Leave it alone.

## Troubleshooting

| Symptom | Likely cause | Check | Fix |
|---|---|---|---|
| Every reply refused: code 10, subcode 2593181. Chatwoot: "Application does not have permission for this action". | The old platform is still a partner, its app subscribed. | The account's `subscribed_apps`. | Remove the partner, wait a few minutes, run the send test. |
| 131042, "Business eligibility payment issue", on every send, replies too. | Billing: an old credit line, or no valid payment method. | WhatsApp Manager's banner; Billing, Credit lines; Chatwoot's failed sends. | Release the line and put the client's card on. If it is stuck, chapter 6. |
| "No valid payment method specified", with cards attached. | The account bills through another line. | Credit lines. | As above. A card change waits for the 5th to the 25th of the month. |
| Deleting the number refused: "unsettled credit". | The allocated line has unsettled charges. | Credit lines. | Settle with the old platform and ask it to release the line. |
| "Phone number migration isn't supported for accounts on the new WhatsApp account model." | Meta's new account model. | None needed. | Delete and add back (chapter 6). |
| "(#100) Before override the current callback uri, your app must be subscribed to receive messages." | The order of the switch. | None needed. | Inbox, then the app's webhook, then the callback. |
| The bot is silent; nothing arrives. | The app is unpublished, the webhook is not on `messages`, or another app's override takes the messages. | `GET /{phone-id}?fields=webhook_configuration`, `subscribed_apps`, the app's mode by eye. | Publish the app; set the webhook again. |
| Every message gets two answers. | The old bot is still on, or the number sits in two accounts our app is subscribed to. | `subscribed_apps` on each account; the old platform's automations. | Turn the old automations off; one subscription only. |
| Templates show as sent but never arrive. | No card on the account Meta counts the number under, or no app subscribed, so no status comes back. | A template to a real phone; the card; `subscribed_apps`. | A card; subscribe our app. |
| A template is APPROVED at Meta, but our system will not send it. | Chatwoot's synced list still says PENDING. | The inbox's template list. | `sync_templates`, or wait for Chatwoot's own refresh. |
| `health_status` reads AVAILABLE while sends fail. | It does not show billing. | None needed. | Go by failed sends, not by `health_status`. |
| A wamid, but nothing on the phone. | Accepted is not delivered. | The message's status in Chatwoot. | A failed status carries the error code. |
| "(#33) The requested phone number has been deleted." | The number was deleted. | None needed. | Add it back (chapter 6). |
| 133016 when registering. | More than 10 registers of one number in 72 hours. | None needed. | Wait. |

## The Homies move, day by day

All times UTC.

- **12 November:** the client asks to go live. The requirement list goes out: admins, verification, the display name, a card, the number and its PIN, who turns ManyChat off, staff, a time after hours.
- **22 November:** a screen share of the client's Meta. We chose to work in their portfolio directly, without partner access. The permanent token waits for a second admin.
- **23 November:** the system user gets the WhatsApp account; the token is approved; four templates are approved in about 20 minutes; the switch scripts and the runbook are ready; the client's app is published.
- **26 November:**
    - 13:19, the first switch: incoming works, every reply is refused (code 10). 13:57, rolled back.
    - About 14:00, ManyChat is removed as a partner. 14:09, the send test passes. 14:10, switched again; 14:12, the first reply is read on a phone.
    - The banner "No valid payment method specified" appears. About 16:00, a card is added and the ManyChat plan cancelled.
- **27 November, 19:17:** every send fails with 131042, from here on.
- **28 November, evening:** the outage is noticed from the client's own messages.
- **29 November:**
    - Morning: the credit line is found ("Allocated from: Manychat", access removed). A card change is refused until the 5th. Meta's new account model rules out moving the number. Deleting it is refused: "unsettled credit".
    - Afternoon: ManyChat's support is asked; its assistant answers the same session. By 16:45 the number is deleted.
- **30 November:** about 09:16, the number is added back under a fresh account, registered, and everything repointed. 09:17, the first reply is read. The templates are approved again, and the alert watch is switched on.

In all, about 45 hours of failed sends, then about 16 and a half hours with the number off WhatsApp. The switch itself took one minute.

## Words you will see

- **Business portfolio** (Business Manager): the client's space in Meta.
- **WhatsApp Business Account**, or **Messaging account** in Meta's new account model: holds the numbers, the templates and the billing.
- **Partner:** another business given access to the client's WhatsApp account, here the old bot platform.
- **Credit line:** paying for WhatsApp through another business's billing. "Allocated from: Manychat" means ManyChat paid Meta and billed the client. "Access removed" does not mean released.
- **Phone number id:** Meta's id for the number on one account. It is new when the number is added again.
- **Override, callback:** where the number's incoming messages are sent; for us, Chatwoot.
- **subscribed_apps:** the apps that receive a WhatsApp account's messages.
- **wamid:** WhatsApp's message id. It means accepted, not delivered.
- **131042:** "Business eligibility payment issue": Meta sends nothing until the billing is fixed.
- **24-hour window:** free-form replies are allowed for 24 hours after the customer's last message; after that, only templates.
- **Template:** a pre-approved message, needed outside the 24-hour window. It belongs to the account.
- **Two-step PIN:** a 6-digit PIN on the number, needed to register it.
- **Default Reply:** ManyChat's catch-all answer. It keeps answering until it is switched off.
