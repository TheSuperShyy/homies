// Chatwoot, as the shortcut uses it: find a contact by phone, find their WhatsApp chat, or create the contact.
//
// It acts as the staff member, with their own Chatwoot access token (Profile settings, Access Token), kept in
// this browser only. Nothing is sent to a tenant here: it opens a chat or a contact page, and the person
// decides what to write or which template to send.

export const DEFAULTS = {
  chatwoot: 'https://chat.srv1879140.hstgr.cloud',
  account: 2,   // Homies
  inbox: 1,     // WhatsApp Homies, 077-668-7949
  // Where a PDF goes for the document template (supabase/functions/debt-tools/doclink.ts).
  docLink: 'https://nmxlhlmcnnggnnuxyelt.supabase.co/functions/v1/debt-tools/doc-link',
};

export async function settings() {
  const s = await chrome.storage.local.get(['token', 'chatwoot', 'account', 'inbox', 'enabled', 'docLink']);
  return {
    token: String(s.token || '').trim(),
    chatwoot: String(s.chatwoot || DEFAULTS.chatwoot).replace(/\/+$/, ''),
    account: Number(s.account || DEFAULTS.account),
    inbox: Number(s.inbox || DEFAULTS.inbox),
    docLink: String(s.docLink || DEFAULTS.docLink),
    enabled: s.enabled !== false,
  };
}

// A PDF from this computer, stored for the document template; the link to paste into it comes back.
export async function uploadDocument(cfg, file) {
  const r = await fetch(cfg.docLink, {
    method: 'POST',
    headers: { 'x-chatwoot-token': cfg.token, 'content-type': 'application/pdf' },
    body: file,
  });
  const out = await r.json().catch(() => ({}));
  if (r.status === 401 || r.status === 403) throw new NoAccess(String(r.status));
  if (!r.ok || !out.url) throw new Error(out.error || `HTTP ${r.status}`);
  return out;
}

export class NoAccess extends Error {}

export async function api(cfg, method, path, body) {
  const r = await fetch(`${cfg.chatwoot}/api/v1/accounts/${cfg.account}${path}`, {
    method,
    headers: { api_access_token: cfg.token, 'Content-Type': 'application/json', Accept: 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (r.status === 401 || r.status === 403) throw new NoAccess(String(r.status));
  if (!r.ok) throw new Error(`Chatwoot ${r.status} on ${method} ${path}`);
  const text = await r.text();
  return text ? JSON.parse(text) : {};
}

// The contact whose number is this one. An exact match wins; otherwise a contact saved with the trunk 0
// (+9720...) or with spaces, which comes to the same number.
export function pickContact(contacts, e164, toE164) {
  const list = Array.isArray(contacts) ? contacts : [];
  return list.find((c) => c.phone_number === e164)
      || list.find((c) => toE164(c.phone_number) === e164)
      || null;
}

// Their latest chat in the WhatsApp inbox, whatever its status: a resolved chat still opens, and Chatwoot
// offers a template there once WhatsApp's 24 hours have passed.
export function pickConversation(conversations, inbox) {
  const list = (Array.isArray(conversations) ? conversations : []).filter((c) => Number(c.inbox_id) === inbox);
  list.sort((a, b) => (Number(b.last_activity_at) || 0) - (Number(a.last_activity_at) || 0));
  return list[0] || null;
}

export const conversationUrl = (cfg, id) => `${cfg.chatwoot}/app/accounts/${cfg.account}/conversations/${id}`;
export const contactUrl = (cfg, id) => `${cfg.chatwoot}/app/accounts/${cfg.account}/contacts/${id}`;

export async function findContact(cfg, e164, searchTerm, toE164) {
  const r = await api(cfg, 'GET', `/contacts/search?q=${encodeURIComponent(searchTerm(e164))}&page=1`);
  return pickContact(r.payload, e164, toE164);
}

export async function latestConversation(cfg, contactId) {
  const r = await api(cfg, 'GET', `/contacts/${contactId}/conversations`);
  return pickConversation(r.payload, cfg.inbox);
}

// A new contact with the number in E.164 and linked to the WhatsApp inbox, so "New message" on the contact
// page offers that inbox and its templates straight away.
export async function createContact(cfg, e164, name) {
  const r = await api(cfg, 'POST', '/contacts', { name, phone_number: e164, inbox_id: cfg.inbox });
  const c = (r.payload && (r.payload.contact || r.payload)) || {};
  if (!c.id) throw new Error('Chatwoot created no contact');
  return c;
}

export async function whoAmI(cfg) {
  const r = await fetch(`${cfg.chatwoot}/api/v1/profile`, {
    headers: { api_access_token: cfg.token, Accept: 'application/json' },
  });
  if (r.status === 401 || r.status === 403) throw new NoAccess(String(r.status));
  if (!r.ok) throw new Error(`Chatwoot ${r.status}`);
  const p = await r.json();
  const inAccount = (p.accounts || []).some((a) => Number(a.id) === cfg.account);
  return { name: p.available_name || p.name || '', inAccount };
}
