// Feature 27: the "Message" button on the dashboard's Tenants page. Of the chat shortcut, which opens a
// tenant's chat from OXS, the owner said on 7 Dec: "no i want that in the voice agent dashboard".
//
// The dashboard sends a tenant's number and their OXS details (type "chat-open", with the tool secret). This
// finds the tenant in Chatwoot and says which page to open there:
//   - their current chat in the WhatsApp inbox: the newest one not resolved, else the newest;
//   - with no chat, their contact page, where Chatwoot's "New message" offers 077's templates (outside
//     WhatsApp's 24 hours only a template can start a chat);
//   - a number Chatwoot does not know becomes a contact first: the OXS name, the number, linked to the
//     WhatsApp inbox, with the contact panel's three OXS fields filled in.
//
// NOTHING IS SENT TO THE TENANT HERE, and no conversation is created: an empty chat would sit in the inbox
// with nothing in it. The person who pressed the button writes, or picks a template, in Chatwoot.
//
// The number rules are the chat shortcut's (chat-shortcut/phone.js): E.164 with the trunk 0 after +972
// dropped, since a contact saved as +9720… still delivers but the tenant's reply comes from +972… and lands
// in another chat (6 Dec, #155 and #153). A contact saved with that 0 is still found.

import { CHATWOOT_BASE, HOMIES_ACCOUNT } from "./doclink.ts";

/** WhatsApp Homies, 077-668-7949. The Voice inbox is 2. */
export const WA_INBOX = 1;

export type ChatOpen =
  | { ok: true; url: string; kind: "conversation" | "contact"; created: boolean }
  | { ok: false; error: "number" | "unavailable" | "chatwoot"; status?: number };

/** Whatever was typed or stored, as one E.164 number, or null. */
export function toE164(value: unknown): string | null {
  const s = String(value ?? "").trim();
  let d = s.replace(/\D+/g, "");
  if (!d) return null;
  if (d.startsWith("00")) d = d.slice(2);
  else if (!s.startsWith("+") && d.startsWith("0")) d = "972" + d.replace(/^0+/, "");
  if (d.startsWith("972")) {
    const n = d.slice(3).replace(/^0+/, "");
    return /^\d{8,9}$/.test(n) ? "+972" + n : null;
  }
  if (!s.startsWith("+") && /^\d{8,9}$/.test(d)) return "+972" + d;
  return /^\d{10,15}$/.test(d) ? "+" + d : null;
}

/** What to search Chatwoot for: the digits after the country code, so +9720… is found as well as +972…. */
export function searchTerm(e164: string): string {
  return e164.startsWith("+972") ? e164.slice(4) : e164.slice(1);
}

/** The contact whose number is this one: an exact match first, then one saved with the trunk 0. */
export function pickContact(contacts: unknown, e164: string): { id: number } | null {
  const list = (Array.isArray(contacts) ? contacts : []) as { id?: unknown; phone_number?: unknown }[];
  const hit = list.find((c) => c?.phone_number === e164)
    ?? list.find((c) => toE164(c?.phone_number) === e164);
  return hit && Number(hit.id) ? { id: Number(hit.id) } : null;
}

/**
 * The chat to open in the WhatsApp inbox: their newest chat that is not resolved, which is where Chatwoot puts
 * the tenant's next message; with none, their newest chat (a resolved chat still opens).
 *
 * Not by last activity: resolving a chat writes an activity line, so on 9 Dec the owner's test tenant had six
 * old chats, resolved together on 7 Dec at 14:02, all "newer" than the open chat they actually write in.
 * Newest by id is also how chatwootConversationFor (index.ts) picks the chat the system sends into.
 */
