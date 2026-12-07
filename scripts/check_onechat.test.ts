// 7 Dec: one open chat after a staff template (scripts/n8n_whatsapp_onechat.py; the owner: "ok go do both").
// Chatwoot puts a tenant's incoming message in the newest unresolved chat of the contact, so Or's answer landed in
// #162 while she watched #159, where her template went. After a staff template, "Others to close" names the tenant's
// other open chats in that inbox that nobody handles, and the bot resolves them. This runs the Code node exactly as it
// goes into n8n. Made-up chats only.
//   node --test scripts/check_onechat.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// A Windows checkout has CRLF line endings; what goes live is LF.
const CODE = readFileSync(new URL("./n8n_whatsapp_onechat.js", import.meta.url), "utf8").replace(/\r\n/g, "\n");

type Item = { json: Record<string, any> };

// n8n's $ and $input. The webhook node "WhatsApp" answers on two outputs, and Chatwoot's event comes out of the
// second; first(b) reads output b, and a node that did not run throws, as in n8n.
const run = (input: Item[], whatsapp?: Item[][]): Item[] => {
  const $ = (name: string) => {
    if (name !== "WhatsApp" || !whatsapp) throw new Error("Referenced node is unexecuted: " + name);
    return { first: (b = 0) => (whatsapp[b] || [])[0] };
  };
  const $input = { first: () => input[0], all: () => input };
  return new Function("$", "$input", CODE)($, $input);
};

// The staff template's event, on the webhook's second output.
const template = (convId: number, inboxId = 1): Item[][] => [[], [{ json: { body: {
  event: "message_created", message_type: "outgoing", private: false, sender: { type: "user", id: 7 },
  additional_attributes: { template_params: { name: "homies_request_followup_he" } },
  conversation: { id: convId, inbox_id: inboxId, contact_inbox: { contact_id: 157 } },
} } }]];

// One chat as GET /contacts/:id/conversations returns it.
const chat = (id: number, status: string, extra: Record<string, any> = {}) =>
  ({ id, inbox_id: 1, status, labels: [], meta: { sender: { id: 157 } }, ...extra });
const ids = (out: Item[]) => out.map((i) => i.json.id);

test("Or's chats: the template went from #159, so #156, #157, #161 and #162 close", () => {
  const convs = [chat(156, "pending"), chat(157, "pending"), chat(159, "open"), chat(161, "pending"), chat(162, "open")];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), [156, 157, 161, 162]);
});

test("the template's own chat is never closed", () => {
  assert.deepEqual(ids(run([{ json: { payload: [chat(159, "open")] } }], template(159))), []);
});

test("a chat a person holds stays open", () => {
  const convs = [chat(159, "open"), chat(162, "open", { meta: { assignee: { id: 5, name: "Yonatan" } } })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), []);
});

// The sandbox run of 7 Dec, 12:35 UTC: every chat there is assigned to the bot itself, so "any assignee" closed nothing.
// A person is told from the bot the way Sort and template release v1 tell them apart.
test("a chat assigned to the bot is nobody's: it closes", () => {
  const bot = { id: 1, name: "Homies bot", outgoing_url: "https://n8n.example/webhook/x" };
  const convs = [chat(159, "open"),
    chat(162, "pending", { meta: { assignee: bot, assignee_type: "AgentBot" } }),
    chat(163, "pending", { meta: { assignee: bot } })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), [162, 163]);
});

test("a person by assignee_type User, or by a user-typed assignee, stays open", () => {
  const convs = [chat(159, "open"),
    chat(162, "open", { meta: { assignee: { id: 5, name: "Yonatan" }, assignee_type: "User" } }),
    chat(163, "open", { meta: { assignee: { id: 6, name: "Or", type: "user" } } })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), []);
});

test("a chat a team holds stays open (Michael's hand-over waits for that team)", () => {
  const convs = [chat(159, "open"), chat(162, "pending", { meta: { team: { id: 4, name: "שירות" } } })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), []);
});

test("a chat with any label stays open (after hours, a hand-over, the bot off)", () => {
  for (const label of ["after-hours", "handover-collections", "bot-off", "מחוץ-לשעות"]) {
    const convs = [chat(159, "open"), chat(162, "open", { labels: [label] })];
    assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), [], label);
  }
});

// one chat v2 (7 Dec): the unrecognised label says who wrote, not that anybody handles the chat.
test("a chat whose only label is לא-מזוהה closes; with another label beside it, it stays", () => {
  const convs = [chat(159, "open"), chat(162, "pending", { labels: ["לא-מזוהה"] }),
    chat(163, "pending", { labels: ["לא-מזוהה", "after-hours"] })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), [162]);
});

test("resolved chats and chats in another inbox are left alone", () => {
  const convs = [chat(159, "open"), chat(150, "resolved"), chat(163, "open", { inbox_id: 3 })];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), []);
});

test("a snoozed chat nobody handles closes too", () => {
  const convs = [chat(159, "open"), chat(170, "snoozed")];
  assert.deepEqual(ids(run([{ json: { payload: convs } }], template(159))), [170]);
});

test("nothing is closed when the chats could not be read or the event is missing", () => {
  assert.deepEqual(run([{ json: { error: { message: "404" } } }], template(159)), []);
  assert.deepEqual(run([{ json: { payload: [chat(162, "open")] } }]), []);
  assert.deepEqual(run([{ json: { payload: [chat(162, "open")] } }], [[], []]), []);
});

test("one item per chat to close, { id }", () => {
  const out = run([{ json: { payload: [chat(159, "open"), chat(162, "open")] } }], template(159));
  assert.deepEqual(out, [{ json: { id: 162 } }]);
});
