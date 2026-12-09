// 9 Dec (scripts/n8n_whatsapp_payways.py, Homies on chats #182 and #186): three changes to "Decide the routing".
//   moveout v1  a move (a tenant leaving or selling, who needs a no-debt confirmation) goes to שירות וגבייה, which
//               issues it, and no longer to the management team.
//   said v1     a WhatsApp hand-over's words are stamped, so the 09:00 page of a night hand-over says what the tenant
//               wants (#182's page had no such line, and the new owners' details were not in it).
//   address v2  a contact newer than the hourly OXS run has no OXS attributes yet, so the note uses the address the
//               bot's own lookup of the number found (#186's first note said "לא ידועה" for a number OXS has).
// Run exactly as scripts/n8n_handover.py builds it. Made-up tenants only.
//   node --test scripts/check_handover_moveout.test.ts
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
const MON_20 = "2026-12-07T20:00:00+02:00";   // Monday evening, after hours: the note waits for 09:00
const MON_21 = "2026-12-07T21:00:00+02:00";
const TUE_09 = "2026-12-08T09:00:00+02:00";   // the 09:00 page
const TUE_10 = "2026-12-08T10:00:00+02:00";   // office hours

type Json = Record<string, any>;
function route(inp: Json, conv: Json = {}): Json {
  const $ = (name: string) => {
    assert.equal(name, "When handed a conversation");
    return { first: () => ({ json: inp }) };
  };
  const $input = { first: () => ({ json: Object.assign({ id: 1, status: "open", labels: [], meta: {} }, conv) }) };
  return decide($, $input, DT)[0].json;
}
const line = (note: string, head: string) => note.split("\n").find((l) => l.startsWith(head)) || "";
const fresh = { meta: { sender: { phone_number: "+972500000001", custom_attributes: {} } } };
const onFile = { meta: { sender: { phone_number: "+972500000001",
                                   custom_attributes: { oxs_building: "הרצל 112, רמת גן", oxs_unit: "4" } } } };
const MOVE = "עוזבת את הדירה בסוף החודש וצריכה אישור על היעדר חובות. הבעלים החדשים: דנה לוי, 050-0000000, נכנסים ב-1 בינואר";
// What a chat looks like after the first call below has been written: its labels and its stamp.
function after(out: Json, conv: Json) {
  return Object.assign({}, conv, { labels: out.labels, custom_attributes: out.stamp });
}

test("a move goes to שירות וגבייה with no department given, and its label says so", () => {
  const out = route({ mode: "new", reason: "move", now_override: TUE_10, description: MOVE }, fresh);
  assert.equal(out.dept, "collections");
  assert.equal(out.team_id, 4);
  assert.deepEqual(out.labels, ["הועבר-לנציג", "הועבר-לגבייה"]);
  assert.ok(out.note.startsWith("[@שירות וגבייה](mention://team/4/collections) "), out.note);
});

test("a department the bot names still wins over the reason's", () => {
  const out = route({ mode: "new", reason: "move", department: "management", now_override: TUE_10, description: MOVE }, fresh);
  assert.equal(out.dept, "management");
});

test("a WhatsApp hand-over at night: the 09:00 page says what the tenant wants, from the stamp", () => {
  const night = route({ mode: "new", reason: "move", now_override: MON_20, description: MOVE,
                        address: "הרצל 112, רמת גן, דירה 4" }, fresh);
  assert.equal(night.page, false, "at night the note waits");
  assert.equal(night.stamp.handover_said, MOVE);
  const page = route({ mode: "page", now_override: TUE_09 }, after(night, fresh));
  assert.equal(line(page.note, "מה הדייר רוצה: "), "מה הדייר רוצה: " + MOVE);
  assert.ok(page.note.includes("דייר פנה מחוץ לשעות הפעילות ועדיין מחכה."), page.note);
});

