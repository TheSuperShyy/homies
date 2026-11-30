import 'server-only';
import { inCallingHours } from '@/lib/dialer-rules';
import { serverClient } from '@/lib/supabase-server';

// Place one outbound debt call to one resident, because a person pressed Call.
//
// This is the whole of "outbound" for now, and on purpose: there is no runner,
// no queue iteration, no schedule. The PRD's release-2 machinery — no-repeat
// rule, do-not-call, calling windows, daily report — is a follow-up the owner
// deferred on 25 Aug. What exists is a person choosing one resident by name
// and pressing a button, which is the decision `handed_over` was always
// waiting for.
//
// THREE GATES, ALL SERVER-SIDE
//   1. CALL_PIN. Written when the dashboard had no login wall (9-26 Aug); the
//      wall is back (middleware.ts), and the PIN stays as the second,
//      deliberate step before a resident's phone rings about money on Homies'
//      bill. It lives in Vercel and is typed next to the button; without it
//      configured the button is not rendered at all.
//   2. press_call() in Postgres (migration 024): flips handed_over for that
//      one resident and returns their composed call — or NULL if they owe
//      nothing, are on do-not-call, or have had four attempts.
//   3. VAPI_PHONE_NUMBER_ID. No number, no call. The Israeli number is being
//      ordered (Omnitelecom); until its Vapi id is set here the page says so
//      instead of pretending. 28 Sep: if Omni offers only its dialer API and no
//      SIP trunk, the press goes to their dialer instead of Vapi -- see
//      docs/features/15-call-button/context.md.
//
// The variables handed to the agent are the same set the browser demo composes
// (web/index.html variablesFor), so the prompt sees nothing new: the SQL view
// does the Hebrew phrases, and gender_forms / has_card are finished here for
// the same reason they are finished there — a model handed a code and a rule
// two hundred lines apart does not carry the branch through the sentence.

const VAPI = 'https://api.vapi.ai';
// The demo agent, kept as the fallback for now (owner, 28 Sep: "revert back to
// the demo one for now"). Before the first real phone call, set
// VAPI_DEBT_ASSISTANT_ID to the live account's debt agent.
const DEBT_HE = '14d502fc-95a9-4fb1-8d93-944dd7e00211'; // Homies — Debt Follow-up (he), the August account

// The office number and email are Homies' own, from docs/reference/homies-faq.txt;
// the bank-transfer line is still the demo's until Homies confirms one. Overridable without a deploy.
// The email is in two SPOKEN forms, not as an address, because the TTS reads what is written
// (26 Nov, the owner): verification_email is said in one go; verification_email_spelled is
// said slowly, with the name spelled, for whoever asks to hear it again. ".il" is the word
// אִיל, pointed: spelled as the letters איי, אל it came out as "al".
const FIXED = {
  callback_number: process.env.HOMIES_CALLBACK_NUMBER ?? '077-6687949',
  verification_email:
    process.env.HOMIES_VERIFICATION_EMAIL_SAY
    ?? 'אופיס שטרודל הומיז מקף מנג\'מנט נקודה קו נקודה אִיל',
  verification_email_spelled:
    process.env.HOMIES_VERIFICATION_EMAIL_SPELLED
    ?? 'אופיס, שטרודל, הומיז, אֵייץ\', אוֹ, אֶם, אַיי, אִי, אֶס, מקף, מנג\'מנט, נקודה, קו, נקודה, אִיל',
  alt_payment: process.env.HOMIES_ALT_PAYMENT ?? 'none',
};

// 30 Sep, owner: one person, in the gender the name gives. `gender` arrives from
// the call queue (migration 038: a value a person set, else the first name, else
// unknown). Unknown is a name used for both, or none at all, and is masculine
// singular: the owner's default. The prompt's bullet around {{gender_forms}}
// carries the one switch rule, so it is not repeated here.
const GENDER_FORMS: Record<string, string> = {
  f: 'הנמענת אישה. פנה אליה בנקבה לאורך כל השיחה: את, שלָךְ, לָךְ, איתָּךְ, תגידי, תשלחי, תבדקי, תסגרי, תוכלי, תרצי. '
    + 'וכשאתה מדבר עליה עם מישהו אחר, גם אז בנקבה: היא, שלה, שתחזור.',
  m: 'הנמען גבר. פנה אליו בזכר לאורך כל השיחה: אתה, שלְךָ, לְךָ, איתְּךָ, תגיד, תשלח, תבדוק, תסגור, תוכל, תרצה. '
    + 'וכשאתה מדבר עליו עם מישהו אחר, גם אז בזכר: הוא, שלו, שיחזור.',
  unknown:
    'השם לא מכריע אם זה גבר או אישה. פנה בזכר, ביחיד: אתה, שלְךָ, לְךָ, איתְּךָ, תגיד, תשלח, תבדוק, תסגור, תוכל, תרצה.',
};

export function callButtonEnabled(): boolean {
  return Boolean(process.env.CALL_PIN);
}

export function phoneNumberConnected(): boolean {
  return Boolean(process.env.VAPI_PHONE_NUMBER_ID);
}

/**
 * One composer for both roads to the debt agent. The outbound phone call
 * (below) and the Voice Agent call page's web call must hand the template the
 * same variables, or the two would drift apart one field at a time and the
 * browser call would stop being a rehearsal of the real one.
 */
