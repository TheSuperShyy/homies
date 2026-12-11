// Feature 27 (9 Dec): the Tenants page, where a person finds a tenant OXS knows and presses "Message" to
// open the tenant's WhatsApp chat in Chatwoot. The owner, 7 Dec, of the chat shortcut that does this from
// OXS: "no i want that in the voice agent dashboard".
//
// The page's pure parts: how a search becomes filters, which rows really match, and how a number is shown.
// No imports, so scripts/check_tenants.test.ts can run it under Node.

/** Where a "Message" may send the browser: Homies' account in Chatwoot, and nowhere else. */
export const CHATWOOT_APP = 'https://chat.srv1879140.hstgr.cloud/app/accounts/2/';

export type Tenant = {
  id: string; full_name: string | null; phone: string | null; building: string | null; unit: string | null;
  payer_role?: string | null;
};

/**
 * The label of a tenant's role in OXS (051's residents.payer_role, OXS's payerType, copied every hour):
 * renter, owner or manager. The owner, 10 Dec: "ok show renter or owner on the tenants page of course".
 * Null for a row OXS gave no role, which the page shows as a dash.
 */
export function roleKey(role: string | null | undefined):
  'tenants.role.renter' | 'tenants.role.owner' | 'tenants.role.manager' | null {
  if (role === 'renter') return 'tenants.role.renter';
  if (role === 'owner') return 'tenants.role.owner';
  if (role === 'manager') return 'tenants.role.manager';
  return null;
}

/**
 * The words of a search, safe inside PostgREST's `or=(…)`. A comma or a bracket there does not fail, it
 * silently turns the rest into more filter clauses, and `%` `_` are ilike's own wildcards; all of them
 * become spaces (the search page's rule). At most five words.
 */
export function words(raw: string): string[] {
  return String(raw ?? '').replace(/[,()"'\\%_*]/g, ' ').split(/\s+/).filter(Boolean).slice(0, 5);
}

/**
 * A word that is part of a phone number: four digits or more, once dashes, dots and a plus are gone. It is
 * matched against the digits after the country code, so "050-1234567", "0501234567" and "+972501234567"
 * all find the tenant whose number is stored as +972501234567.
 */
export function phoneDigits(word: string): string | null {
  let d = String(word ?? '').replace(/[-.+]/g, '');
  if (!/^\d{4,}$/.test(d)) return null;
  if (d.startsWith('00')) d = d.slice(2);
  if (d.startsWith('972')) d = d.slice(3);
  return d.replace(/^0+/, '') || null;
}

/** A short number (a flat, or a house number): up to three digits, maybe with a letter, as in 12א. */
const isShort = (w: string) => /^\d{1,3}[א-ת]?$/.test(w);

/** One word as a PostgREST `or` filter. The page ANDs the words: two `or` params are both applied. */
export function orFor(word: string): string {
  const digits = phoneDigits(word);
  if (digits) return `phone.ilike.%${digits}%`;
  if (isShort(word)) return `unit.eq.${word},building.ilike.%${word}%`;
  return `full_name.ilike.%${word}%,building.ilike.%${word}%`;
}

const lower = (s: string | null | undefined) => String(s ?? '').toLocaleLowerCase('he');

/**
 * Whether a row really matches every word. The database's filter is loose on purpose: "2" there is any
 * building with a 2 in it. Here a short number must be the flat, or a whole number in the building's name,
 * so "בר כוכבא 23 2" is flat 2 of that building and not every flat in it.
 */
export function keep(row: Tenant, ws: string[]): boolean {
  const phone = String(row.phone ?? '').replace(/\D+/g, '');
  const tokens = lower(row.building).split(/[^0-9א-תa-z]+/i).filter(Boolean);
  return ws.every((w) => {
    const digits = phoneDigits(w);
    if (digits) return phone.includes(digits);
    if (isShort(w)) return String(row.unit ?? '').trim() === w || tokens.includes(lower(w));
    return lower(row.full_name).includes(lower(w)) || lower(row.building).includes(lower(w));
  });
}

const collator = new Intl.Collator('he', { numeric: true, sensitivity: 'base' });

/** By building, then flat as a number (2 before 10), then name. */
export function byPlace(a: Tenant, b: Tenant): number {
  return collator.compare(a.building ?? '', b.building ?? '')
    || collator.compare(String(a.unit ?? ''), String(b.unit ?? ''))
    || collator.compare(a.full_name ?? '', b.full_name ?? '');
}

/** "054-123-4567" for an Israeli number, the E.164 form for any other. */
export function display(e164: string | null | undefined): string {
  const p = String(e164 ?? '');
  if (!p.startsWith('+972')) return p;
  const n = '0' + p.slice(4);
  return n.length === 10 ? `${n.slice(0, 3)}-${n.slice(3, 6)}-${n.slice(6)}`
                         : `${n.slice(0, 2)}-${n.slice(2, 5)}-${n.slice(5)}`;
}

/**
 * Whether WhatsApp can reach the number. An Israeli landline (02, 03, 04, 08, 09) cannot, so its row has no
 * button. 07x numbers can be on WhatsApp (Homies' own 077 is), and mobiles and foreign numbers keep it.
 */
export function canWhatsApp(e164: string | null | undefined): boolean {
  const p = String(e164 ?? '');
  if (!/^\+\d{8,15}$/.test(p)) return false;
  return !/^\+972[23489]/.test(p);
}

/** Only ever back to the Tenants page, whatever the form carries. */
export function backTo(v: unknown): string {
  const s = String(v ?? '');
  return /^\/tenants(\?[^#\s]*)?$/.test(s) ? s : '/tenants';
}

/** The page the form came from, with this press's error in place of any earlier one. */
export function withError(back: string, code: string, why = ''): string {
  const [path, query = ''] = back.split('?');
  const q = new URLSearchParams(query);
  q.delete('e');
  q.delete('w');
  q.set('e', code);
  if (why) q.set('w', why.slice(0, 40));
  return `${path}?${q.toString()}`;
}

/** The Chatwoot page the system answered with, if it is one of Homies' own; anything else is refused. */
export function chatwootPage(url: unknown): string | null {
  const s = String(url ?? '');
  return s.startsWith(CHATWOOT_APP) && /^[\w/:.-]+$/.test(s) ? s : null;
}
