// Feature 23: the dashboard dialer's tick rules, in debt-tools (supabase/functions/debt-tools/dialer.ts).
//   node --test scripts/check_dialer_queue.test.ts
//
// The tick keeps its own copies of the dialer test page's rules (calling hours, the external_id,
// reading Tokomni's answer), because the function cannot import the dashboard. These tests hold
// the two side by side, so neither can change alone.
import { test } from "node:test";
import assert from "node:assert/strict";
import * as tick from "../supabase/functions/debt-tools/dialer.ts";
import * as page from "../dashboard/lib/dialer-rules.ts";

test("calling hours: the tick and the dialer test page agree, minute by minute over a week", () => {
  // Winter (UTC+2) from Sunday 1 Nov 2026, and a summer week (UTC+3) from Sunday 12 Jul 2026.
  for (const start of ["2026-11-01T00:00:00Z", "2026-07-12T00:00:00Z"]) {
    const t0 = Date.parse(start);
    for (let m = 0; m < 7 * 24 * 60; m += 7) {
      const at = new Date(t0 + m * 60_000);
      assert.equal(tick.inCallingHours(at), page.inCallingHours(at), at.toISOString());
    }
  }
});

test("calling hours: Sunday to Thursday 09-19, never Friday or Saturday", () => {
  const at = (iso: string) => tick.inCallingHours(new Date(iso));
  assert.equal(at("2026-11-25T06:59:00Z"), false); // Wednesday 08:59
  assert.equal(at("2026-11-25T07:00:00Z"), true);  // 09:00
  assert.equal(at("2026-11-25T16:59:00Z"), true);  // 18:59
  assert.equal(at("2026-11-25T17:00:00Z"), false); // 19:00, no new call after 7 pm (30 Nov 2026)
  assert.equal(at("2026-11-25T18:00:00Z"), false); // 20:00
  assert.equal(at("2026-11-27T07:00:00Z"), false); // Friday 09:00, no calls on Friday (30 Nov 2026)
  assert.equal(at("2026-11-27T10:59:00Z"), false); // Friday 12:59, open before 30 Nov
  assert.equal(at("2026-11-28T09:00:00Z"), false); // Saturday 11:00
});

test("localOf: residents.phone to Omni's local form, nothing else", () => {
  assert.equal(tick.localOf("+972541234567"), "0541234567");
  assert.equal(tick.localOf("+97231234567"), "031234567");
  for (const bad of ["0541234567", "+639171234567", "", "+9725412345678", "+972-54-1234567"]) {
    assert.equal(tick.localOf(bad), null, bad);
  }
  // The round trip with the test page's own helpers.
  assert.equal(page.e164(tick.localOf("+972541234567")!), "+972541234567");
});

test("externalIdFor, leadsAdded, answerText: the same as the dialer test page's", () => {
  const at = new Date("2026-11-25T09:30:05.123Z");
  for (const id of ["0b1f9a52-3c1e-4d2a-9a77-1f2e3d4c5b6a", null]) {
    assert.equal(tick.externalIdFor(id, at), page.externalIdFor(id, at));
  }
  assert.equal(tick.externalIdFor("r", at), "r-20261125T093005");
  const bodies = [
    '{"inserted_count":1}', '{"inserted_count":0,"blacklisted_items":[{"number":"0541234567"}]}',
    '{"failed_items":[{"reason":"campaign not found"}]}', '{"invalid":[{"error":"number"}]}',
    '{"error_msg":"404 Route Not Found"}', "<html><title>500 Internal Server Error</title></html>",
    "", "not json",
  ];
  for (const b of bodies) {
    assert.equal(tick.leadsAdded(b), page.leadsAdded(b), b);
    assert.equal(tick.answerText(b), page.answerText(b), b);
  }
});

test("sendResult: only a lead Tokomni took, or no answer at all, holds the line", () => {
  assert.equal(tick.sendResult(200, '{"inserted_count":1}'), "ringing");
  assert.equal(tick.sendResult(200, "{}"), "ringing"); // says nothing about the count: as the test page
  assert.equal(tick.sendResult(200, '{"inserted_count":0}'), "failed");
  for (const s of [207, 400, 401, 404, 500, 502]) assert.equal(tick.sendResult(s, "{}"), "failed", String(s));
  // No answer (a timeout): on 16 Nov such a lead rang anyway, so it is treated as sent.
  assert.equal(tick.sendResult(0, "TimeoutError"), "ringing");
});