export function debtVariableValues(p: Record<string, any>, phone: string): Record<string, string> {
  const gender = String(p.gender ?? 'unknown');
  return {
    phone,
    // 20 Sep: send_payment_link resolves the resident from this (it used to
    // fall back to the first charge's owner, and still does for old envelopes).
    resident_id: String(p.resident_id ?? ''),
    first_name: String(p.first_name ?? ''),
    gender,
    gender_forms: GENDER_FORMS[gender] ?? GENDER_FORMS.unknown,
    card_last4: String(p.card_last4 ?? ''),
    has_card: String(p.card_last4 ?? '').trim() ? 'yes' : 'no',
    building: String(p.building ?? ''),
    unit: String(p.unit ?? ''),
    amount: String(p.amount ?? ''),
    apartments_phrase: String(p.apartments_phrase ?? ''),
    breakdown_phrase: String(p.breakdown_phrase ?? ''),
    months_phrase: String(p.months_phrase ?? ''),
    attempt: String(p.attempt ?? '1'),
    // The whitelist the end-of-call writer resolves every tool call against.
    // Sent as JSON text: variableValues are template substitutions.
    charges: JSON.stringify(p.charges ?? []),
    ...FIXED,
  };
}

/** The debt assistant id the web call should use; null hides the debt tab. */
export function debtAssistantId(): string | null {
  return process.env.NEXT_PUBLIC_VAPI_DEBT_ASSISTANT_ID ?? DEBT_HE;
}

// 8 Oct, owner: "lets do your suggestion". The voice carries a pronunciation
// dictionary that says a bare לך, שלך or איתך in the masculine (7 Oct), and the
// debt model writes them bare, so a woman heard feminine verbs next to masculine
// pronouns. A call to a resident the record already calls a woman (gender 'f': set
// by a person, or a name given to women only, migration 038) carries the same
// voice with the feminine dictionary instead. Everyone else keeps the masculine
// one, a name used for both genders included. The whole voice is copied from the
// assistant because Vapi does not document whether an override merges into the
// voice or replaces it; anything that fails leaves the call exactly as it was.
const FEMININE_DICT = process.env.CARTESIA_DICT_FEMININE ?? 'pdict_yXyrirkyZTjGL99Es7F9Ax';

export async function voiceFor(gender: string, assistantId: string | null): Promise<Record<string, unknown> | null> {
  const key = process.env.VAPI_PRIVATE_KEY;
  if (gender !== 'f' || !assistantId || !key) return null;
  try {
    const res = await fetch(`${VAPI}/assistant/${assistantId}`, {
      headers: { Authorization: `Bearer ${key}` },
      cache: 'no-store',
    });
    if (!res.ok) return null;
    const voice = (await res.json())?.voice;
    if (!voice || voice.provider !== 'cartesia') return null;
    return { ...voice, pronunciationDictId: FEMININE_DICT };
  } catch {
    return null;
  }
}

/** Returns 'ok:<call id>' or 'err:<reason a person can read>'. Never throws. */
export async function callResident(phone: string, pin: string): Promise<string> {
  const PIN = process.env.CALL_PIN;
  if (!PIN) return 'err:Calling is switched off (CALL_PIN is not set in Vercel).';
  if (!pin || pin !== PIN) return 'err:Wrong PIN.';
  if (!/^\+972\d{8,9}$/.test(phone)) return 'err:That is not an Israeli mobile number.';
  // The dialer's calling hours hold for this button too (30 Nov 2026: no new call to a tenant after 19:00,
  // and none on Friday or Saturday).
  if (!inCallingHours(new Date())) {
    return 'err:Outside calling hours: calls go out Sunday to Thursday 09:00-19:00, Israel time, never on Friday or Saturday.';
  }

  const key = process.env.VAPI_PRIVATE_KEY;
  const phoneNumberId = process.env.VAPI_PHONE_NUMBER_ID;
  const assistantId = process.env.VAPI_DEBT_ASSISTANT_ID ?? DEBT_HE;
  if (!key) return 'err:VAPI_PRIVATE_KEY is not set in Vercel.';
  if (!phoneNumberId) {
    return 'err:No phone number is connected yet. Order the Israeli number, then set VAPI_PHONE_NUMBER_ID.';
  }

  // Gate 2: the database decides eligibility and composes the call.
  const { data, error } = await serverClient().rpc('press_call', { p_phone: phone });
  if (error) return `err:${error.message}`;
  if (!data) return 'err:Not eligible: nothing unpaid, on do-not-call, or already called four times.';
  const p = data as Record<string, any>;

  const variableValues = debtVariableValues(p, phone);
  const voice = await voiceFor(variableValues.gender, assistantId);

  const res = await fetch(`${VAPI}/call`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      assistantId,
      phoneNumberId,
      customer: { number: phone, name: variableValues.first_name || undefined },
      assistantOverrides: { variableValues, ...(voice ? { voice } : {}) },
    }),
    cache: 'no-store',
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = Array.isArray(body?.message) ? body.message.join('; ') : (body?.message ?? res.statusText);
    return `err:Vapi ${res.status}: ${String(msg).slice(0, 160)}`;
  }
  return `ok:${body?.id ?? ''}`;
}
