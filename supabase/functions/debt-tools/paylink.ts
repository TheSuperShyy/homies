// The debt call's payment link: how long the caller waits for it (10 Nov).
//
// send_payment_link answers while the tenant is on the line, and Vapi stops
// waiting after its tool timeout. On the first real debt call (26 Oct) the tool
// took about 12 s and Vapi gave up at 10: the tenant heard an improvised line
// with a wrong office number while the function was still working. The time
// went on steps run one after another, among them a model's line that the
// template then threw away and one fixed 2 s wait before looking for
// WhatsApp's id. The rules below are the timing ones. Pure, so Node can test
// them: scripts/check_paylink.test.ts.

/** Meta takes free text only inside 24 hours of the tenant's last message. */
export const WINDOW_MS = 24 * 3600 * 1000;

/**
 * Is the tenant's WhatsApp window open? `lastInMs` is their last message to
 * our number, 0 when they never wrote. Shut is the ordinary case on a debt
 * call: we ring someone who has not written to us, so the link goes as the
 * template and no model line is needed.
 */
export function windowOpen(lastInMs: number, nowMs: number): boolean {
  return lastInMs > 0 && nowMs - lastInMs <= WINDOW_MS;
}

/**
 * May free text go into this Chatwoot conversation? (26 Nov, the owner's call to Ido: "why did the
 * whatsapp message did not send we have a template message on it".) Until then the Chatwoot route
 * never asked: it posted the link as free text to everyone, waited, and sent the template only after
 * Meta refused, so nearly every debt call left a failed message above the delivered template.
 * Chatwoot answers `can_reply` on a conversation, and for a WhatsApp inbox it is Meta's own rule:
 * the contact's last message in it is under 24 hours old. Only an explicit false shuts the window;
 * a read that failed, or a Chatwoot without the field, keeps the old way (free text, then the
 * template after a refusal).
 */
export function freeTextAllowed(conversation: unknown): boolean {
  return (conversation as any)?.can_reply !== false;
}

/**
 * When WhatsApp's id is looked for after a send. A message WhatsApp took
 * carries the id within a moment, so the first look comes early and a yes ends
 * the waiting; only a refusal uses them all.
 */
export const DELIVERY_WAITS_MS = [700, 900, 1400];

/**
 * 17 Nov (the owner, after a test call that waited about 8 s for the link: "the
 * delay is super trash ... make it fast"): the tenant no longer waits on the
 * line for WhatsApp. send_payment_link answers once the link exists; the send,
 * WhatsApp's id and the office's rows finish after the answer. So the agent is
 * told the link is on its way, never that it arrived. A send that fails later
 * files the OPEN ticket as before, and the office sends the link by hand.
 */
export const ON_ITS_WAY = "The link is on its way to their WhatsApp, to the number we have. Say it is on its "
  + "way and ask them to finish the payment when it arrives; do not say it has already arrived.";

/**
 * 26 Nov (the owner, after the call to Ido: "if you want i can send it via whatsapp"): the office
 * email for a receipt, written out on WhatsApp for a tenant who could not catch it on the phone.
 * The same words go as free text inside the window and as the `receipt_email_he` template outside
 * it, so this is the template's body with `{{1}}` filled in. docs/features/11-whatsapp-bot/templates.md
 * holds that body, and scripts/check_paylink.test.ts checks that the two match.
 */
export const EMAIL_BODY = "שלום, כאן מיכאל מהומי'ז. כמו שסיכמנו בשיחה, זאת כתובת המייל לשליחת "
  + "אסמכתא על התשלום: {{1}} תודה, ואם משהו לא ברור אפשר לכתוב לנו כאן.";

export function emailMessage(address: string): string {
  return EMAIL_BODY.replace("{{1}}", address);
}

export const EMAIL_ON_ITS_WAY = "The email address is on its way to their WhatsApp, to the number we have. "
  + "Say so in your own words; do not say it has already arrived, and do not spell it out again unless they ask.";

/**
 * One send per call while it is still going: a second ask in the same call is
 * told the link is on its way instead of sending it twice (the row that says
 * "sent" is only written when the send is done). `key` is the call's
 * interaction id; without one there is nothing to hold.
 */
export function claimOnce(inFlight: Set<string>, key: string | null): boolean {
  if (!key) return true;
  if (inFlight.has(key)) return false;
  inFlight.add(key);
  return true;
}

