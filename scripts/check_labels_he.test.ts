// 6 Dec: Chatwoot's labels carry Hebrew names (Homies' onboarding meeting), and the code keeps its English keys
// (scripts/n8n_labels_he.py). These run the code as deployed: the shared rules file, and "Decide the routing"
// exactly as scripts/n8n_handover.py builds it. Made-up conversations only.
//   node --test scripts/check_labels_he.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// A Windows checkout has CRLF line endings; what goes live is LF.
const read = (file: string) => readFileSync(new URL(file, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const RULES = read("./n8n_handover_rules.js");
const HANDOVER_PY = read("./n8n_handover.py");
const HEALTH_PY = read("./n8n_bot_health.py");
const HANDBACK_PY = read("./n8n_handback_escalate.py");

const R = new Function(`${RULES}
return { labelNames, labelKey, labelHe, isOpenHandover };`)();
const NAMES: Record<string, string> = R.labelNames();

const BLOCK = (text: string) => {
  const m = text.match(/\/\/ --- labels in Hebrew \(6 Dec\) ---\n[\s\S]*?\/\/ --- end labels ---\n/);
  assert.ok(m, "the labels block is missing");
  return m[0];
};
const DECIDE = (() => {
  const m = HANDOVER_PY.match(/^DECIDE = r"""\n([\s\S]*?)\n"""$/m);
  assert.ok(m, "DECIDE not found in n8n_handover.py");
  return m[1];
})();

test("the nine labels, each with one Hebrew name Chatwoot accepts", () => {
  assert.deepEqual(Object.keys(NAMES).sort(), ["after-hours", "bank-transfer", "bot-off", "escalated", "handover",
    "handover-collections", "handover-management", "handover-operations", "handover-service"]);
  const titles = Object.values(NAMES);
  assert.equal(new Set(titles).size, titles.length, "two labels share a name");
  for (const t of titles) {
    // app/models/label.rb: letters, digits, _ and -, stored lower-case.
    assert.match(t, /^[\p{L}\p{N}_-]+$/u, t);
    assert.equal(t, t.toLowerCase());
    assert.ok(!(t in NAMES), `${t} is also a key`);
  }
});

test("labelKey reads the Hebrew name and the old English one alike; labelHe writes Hebrew", () => {
  for (const [key, he] of Object.entries(NAMES)) {
    assert.equal(R.labelKey(he), key);
    assert.equal(R.labelKey(key), key);
    assert.equal(R.labelHe(key), he);
  }
  // A label of the office's own is left as it is, both ways.
  assert.equal(R.labelKey("דחוף"), "דחוף");
  assert.equal(R.labelHe("דחוף"), "דחוף");
});

test("an open hand-over is found by either name", () => {
  assert.equal(R.isOpenHandover({ status: "open", labels: ["הועבר-לנציג", "הועבר-לשירות"] }), true);
  assert.equal(R.isOpenHandover({ status: "open", labels: ["handover"] }), true);
  assert.equal(R.isOpenHandover({ status: "open", labels: ["הועבר-לשירות"] }), false);
  assert.equal(R.isOpenHandover({ status: "resolved", labels: ["הועבר-לנציג"] }), false);
});

test("every copy of the three functions is the rules file's", () => {
  assert.equal(BLOCK(DECIDE), BLOCK(RULES));
});

test("the two Chatwoot reads ask for the handover label by its Hebrew name", () => {
  const filter = new RegExp(`\\{"name": "labels\\[\\]", "value": "${NAMES["handover"]}"\\}`);
  assert.match(HEALTH_PY, filter, "n8n_bot_health.py");
  assert.match(HANDBACK_PY, filter, "n8n_handback_escalate.py");
  assert.doesNotMatch(HEALTH_PY + HANDBACK_PY, /"labels\[\]", "value": "handover"/);
  // Decide what to tell reads bot-off through the rules' labelKey.
  assert.match(HEALTH_PY, /\(c\.labels \|\| \[\]\)\.map\(labelKey\)\.includes\('bot-off'\)/);
});

// --- "Decide the routing", run as n8n runs it ---------------------------------------------------
// Luxon is not installed here; the code uses fromISO, now, setZone, weekday, hour, diff and toISO. December is
// UTC+2 in Israel, and every moment below is in December.
class DT {
  ms: number;
  constructor(ms: number, _local = false) { this.ms = ms; }
  static fromISO(s: string, opts?: { zone?: string }) { return new DT(Date.parse(s), !!(opts && opts.zone)); }
  static now() { return new DT(Date.now()); }
  get isValid() { return Number.isFinite(this.ms); }
  setZone() { return new DT(this.ms, true); }
  private get il() { return new Date(this.ms + 2 * 3600e3); }
  get hour() { return this.il.getUTCHours(); }
  get weekday() { const d = this.il.getUTCDay(); return d === 0 ? 7 : d; }
  diff(o: DT, unit: string) { const m = (this.ms - o.ms) / 60e3; return unit === "hours" ? { hours: m / 60 } : { minutes: m }; }
  toISO() { return new Date(this.ms).toISOString(); }
}
const decide = new Function("$", "$input", "DateTime", DECIDE);
const MON_10 = "2026-12-07T10:00:00+02:00";   // Monday, office hours
const MON_20 = "2026-12-07T20:00:00+02:00";   // Monday evening

function route(inp: Record<string, unknown>, conv: Record<string, unknown>) {
  const $ = (name: string) => {
    assert.equal(name, "When handed a conversation");
    return { first: () => ({ json: inp }) };
  };
  const $input = { first: () => ({ json: Object.assign({ id: 1, status: "open", labels: [], meta: {} }, conv) }) };
  return decide($, $input, DT)[0].json;
}

test("a new hand-over is labelled in Hebrew: הועבר-לנציג and the department's label", () => {
  const out = route({ mode: "new", reason: "other", now_override: MON_10, description: "רוצה לדבר עם נציג" }, {});
  assert.equal(out.skip, false);
  assert.deepEqual(out.labels, ["הועבר-לנציג", "הועבר-לשירות"]);
});

test("after hours adds מחוץ-לשעות; a bank transfer adds העברה-בנקאית and goes to גבייה", () => {
  // A contract: a move goes to שירות וגבייה since moveout v1 (9 Dec, scripts/check_handover_moveout.test.ts).
  const night = route({ mode: "new", reason: "contract", now_override: MON_20 }, {});
  assert.deepEqual(night.labels, ["הועבר-לנציג", "הועבר-להנהלה", "מחוץ-לשעות"]);
  const bank = route({ mode: "new", reason: "bank_transfer", now_override: MON_10 }, {});
  assert.deepEqual(bank.labels, ["הועבר-לנציג", "הועבר-לגבייה", "העברה-בנקאית"]);
});

test("an escalation adds לא-נענה-בזמן", () => {
  const out = route({ mode: "escalate1", now_override: MON_10 },
    { labels: ["הועבר-לנציג", "הועבר-לתפעול"], custom_attributes: { handover_department: "operations" } });
  assert.deepEqual(out.labels, ["הועבר-לנציג", "הועבר-לתפעול", "לא-נענה-בזמן"]);
});

test("a chat still carrying the English names is read the same, and written back in Hebrew", () => {
  const out = route({ mode: "escalate1", now_override: MON_10 },
    { labels: ["handover", "handover-operations", "דחוף"], custom_attributes: { handover_department: "operations" } });
  assert.deepEqual(out.labels, ["הועבר-לנציג", "הועבר-לתפעול", "דחוף", "לא-נענה-בזמן"]);
});

test("served takes off every hand-over label in either name, and keeps the bank transfer and the office's own", () => {
  for (const labels of [["הועבר-לנציג", "הועבר-לגבייה", "מחוץ-לשעות", "לא-נענה-בזמן", "העברה-בנקאית", "דחוף"],
                        ["handover", "handover-collections", "after-hours", "escalated", "bank-transfer", "דחוף"]]) {
    const out = route({ mode: "served", now_override: MON_10 }, { labels });
    assert.deepEqual(out.labels, ["העברה-בנקאית", "דחוף"], labels.join(","));
  }
});

test("the duplicate guard sees an open hand-over by either name", () => {
  for (const name of ["הועבר-לנציג", "handover"]) {
    const out = route({ mode: "new", reason: "billing", now_override: MON_10 },
      { labels: [name, "הועבר-לגבייה"],
        custom_attributes: { handover_at: "2026-12-07T09:30:00+02:00", handover_reasons: "billing" } });
    assert.equal(out.skip, true, name);
  }
});

test("a move to another department leaves one department label", () => {
  const out = route({ mode: "new", reason: "emergency", now_override: MON_10 },
    { labels: ["הועבר-לנציג", "הועבר-לשירות"],
      custom_attributes: { handover_at: "2026-12-07T09:30:00+02:00", handover_reasons: "other" } });
  assert.deepEqual(out.labels, ["הועבר-לנציג", "הועבר-לתפעול"]);
});
