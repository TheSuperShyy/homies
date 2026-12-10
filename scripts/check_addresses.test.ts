// Corner buildings' second addresses (10 Dec 2026, Homies via the owner, WhatsApp chat 190):
// supabase/functions/debt-tools/addresses.ts, read by matchBuilding() in index.ts.
//   node --test scripts/check_addresses.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { SECOND_ADDRESSES, secondAddressIn, secondAddressNote, secondAddressText } from "../supabase/functions/debt-tools/addresses.ts";

const INDEX = readFileSync(new URL("../supabase/functions/debt-tools/index.ts", import.meta.url), "utf8").replace(/\r\n/g, "\n");

// index.ts's norm(), the same text: the street is compared through it on both sides.
const NORM_SRC = `function norm(value: unknown): string {
  return String(value ?? "")
    .replace(/["'\`׳״]/g, "")
    .replace(/(^|\\s)(רחוב|רח)(\\s|$)/g, " ")
    .replace(/\\s+/g, " ")
    .trim();
}`;
function norm(value: unknown): string {
  return String(value ?? "")
    .replace(/["'`׳״]/g, "")
    .replace(/(^|\s)(רחוב|רח)(\s|$)/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

test("norm here is index.ts's norm, character for character", () => {
  assert.ok(INDEX.includes(NORM_SRC), "index.ts's norm() changed: copy it here again");
});

test("chat 190's words find the corner building's second address", () => {
  const hit = (s: string) => secondAddressIn(s, norm);
  for (const said of [
    "מדובר בהשניים 23 גבעתיים",          // the tenant's own line, the preposition glued on
    "השניים 23, גבעתיים",
    "רחוב השניים 23",
    "רח' השנים 23 גבעתיים",              // the other spelling
    "השניים 23",                         // no city
  ]) {
    const a = hit(said);
    assert.ok(a, said);
    assert.deepEqual(a!.is, { street: "ארלוזורוב", number: "13", city: "רמת גן" }, said);
  }
  for (const said of ["השניים 25 גבעתיים", "השניים גבעתיים", "ארלוזורוב 13 רמת גן", "הרצל 23", "", "123 השניים"]) {
    assert.equal(hit(said), null, said);
  }
});

test("every second address is well formed: a street, a digit number, and an OXS building that is another address", () => {
  for (const a of SECOND_ADDRESSES) {
    assert.ok(a.streets.length && a.streets.every((s) => norm(s).length > 2), JSON.stringify(a));
    assert.match(a.number, /^\d+[א-ת]?$/);
    assert.match(a.is.number, /^\d+[א-ת]?$/);
    assert.ok(a.city && a.is.city && a.is.street, JSON.stringify(a));
    assert.ok(!a.streets.map(norm).includes(norm(a.is.street)) || a.number !== a.is.number, "an address cannot be its own second");
  }
});

test("the note names both addresses and says the ticket's building, in English around them", () => {
  const a = SECOND_ADDRESSES[0];
  assert.equal(secondAddressText(a), "השניים 23, גבעתיים");
  const filed = secondAddressNote(a, "ארלוזורוב 13, רמת גן", true);
  assert.match(filed, /the ticket is filed on ארלוזורוב 13, רמת גן/);
  assert.match(filed, /השניים 23, גבעתיים/);
  const before = secondAddressNote(a, "ארלוזורוב 13, רמת גן", false);
  assert.doesNotMatch(before, /filed/);
  assert.match(before, /name ארלוזורוב 13, רמת גן/);
});

test("matchBuilding reads a second address first, and the two tools pass the note on", () => {
  const body = INDEX.slice(INDEX.indexOf("async function matchBuilding("), INDEX.indexOf("// Pass one:"));
  assert.match(body, /const second = secondAddressIn\(said, norm\);/);
  assert.match(body, /if \(b\) return \{ status: "found", building: b, second \};/);
  assert.match(INDEX, /\| \{ status: "found"; building: any; second\?: SecondAddress \}/);
  assert.match(INDEX, /note: secondAddressNote\(m\.second, String\(b\.address\), false\)/);
  assert.match(INDEX, /note: secondAddressNote\(m\.second, building, true\)/);
});
