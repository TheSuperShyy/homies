// template release v1: a staff template hands the chat to Michael; a typed reply still takes it over.
//   node --test scripts/check_template_release.test.ts
//
// 7 Dec, the owner: "when i click yes the bot is not responding fix this pls". Or sent the follow-up
// template to her own number and answered "כן": Sort found a person assigned and stayed silent. The chat
// was pending, so the 15-minute handback (open chats only) would never have given it back either.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("./n8n_whatsapp_template_release.js", import.meta.url), "utf8");
const claimFor = new Function(src + "\nreturn claimFor;")() as (body: unknown) => Record<string, unknown> | null;

const OR = 20;
const YONATAN = 25;
const msg = (extra: Record<string, unknown>) => ({
  event: "message_created", message_type: "outgoing", private: false,
  sender: { id: OR, type: "user" }, conversation: { id: 159, meta: {} }, additional_attributes: {}, ...extra,
});
const template = { template_params: { name: "homies_request_followup_he", category: "UTILITY", language: "he" } };
const heldBy = (id: number, type = "User") => ({ id: 159, meta: { assignee: { id, type: type.toLowerCase() }, assignee_type: type } });

test("a typed reply is a takeover, as before: the sender is assigned", () => {
  const out = claimFor(msg({ content: "שלום טומי" }));
  assert.deepEqual(out, { _reply: "", _work: false, _claim: true, conv_id: 159, claim_user: OR });
});

test("a template on a chat nobody holds assigns nobody (Or's 7 Dec test in #159)", () => {
  const out = claimFor(msg({ additional_attributes: template }));
  assert.equal(out?._claim, undefined);
  assert.equal(out?._template, "homies_request_followup_he");
});

test("a template on a chat its sender holds takes the sender off (Chatwoot's new-conversation self-assign, #162)", () => {
  const out = claimFor(msg({ additional_attributes: template, conversation: heldBy(OR) }));
  assert.deepEqual(out, { _reply: "", _work: false, _claim: true, conv_id: 159, claim_user: null,
    _template: "homies_request_followup_he" });
});

test("a template on a chat someone else holds leaves them on it", () => {
  const out = claimFor(msg({ additional_attributes: template, conversation: heldBy(YONATAN) }));
  assert.equal(out?._claim, undefined);
});

test("a chat held by the agent bot is not a person's, even with the same id", () => {
  const out = claimFor(msg({ additional_attributes: template, conversation: heldBy(OR, "AgentBot") }));
  assert.equal(out?._claim, undefined);
});

test("private notes, the bot's own messages and the tenant's messages are not claims", () => {
  assert.equal(claimFor(msg({ private: true })), null);
  assert.equal(claimFor(msg({ sender: { id: 1, type: "agent_bot" } })), null);
  assert.equal(claimFor(msg({ message_type: "incoming", sender: { id: 157, type: "contact" } })), null);
});
