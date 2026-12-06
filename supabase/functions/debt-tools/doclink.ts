// Feature 26: a link to a PDF that a WhatsApp template can carry (`homies_document_he`).
//
// WHY. A template's document is a LINK that Meta fetches when the message goes out: Chatwoot's template box
// takes a link and a file name, with no upload. On 6 Dec Meta would not fetch Chatwoot's own attachment
// links. The redirecting one got its 302 and stopped there, the direct one was never fetched at all, and
// both failed with 131053 "Your server hosting media content did not respond back in time". A signed link
// from our storage was delivered in 7 seconds. So the chat shortcut's "document link" button sends the PDF
// here and copies back the link to paste into the template.
//
// WHO. Only a person with a Chatwoot login in Homies' account: their own access token is checked against
// Chatwoot's /profile. The tool secret is neither needed nor accepted on this path.
//
// WHAT. A PDF of up to 16 MB, kept in the private bucket `template-docs` under a random name, and a link
// that lasts 7 days. The file name the tenant sees is the one typed in Chatwoot's template box.

export const DOC_BUCKET = "template-docs";
export const DOC_MAX_BYTES = 16 * 1024 * 1024;
export const DOC_LINK_SECONDS = 7 * 24 * 3600;
export const CHATWOOT_BASE = "https://chat.srv1879140.hstgr.cloud";
export const HOMIES_ACCOUNT = 2;

// The request is for this route: .../functions/v1/debt-tools/doc-link
export function isDocLinkPath(url: string): boolean {
  try {
    return new URL(url).pathname.replace(/\/+$/, "").endsWith("/doc-link");
  } catch {
    return false;
  }
}

// A PDF starts with "%PDF-".
export function isPdf(bytes: Uint8Array): boolean {
  return bytes.length > 5 && bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44
    && bytes[3] === 0x46 && bytes[4] === 0x2d;
}

// Where the file is kept: the month, then a random name. Nothing of the tenant's is in the path.
export function docPath(now: Date, id: string): string {
  return `${now.toISOString().slice(0, 7)}/${id}.pdf`;
}

// The Chatwoot user belongs to Homies' account.
export function inHomies(profile: unknown): boolean {
  const accounts = (profile as { accounts?: unknown } | null)?.accounts;
  return Array.isArray(accounts)
    && accounts.some((a) => Number((a as { id?: unknown } | null)?.id) === HOMIES_ACCOUNT);
}

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "POST, OPTIONS",
  "access-control-allow-headers": "content-type, x-chatwoot-token",
};

const answer = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...CORS } });

export async function docLink(req: Request, supabaseUrl: string, serviceKey: string): Promise<Response> {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (req.method !== "POST") return answer(405, { ok: false, error: "post" });

  const token = String(req.headers.get("x-chatwoot-token") ?? "").trim();
  if (!token) return answer(401, { ok: false, error: "token" });
  const who = await fetch(`${CHATWOOT_BASE}/api/v1/profile`, {
    headers: { api_access_token: token, accept: "application/json" },
  });
  if (!who.ok) return answer(401, { ok: false, error: "token" });
  const profile = await who.json().catch(() => null);
  if (!inHomies(profile)) return answer(403, { ok: false, error: "account" });

  if (Number(req.headers.get("content-length") ?? 0) > DOC_MAX_BYTES) {
    return answer(413, { ok: false, error: "size" });
  }
  const bytes = new Uint8Array(await req.arrayBuffer());
  if (bytes.length > DOC_MAX_BYTES) return answer(413, { ok: false, error: "size" });
  if (!isPdf(bytes)) return answer(415, { ok: false, error: "pdf" });

  const path = docPath(new Date(), crypto.randomUUID());
  const auth = { apikey: serviceKey, authorization: `Bearer ${serviceKey}` };
  const put = await fetch(`${supabaseUrl}/storage/v1/object/${DOC_BUCKET}/${path}`, {
    method: "POST", headers: { ...auth, "content-type": "application/pdf" }, body: bytes,
  });
  if (!put.ok) {
    console.error("doc-link upload", put.status, (await put.text()).slice(0, 200));
    return answer(502, { ok: false, error: "storage" });
  }
  const sign = await fetch(`${supabaseUrl}/storage/v1/object/sign/${DOC_BUCKET}/${path}`, {
    method: "POST", headers: { ...auth, "content-type": "application/json" },
    body: JSON.stringify({ expiresIn: DOC_LINK_SECONDS }),
  });
  const signed = await sign.json().catch(() => null) as { signedURL?: string } | null;
  if (!sign.ok || !signed?.signedURL) {
    console.error("doc-link sign", sign.status);
    return answer(502, { ok: false, error: "sign" });
  }
  console.log("doc-link", (profile as { id?: unknown }).id ?? "?", bytes.length);
  return answer(200, {
    ok: true,
    url: `${supabaseUrl}/storage/v1${signed.signedURL}`,
    expires_at: new Date(Date.now() + DOC_LINK_SECONDS * 1000).toISOString(),
  });
}