export function pickConversation(conversations: unknown, inbox = WA_INBOX): { id: number } | null {
  const list = ((Array.isArray(conversations) ? conversations : []) as
    { id?: unknown; inbox_id?: unknown; status?: unknown }[])
    .filter((c) => Number(c?.inbox_id) === inbox && Number(c?.id))
    .sort((a, b) => Number(b.id) - Number(a.id));
  const live = list.find((c) => String(c.status ?? "") !== "resolved");
  const pick = live ?? list[0];
  return pick ? { id: Number(pick.id) } : null;
}

export const conversationUrl = (id: number) =>
  `${CHATWOOT_BASE}/app/accounts/${HOMIES_ACCOUNT}/conversations/${id}`;
export const contactUrl = (id: number) =>
  `${CHATWOOT_BASE}/app/accounts/${HOMIES_ACCOUNT}/contacts/${id}`;

/** The OXS details a new contact is made with, as the hourly contact panel writes them. */
export type Tenant = { name?: unknown; building?: unknown; unit?: unknown };

export function newContact(e164: string, t: Tenant) {
  const clean = (v: unknown) => String(v ?? "").replace(/\s+/g, " ").trim().slice(0, 120);
  const name = clean(t.name);
  return {
    name: name || e164,
    phone_number: e164,
    inbox_id: WA_INBOX,
    // scripts/chatwoot_contact_details.py: שם ב-OXS, בניין, דירה.
    custom_attributes: { oxs_name: name, oxs_building: clean(t.building), oxs_unit: clean(t.unit) },
  };
}

// No parameter property (`constructor(readonly status…)`): Node's type stripping, which runs the tests,
// refuses that syntax.
class Refused extends Error {
  status: number;
  constructor(status: number) {
    super(`chatwoot ${status}`);
    this.status = status;
  }
}

/**
 * Find (or make) the tenant's contact and say which Chatwoot page to open. `f` is fetch, passed in so the
 * tests can stand in for Chatwoot. The admin token reads and creates; nothing here posts a message.
 */
export async function chatOpen(f: typeof fetch, token: string, phone: unknown, t: Tenant): Promise<ChatOpen> {
  const e164 = toE164(phone);
  if (!e164) return { ok: false, error: "number" };
  if (!token) return { ok: false, error: "unavailable" };

  const call = async (method: string, path: string, body?: unknown) => {
    const res = await f(`${CHATWOOT_BASE}/api/v1/accounts/${HOMIES_ACCOUNT}${path}`, {
      method,
      headers: { api_access_token: token, "Content-Type": "application/json", Accept: "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(8000),
    });
    return { status: res.status, j: await res.json().catch(() => null) as any };
  };
  const find = async (q: string) => {
    const s = await call("GET", `/contacts/search?q=${encodeURIComponent(q)}&page=1`);
    if (s.status >= 300) throw new Refused(s.status);
    return pickContact(s.j?.payload, e164);
  };

  try {
    let contact = await find(searchTerm(e164));
    let created = false;
    if (!contact) {
      const c = await call("POST", "/contacts", newContact(e164, t));
      const id = Number(c.j?.payload?.contact?.id ?? c.j?.payload?.id ?? c.j?.id ?? 0);
      if (c.status < 300 && id) {
        contact = { id };
        created = true;
      } else if (c.status === 422) {
        // "Phone number has already been taken": Chatwoot has the number under a form the search missed.
        contact = await find(e164);
        if (!contact) return { ok: false, error: "chatwoot", status: 422 };
      } else {
        return { ok: false, error: "chatwoot", status: c.status };
      }
    }
    if (!created) {
      const cv = await call("GET", `/contacts/${contact.id}/conversations`);
      if (cv.status >= 300) return { ok: false, error: "chatwoot", status: cv.status };
      const conv = pickConversation(cv.j?.payload);
      if (conv) return { ok: true, url: conversationUrl(conv.id), kind: "conversation", created: false };
    }
    return { ok: true, url: contactUrl(contact.id), kind: "contact", created };
  } catch (e) {
    return { ok: false, error: "chatwoot", status: e instanceof Refused ? e.status : undefined };
  }
}
