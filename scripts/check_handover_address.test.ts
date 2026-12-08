// 8 Dec (address v1, scripts/n8n_handover_address.py): Homies on chat #172, the WhatsApp hand-over note had no
// address and no flat. "Decide the routing" now writes the tenant's building and flat from the contact's OXS
// attributes (oxs_building, oxs_unit), or says the number is not in OXS. Run exactly as scripts/n8n_handover.py
// builds it. Made-up tenants only.
//   node --test scripts/check_handover_address.test.ts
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

// Luxon is not installed here; the same stand-in as scripts/check_labels_he.test.ts (December is UTC+2 in Israel).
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
const TUE_20 = "2026-12-08T20:00:00+02:00";   // Tuesday evening

function note(inp: Record<string, unknown>, conv: Record<string, unknown> = {}) {
  const $ = (name: string) => {
    assert.equal(name, "When handed a conversation");
    return { first: () => ({ json: inp }) };
  };
  const $input = { first: () => ({ json: Object.assign({ id: 1, status: "open", labels: [], meta: {} }, conv) }) };
  return String(decide($, $input, DT)[0].json.note).split("\n");
}
const known = (attrs: Record<string, string>) => ({ meta: { sender: { phone_number: "+972500000001", custom_attributes: attrs } } });
const address = (lines: string[]) => lines.filter((l) => l.startsWith("כתובת"));
const NEW = { mode: "new", reason: "caller_request", now_override: TUE_10, description: "ביקש שיחזרו אליו" };

test("a WhatsApp note names the building and flat OXS holds, right after the phone", () => {
  const lines = note(NEW, known({ oxs_name: "ליאור גנדין", oxs_building: "הרצל 112, רמת גן", oxs_unit: "2" }));
  assert.deepEqual(address(lines), ["כתובת לפי OXS: הרצל 112, רמת גן, דירה 2"]);
  const phone = lines.findIndex((l) => l.startsWith("הטלפון של הדייר: "));
  assert.ok(phone > 0, "no phone line");
  assert.equal(lines[phone + 1], "כתובת לפי OXS: הרצל 112, רמת גן, דירה 2");
});

test("a building with no flat on file, and a flat written with spaces", () => {
  assert.deepEqual(address(note(NEW, known({ oxs_building: "הרצל 112, רמת גן" }))), ["כתובת לפי OXS: הרצל 112, רמת גן"]);
  assert.deepEqual(address(note(NEW, known({ oxs_building: "הרצל 112, רמת גן", oxs_unit: " 2 " }))),
    ["כתובת לפי OXS: הרצל 112, רמת גן, דירה 2"]);
});

test("a number OXS does not know says so, instead of saying nothing", () => {
  for (const conv of [{}, known({}), known({ oxs_building: "", oxs_unit: "" })]) {
    assert.deepEqual(address(note(NEW, conv)), ["כתובת: לא ידועה, המספר לא מופיע ב-OXS."]);
  }
});

test("the 09:00 page of an evening hand-over carries it too", () => {
  const lines = note({ mode: "page", now_override: TUE_10 },
    Object.assign(known({ oxs_building: "הרצל 112, רמת גן", oxs_unit: "2" }),
      { custom_attributes: { handover_at: "2026-12-07T20:00:00+02:00", handover_reason: "caller_request" } }));
  assert.deepEqual(address(lines), ["כתובת לפי OXS: הרצל 112, רמת גן, דירה 2"]);
  const evening = note(Object.assign({}, NEW, { now_override: TUE_20 }), known({ oxs_building: "הרצל 112, רמת גן" }));
  assert.deepEqual(address(evening), ["כתובת לפי OXS: הרצל 112, רמת גן"]);
});

test("voice and phone-call notes keep their own address line, and no OXS line", () => {
  const voice = note(Object.assign({}, NEW, { channel: "voice" }),
    Object.assign(known({ oxs_building: "מקום אחר 1" }), { additional_attributes: { building: "הרצל 112, רמת גן", unit: "2" } }));
  assert.deepEqual(address(voice), ["כתובת: הרצל 112, רמת גן, דירה 2"]);
  const phone = note(Object.assign({}, NEW, { channel: "phone", address: "הרצל 112 דירה 2" }), known({ oxs_building: "מקום אחר 1" }));
  assert.deepEqual(address(phone), ["כתובת: הרצל 112 דירה 2"]);
  const nothing = note(Object.assign({}, NEW, { channel: "voice" }), {});
  assert.deepEqual(address(nothing), []);
});

test("escalations and added details are as they were", () => {
  const conv = Object.assign(known({ oxs_building: "הרצל 112, רמת גן", oxs_unit: "2" }),
    { custom_attributes: { handover_at: "2026-12-08T09:30:00+02:00", handover_reasons: "caller_request",
                           handover_reason: "caller_request", handover_notes: "x" },
      labels: ["הועבר-לנציג", "הועבר-לשירות"] });
  for (const mode of ["escalate1", "escalate2"]) {
    assert.deepEqual(address(note({ mode, now_override: TUE_10 }, conv)), [], mode);
  }
  const more = note(Object.assign({}, NEW, { description: "עוד פרט חדש" }), conv);
  assert.equal(more[0].includes("הדייר הוסיף פרטים"), true);
  assert.deepEqual(address(more), []);
});
