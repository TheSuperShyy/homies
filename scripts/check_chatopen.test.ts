// Feature 27: the dashboard's "Message" button, its Chatwoot half (supabase/functions/debt-tools/chatopen.ts).
//   node --test scripts/check_chatopen.test.ts
// No network: Chatwoot is stood in for by a fake fetch. Made-up numbers and ids only.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  chatOpen, contactUrl, conversationUrl, newContact, pickContact, pickConversation, searchTerm, toE164, WA_INBOX,
} from "../supabase/functions/debt-tools/chatopen.ts";

const N = "+972541234567";

test("a number becomes one E.164 form, the trunk 0 after +972 dropped", () => {
  assert.equal(toE164("054-123-4567"), N);
  assert.equal(toE164("+972 54-123-4567"), N);
  assert.equal(toE164("+9720541234567"), N);
  assert.equal(toE164("00972541234567"), N);
  assert.equal(toE164(N), N);
  assert.equal(toE164("+63 917 123 4567"), "+639171234567");
  assert.equal(toE164("hello"), null);
  assert.equal(toE164("12"), null);
  assert.equal(toE164(undefined), null);
});

test("Chatwoot is searched by the digits after the country code", () => {
  assert.equal(searchTerm(N), "541234567");
  assert.equal(searchTerm("+639171234567"), "639171234567");
});

test("the contact with this number: an exact match first, then one saved with the trunk 0", () => {
  const list = [{ id: 5, phone_number: "+9720541234567" }, { id: 9, phone_number: N }, { id: 3, phone_number: "+972541234568" }];
  assert.deepEqual(pickContact(list, N), { id: 9 });
  assert.deepEqual(pickContact([list[0], list[2]], N), { id: 5 });
  assert.equal(pickContact([list[2]], N), null);
  assert.equal(pickContact(null, N), null);
});

test("the chat that opens: the newest not resolved, else the newest; another inbox's never", () => {
  const convs = [
    { id: 10, inbox_id: WA_INBOX, last_activity_at: 100, status: "resolved" },
    { id: 11, inbox_id: WA_INBOX, last_activity_at: 300, status: "resolved" },
    { id: 12, inbox_id: 2, last_activity_at: 900, status: "open" },
  ];
  assert.deepEqual(pickConversation(convs), { id: 11 });
  assert.equal(pickConversation([convs[2]]), null);
  assert.equal(pickConversation(undefined), null);
  // 9 Dec, the owner's test tenant: old chats resolved together later than the open chat's last message.
  // Resolving writes an activity line, so "last activity" pointed at an old chat; the open one is theirs.
  const real = [
    { id: 93, inbox_id: WA_INBOX, last_activity_at: 2000, status: "resolved" },
    { id: 102, inbox_id: WA_INBOX, last_activity_at: 1999, status: "resolved" },
    { id: 171, inbox_id: WA_INBOX, last_activity_at: 1000, status: "open" },
    { id: 133, inbox_id: WA_INBOX, last_activity_at: 900, status: "resolved" },
  ];
  assert.deepEqual(pickConversation(real), { id: 171 });
  assert.deepEqual(pickConversation([{ id: 5, inbox_id: WA_INBOX, status: "pending" }, { id: 9, inbox_id: WA_INBOX, status: "resolved" }]), { id: 5 },
    "a pending chat is not resolved either");
});

test("a new contact carries the OXS name and the contact panel's three fields", () => {
  const c = newContact(N, { name: "  ישראל  ישראלי ", building: "בר כוכבא 23", unit: 2 });
  assert.equal(c.name, "ישראל ישראלי");
  assert.equal(c.phone_number, N);
  assert.equal(c.inbox_id, WA_INBOX);
  assert.deepEqual(c.custom_attributes, { oxs_name: "ישראל ישראלי", oxs_building: "בר כוכבא 23", oxs_unit: "2" });
  assert.equal(newContact(N, {}).name, N);
});

// A fake Chatwoot. Each route answers from the table; every call is written down.
type Route = { status: number; body?: unknown };
function fake(routes: Record<string, Route>, calls: { method: string; path: string; body?: any }[]) {
  return (async (input: string | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const path = url.pathname.replace(/^\/api\/v1\/accounts\/2/, "") + url.search;
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    assert.equal((init?.headers as Record<string, string>)?.api_access_token, "admin");
    const r = routes[`${method} ${path}`] ?? routes[`${method} ${url.pathname.replace(/^\/api\/v1\/accounts\/2/, "")}`];
    return new Response(r ? JSON.stringify(r.body ?? {}) : "nope", { status: r ? r.status : 500 });
  }) as typeof fetch;
}

