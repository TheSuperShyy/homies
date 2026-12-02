// 28 Nov: what a ticket gains after it opens goes into its OXS call as notes.
//   node --test scripts/check_oxs_notes.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  callTexts, descriptionParts, detailNote, missingParts, OXS_FILES_PER_CALL, OXS_ID, photoFileName, photoSent,
  photosNote, photosNoted, photosSent, photosToSend, ticketLink,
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

// 2 Dec, API rev 1.12: the photos go into the call as files. The log line is
// the one OXS wrote on the test call 255-30843-26 for a file we sent, and the
// attachment's name is the one it gave (made-up message ids below).
const P = (path: string, mime = "image/jpeg", file_size = 120_000) => ({ storage_path: path, mime, file_size });
const P1 = P("972500000000/48213-0.jpg");
const P2 = P("972500000000/48213-1.png", "image/png");
const W1 = P("972500000000/48214-0.webp", "image/webp");
const sentLog = (name: string) => ({ createdAt: "2026-12-02T10:10:54.211Z", text: "קובץ צורף: " + name,
                                     createdByApiKeyId: "6a71b797dbf3441416750bc7", isUpdateMessage: false });
const onCall = (n: number) => Array.from({ length: n }, (_, i) => ({ name: `255-30843-26_a1b2c3d${i}x.jpg`, kind: "image", description: null }));

test("photoFileName: the file's own name, with no phone number from the path", () => {
  assert.equal(photoFileName("972500000000/48213-0.jpg"), "tenant-photo-48213-0.jpg");
  assert.equal(photoFileName("972500000000/uchat-77-2.png"), "tenant-photo-uchat-77-2.png");
  assert.ok(!photoFileName("972500000000/48213-0.jpg").includes("972500000000"));
});

test("photoSent: read from OXS's log line, in either log shape; a near name is not ours", () => {
  const call = { ...CALL, treatment: { log: [sentLog("tenant-photo-48213-0.jpg")] } };
  assert.ok(photoSent(call, "tenant-photo-48213-0.jpg"));
  assert.ok(!photoSent(call, "tenant-photo-48213-1.png"));
  assert.ok(!photoSent(call, "tenant-photo-8213-0.jpg"));
  assert.ok(photoSent({ ...CALL, treatmentLog: ["קובץ צורף: tenant-photo-48213-0.jpg"] }, "tenant-photo-48213-0.jpg"));
  assert.ok(!photoSent(call, ""));
});

test("photoSent: a file someone removed later still counts as sent, so it is never sent again", () => {
  const call = { ...CALL, attachments: [], treatment: { log: [{ text: "קובץ הוסר: 255-30843-26_fb022aa2tenantphoto482130.jpg" }, sentLog("tenant-photo-48213-0.jpg")] } };
  assert.ok(photoSent(call, "tenant-photo-48213-0.jpg"));
  assert.deepEqual(photosToSend([P1], call), []);
});

test("photosToSend: the ones not sent yet, oldest first; a WEBP stays ours", () => {
  assert.deepEqual(photosToSend([P1, W1, P2], { ...CALL, attachments: [] }), [P1, P2]);
  const half = { ...CALL, attachments: onCall(1), treatment: { log: [sentLog(photoFileName(P1.storage_path))] } };
  assert.deepEqual(photosToSend([P1, W1, P2], half), [P2]);
  assert.equal(photosSent([P1, W1, P2], half), 1);
});

test("photosToSend: never past OXS's 10 files a call, counting files a manager added", () => {
  assert.equal(OXS_FILES_PER_CALL, 10);
  const many = Array.from({ length: 6 }, (_, i) => P(`972500000000/5000${i}-0.jpg`));
  assert.equal(photosToSend(many, { ...CALL, attachments: onCall(7) }).length, 3);
  assert.deepEqual(photosToSend(many, { ...CALL, attachments: onCall(7) }), many.slice(0, 3));
  assert.deepEqual(photosToSend(many, { ...CALL, attachments: onCall(10) }), []);
  assert.equal(photosToSend(many, CALL).length, 6);     // a call read without `attachments`: room for all
});

test("photosToSend: a file over OXS's 10 MB stays ours", () => {
  assert.deepEqual(photosToSend([P("9/1-0.jpg", "image/jpeg", 11 * 1024 * 1024)], CALL), []);
  assert.deepEqual(photosToSend([P("9/1-0.jpg", "image/jpeg", 0)], CALL).length, 1);
});
