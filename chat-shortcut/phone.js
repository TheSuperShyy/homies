// Phone numbers for the chat shortcut: whatever OXS, a link or a person typed, as one E.164 number.
//
// The same rule as identity.ts phoneOf() and chatwoot_contact_details.py phone_of(), with one addition for
// WhatsApp links. Israeli numbers lose their trunk 0 after +972: a contact saved as +9720545... still
// delivers, but the tenant's reply comes from +972545... and lands in another chat (6 Dec, #155 and #153).
//
//   "054-123-4567"           -> +972541234567   (Israeli, national)
//   "+972 54-123-4567"       -> +972541234567
//   "+9720541234567"         -> +972541234567   (the trunk 0 dropped)
//   "00972541234567"         -> +972541234567
//   "972541234567"           -> +972541234567   (a WhatsApp link's digits)
//   "541234567"              -> +972541234567
//   "+63 917 123 4567"       -> +639171234567   (another country, kept)
//   "639171234567"           -> +639171234567   (a WhatsApp link's digits for another country)
//   "hello", "12"            -> null

export function toE164(value) {
  const s = String(value ?? '').trim();
  let d = s.replace(/\D+/g, '');
  if (!d) return null;
  if (d.startsWith('00')) d = d.slice(2);            // 00 is the international prefix
  else if (!s.startsWith('+') && d.startsWith('0')) d = '972' + d.replace(/^0+/, '');  // national Israeli
  if (d.startsWith('972')) {
    const n = d.slice(3).replace(/^0+/, '');
    return /^\d{8,9}$/.test(n) ? '+972' + n : null;
  }
  if (!s.startsWith('+') && /^\d{8,9}$/.test(d)) return '+972' + d;  // Israeli without its 0
  return /^\d{10,15}$/.test(d) ? '+' + d : null;       // another country (WhatsApp links carry no "+")
}

// "054-123-4567" for an Israeli number, the E.164 form for any other.
export function display(e164) {
  if (!e164) return '';
  if (!e164.startsWith('+972')) return e164;
  const n = '0' + e164.slice(4);
  return n.length === 10 ? `${n.slice(0, 3)}-${n.slice(3, 6)}-${n.slice(6)}`
                         : `${n.slice(0, 2)}-${n.slice(2, 5)}-${n.slice(5)}`;
}

// What to search Chatwoot for: the digits after the country code, so a contact saved as +9720545...
// (before the merge on 6 Dec) is found as well as +972545...
export function searchTerm(e164) {
  return e164.startsWith('+972') ? e164.slice(4) : e164.slice(1);
}

// The number inside a link someone clicked or right-clicked: WhatsApp Web, api.whatsapp.com, wa.me,
// whatsapp:// (the desktop app) or tel:. Anything else gives back the text as it is.
export function phoneFromLink(href) {
  const h = String(href ?? '').trim();
  const q = h.match(/[?&]phone=([^&#]*)/i);
  if (q) return decodeURIComponent(q[1].replace(/\+/g, '%2B'));
  const wa = h.match(/^https?:\/\/(?:www\.)?wa\.me\/([^/?#]+)/i);
  if (wa) return decodeURIComponent(wa[1]);
  const tel = h.match(/^tel:(.+)$/i);
  if (tel) return decodeURIComponent(tel[1]);
  return h;
}