test("lineOf: busy while a call on 208 has not ended, else quiet since the newest end", () => {
  const ended = (endedAt: string) => ({ status: "ended", createdAt: "2026-11-25T08:00:00Z", endedAt });
  assert.deepEqual(tick.lineOf([]), { busy: false, quietSince: new Date(0).toISOString() });
  assert.deepEqual(tick.lineOf(null), { busy: false, quietSince: new Date(0).toISOString() });
  assert.deepEqual(
    tick.lineOf([ended("2026-11-25T08:01:00.000Z"), ended("2026-11-25T08:05:30.000Z")]),
    { busy: false, quietSince: "2026-11-25T08:05:30.000Z" });
  for (const status of ["queued", "ringing", "in-progress", "forwarding"]) {
    assert.equal(tick.lineOf([ended("2026-11-25T08:01:00Z"), { status, createdAt: "2026-11-25T08:06:00Z" }]).busy,
                 true, status);
  }
});

// ---- the page's list (dashboard/lib/dialer-board.ts) ------------------------------------------
import * as list from "../dashboard/lib/dialer-board.ts";

const person = (phone: string, name: string, extra: Record<string, unknown> = {}) =>
  ({ full_name: name, building: "בר כוכבא 23, תל אביב - יפו", phone, do_not_call: false, ...extra });

test("groupOwing: one row per phone, its flats and months, largest first", () => {
  const charges = [
    { resident_id: "a", period: "2026-09-01", amount: "500", attempts: 1, unit: "4", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "a", period: "2026-10-01", amount: 500, attempts: 2, unit: "4", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "a", period: "2026-10-01", amount: 700, attempts: 0, unit: "9", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "b", period: "2026-10-01", amount: 3000, attempts: 0, unit: "2", residents: person("+972542222222", "משה כהן") },
    { resident_id: "c", period: "2026-10-01", amount: 0, attempts: 0, unit: "1", residents: person("+972543333333", "אפס") },
  ];
  const rows = list.groupOwing(charges as any, []);
  assert.deepEqual(rows.map((r) => [r.phone, r.owed]), [["+972542222222", 3000], ["+972541111111", 1700]]);
  const dana = rows[1];
  assert.deepEqual(dana.units, ["4", "9"]);
  assert.deepEqual(dana.months, ["2026-09", "2026-10"]);
  assert.equal(dana.tries, 2);
  assert.equal(dana.callable, true);
  assert.equal(dana.name, "דנה לוי");
});

test("groupOwing (feature 24): a special payment counts in the amount and is named, never as a month", () => {
  const charges = [
    { resident_id: "a", period: "2025-11-01", amount: 400, attempts: 0, unit: "7", kind: "monthly", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "a", period: "2026-10-01", amount: 600, attempts: 1, unit: "7", kind: "monthly", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "a", period: null, amount: 1273, attempts: 0, unit: "7", kind: "special", label: " קרן  חירום ", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "a", period: null, amount: 297, attempts: 0, unit: "7", kind: "special", label: "שיפוץ לובי", residents: person("+972541111111", "דנה לוי") },
    { resident_id: "b", period: null, amount: 5000, attempts: 4, unit: "2", kind: "special", label: "גבייה מיוחדת", residents: person("+972542222222", "משה כהן") },
  ];
  const rows = list.groupOwing(charges as any, []);
  assert.deepEqual(rows.map((r) => [r.phone, r.owed, r.special]), [["+972542222222", 5000, 5000], ["+972541111111", 2570, 1570]]);
  const [moshe, dana] = rows;
  assert.deepEqual(dana.months, ["2025-11", "2026-10"]);
  assert.deepEqual(dana.specials, ["קרן חירום", "שיפוץ לובי"]);
  assert.deepEqual(moshe.months, []);
  assert.equal(moshe.callable, false);
  assert.equal(list.monthRange(dana.months, "en").range, "Nov 2025 – Oct 2026");
});

test("groupOwing: a couple on one phone is one row, under the one who owes more; do-not-call from either", () => {
  const charges = [
    { resident_id: "h", period: "2026-10-01", amount: 200, attempts: 0, unit: "5", residents: person("+972544444444", "יוסי") },
    { resident_id: "w", period: "2026-10-01", amount: 900, attempts: 0, unit: "5", residents: person("+972544444444", "רחל", { do_not_call: true }) },
  ];
  const [row] = list.groupOwing(charges as any, []);
  assert.equal(row.owed, 1100);
  assert.equal(row.name, "רחל");
  assert.equal(row.dnc, true);
  assert.equal(list.blockOf(row, undefined, "2026-11-25"), "dnc");
});

