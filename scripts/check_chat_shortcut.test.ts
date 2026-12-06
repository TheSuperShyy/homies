// Feature 26: the chat shortcut's rules (chat-shortcut/phone.js, chat-shortcut/chatwoot.js).
//   node --test scripts/check_chat_shortcut.test.ts
// Made-up numbers only.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { display, phoneFromLink, searchTerm, toE164 } from "../chat-shortcut/phone.js";
import { pickContact, pickConversation } from "../chat-shortcut/chatwoot.js";

test("every way a number is written comes to one E.164 number", () => {
  const cases: [string, string | null][] = [
    ["054-123-4567", "+972541234567"],
    ["0541234567", "+972541234567"],
    ["+972 54-123-4567", "+972541234567"],
    ["+9720541234567", "+972541234567"],   // the trunk 0 that sent replies to another chat (6 Dec)
    ["00972541234567", "+972541234567"],
    ["972541234567", "+972541234567"],      // a WhatsApp link's digits
    ["9720541234567", "+972541234567"],
    ["541234567", "+972541234567"],
    ["03-123-4567", "+97231234567"],
    ["+63 917 123 4567", "+639171234567"],  // another country stays as it is
    ["639171234567", "+639171234567"],      // a WhatsApp link's digits for another country
    ["0063 917 123 4567", "+639171234567"],
    ["hello", null],
    ["12", null],
    ["", null],
  ];
  for (const [raw, want] of cases) assert.equal(toE164(raw), want, raw);
});

test("the number is shown the way the office writes it", () => {
  assert.equal(display("+972541234567"), "054-123-4567");
  assert.equal(display("+97231234567"), "03-123-4567");
  assert.equal(display("+639171234567"), "+639171234567");
});

test("the search finds a contact saved with or without the trunk 0", () => {
  assert.equal(searchTerm("+972541234567"), "541234567");
  assert.equal("+9720541234567".includes(searchTerm("+972541234567")), true);
  assert.equal(searchTerm("+639171234567"), "639171234567");
});

test("the number is read out of every kind of WhatsApp or phone link", () => {
  assert.equal(toE164(phoneFromLink("https://web.whatsapp.com/send?phone=972541234567&text=hi")), "+972541234567");
  assert.equal(toE164(phoneFromLink("https://api.whatsapp.com/send/?phone=%2B972541234567")), "+972541234567");
  assert.equal(toE164(phoneFromLink("https://api.whatsapp.com/send?phone=+972541234567")), "+972541234567");
  assert.equal(toE164(phoneFromLink("https://wa.me/972541234567?text=hi")), "+972541234567");
  assert.equal(toE164(phoneFromLink("whatsapp://send?phone=0541234567")), "+972541234567");
  assert.equal(toE164(phoneFromLink("tel:+972-54-123-4567")), "+972541234567");
});

test("the exact contact wins, and a trunk-0 twin is still found", () => {
  const exact = { id: 1, phone_number: "+972541234567" };
  const zero = { id: 2, phone_number: "+9720541234567" };
  const other = { id: 3, phone_number: "+972541234568" };
  assert.equal(pickContact([zero, exact, other], "+972541234567", toE164)?.id, 1);
  assert.equal(pickContact([other, zero], "+972541234567", toE164)?.id, 2);
  assert.equal(pickContact([other], "+972541234567", toE164), null);
  assert.equal(pickContact(undefined, "+972541234567", toE164), null);
});

test("the latest chat in the WhatsApp inbox opens, whatever its status", () => {
  const convs = [
    { id: 10, inbox_id: 1, last_activity_at: 100, status: "resolved" },
    { id: 11, inbox_id: 2, last_activity_at: 300, status: "open" },       // the Voice inbox
    { id: 12, inbox_id: 1, last_activity_at: 200, status: "resolved" },
  ];
  assert.equal(pickConversation(convs, 1)?.id, 12);
  assert.equal(pickConversation([convs[1]], 1), null);
  assert.equal(pickConversation(undefined, 1), null);
});

// The redirect rules in background.js are regular expressions Chrome runs; these are the same patterns.
test("OXS's WhatsApp links are caught, and only the number is carried", () => {
  const bg = readFileSync(new URL("../chat-shortcut/background.js", import.meta.url), "utf8");
  const patterns = [...bg.matchAll(/regexFilter: '([^']+)'/g)].map((m) => new RegExp(m[1].replace(/\\\\/g, "\\")));
  assert.equal(patterns.length, 2);
  const caught = (url: string) => {
    for (const p of patterns) { const m = url.match(p); if (m) return toE164(decodeURIComponent(m[1])); }
    return null;
  };
  assert.equal(caught("https://web.whatsapp.com/send?phone=972541234567&text=%D7%A9%D7%9C%D7%95%D7%9D"), "+972541234567");
  assert.equal(caught("https://api.whatsapp.com/send/?text=hi&phone=0541234567"), "+972541234567");
  assert.equal(caught("https://wa.me/972541234567"), "+972541234567");
  assert.equal(caught("https://web.whatsapp.com/"), null);
  assert.equal(caught("https://example.com/send?phone=972541234567"), null);
});
