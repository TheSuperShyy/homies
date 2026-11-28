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
// Stateless on purpose: what OXS already holds is read back from the call
// itself (its description and its treatment log), so running twice adds
// nothing the second time. Pure, so node --test holds it to its cases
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