test("groupOwing: four tries on every open month means the row cannot be ticked", () => {
  const charges = [
    { resident_id: "x", period: "2026-09-01", amount: 100, attempts: 4, unit: "1", residents: person("+972545555555", "x") },
  ];
  const [row] = list.groupOwing(charges as any, []);
  assert.equal(row.callable, false);
  assert.equal(list.blockOf(row, undefined, "2026-11-25"), "tries");
});

test("groupOwing: the last call is the newest outcome of anyone on the number", () => {
  const charges = [
    { resident_id: "h", period: "2026-10-01", amount: 200, attempts: 1, unit: "5", residents: person("+972544444444", "יוסי") },
    { resident_id: "w", period: "2026-10-01", amount: 900, attempts: 1, unit: "5", residents: person("+972544444444", "רחל") },
  ];
  const outcomes = [
    { resident_id: "w", outcome: "promised", created_at: "2026-11-24T10:00:00Z" },
    { resident_id: "h", outcome: "no_answer", created_at: "2026-11-20T10:00:00Z" },
    { resident_id: "w", outcome: "no_answer", created_at: "2026-11-19T10:00:00Z" },
  ];
  const [row] = list.groupOwing(charges as any, outcomes);
  assert.equal(row.last?.outcome, "promised");
});

test("blockOf and todayByPhone: queued or already rang today cannot be ticked again", () => {
  const [row] = list.groupOwing([
    { resident_id: "a", period: "2026-10-01", amount: 100, attempts: 0, unit: "1", residents: person("+972541111111", "a") },
  ] as any, []);
  const day = list.israelDate(new Date("2026-11-25T08:00:00Z"));
  assert.equal(day, "2026-11-25");
  const call = (status: string, pressed_at: string, sent_at: string | null = pressed_at) => ({
    id: status + pressed_at, phone: row.phone, name: "a", status, why: null, pressed_by: "x@y", pressed_at,
    sent_at, answered_at: null, ended_at: null, outcome: null, interaction_id: null, attempt: 1, amount: 100,
  });
  const at = (calls: any[]) => list.blockOf(row, list.todayByPhone(calls, day).get(row.phone), day);
  assert.equal(at([]), null);
  assert.equal(at([call("waiting", "2026-11-25T07:30:00Z", null)]), "queued");
  assert.equal(at([call("ringing", "2026-11-25T07:30:00Z")]), "queued");
  assert.equal(at([call("no_answer", "2026-11-25T07:30:00Z")]), "today");
  assert.equal(at([call("done", "2026-11-25T07:30:00Z")]), "today");
  // Skipped, refused or cancelled today never rang: it may be pressed again.
  for (const s of ["skipped", "failed", "cancelled"]) assert.equal(at([call(s, "2026-11-25T07:30:00Z")]), null, s);
  // Yesterday in Israel (22:30 UTC on the 24th is 00:30 on the 25th, so this one is the 24th).
  assert.equal(at([call("no_answer", "2026-11-24T21:30:00Z")]), null);
  assert.equal(at([call("no_answer", "2026-11-24T22:30:00Z")]), "today");
});

test("the day filter (3 Dec): only a real day up to today is shown, and its window holds all of it", () => {
  const today = "2026-12-03";
  assert.equal(list.pickDay(undefined, today), today);
  assert.equal(list.pickDay("", today), today);
  assert.equal(list.pickDay("2026-12-02", today), "2026-12-02");
  assert.equal(list.pickDay(" 2026-11-26 ", today), "2026-11-26");
  assert.equal(list.pickDay(today, today), today);
  // A day still to come is today; so is anything that is not a day (Date() would roll 30 Feb to March).
  assert.equal(list.pickDay("2026-12-04", today), today);
  for (const bad of ["2026-02-30", "2026-13-01", "2026-12-2", "yesterday", "2026-12-02T00:00"]) {
    assert.equal(list.pickDay(bad, today), today, bad);
  }
  // Yesterday across a month, a year and a leap day.
  assert.equal(list.shiftDay("2026-12-01", -1), "2026-11-30");
  assert.equal(list.shiftDay("2027-01-01", -1), "2026-12-31");
  assert.equal(list.shiftDay("2028-03-01", -1), "2028-02-29");
  // The query's window holds the whole Israel day, in winter (UTC+2) and in summer (UTC+3).
  for (const [d, first, last] of [
    ["2026-12-02", "2026-12-01T22:00:00Z", "2026-12-02T21:59:59Z"],
    ["2026-07-15", "2026-07-14T21:00:00Z", "2026-07-15T20:59:59Z"],
  ]) {
    assert.equal(list.israelDate(first), d);
    assert.equal(list.israelDate(new Date(Date.parse(first) - 1000)), list.shiftDay(d, -1));
    assert.equal(list.israelDate(last), d);
    assert.equal(list.israelDate(new Date(Date.parse(last) + 1000)), list.shiftDay(d, 1));
    const w = list.dayWindow(d);
    assert.ok(Date.parse(w.from) <= Date.parse(first) && Date.parse(last) < Date.parse(w.to), d);
  }
});

