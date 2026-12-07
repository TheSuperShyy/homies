// Ticket opened now? (7 Dec, scripts/n8n_whatsapp_askwho.py). Every tenant is asked their name, address and flat,
// and a ticket opens on what they say (Ido and Yariv, after Homies' 6 Dec meeting). This finds the tickets
// open_request opened this turn, so the next steps can hold them against what OXS has for the number: in this
// answer's steps, and in a first draft's that was thrown away (Try again keeps them, and its ticket stays open).
// A ticket folded into one already open is not new, and an answer that opened nothing is no ticket.
// One item per new ticket, { reference }. None: the branch ends here.
const resultOf = (o) => {
  try {
    const x = typeof o === 'string' ? JSON.parse(o) : o;
    const y = Array.isArray(x) ? x[0] : x;
    const r = y.results[0].result;
    return (typeof r === 'string' ? JSON.parse(r) : r) || {};
  } catch (e) {
    return {};
  }
};
const toolOf = (s) => String(((s || {}).action || {}).tool || (s || {}).tool || '');
const openedIn = (steps) => {
  const refs = [];
  for (const s of steps || []) {
    if (toolOf(s) !== 'open_request') continue;
    const r = resultOf((s || {}).observation);
    const ref = String(r.reference || '').trim();
    if (r.ok !== true || !ref || r.opened === false || r.opened_now === false || r.duplicate || r.already_open) continue;
    if (!refs.includes(ref)) refs.push(ref);
  }
  return refs;
};
let first = [];
try {
  first = $('Try again').first().json.first_steps || [];
} catch (e) {
  first = [];
}
const now = (($input.first() || {}).json || {}).intermediateSteps || [];
return openedIn([].concat(first, now)).map((reference) => ({ json: { reference } }));
