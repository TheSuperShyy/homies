// 8 Dec (update template v1, scripts/n8n_handover_template.py): Eden on chats #178-#179 asked whether a phone
// caller's bank details take a template first and the details after. They take one message: the note of a phone
// call handed over in the tenant's WhatsApp chat names homies_request_update_he (UTILITY), whose blank carries the
// team's own words, and no longer homies_message_he (MARKETING, Meta's per-user limit). Run exactly as
// scripts/n8n_handover.py builds it. Made-up tenants only.
//   node --test scripts/check_handover_template.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// A Windows checkout has CRLF line endings; what goes live is LF.
const HANDOVER_PY = readFileSync(new URL("./n8n_handover.py", import.meta.url), "utf8").replace(/\r\n/g, "\n");
const DECIDE = (() => {
  const m = HANDOVER_PY.match(/^DECIDE = r"""\n([\s\S]*?)\n"""$/m);
  assert.ok(m, "DECIDE not found in n8n_handover.py");
  return m[1];
})();

// Luxon is not installed here; the same stand-in as scripts/check_handover_address.test.ts (December is UTC+2).
class DT {
  ms: number;
  constructor(ms: number) { this.ms = ms; }
  static fromISO(s: string) { return new DT(Date.parse(s)); }
  static now() { return new DT(Date.now()); }
  get isValid() { return Number.isFinite(this.ms); }
  setZone() { return new DT(this.ms); }
  private get il() { return new Date(this.ms + 2 * 3600e3); }
  get hour() { return this.il.getUTCHours(); }
  get weekday() { const d = this.il.getUTCDay(); return d === 0 ? 7 : d; }
  diff(o: DT, unit: string) { const m = (this.ms - o.ms) / 60e3; return unit === "hours" ? { hours: m / 60 } : { minutes: m }; }
  toISO() { return new Date(this.ms).toISOString(); }
}
const decide = new Function("$", "$input", "DateTime", DECIDE);
const TUE_10 = "2026-12-08T10:00:00+02:00";   // Tuesday, office hours

function note(inp: Record<string, unknown>, conv: Record<string, unknown> = {}) {
  const $ = (name: string) => {
    assert.equal(name, "When handed a conversation");
    return { first: () => ({ json: inp }) };
  };
  const $input = { first: () => ({ json: Object.assign({ id: 1, status: "open", labels: [], meta: {} }, conv) }) };
  return String(decide($, $input, DT)[0].json.note);
}
const todo = (text: string) => text.split("\n").find((l) => l.startsWith("מה לעשות")) || "";
const tenant = { meta: { sender: { phone_number: "+972500000001", custom_attributes: {} } } };
const call = (reason: string, more: Record<string, unknown> = {}) => Object.assign(
  { mode: "new", reason, channel: "phone", now_override: TUE_10, address: "הרצל 112 דירה 2",
    description: "ליאור גנדין: לשלם בהעברה בנקאית" }, more);
const ONE = " זאת הודעה אחת, ולא צריך לחכות שהוא יענה קודם.";

test("a phone caller's bank transfer: the update template, with the account details in it, as one message", () => {
  const text = note(call("bank_transfer"), tenant);
  const line = todo(text);
  assert.ok(line.includes("שולחים לו כאן את פרטי החשבון של הבניין שלו."), line);
  assert.ok(line.includes("בוחרים את התבנית homies_request_update_he וכותבים בה את פרטי החשבון, בשורה אחת." + ONE), line);
  assert.ok(!text.includes("homies_message_he"), "the MARKETING template is still named");
});

test("any other phone hand-over names the same template for the message", () => {
  for (const reason of ["caller_request", "payment", "other"]) {
    const line = todo(note(call(reason), tenant));
    assert.ok(line.includes("בוחרים את התבנית homies_request_update_he וכותבים בה את ההודעה, בשורה אחת." + ONE), reason);
    assert.ok(!line.includes("homies_message_he"), reason);
  }
});

test("an emergency phone hand-over keeps its call-now words and its 10-minute line", () => {
  const line = todo(note(call("emergency"), tenant));
  assert.ok(line.includes("עונים לו כאן עכשיו, או מתקשרים אליו למספר שלמעלה."), line);
  assert.ok(line.includes("homies_request_update_he"), line);
  assert.ok(line.endsWith(" אם אף אחד לא עונה תוך 10 דקות, ההנהלה מקבלת את זה גם."), line);
});

test("WhatsApp and Voice-inbox notes name no template, as before", () => {
  const wa = note({ mode: "new", reason: "bank_transfer", now_override: TUE_10, description: "פרטי חשבון" }, tenant);
  assert.equal(todo(wa), "מה לעשות: לשלוח לדייר כאן, בשיחה הזאת, את פרטי החשבון של הבניין שלו."
    + " ברגע שמישהו מכם עונה, הבוט מפסיק לענות לו. עד אז הבוט ממשיך לענות לו במקומכם.");
  const voice = note({ mode: "new", reason: "bank_transfer", channel: "voice", now_override: TUE_10,
                       phone: "+972500000001", description: "פרטי חשבון" }, {});
  assert.ok(todo(voice).startsWith("מה לעשות: זאת הייתה שיחת טלפון עם הבוט והיא כבר נגמרה"), todo(voice));
  for (const text of [wa, voice]) assert.ok(!text.includes("homies_"), text);
});