test("a contact newer than the hourly OXS run: the bot's own lookup gives the address, on the note and the page", () => {
  const night = route({ mode: "new", reason: "bank_transfer", now_override: MON_20, description: "רוצה לשלם בהעברה",
                        address: "הרצל 112, רמת גן, דירה 4" }, fresh);
  assert.equal(night.stamp.handover_address, "הרצל 112, רמת גן, דירה 4");
  const page = route({ mode: "page", now_override: TUE_09 }, after(night, fresh));
  assert.equal(line(page.note, "כתובת"), "כתובת לפי OXS: הרצל 112, רמת גן, דירה 4");
  const now = route({ mode: "new", reason: "bank_transfer", now_override: TUE_10, description: "רוצה לשלם בהעברה",
                      address: "הרצל 112, רמת גן, דירה 4" }, fresh);
  assert.equal(line(now.note, "כתובת"), "כתובת לפי OXS: הרצל 112, רמת גן, דירה 4");
});

test("the contact's OXS attributes still come first, and nothing at all still says the number is not in OXS", () => {
  const known = route({ mode: "new", reason: "move", now_override: TUE_10, description: MOVE,
                        address: "ביאליק 3, רמת גן, דירה 9" }, onFile);
  assert.equal(line(known.note, "כתובת"), "כתובת לפי OXS: הרצל 112, רמת גן, דירה 4");
  const none = route({ mode: "new", reason: "move", now_override: TUE_10, description: MOVE }, fresh);
  assert.equal(line(none.note, "כתובת"), "כתובת: לא ידועה, המספר לא מופיע ב-OXS.");
});

test("two matters in one night: the page carries both tenants' words", () => {
  const first = route({ mode: "new", reason: "move", now_override: MON_20, description: MOVE }, fresh);
  const second = route({ mode: "new", reason: "billing", now_override: MON_21, description: "צריכה את האישור במייל" },
                       after(first, fresh));
  assert.equal(second.skip, false);
  assert.equal(second.stamp.handover_said, MOVE + " / צריכה את האישור במייל");
  const page = route({ mode: "page", now_override: TUE_09 }, after(second, fresh));
  assert.equal(line(page.note, "מה הדייר רוצה: "), "מה הדייר רוצה: " + MOVE + " / צריכה את האישור במייל");
});

test("more of the same matter at night is added to the page's words", () => {
  const first = route({ mode: "new", reason: "move", now_override: MON_20, description: "עוזבת את הדירה בסוף החודש" }, fresh);
  const more = route({ mode: "new", reason: "move", source: "tool", now_override: MON_21, description: MOVE },
                     after(first, fresh));
  assert.equal(more.addition, true);
  assert.equal(more.stamp.handover_said, "עוזבת את הדירה בסוף החודש / " + MOVE);
});

test("a hand-over a person already answered leaves no words behind for the next one", () => {
  const first = route({ mode: "new", reason: "move", now_override: MON_20, description: MOVE }, fresh);
  const served = route({ mode: "served", now_override: MON_21 }, after(first, fresh));
  const next = route({ mode: "new", reason: "bank_transfer", now_override: TUE_10, description: "פרטי חשבון" },
                     after(served, fresh));
  assert.equal(next.stamp.handover_said, "פרטי חשבון");
});

test("a Voice-inbox note stamps no words, as before (its chat's messages are the caller's words)", () => {
  const out = route({ mode: "new", reason: "move", channel: "voice", now_override: TUE_10, phone: "+972500000001",
                      description: MOVE }, {});
  assert.equal(out.stamp.handover_said, "");
  assert.equal(out.stamp.handover_address, "");
});

test("a phone call still stamps its words and its address for the page", () => {
  const out = route({ mode: "new", reason: "bank_transfer", channel: "phone", now_override: MON_20,
                      address: "הרצל 112 דירה 2", description: "לשלם בהעברה בנקאית" }, fresh);
  assert.equal(out.stamp.handover_said, "לשלם בהעברה בנקאית");
  assert.equal(out.stamp.handover_address, "הרצל 112 דירה 2");
  const page = route({ mode: "page", now_override: TUE_09 }, after(out, fresh));
  assert.equal(line(page.note, "מה הדייר רוצה: "), "מה הדייר רוצה: לשלם בהעברה בנקאית");
});