/**
 * Ask `check` after each wait and stop at the first yes. A read that throws is
 * a "not yet": the next wait asks again. False only when every wait was used.
 */
export async function pollUntil(
  check: () => Promise<boolean>,
  waitsMs: number[],
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
): Promise<boolean> {
  for (const ms of waitsMs) {
    await sleep(ms);
    try {
      if (await check()) return true;
    } catch {
      // not yet
    }
  }
  return false;
}

/** Step times for one log line: "lookups 412, template 1530, total 2030" (ms). */
export function stopwatch(now: () => number = Date.now) {
  const t0 = now();
  let last = t0;
  const laps: string[] = [];
  return {
    lap(label: string) {
      const t = now();
      laps.push(`${label} ${t - last}`);
      last = t;
    },
    total() {
      return now() - t0;
    },
    text() {
      return [...laps, `total ${now() - t0}`].join(", ");
    },
  };
}

// ---------------------------------------------------------------------------
// The line above the link (2 Dec, the owner: "change it to gemini 3.1 pro too and add a fallback of
// a cheaper model like gpt 6 terra").
//
// After a debt call, when the tenant's WhatsApp window is open, a model writes one or two sentences
// above the payment link. Until 2 Dec that was google/gemini-2.5-flash, which OpenRouter no longer
// serves (no endpoints on 2 Dec): the call failed, and the link went alone. Now the chat bot's own
// model writes it, and GPT-6.1 Terra, the cheaper one ($1 / $5 per 1M tokens against $2 / $12),
// takes over when Gemini errors, runs out of time or comes back empty.
//
// Both think before they answer, and OpenRouter counts the thinking against max_tokens, so the caps
// leave room for it; a cap the thinking fills comes back empty and counts as a miss. The delivery
// runs after the agent has been answered, so a slow model delays the WhatsApp message, never the
// call. When neither answers in time, the link goes alone, as before.
// ---------------------------------------------------------------------------

export type LineModel = { model: string; timeoutMs: number; params: Record<string, unknown> };

export const LINE_MODELS: LineModel[] = [
  {
    model: "google/gemini-3.1-pro-preview",
    timeoutMs: 6000,
    params: { temperature: 1.0, max_tokens: 2048, reasoning: { effort: "low", exclude: true } },
  },
  {
    model: "openai/gpt-6.1-terra",
    timeoutMs: 4000,
    params: { max_tokens: 1024, reasoning: { effort: "low", exclude: true } },
  },
];

/** A model's line made safe to send: no URL (code appends the link), no markdown, at most 400 characters. */
export function cleanLine(text: unknown): string {
  return String(text ?? "").replace(/https?:\/\/\S+/g, "").replace(/[*_`#]+/g, "").trim().slice(0, 400);
}

type FetchLike = (
  url: string,
  init: { method: string; headers: Record<string, string>; body: string; signal: AbortSignal },
) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;

/**
 * The line from the first model that answers in time with text. `model` is the one that wrote it,
 * empty when none did; `tried` says how each attempt ended, for the log. Never the text itself.
 */
export async function writeLine(
  fetchFn: FetchLike, key: string, system: string, user: string, models: LineModel[] = LINE_MODELS,
): Promise<{ text: string; model: string; tried: string[] }> {
  const tried: string[] = [];
  for (const m of models) {
    try {
      const res = await fetchFn("https://openrouter.ai/api/v1/chat/completions", {
        method: "POST",
        headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
        body: JSON.stringify({
          model: m.model, ...m.params,
          messages: [{ role: "system", content: system }, { role: "user", content: user }],
        }),
        signal: AbortSignal.timeout(m.timeoutMs),
      });
      const j = (await res.json().catch(() => null)) as { choices?: { message?: { content?: unknown } }[] } | null;
      const text = res.ok ? cleanLine(j?.choices?.[0]?.message?.content) : "";
      if (text) {
        tried.push(m.model + " ok");
        return { text, model: m.model, tried };
      }
      tried.push(m.model + (res.ok ? " empty" : " http " + res.status));
    } catch (e) {
      tried.push(m.model + ((e as { name?: string })?.name === "TimeoutError" ? " timeout" : " error"));
    }
  }
  return { text: "", model: "", tried };
}
