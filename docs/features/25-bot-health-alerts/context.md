# Bot health alerts: context

## Why this exists

From 27 Nov 19:17 UTC to 29 Nov, every reply from Homies' number failed with Meta's 131042, a payment problem on the
WhatsApp account. Meta's `health_status` read AVAILABLE throughout. Tenants (#111 to #114) got nothing, and the
owner learned of it from Yariv. On 29 Nov the owner asked: "lets put error handling so we are notified in the email
if the bot stop working or something like this", the emails to them only.

## Decisions

**Watch the outcome as well as the parts.** The watch reads Chatwoot's refused replies and unanswered tenants, as
well as Meta's number status and our app's subscription. The 131042 outage showed that every part can look healthy
while nothing gets through. An unanswered tenant also catches every other cause: n8n down for the bot, an empty AI
wallet, a broken webhook. Rejected: checking only Meta's `health_status`, which said AVAILABLE through the whole
outage.

**A problem clears on the thing that fixes it, not on time.**
- A refused reply clears only when a later reply goes through.
- A reported wait clears only when the bot answers, a person takes the chat, or it is closed.

Caught by the Node harness before going live: a 3-hour window would have sent "all clear" on a still-broken bot just
because no tenant wrote.

**141010 on the business is not an alert.** Homies' business is not verified with Meta, which caps new conversations
at about 250 a day. The first run (30 Nov 09:35 UTC) emailed it as "Meta limits 077's sending: LIMITED". The
number and the account were AVAILABLE. Every email now states it on a line of its own. Verifying the business with
Meta lifts it; that is Homies' to do.

**One email per change, a reminder every 3 hours, and "all clear".** Rejected: an email every run, which is noise
within the hour.

**Built in n8n, beside the bot.** It reuses the bot's own credentials (Meta typing, Chatwoot admin, Brevo SMTP), and
n8n has the Error Trigger. Rejected:
- a scheduled job in our own system: more code, and a deploy through CI;
- an outside uptime service, which cannot see WhatsApp's errors.

## Constraints

- **Chatwoot's conversation list shows only each chat's last non-activity message.** A refused reply followed by a
  new tenant message is seen as a wait instead. That is still an alert.
- **Error Trigger static data:** the 30-minute limit per failing step lives in the alert workflow's static data.
- **Brevo is the sender,** the same as the collections email (`chatwoot_smtp.py`).

## Known failure modes

- **n8n itself down:** the watch goes down with the bot, and no email comes. An outside heartbeat would cover it; not
  built.
- **Brevo refusing mail:** the email node retries 3 times, then the run fails. The watch's own error workflow is the
  alert, which also mails through Brevo, so a Brevo outage is silent.
- **More than 25 active chats in 5 minutes:** older chats drop out of the read. With 33 chats in inbox 1 in all
  (30 Nov), not near.

## Open questions

- Whether replies without a payment method on "Homies Management" go through (the card was missing on 30 Nov). The
  watch reports it either way.

## Related

`feature.md`; `scripts/n8n_bot_health.py`; CONTEXT's 17 Nov "Sort's three off switches" (what makes a chat the
bot's); feature 19 (the sandbox), which this does not touch.