const SEARCH = `GET /contacts/search?q=541234567&page=1`;

test("a tenant with a chat: their latest WhatsApp chat opens, and nothing is posted", async () => {
  const calls: any[] = [];
  const f = fake({
    [SEARCH]: { status: 200, body: { payload: [{ id: 9, phone_number: N }] } },
    "GET /contacts/9/conversations": { status: 200, body: { payload: [{ id: 133, inbox_id: 1, last_activity_at: 5 }] } },
  }, calls);
  const r = await chatOpen(f, "admin", N, { name: "x" });
  assert.deepEqual(r, { ok: true, url: conversationUrl(133), kind: "conversation", created: false });
  assert.ok(calls.every((c) => c.method === "GET"), "only reads");
  assert.match(conversationUrl(133), /\/app\/accounts\/2\/conversations\/133$/);
});

test("a known contact with no WhatsApp chat: their contact page, where New message offers the templates", async () => {
  const calls: any[] = [];
  const f = fake({
    [SEARCH]: { status: 200, body: { payload: [{ id: 9, phone_number: "+9720541234567" }] } },
    "GET /contacts/9/conversations": { status: 200, body: { payload: [{ id: 50, inbox_id: 2 }] } },
  }, calls);
  const r = await chatOpen(f, "admin", "054-123-4567", { name: "x" });
  assert.deepEqual(r, { ok: true, url: contactUrl(9), kind: "contact", created: false });
  assert.ok(calls.every((c) => c.method === "GET"), "no contact made, no chat made");
});

test("an unknown number becomes a contact with the OXS details, and its page opens; no chat is made", async () => {
  const calls: any[] = [];
  const f = fake({
    [SEARCH]: { status: 200, body: { payload: [] } },
    "POST /contacts": { status: 200, body: { payload: { contact: { id: 77 }, contact_inbox: {} } } },
  }, calls);
  const r = await chatOpen(f, "admin", N, { name: "ישראל ישראלי", building: "בר כוכבא 23", unit: "2" });
  assert.deepEqual(r, { ok: true, url: contactUrl(77), kind: "contact", created: true });
  const posts = calls.filter((c) => c.method === "POST");
  assert.equal(posts.length, 1);
  assert.equal(posts[0].path, "/contacts");
  assert.equal(posts[0].body.phone_number, N);
  assert.equal(posts[0].body.inbox_id, WA_INBOX);
  assert.equal(posts[0].body.custom_attributes.oxs_unit, "2");
  assert.ok(!calls.some((c) => c.path.startsWith("/conversations")), "no conversation touched");
});

test("a number Chatwoot already holds under a form the search missed is found by the whole number", async () => {
  const calls: any[] = [];
  const f = fake({
    [SEARCH]: { status: 200, body: { payload: [] } },
    "POST /contacts": { status: 422, body: { message: "Phone number has already been taken" } },
    [`GET /contacts/search?q=${encodeURIComponent(N)}&page=1`]: { status: 200, body: { payload: [{ id: 4, phone_number: N }] } },
    "GET /contacts/4/conversations": { status: 200, body: { payload: [] } },
  }, calls);
  const r = await chatOpen(f, "admin", N, { name: "x" });
  assert.deepEqual(r, { ok: true, url: contactUrl(4), kind: "contact", created: false });
});

test("a bad number, no token, or Chatwoot refusing: an error, never a page", async () => {
  const calls: any[] = [];
  assert.deepEqual(await chatOpen(fake({}, calls), "admin", "12", {}), { ok: false, error: "number" });
  assert.deepEqual(await chatOpen(fake({}, calls), "", N, {}), { ok: false, error: "unavailable" });
  assert.equal(calls.length, 0, "neither reaches Chatwoot");
  const r = await chatOpen(fake({ [SEARCH]: { status: 401 } }, calls), "admin", N, {});
  assert.deepEqual(r, { ok: false, error: "chatwoot", status: 401 });
  const r2 = await chatOpen(fake({
    [SEARCH]: { status: 200, body: { payload: [] } }, "POST /contacts": { status: 500 },
  }, []), "admin", N, {});
  assert.deepEqual(r2, { ok: false, error: "chatwoot", status: 500 });
});
