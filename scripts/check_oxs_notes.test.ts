// 28 Nov: what a ticket gains after it opens goes into its OXS call as notes.
//   node --test scripts/check_oxs_notes.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  callTexts, descriptionParts, detailNote, missingParts, OXS_ID, photosNote, photosNoted, ticketLink,
} from "../supabase/functions/debt-tools/oxsnotes.ts";

// The shape of the 27 Nov case (made-up words and people): the call went into
// OXS with the first sentence, and four more parts and three photos came after.
const OURS = "ניקיון לובי וחדרי מדרגות | תמונות של הצמחייה | לגזום צמחים בלובי, ולהוסיף אדמה באדנית. "
  + "| הרצפה בחדר האשפה מסריחה | לנקות אבק בלובי";
const CALL = {
  _id: "6b09d6b805fcc22d1d336f52",
  taskNumber: "255-30793-26",
  serviceCallData: { description: "ניקיון לובי וחדרי מדרגות [בוט, סימוכין 255-1454-26] [דיווח: ישראל ישראלי]" },
  treatmentLog: [],
};
const LINK = "https://homies-dashboard.vercel.app/tickets?ref=255-1454-26";

test("descriptionParts: split on ' | ', trimmed, empties dropped", () => {
  assert.deepEqual(descriptionParts("א | ב  ג |  | ד "), ["א", "ב ג", "ד"]);
  assert.deepEqual(descriptionParts(""), []);
  assert.deepEqual(descriptionParts(null), []);
});

test("missingParts: what OXS lacks, in our order; the first part is already in its description", () => {
  assert.deepEqual(missingParts(OURS, CALL), [
    "תמונות של הצמחייה",
    "לגזום צמחים בלובי, ולהוסיף אדמה באדנית.",
    "הרצפה בחדר האשפה מסריחה",
    "לנקות אבק בלובי",
  ]);
});

test("missingParts: once the note is in the log, nothing is missing (a second run adds nothing)", () => {
  const after = { ...CALL, treatmentLog: [detailNote(missingParts(OURS, CALL))] };
  assert.deepEqual(missingParts(OURS, after), []);
});

test("missingParts: a later part only, after an earlier note", () => {
  const noted = { ...CALL, treatmentLog: [detailNote(["תמונות של הצמחייה", "לגזום צמחים בלובי, ולהוסיף אדמה באדנית."])] };
  assert.deepEqual(missingParts(OURS, noted), ["הרצפה בחדר האשפה מסריחה", "לנקות אבק בלובי"]);
});

test("missingParts: log entries as objects are read too, and the other log shape", () => {
  const asObjects = { ...CALL, treatmentLog: [{ date: "2026-11-27", text: detailNote(missingParts(OURS, CALL)) }] };
  assert.deepEqual(missingParts(OURS, asObjects), []);
  const nested = { ...CALL, treatment: { log: [{ note: { text: "[בוט] נוסף לקריאה: לנקות אבק בלובי" } }] } };
  assert.deepEqual(missingParts(OURS, nested).includes("לנקות אבק בלובי"), false);
});

test("missingParts: a part said twice goes once; spacing does not make a part new", () => {
  assert.deepEqual(missingParts("א | ב | ב | ג  ד", { serviceCallData: { description: "א" }, treatmentLog: ["ג ד"] }), ["ב"]);
});

test("photosNoted: none, then the count a note gave, the highest when there are several", () => {
  assert.equal(photosNoted(CALL), 0);
  assert.equal(photosNoted({ ...CALL, treatmentLog: [photosNote(3, LINK)] }), 3);
  assert.equal(photosNoted({ ...CALL, treatmentLog: [photosNote(2, LINK), "צוות בדרך", photosNote(5, LINK)] }), 5);
});

test("the notes: marked as the bot's, the parts joined as our description joins them, the count and the link", () => {
  assert.equal(detailNote(["א", " ב  ג "]), "[בוט] נוסף לקריאה: א | ב ג");
  assert.equal(photosNote(3, LINK), "[בוט] תמונות מהפונה בקריאה: 3. לצפייה: " + LINK);
  assert.ok(callTexts({ treatmentLog: [photosNote(1, LINK)] })[0].includes(LINK));
});

test("ticketLink: the dashboard's tickets page narrowed to one reference", () => {
  assert.equal(ticketLink("https://homies-dashboard.vercel.app/", "255-1454-26"), LINK);
  assert.equal(ticketLink("https://x.test", "a b"), "https://x.test/tickets?ref=a%20b");
});

test("OXS_ID: OXS's _id only, never the emergency stub's marker", () => {
  assert.ok(OXS_ID.test("6b09d6b805fcc22d1d336f52"));
  assert.ok(!OXS_ID.test("partial:emergency_transfer"));
  assert.ok(!OXS_ID.test("255-30793-26"));
  assert.ok(!OXS_ID.test(""));
});
