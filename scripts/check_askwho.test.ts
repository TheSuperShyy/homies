// 7 Dec: every tenant is asked their name, address and flat, a ticket opens on what they say, and when that is not
// what OXS has for the number the team gets a private note (scripts/n8n_whatsapp_askwho.py, agreed by Ido and
// Yariv). These run the two Code nodes exactly as they go into n8n. Made-up tenants only.
//   node --test scripts/check_askwho.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// A Windows checkout has CRLF line endings; what goes live is LF.
const read = (file: string) => readFileSync(new URL(file, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const TICKET = read("./n8n_whatsapp_askwho_ticket.js");
const DIFFERS = read("./n8n_whatsapp_askwho_differs.js");

type Item = { json: Record<string, any> };

// n8n's $ and $input for one execution: `nodes` holds the items of each node that ran, and a node that did not run
// throws when it is read, as it does in n8n.
const run = (code: string, input: Item[], nodes: Record<string, Item[]> = {}): Item[] => {
  const $ = (name: string) => {
    if (!(name in nodes)) throw new Error("Referenced node is unexecuted: " + name);
    return { first: () => nodes[name][0], all: () => nodes[name] };
  };
  const $input = { first: () => input[0], all: () => input };
  return new Function("$", "$input", code)($, $input);
};

// What open_request's tool step looks like in the agent's intermediateSteps (execution 238255, 6 Dec).
const obs = (result: unknown) => JSON.stringify([{ results: [{ toolCallId: "wa", result: JSON.stringify(result) }] }]);
const step = (tool: string, result: unknown) => ({ action: { tool, toolInput: {} }, observation: obs(result) });
const agent = (...steps: unknown[]): Item[] => [{ json: { output: "...", intermediateSteps: steps } }];
const refs = (items: Item[]) => items.map((i) => i.json.reference);

test("a ticket opened in this answer is found, with its reference", () => {
  const out = run(TICKET, agent(step("open_request", { ok: true, reference: "255-9001-26", reference_spoken: "x" })));
  assert.deepEqual(refs(out), ["255-9001-26"]);
});

test("nothing opened, a duplicate, an error or another tool: no ticket", () => {
  const none = [
    step("open_request", { ok: true, opened: false, reason: "need_name" }),
    step("open_request", { ok: true, opened: false, building_found: false, reason: "street_unknown" }),
    step("open_request", { ok: true, reference: "255-9002-26", duplicate: true, already_open: true, opened_now: false }),
    step("open_request", { ok: false, error: "boom" }),
    step("get_balance", { ok: true, found: true, reference: "255-9003-26" }),
    { action: { tool: "open_request" }, observation: "not json" },
  ];
  assert.deepEqual(refs(run(TICKET, agent(...none))), []);
  assert.deepEqual(refs(run(TICKET, [])), []);
});

test("a ticket the thrown-away first draft opened counts, once, and Try again not running is fine", () => {
  const first = [{ tool: "open_request", observation: obs({ ok: true, reference: "255-9004-26" }) }];
  const again = agent(step("open_request", { ok: true, reference: "255-9004-26", duplicate: true, opened_now: false }));
  assert.deepEqual(refs(run(TICKET, again, { "Try again": [{ json: { first_steps: first } }] })), ["255-9004-26"]);
  assert.deepEqual(refs(run(TICKET, agent(step("open_request", { ok: true, reference: "255-9005-26" })))),
    ["255-9005-26"]);
});

test("two tickets in one turn are two items", () => {
  const out = run(TICKET, agent(step("open_request", { ok: true, reference: "255-9006-26" }),
    step("open_request", { ok: true, reference: "255-9007-26" })));
  assert.deepEqual(refs(out), ["255-9006-26", "255-9007-26"]);
});

// --- Differs from OXS? ---
const BK = "בר כוכבא 23, תל אביב - יפו";
const ticket = (over: Record<string, unknown> = {}): Item[] =>
  [{ json: { reference: "255-9010-26", building: BK, reported_unit: "2", reported_by_name: "דני לוי", ...over } }];
const onFile = (...rows: Record<string, unknown>[]) => ({ "Who is writing?": rows.map((json) => ({ json })) });
const DANI = { full_name: "דני לוי", building: BK, unit: "2" };
const note = (items: Item[]) => (items.length ? items[0].json.note : null);

test("the same name, building and flat: no note", () => {
  assert.equal(note(run(DIFFERS, ticket(), onFile(DANI))), null);
  // The first name alone, a flat with a leading zero or "דירה", spacing and quote marks: still the same.
  assert.equal(note(run(DIFFERS, ticket({ reported_by_name: "דני", reported_unit: "דירה 02" }), onFile(DANI))), null);
  assert.equal(note(run(DIFFERS, ticket({ building: "ז׳בוטינסקי 5,  רמת גן", reported_unit: "4" }),
    onFile({ full_name: "דני לוי", building: "ז'בוטינסקי 5, רמת גן", unit: "4" }))), null);
  // No flat given, the building is his: nothing to hold against.
  assert.equal(note(run(DIFFERS, ticket({ reported_unit: null }), onFile(DANI))), null);
  // A name in Latin letters cannot be held against a Hebrew one.
  assert.equal(note(run(DIFFERS, ticket({ reported_by_name: "Dani Levi" }), onFile(DANI))), null);
});

test("another flat: the note says what he gave, what OXS has, and that the ticket went by what he gave", () => {
  const out = run(DIFFERS, ticket({ reported_unit: "5" }), onFile(DANI));
  assert.equal(out.length, 1);
  assert.equal(out[0].json.reference, "255-9010-26");
  assert.equal(out[0].json.note, [
    "הפרטים שהפונה מסר שונים ממה שרשום ב-OXS למספר הזה.",
    "הפונה מסר: דני לוי, " + BK + ", דירה 5.",
    "ב-OXS רשום: דני לוי, " + BK + ", דירה 2.",
    "הקריאה 255-9010-26 נפתחה לפי מה שהפונה מסר.",
  ].join("\n"));
});

test("another building, or another person's name: a note", () => {
  assert.match(note(run(DIFFERS, ticket({ building: "הרצל 10, תל אביב - יפו" }), onFile(DANI))),
    /הפונה מסר: דני לוי, הרצל 10, תל אביב - יפו, דירה 2\./);
  const other = note(run(DIFFERS, ticket({ reported_by_name: "מיכל כהן" }), onFile(DANI)));
  assert.match(other, /הפונה מסר: מיכל כהן, /);
  assert.match(other, /ב-OXS רשום: דני לוי, /);
  // No flat given, in another building: said so.
  assert.match(note(run(DIFFERS, ticket({ building: "הרצל 10, תל אביב - יפו", reported_unit: "" }), onFile(DANI))),
    /הרצל 10, תל אביב - יפו, בלי מספר דירה\./);
  // A name the tenant would not give is not a difference.
  assert.equal(note(run(DIFFERS, ticket({ reported_by_name: null }), onFile(DANI))), null);
});

test("several flats on file: one of them is no difference, another flat lists them all", () => {
  const two = onFile(DANI, { full_name: "דני לוי", building: "הרצל 10, תל אביב - יפו", unit: "7" });
  assert.equal(note(run(DIFFERS, ticket({ building: "הרצל 10, תל אביב - יפו", reported_unit: "7" }), two)), null);
  assert.match(note(run(DIFFERS, ticket({ reported_unit: "9" }), two)),
    /ב-OXS רשום: דני לוי, עם כמה דירות: בר כוכבא 23, תל אביב - יפו, דירה 2; הרצל 10, תל אביב - יפו, דירה 7\./);
});

test("nobody on file, a ticket that could not be read, or Who is writing? not run: no note", () => {
  // Who is writing? always outputs one item; with nobody on file it is empty.
  assert.deepEqual(run(DIFFERS, ticket({ reported_unit: "5" }), onFile({})), []);
  assert.deepEqual(run(DIFFERS, [{ json: { error: { message: "timeout" } } }], onFile(DANI)), []);
  assert.deepEqual(run(DIFFERS, ticket({ building: "" }), onFile(DANI)), []);
  assert.deepEqual(run(DIFFERS, ticket({ reported_unit: "5" }), {}), []);
});
