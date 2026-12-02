// What a ticket gains after it opens, carried into its OXS call (28 Nov 2026).
//
// Yariv, 28 Nov, on a tenant's cleaning ticket (ours 255-1454-26, OXS
// 255-30793-26): "He didn't add the images she attached, and more than half of
// her complaints weren't included". The mirror (oxsMirror in index.ts) files a
// call ONCE, at the opening, with the first sentence. Everything after it --
// add_request_detail, a second report folded into the first, the photos --
// stayed on our row, while Homies' staff work in OXS.
//
// OXS's External API rev 1.9 takes a treatment note on an existing call
// (POST /service-calls/:taskNumber/notes, "No one is notified") and has no way
// to add a photo. So each part of our description that OXS does not hold yet
// goes in as a note, and the photos as a note with their count and a link to
// the ticket on the dashboard. The owner, 28 Nov: "go ahead with the notes
// fix"; the photos themselves wait on an endpoint the owner is asking OXS for.
//
// 2 Dec: OXS shipped that endpoint (API rev 1.12, POST
// /service-calls/:taskNumber/attachments, "No one is notified"), and the owner
// said "go ahead and build the photo upload to oxs". So the photos now go into
// the call as files, under its images, as a manager's would. The count-and-link
// note stays for what OXS will not take as a file: a WEBP, a call that already
// holds its 10 files, a refusal.
//
// Stateless on purpose: what OXS already holds is read back from the call
// itself (its description and its treatment log), so running twice adds
// nothing the second time. For a photo that is the log's "קובץ צורף: <name>"
// line, which keeps the name we sent (read on the test call, 2 Dec) even after
// someone removes the file, so a photo a manager deleted is not sent again.
// Pure, so node --test holds it to its cases
// (scripts/check_oxs_notes.test.ts); scripts/oxs_notes_backfill.py writes the
// same two notes for tickets from before this, and must keep the same words.

/** OXS's `_id`, what `requests.oxs_ref` holds for a call we filed or imported. */
export const OXS_ID = /^[0-9a-f]{24}$/;

/** The words the photos note carries its count after; photosNoted() reads them back. */
const PHOTOS_MARK = "תמונות מהפונה בקריאה:";
const PHOTOS_COUNT = /תמונות מהפונה בקריאה: (\d+)/;

function norm(value: unknown): string {
  return String(value ?? "").replace(/\s+/g, " ").trim();
}

/** Our description's parts, split the way add_request_detail and the duplicate guard join them. */
export function descriptionParts(description: unknown): string[] {
  return String(description ?? "").split(" | ").map(norm).filter(Boolean);
}

/** One treatment-log entry as text, whatever shape OXS gives it: a string, or an object holding strings. */
function entryText(entry: unknown): string {
  if (typeof entry === "string") return entry;
  if (entry && typeof entry === "object") {
    return Object.values(entry as Record<string, unknown>).map(entryText).join(" ");
  }
  return "";
}

/** Every text OXS holds for a call: its description and each entry of its treatment log. */
export function callTexts(call: any): string[] {
  const log = [
    ...(Array.isArray(call?.treatmentLog) ? call.treatmentLog : []),
    ...(Array.isArray(call?.treatment?.log) ? call.treatment.log : []),
  ];
  return [call?.serviceCallData?.description, ...log.map(entryText)].map(norm).filter(Boolean);
}

/** The parts of our description that OXS does not hold yet, in our order, each once. */
export function missingParts(description: unknown, call: any): string[] {
  const held = callTexts(call);
  const seen = new Set<string>();
  return descriptionParts(description).filter((part) => {
    if (seen.has(part)) return false;
    seen.add(part);
    return !held.some((text) => text.includes(part));
  });
}

/** The most photos a note on this call has already counted; 0 when none has. */
export function photosNoted(call: any): number {
  let most = 0;
  for (const text of callTexts(call)) {
    const m = text.match(PHOTOS_COUNT);
    if (m) most = Math.max(most, Number(m[1]));
  }
  return most;
}

/** The note for what was added after the call opened. */
export function detailNote(parts: string[]): string {
  return "[בוט] נוסף לקריאה: " + parts.map(norm).filter(Boolean).join(" | ");
}

/** The note for the photos: OXS's API takes none, so it says how many there are and where. */
export function photosNote(total: number, link: string): string {
  return `[בוט] ${PHOTOS_MARK} ${total}. לצפייה: ${link}`;
}

/** Where a ticket's photos are seen: the dashboard's tickets page, narrowed to that one ticket. */
export function ticketLink(base: string, reference: string): string {
  return `${String(base).replace(/\/+$/, "")}/tickets?ref=${encodeURIComponent(reference)}`;
}

// ---------------------------------------------------------------------------
// The photos themselves, as files on the call (API rev 1.12, 2 Dec)
// ---------------------------------------------------------------------------

/** One of our photos, as `request_media` holds it. */
export interface OurPhoto {
  storage_path: string;
  mime: string;
  file_size?: number | null;
}

/** The types OXS takes on a call are JPG, PNG and PDF; ours are JPG, PNG or WEBP, so a WEBP stays ours. */
const OXS_PHOTO_TYPES = new Set(["image/jpeg", "image/png"]);
/** OXS's limits: 10 MB a file, and 10 files on one call, whoever added them. */
export const OXS_FILE_MAX_BYTES = 10 * 1024 * 1024;
export const OXS_FILES_PER_CALL = 10;

/**
 * The name a photo goes to OXS under: its own file name in our bucket, without
 * the phone number that heads the path (`<phone>/<message id>-<n>.<ext>`), so
 * no number reaches the call's log. OXS logs it as given: "קובץ צורף: <name>".
 */
export function photoFileName(storagePath: string): string {
  const base = String(storagePath ?? "").split("/").pop() ?? "";
  return "tenant-photo-" + base;
}

/** True once OXS's log says this file was attached, even if someone has removed it since. */
export function photoSent(call: any, name: string): boolean {
  return !!name && callTexts(call).some((text) => text.includes(name));
}

/** How many of our photos OXS's log already shows on the call. */
export function photosSent(photos: OurPhoto[], call: any): number {
  return photos.filter((p) => photoSent(call, photoFileName(p.storage_path))).length;
}

/**
 * The photos to send now, oldest first as given: not on the call before, a type
 * and size OXS takes, and only as many as the call has room for.
 */
export function photosToSend(photos: OurPhoto[], call: any): OurPhoto[] {
  const held = Array.isArray(call?.attachments) ? call.attachments.length : 0;
  const room = Math.max(0, OXS_FILES_PER_CALL - held);
  return photos
    .filter((p) => OXS_PHOTO_TYPES.has(String(p.mime)))
    .filter((p) => !p.file_size || p.file_size <= OXS_FILE_MAX_BYTES)
    .filter((p) => !photoSent(call, photoFileName(p.storage_path)))
    .slice(0, room);
}
