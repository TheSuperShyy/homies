// Feature 26: the document link for the chat shortcut (supabase/functions/debt-tools/doclink.ts).
//   node --test scripts/check_doclink.test.ts
// No network: Chatwoot and storage are stood in for by a fake fetch. Made-up tokens and files only.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  docLink, docPath, DOC_BUCKET, DOC_LINK_SECONDS, DOC_MAX_BYTES, HOMIES_ACCOUNT, inHomies, isDocLinkPath, isPdf,
} from "../supabase/functions/debt-tools/doclink.ts";

const PDF = new TextEncoder().encode("%PDF-1.4\n%fake\n");
const SB = "https://example.supabase.co";

test("only the doc-link path is the doc-link route", () => {
  assert.equal(isDocLinkPath(`${SB}/functions/v1/debt-tools/doc-link`), true);
  assert.equal(isDocLinkPath(`${SB}/functions/v1/debt-tools/doc-link/`), true);
  assert.equal(isDocLinkPath("http://localhost/debt-tools/doc-link"), true);
  assert.equal(isDocLinkPath(`${SB}/functions/v1/debt-tools`), false);
  assert.equal(isDocLinkPath(`${SB}/functions/v1/debt-tools/doc-links`), false);
  assert.equal(isDocLinkPath("not a url"), false);
});

test("a PDF is told by its first bytes", () => {
  assert.equal(isPdf(PDF), true);
  assert.equal(isPdf(new TextEncoder().encode("<html>")), false);
  assert.equal(isPdf(new TextEncoder().encode("%PDF")), false);
});

test("the path holds the month and a random name, nothing of the tenant's", () => {
  assert.equal(docPath(new Date("2026-12-06T15:00:00Z"), "abc"), "2026-12/abc.pdf");
});

test("only a member of Homies' Chatwoot account counts", () => {
  assert.equal(HOMIES_ACCOUNT, 2);
  assert.equal(inHomies({ accounts: [{ id: 3 }, { id: 2 }] }), true);
  assert.equal(inHomies({ accounts: [{ id: 3 }] }), false);
  assert.equal(inHomies({}), false);
  assert.equal(inHomies(null), false);
});

// A fake fetch that answers Chatwoot's /profile and storage's upload and sign.
function fakeFetch(profile: { status: number; body?: unknown }, calls: string[]) {
  return async (input: string | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push(`${init?.method ?? "GET"} ${url}`);
    if (url.endsWith("/api/v1/profile")) {
      return new Response(JSON.stringify(profile.body ?? {}), { status: profile.status });
    }
    if (url.includes(`/storage/v1/object/sign/${DOC_BUCKET}/`)) {
      const body = JSON.parse(String(init?.body ?? "{}"));
      assert.equal(body.expiresIn, DOC_LINK_SECONDS);
      return new Response(JSON.stringify({ signedURL: url.slice(url.indexOf("/object/")) + "?token=t" }), { status: 200 });
    }
    if (url.includes(`/storage/v1/object/${DOC_BUCKET}/`)) return new Response("{}", { status: 200 });
    return new Response("unexpected", { status: 500 });
  };
}

async function run(req: Request, profile: { status: number; body?: unknown }) {
  const calls: string[] = [];
  const real = globalThis.fetch;
  globalThis.fetch = fakeFetch(profile, calls) as typeof fetch;
  try {
    const res = await docLink(req, SB, "service-key");
    return { status: res.status, body: res.status === 204 ? null : await res.json(), calls };
  } finally {
    globalThis.fetch = real;
  }
}

const post = (headers: Record<string, string>, body: Uint8Array = PDF) =>
  new Request(`${SB}/functions/v1/debt-tools/doc-link`, { method: "POST", headers, body });
const MEMBER = { status: 200, body: { id: 7, accounts: [{ id: 2 }] } };

test("a member's PDF is stored privately and a 7-day link comes back", async () => {
  const r = await run(post({ "x-chatwoot-token": "tok", "content-type": "application/pdf" }), MEMBER);
  assert.equal(r.status, 200);
  assert.equal(r.body.ok, true);
  assert.match(r.body.url, new RegExp(`^${SB}/storage/v1/object/sign/${DOC_BUCKET}/\\d{4}-\\d{2}/[0-9a-f-]{36}\\.pdf\\?token=t$`));
  assert.ok(Date.parse(r.body.expires_at) > Date.now() + 6 * 24 * 3600 * 1000);
  assert.deepEqual(r.calls.map((c) => c.split(" ")[0]), ["GET", "POST", "POST"]);
});

test("no token, a bad token or another account gets nothing stored", async () => {
  for (const [headers, profile, status] of [
    [{}, MEMBER, 401],
    [{ "x-chatwoot-token": "bad" }, { status: 401 }, 401],
    [{ "x-chatwoot-token": "tok" }, { status: 200, body: { accounts: [{ id: 3 }] } }, 403],
  ] as const) {
    const r = await run(post(headers as Record<string, string>), profile);
    assert.equal(r.status, status);
    assert.equal(r.calls.some((c) => c.includes("/storage/")), false);
  }
});

test("only a PDF, and only up to the size limit", async () => {
  const notPdf = await run(post({ "x-chatwoot-token": "tok" }, new TextEncoder().encode("hello there")), MEMBER);
  assert.equal(notPdf.status, 415);
  const big = new Uint8Array(DOC_MAX_BYTES + 1);
  big.set(PDF);
  const tooBig = await run(post({ "x-chatwoot-token": "tok" }, big), MEMBER);
  assert.equal(tooBig.status, 413);
  for (const r of [notPdf, tooBig]) assert.equal(r.calls.some((c) => c.includes("/storage/")), false);
});

test("a preflight is answered and a GET is refused", async () => {
  const pre = await run(new Request(`${SB}/functions/v1/debt-tools/doc-link`, { method: "OPTIONS" }), MEMBER);
  assert.equal(pre.status, 204);
  const get = await run(new Request(`${SB}/functions/v1/debt-tools/doc-link`), MEMBER);
  assert.equal(get.status, 405);
});
