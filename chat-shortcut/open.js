// Opens a tenant's chat in Chatwoot from a phone number: OXS's WhatsApp button, the right-click item or the
// number typed in the shortcut's window. Their latest WhatsApp chat opens; with none, their contact page
// opens, where "New message" offers WhatsApp's templates; an unknown number becomes a contact first, with
// the name the staff member types. Nothing is sent to anybody from here.

import { display, searchTerm, toE164 } from './phone.js';
import {
  conversationUrl, contactUrl, createContact, findContact, latestConversation, NoAccess, settings,
} from './chatwoot.js';

const $ = (id) => document.getElementById(id);

function say(title, text = '') {
  $('title').textContent = title;
  $('text').textContent = text;
}

function needSettings(text) {
  say('צריך להגדיר את הקיצור פעם אחת', text);
  $('links').hidden = false;
}

async function main() {
  const params = new URLSearchParams(location.search);
  const raw = params.get('phone') || '';
  const e164 = toE164(raw);
  if (!e164) {
    say('זה לא נראה כמו מספר טלפון', raw ? `קיבלתי: ${raw}` : 'לא הגיע מספר.');
    return;
  }
  const shown = display(e164);
  const cfg = await settings();
  if (!cfg.token) {
    needSettings("כדי לפתוח צ'אטים, הקיצור צריך את קוד הגישה שלך מ-Chatwoot.");
    return;
  }

  say(`מחפש את ${shown}…`);
  try {
    const contact = await findContact(cfg, e164, searchTerm, toE164);
    if (contact) {
      const conv = await latestConversation(cfg, contact.id);
      say(`פותח את ${contact.name || shown}…`);
      location.replace(conv ? conversationUrl(cfg, conv.id) : contactUrl(cfg, contact.id));
      return;
    }

    say(`עוד אין איש קשר עם המספר ${shown}`, "אפשר ליצור אותו עכשיו ולשלוח לו תבנית מדף איש הקשר.");
    $('create').hidden = false;
    $('name').focus();
    $('create').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      $('go').disabled = true;
      try {
        const c = await createContact(cfg, e164, $('name').value.trim() || shown);
        say(`נוצר איש קשר, פותח…`);
        location.replace(contactUrl(cfg, c.id));
      } catch (err) {
        $('go').disabled = false;
        say('לא הצלחתי ליצור את איש הקשר', String(err.message || err));
      }
    });
  } catch (err) {
    if (err instanceof NoAccess) {
      needSettings('Chatwoot לא קיבל את קוד הגישה. כדאי להעתיק אותו שוב מהפרופיל ב-Chatwoot.');
    } else {
      say("לא הצלחתי להגיע ל-Chatwoot", String(err.message || err));
    }
  }
}

main();
