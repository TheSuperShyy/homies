// Differs from OXS? (7 Dec, scripts/n8n_whatsapp_askwho.py). The ticket opened on what the tenant said: Read the new
// ticket has its building, flat and name as open_request stored them. Who is writing? has what OXS holds for the
// number. When the two are not the same, the team gets a private note in the conversation, and the ticket stays as
// the tenant said (Ido and Yariv). Nobody on file for the number: nothing to compare, no note.
//   A flat counts as the same when the building is one of the number's on file and the flat is that building's, or
//   was not given. A name counts as the same when the words of one are all in the other ("אסף" of "אסף קליקס"), or
//   when one is in Hebrew letters and the other in Latin ones, which cannot be compared.
// One item per ticket that differs, { reference, note }. None: the branch ends here.
const norm = (s) => String(s == null ? '' : s).replace(/["'׳״‘’“”]/g, '').replace(/\s+/g, ' ').trim();
const flat = (s) => norm(s).replace(/^דירה\s*/, '').replace(/^0+(?=\d)/, '').toLowerCase();
const words = (s) => norm(s).toLowerCase().replace(/[.,;:()]/g, ' ').split(' ').filter(Boolean);
const script = (s) => (/[א-ת]/.test(s) ? 'he' : /[a-z]/i.test(s) ? 'latin' : '');
const sameName = (a, b) => {
  const x = words(a);
  const y = words(b);
  if (!x.length || !y.length || script(a) !== script(b)) return true;
  return x.every((w) => y.includes(w)) || y.every((w) => x.includes(w));
};
const place = (building, unit) => norm(building) + (flat(unit) ? ', דירה ' + norm(unit) : ', בלי מספר דירה');
const differs = (ticket, rows) => {
  const t = ticket || {};
  const onFile = (rows || []).filter((r) => r && (r.full_name || r.building));
  if (!onFile.length || !norm(t.reference) || !norm(t.building)) return null;
  const sameFlat = onFile.some((r) => norm(r.building) === norm(t.building)
    && (!flat(t.reported_unit) || flat(r.unit) === flat(t.reported_unit)));
  const sameWho = !norm(t.reported_by_name) || onFile.some((r) => sameName(t.reported_by_name, r.full_name));
  if (sameFlat && sameWho) return null;
  const file = onFile.length === 1
    ? place(onFile[0].building, onFile[0].unit)
    : 'עם כמה דירות: ' + onFile.map((r) => place(r.building, r.unit)).join('; ');
  return [
    'הפרטים שהפונה מסר שונים ממה שרשום ב-OXS למספר הזה.',
    'הפונה מסר: ' + (norm(t.reported_by_name) || 'בלי שם') + ', ' + place(t.building, t.reported_unit) + '.',
    'ב-OXS רשום: ' + norm(onFile[0].full_name) + ', ' + file + '.',
    'הקריאה ' + norm(t.reference) + ' נפתחה לפי מה שהפונה מסר.',
  ].join('\n');
};
let rows = [];
try {
  rows = $('Who is writing?').all().map((i) => i.json);
} catch (e) {
  rows = [];
}
const out = [];
for (const item of $input.all()) {
  const note = differs(item.json, rows);
  if (note) out.push({ json: { reference: norm(item.json.reference), note } });
}
return out;
