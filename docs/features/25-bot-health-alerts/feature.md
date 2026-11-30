# Bot health alerts

**Estimate:** 0.5d
**Depends on:** the live WhatsApp bot on Homies' number (inbox 1), the Brevo SMTP login in n8n
**Status:** live since 30 Nov 2026, 09:34 UTC

## Purpose

An email to the owner when the WhatsApp bot stops working. From 27 to 29 Nov 2026, Meta refused every reply from
Homies' number because of a payment problem on the account, and nobody knew until tenants complained. Without this,
the next outage of any kind is again found by a tenant.

## Behaviour

Two n8n workflows on Homies' instance, both built by `scripts/n8n_bot_health.py`.

**"Homies — Bot health watch"**, every 5 minutes:

1. **Ask Meta about 077:** status, platform, quality rating, `health_status`, and where its webhook points.
2. **Ask Meta which apps get the messages:** the account's `subscribed_apps`.
3. **Read the latest chats:** Chatwoot inbox 1, the 25 most recently active conversations, with each one's last
   non-activity message.
4. **Read the AI account balance:** OpenRouter's credits minus its usage.
5. **Decide what to tell:** a Code node. Its memory is the workflow's static data: the open problems and when each
   was last emailed, plus the chats already reported as waiting.
6. **Email the alert:** to `ALERT_EMAIL` (.env), through the Brevo SMTP login.

Every read continues on error, so a failed read is itself a problem to report and the run stays green.

What counts as a problem:

| Key | Problem | When it clears |
|---|---|---|
| `number` | 077 not CONNECTED on the Cloud API | It is CONNECTED again. |
| `quality` | Quality rating RED or FLAGGED | Any other rating. |
| `health` | An entity's `can_send_message` is not AVAILABLE. Exception: the business at LIMITED with only 141010 (not verified, a standing cap). | It is AVAILABLE. |
| `webhook` | 077's webhook does not point at Chatwoot | It does. |
| `app` | Our HOMIES app is not subscribed to 077's account | It is. |
| `refused` | Meta refused a reply with an account-wide error (payment, account, token, template ...) | A later reply goes through (sent, delivered or read). Age does not clear it. |
| `refused-many` | 3 or more replies refused in 3 hours with one-tenant errors (131026, 131047, 131051, 131021, 131050, 131049, 130472) | Fewer than 3 in the last 3 hours. |
| `waiting` | A tenant's last message has had no answer for 10 minutes, in a chat the bot owns (no person assigned, no `bot-off` label, not resolved or snoozed). New waits count only 6 hours back. | The bot answers, a person takes the chat, or it is closed. |
| `ai-low` | Under $5 left on the AI account | $5 or more again. |
| `*-read` | A read failed | The read works again. |

**Emails:** one when a problem starts, a reminder every 3 hours while it lasts, and "all clear" when it ends. Several
in one run share one email. The very first run emails "the watch is on" with the state.

**"Homies — Bot error alert"** is an Error Trigger, then "Write the alert", then the email: one email per failing
step, at most every 30 minutes. It is the error workflow of the live bot (`u2JjrbcNPYyyh3yl`) and of the watch.

`--activate` also switched off "Homies — WhatsApp number watch", which watched the retired test number.

## Interface

```
python scripts/n8n_bot_health.py               # dry run
python scripts/n8n_bot_health.py --apply       # create or update both workflows (left inactive)
python scripts/n8n_bot_health.py --activate    # both on; the old number watch off
python scripts/n8n_bot_health.py --hook-bot    # the live bot's error workflow (gate first, with --dump F)
python scripts/n8n_bot_health.py --open        # the watch's memory
```

## Data

Reads only: Meta's phone number and account (`HOMIES_N8N_CRED_TYPING`, Homies' token), Chatwoot account 2's
conversations (the admin credential), and OpenRouter's `/api/v1/credits` (`N8N_OPENROUTER_HEADER_CRED_ID`, made from
`OPENROUTER_API_KEY`). It writes nothing but email and its own static data.

## Acceptance

1. The first run emails "the watch is on" or a real problem. Seen 30 Nov 09:35 UTC: it reported the business's
   141010 cap, which the rule now ignores.
2. A workflow that throws, with the alert as its error workflow, produces one email. Seen 30 Nov 09:36 UTC: the
   throwaway test workflow, deleted after.
3. Made-up inputs, run through the Decide code in Node (`local/` harness, 30 Nov):
   - a refused 131042 reply and a 15-minute wait open two problems;
   - 7 hours later with nothing new, they are reminded, not cleared;
   - a delivered reply after them clears both;
   - the real 141010 payload opens nothing;
   - a blocked account alerts.
4. The live bot's error workflow is the alert, set after `check_whatsapp_rules.py --candidate --replay` (all green,
   0 replies changed).
