// Feature 27: the dashboard's Tenants page, its pure parts (dashboard/lib/tenants.ts).
//   node --test scripts/check_tenants.test.ts
// Made-up tenants and numbers only.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  backTo, byPlace, canWhatsApp, chatwootPage, CHATWOOT_APP, display, keep, orFor, phoneDigits, roleKey, words,
  withError, type Tenant,
} from "../dashboard/lib/tenants.ts";

const row = (full_name: string, phone: string, building: string, unit: string): Tenant =>
  ({ id: "00000000-0000-0000-0000-000000000000", full_name, phone, building, unit });

test("a search's words cannot break PostgREST's or-filter", () => {
  assert.deepEqual(words('  כהן,  (הרצל) 12 '), ["כהן", "הרצל", "12"]);
  assert.deepEqual(words('a%b_c*d"e\'f\\g'), ["a", "b", "c", "d", "e", "f", "g"].slice(0, 5));
  assert.equal(words("1 2 3 4 5 6 7").length, 5);
  assert.deepEqual(words(""), []);
});

test("a phone in any form becomes the digits after the country code", () => {
  assert.equal(phoneDigits("050-1234567"), "501234567");
  assert.equal(phoneDigits("0501234567"), "501234567");
  assert.equal(phoneDigits("+972501234567"), "501234567");
  assert.equal(phoneDigits("00972501234567"), "501234567");
  assert.equal(phoneDigits("4567"), "4567");
  assert.equal(phoneDigits("123"), null, "three digits are a flat or a house number");
  assert.equal(phoneDigits("כהן"), null);
});

test("each word is one or-filter: a phone, a flat or house number, or a name or building", () => {
  assert.equal(orFor("050-1234567"), "phone.ilike.%501234567%");
  assert.equal(orFor("12"), "unit.eq.12,building.ilike.%12%");
  assert.equal(orFor("12א"), "unit.eq.12א,building.ilike.%12א%");
  assert.equal(orFor("כהן"), "full_name.ilike.%כהן%,building.ilike.%כהן%");
});

test("a short number is the flat, or a whole number in the building, never part of one", () => {
  const two = row("ישראל ישראלי", "+972501234567", "בר כוכבא 23", "2");
  const twelve = row("שרה לוי", "+972521234567", "בר כוכבא 23", "12");
  const ws = words("בר כוכבא 23 2");
  assert.equal(keep(two, ws), true);
  assert.equal(keep(twelve, ws), false, "flat 12 is not flat 2, though 2 is in 23 and in 12");
  assert.equal(keep(twelve, words("כוכבא 23")), true);
  assert.equal(keep(twelve, words("כוכבא 3")), false, "3 is not a whole number in the building");
});

test("names and phones match as typed, every word must match", () => {
  const r = row("ישראל ישראלי", "+972501234567", "הרצל 10", "4");
  assert.equal(keep(r, words("ישראלי")), true);
  assert.equal(keep(r, words("050-1234567")), true);
  assert.equal(keep(r, words("4567")), true);
  assert.equal(keep(r, words("ישראלי הרצל")), true);
  assert.equal(keep(r, words("ישראלי כהן")), false);
  assert.equal(keep(r, words("052-1234567")), false);
});

test("the list is by building, then flat as a number, then name", () => {
  const a = row("ב", "+972500000001", "הרצל 10", "10");
  const b = row("א", "+972500000002", "הרצל 10", "2");
  const c = row("א", "+972500000003", "בר כוכבא 23", "5");
  assert.deepEqual([a, b, c].sort(byPlace).map((r) => r.phone), ["+972500000003", "+972500000002", "+972500000001"]);
});

test("a number is shown the way Israelis write it; another country's stays E.164", () => {
  assert.equal(display("+972501234567"), "050-123-4567");
  assert.equal(display("+97221234567"), "02-123-4567");
  assert.equal(display("+639171234567"), "+639171234567");
  assert.equal(display(null), "");
});

test("a landline gets no button; mobiles, 07x and other countries do", () => {
  assert.equal(canWhatsApp("+972501234567"), true);
  assert.equal(canWhatsApp("+972776687949"), true, "07x can be on WhatsApp, as 077 is");
  assert.equal(canWhatsApp("+639171234567"), true);
  for (const p of ["+97221234567", "+97231234567", "+97241234567", "+97281234567", "+97291234567"]) {
    assert.equal(canWhatsApp(p), false, p);
  }
  assert.equal(canWhatsApp(""), false);
  assert.equal(canWhatsApp("0501234567"), false, "only the stored E.164 form");
});

test("the form can only come back to the Tenants page", () => {
  assert.equal(backTo("/tenants?q=%D7%9B%D7%94%D7%9F"), "/tenants?q=%D7%9B%D7%94%D7%9F");
  assert.equal(backTo("/tenants"), "/tenants");
  assert.equal(backTo("https://evil.example/"), "/tenants");
  assert.equal(backTo("/dialer"), "/tenants");
  assert.equal(backTo("//evil.example"), "/tenants");
  assert.equal(withError("/tenants?q=x&e=old&w=1", "chatwoot", "401"), "/tenants?q=x&e=chatwoot&w=401");
  assert.equal(withError("/tenants", "notfound"), "/tenants?e=notfound");
});

test("each row shows the role OXS gives: renter, owner or manager, else a dash", () => {
  assert.equal(roleKey("renter"), "tenants.role.renter");
  assert.equal(roleKey("owner"), "tenants.role.owner");
  assert.equal(roleKey("manager"), "tenants.role.manager");
  assert.equal(roleKey(null), null, "before the first import with 051, and rows not from OXS");
  assert.equal(roleKey(undefined), null);
  assert.equal(roleKey("tenant"), null, "OXS's own word is not stored; the import writes renter");
});

test("the browser is only ever sent to a page of Homies' account in Chatwoot", () => {
  assert.equal(chatwootPage(`${CHATWOOT_APP}conversations/133`), `${CHATWOOT_APP}conversations/133`);
  assert.equal(chatwootPage(`${CHATWOOT_APP}contacts/77`), `${CHATWOOT_APP}contacts/77`);
  assert.equal(chatwootPage("https://chat.srv1879140.hstgr.cloud/app/accounts/3/contacts/1"), null);
  assert.equal(chatwootPage("https://evil.example/app/accounts/2/"), null);
  assert.equal(chatwootPage(`${CHATWOOT_APP}contacts/1"><script>`), null);
  assert.equal(chatwootPage(undefined), null);
});