test("the day filter: the cards count the calls sent to ring on that Israel day, as today's always did", () => {
  const call = (i: number, status: string, sent_at: string | null) => ({
    id: String(i), phone: "+972541111111", name: "a", status, why: null, pressed_by: "x@y",
    pressed_at: sent_at ?? "2026-12-02T08:00:00Z", sent_at, answered_at: null, ended_at: null, outcome: null,
    interaction_id: null, attempt: 1, amount: 100,
  });
  const calls = [
    call(1, "done", "2026-12-02T12:22:00Z"), call(2, "done", "2026-12-02T13:01:00Z"),
    call(3, "no_answer", "2026-12-02T09:00:00Z"), call(4, "ringing", "2026-12-02T14:00:00Z"),
    // Never rang: not counted.
    call(5, "skipped", null), call(6, "failed", "2026-12-02T10:00:00Z"), call(7, "cancelled", null),
    call(8, "done", "2026-12-01T21:30:00Z"),      // 23:30 on 1 Dec in Israel
    call(9, "no_answer", "2026-12-02T22:30:00Z"), // 00:30 on 3 Dec in Israel
  ];
  assert.deepEqual(list.dayCounts(calls as any, "2026-12-02"), { called: 4, answered: 2, noAnswer: 1 });
  assert.deepEqual(list.dayCounts(calls as any, "2026-12-01"), { called: 1, answered: 1, noAnswer: 0 });
  assert.deepEqual(list.dayCounts(calls as any, "2026-12-03"), { called: 1, answered: 0, noAnswer: 1 });
  assert.deepEqual(list.dayCounts([], "2026-12-02"), { called: 0, answered: 0, noAnswer: 0 });
});

test("skipSummary and parseSummary: the press's reasons survive the URL", () => {
  const s = list.skipSummary([{ why: "today" }, { why: "paid" }, { why: "today" }, {}]);
  assert.equal(s, "today:2,paid:1,other:1");
  assert.deepEqual(list.parseSummary(s), [["today", 2], ["paid", 1], ["other", 1]]);
  assert.deepEqual(list.parseSummary(""), []);
  assert.deepEqual(list.parseSummary("junk,a:0,b:x"), []);
});

test("matches: a name, a building or a flat, or the phone however its digits are typed", () => {
  const [row] = list.groupOwing([
    { resident_id: "a", period: "2026-10-01", amount: 100, attempts: 0, unit: "12", residents: person("+972541234567", "עידו קליקס") },
  ] as any, []);
  for (const q of ["", "עידו", "קליקס", "כוכבא", "12", "054-123", "0541234567", "972541234567", "4567"]) {
    assert.equal(list.matches(row, q), true, q);
  }
  for (const q of ["משה", "0549999", "רוטשילד"]) assert.equal(list.matches(row, q), false, q);
});

test("monthRange: a short range in place of the month list, every month kept for the tooltip", () => {
  assert.deepEqual(list.monthRange(["2026-10", "2026-07", "2026-08", "2026-10"], "en"),
    { range: "Jul–Oct 2026", full: "Jul 2026, Aug 2026, Oct 2026" });
  assert.equal(list.monthRange(["2026-10"], "en").range, "Oct 2026");
  assert.equal(list.monthRange(["2025-11", "2026-02"], "en").range, "Nov 2025 – Feb 2026");
  assert.equal(list.monthRange(["2026-01", "2026-04", "2026-10"], "he").range, "ינואר–אוקטובר 2026");
  assert.deepEqual(list.monthRange([], "he"), { range: "", full: "" });
  assert.deepEqual(list.monthRange(["junk"], "en"), { range: "", full: "" });
});
