'use strict';
// The code half of the WhatsApp QA harness (scripts/wa_qa.py). A Claude
// player writes the model's turns offline; this runs the live workflow's OWN
// code around each of them, so what is graded is what a handset would get:
//
//   the inject       the bracket facts the model was handed, rendered by the
//                    live expression with the scenario's clock;
//   Worth a word?    the note the payment-ack model reads, and A word first?,
//                    which decides whether its ack went out;
//   Reply usable?    every guard, by id, and the note Try again would write;
//   Send             the greeting/name filter and the buttons;
//   Two parts?       the payment split, and Send the rest.
//
// Nothing here is a copy of n8n's code: every expression is the live node's
// own, extracted by wa_qa.py the way check_whatsapp_rules.py does it. No
// network, no model, nothing written to disk. Fed on stdin:
//   { code, clock: { time: 'HH:mm', weekday: 1-7, iso: '...' }, turns: [...] }
// and prints one JSON result per turn.
const fs = require('fs');

const P = JSON.parse(fs.readFileSync(0, 'utf8'));
const NL = String.fromCharCode(10);

function compile(args, body, what) {
  try {
    return new Function(...args, body);
  } catch (e) {
    return () => { throw new Error(what + ' does not compile: ' + e.message); };
  }
}

function build(X) {
  const map = (o, args) => Object.fromEntries(Object.entries(o || {})
    .map(([k, v]) => [k, compile(args, 'return (' + v + ');', k)]));
  return {
    isGreeting: compile(['text'], X.sort_greeting + NL + 'return isGreeting;', 'Sort greeting test'),
    // `$now` since 9 Nov (n8n_whatsapp_feedback9.py): danger v6 reads the office hours off the scenario's clock.
    send: compile(['$json', '$', '$now'], 'return (' + X.send_body + ');', 'Send'),
    sendRest: compile(['$json', '$'], 'return (' + X.send_rest + ');', 'Send the rest'),
    two: compile(['$json', '$'], 'return (' + X.two_parts + ');', 'Two parts?'),
    reply: map(X.reply_usable, ['$json', '$runIndex', '$']),
    // Date is an argument so the ack note's hour word follows the scenario's
    // clock and not this machine's.
    worth: compile(['$json', 'Date'], 'return (' + X.worth_text + ');', 'Worth a word?'),
    word: compile(['$json', '$'], 'return (' + X.word_gate + ');', 'A word first?'),
    carry: X.carry_on ? compile(['$json', '$'], 'return (' + X.carry_on + ');', 'Carry on') : null,
    // `$` since 29 Oct: section 6's inject reads the sender's line from `Add who` (as the gate's harness).
    inject: compile(['$json', '$now', '$'], 'return (' + X.inject + ');', 'the inject'),
    tryAgain: compile(['$json', '$'], 'return (' + X.try_again + ');', 'Try again'),
    sayNow: compile(['$json'], 'return (' + X.say_now + ');', 'Say it now'),
    // 5 Oct: the last resort without a model (scripts/n8n_whatsapp_safetynet.py).
    claimed: map(X.claimed, ['$json', '$runIndex', '$']),
    mend: X.mend ? compile(['$json', '$'], 'return (' + X.mend + ');', 'Mend the reply') : null,
  };
}

// 5 Oct: what the truth guards read besides the reply. The last twelve messages
// of the chat (`Anything newer?`; a ticket number from earlier in the chat is
// real only if it is there), and on the second pass Try again's item (the first
// pass's tools, draft and verdict). Send keeps its own world: rows there are
// what it reads for the menu race, and an empty list is what it got before.
function guardWorld(nodes, o) {
  return Object.assign({}, nodes, {
    // 18 Oct, late: a row may carry its direction ({direction, body}); the chat about a
    // manager is read off the resident's own rows (n8n_whatsapp_retry.MGR_CTX). A bare
    // string is a row of unknown direction, read as the bot's, as before.
    // 19 Oct: players and grade hand `recent` OLDEST first (this message last, as
    // PLAYER.md says); production's `Anything newer?` is `order=created_at.desc`,
    // NEWEST first, and the `repeat` guard and the manager test now read the first
    // rows. Reversed here, once, so the checks read what they read in production.
    'Anything newer?': { all: () => (o.recent || []).slice().reverse().map((b) => ({ json: (b && typeof b === 'object')
      ? { direction: b.direction, body: String(b.body || '') } : { direction: 'outbound', body: b } })) },
    'Try again': { first: () => { if (!o.first_try) throw new Error('unexecuted'); return { json: o.first_try }; } },
  });
}

// The agent's intermediateSteps, the way n8n records an HTTP tool's run.
function stepsOf(calls) {
  return (calls || []).map((c) => ({
    action: { tool: c.name, toolInput: c.arguments || {} },
    observation: JSON.stringify([{ results: [{ toolCallId: 'wa', result: JSON.stringify(c.result == null ? {} : c.result) }] }]),
  }));
}

function fakeDate(iso) {
  const Real = Date;
  class Fixed extends Real {
    constructor(...a) { if (a.length) { super(...a); } else { super(iso); } }
    static now() { return new Real(iso).getTime(); }
  }
  return Fixed;
}

// One turn, the way n8n hands each node its world.
function run(E, clock, o) {
  const S = {
    greeting: false, greeted: !!o.greeted, last_bot: o.last_bot || '', text: o.text || '',
    tap_now: !!o.tap_now, tap: o.tap || '', photo: !!o.photo, attachment: !!o.attachment,
    to: '599000000', conv_id: 0, burst_size: 1,
  };
  const ack = String(o.ack || '').trim();
  const wrote = ack.toUpperCase() === 'NONE' ? '' : ack;
  let ackSent = false;
  let acked = '';
  const steps = stepsOf(o.tool_calls);
  const $now = { setZone: () => ({ toFormat: () => clock.time, weekday: clock.weekday }) };
  const nodes = {
    'Sort': { first: () => ({ json: S }) },
    'Still the last word?': { first: () => ({ json: Object.assign({}, S) }) },
    'Carry on': { first: () => ({ json: Object.assign({}, S, { acked }) }) },
    'Answer the resident': { first: () => ({ json: { output: o.output || '', intermediateSteps: steps } }) },
    'Type for a moment': { first: () => ({ json: { output: o.output || '' } }) },
    'Anything newer?': { all: () => [] },
    'Say it now': { all: () => { if (!ackSent) throw new Error('unexecuted'); return [{ json: {} }]; } },
    'Worth a word?': { first: () => ({ json: { output: ack || 'NONE' } }) },
  };
  const $ = (name) => { if (!nodes[name]) throw new Error('no node ' + name); return nodes[name]; };
  // A word first? reads the resident's words (1 Oct evening), and Carry on reports
  // only a note that went out; a code.json from before has no carry_on.
  // 7 Dec (askwho v1): it also reads the chat's last twelve messages, as it does in
  // production, so it gets the rows the guards get.
  const gw = guardWorld(nodes, o);
  const $w = (name) => { if (!gw[name]) throw new Error('no node ' + name); return gw[name]; };
  ackSent = wrote !== '' && E.word({ output: wrote }, $w) === true;
  acked = E.carry ? String(JSON.parse(E.carry({}, $)).acked || '') : wrote;

  const out = { text: o.text || '' };
  // What the two models read.
  out.worth_input = String(E.worth({ greeted: S.greeted, text: S.text }, fakeDate(clock.iso)));
  out.inject = String(E.inject({
    greeted: S.greeted, text: S.text, tap_now: S.tap_now, photo: S.photo, attachment: S.attachment,
    last_bot: S.last_bot, retry_note: o.retry_note || '', acked,
  }, $now, (name) => {
    // n8n's `$('Add who')`: not run (a number not on file) unless the scenario gives `who`.
    if (name !== 'Add who') return $(name);
    return { isExecuted: o.who !== undefined, first: () => ({ json: { who_text: o.who || '' } }) };
  }));
  out.ack_sent = ackSent;
  out.ack_text = ackSent ? JSON.parse(E.sayNow({ output: acked })).content : '';

  // The guards, by id, on the first pass or (run_index 1) on Try again's.
  const nodesG = guardWorld(nodes, o);
  const $g = (name) => { if (!nodesG[name]) throw new Error('no node ' + name); return nodesG[name]; };
  const j = { output: o.output || '', intermediateSteps: steps };
  out.guards = {};
  for (const [id, f] of Object.entries(E.reply)) {
    try { out.guards[id] = f(j, o.run_index || 0, $g) === true; } catch (e) { out.guards[id] = 'THREW ' + e.message; }
  }
  out.failed = Object.entries(out.guards).filter(([, v]) => v !== true).map(([k]) => k);
  // Try again's whole item (5 Oct: it carries the first pass's tools, draft and
  // verdict besides the note), so the second pass and the last resort read it.
  out.try_item = out.failed.length ? JSON.parse(E.tryAgain(j, $g)) : null;
  out.retry_note = out.try_item ? out.try_item.retry_note : '';

  // Send, and the payment split.
  let sent;
  try { sent = JSON.parse(E.send({ output: o.output || '' }, $, $now)); } catch (e) { sent = { content: 'THREW ' + e.message }; }
  let two = false;
  try { two = E.two({}, $) === true; } catch (e) { two = false; }
  const handset = [];
  if (ackSent) handset.push(out.ack_text);
  handset.push(sent.content);
  if (two) {
    try { handset.push(JSON.parse(E.sendRest({}, $)).content); } catch (e) { handset.push('THREW ' + e.message); }
  }
  out.two = two;
  out.buttons = sent.content_type === 'input_select';
  out.handset = handset;
  return out;
}

const E = build(P.code);
if (P.mode === 'sort') {
  console.log(JSON.stringify((P.texts || []).map((t) => E.isGreeting(t) === true)));
} else if (P.mode === 'mend') {
  // 5 Oct: after two rejected passes, Claimed a ticket? and Mend the reply. The
  // rescue ticket (Open it anyway) is simulated: when Claimed fires, the ticket
  // service mints a stub, `P.rescue`. Then Send, on the mended text.
  const S = { greeting: false, greeted: true, last_bot: '', text: P.text || '', tap_now: false, tap: '',
              photo: false, attachment: false, to: '599000000', conv_id: 0, burst_size: 1 };
  const steps2 = stepsOf(P.tool_calls);
  const nodes = {
    'Sort': { first: () => ({ json: S }) },
    'Still the last word?': { first: () => ({ json: Object.assign({}, S) }) },
    'Carry on': { first: () => ({ json: Object.assign({}, S, { acked: '' }) }) },
    'Answer the resident': { first: () => ({ json: { output: P.output || '', intermediateSteps: steps2 } }) },
    'Anything newer?': { all: () => [] },
    'Say it now': { all: () => { throw new Error('unexecuted'); } },
    'Worth a word?': { first: () => ({ json: { output: 'NONE' } }) },
  };
  const nodesG = guardWorld(nodes, P);
  const $g = (name) => { if (!nodesG[name]) throw new Error('no node ' + name); return nodesG[name]; };
  const j = { output: P.output || '', intermediateSteps: steps2 };
  let claimed = false;
  try { claimed = Object.values(E.claimed).every((f) => f(j, 1, $g) === true); } catch (e) { claimed = 'THREW ' + e.message; }
  const input = claimed === true ? { results: [{ result: JSON.stringify(P.rescue || {}) }] } : j;
  let mended;
  try { mended = JSON.parse(E.mend(input, $g)); } catch (e) { mended = { output: 'THREW ' + e.message, mended: 'error' }; }
  nodes['Type for a moment'] = { first: () => ({ json: { output: mended.output } }) };
  const $ = (name) => { if (!nodes[name]) throw new Error('no node ' + name); return nodes[name]; };
  let sent;
  try { sent = JSON.parse(E.send({ output: mended.output }, $)).content; } catch (e) { sent = 'THREW ' + e.message; }
  console.log(JSON.stringify({ claimed, rescue: claimed === true ? (P.rescue || {}) : null, output: mended.output,
    mended: mended.mended, sent }));
} else if (P.mode === 'say_again') {
  // After two rejected passes: Open it anyway's result, then what Say it again
  // reads; with `output`, Second try usable?'s checks on what it wrote.
  const S = { greeting: false, greeted: true, last_bot: '', text: P.text || '', tap_now: false, tap: '',
              photo: false, attachment: false, to: '599000000', conv_id: 0, burst_size: 1 };
  const nodes = {
    'Sort': { first: () => ({ json: S }) },
    'Still the last word?': { first: () => ({ json: Object.assign({}, S) }) },
    'Carry on': { first: () => ({ json: Object.assign({}, S, { acked: '' }) }) },
    'Answer the resident': { first: () => ({ json: { output: P.draft || '', intermediateSteps: [] } }) },
    'Type for a moment': { first: () => ({ json: { output: P.output || '' } }) },
    'Anything newer?': { all: () => [] },
    'Say it now': { all: () => { throw new Error('unexecuted'); } },
    'Worth a word?': { first: () => ({ json: { output: 'NONE' } }) },
  };
  const $ = (name) => { if (!nodes[name]) throw new Error('no node ' + name); return nodes[name]; };
  const reads = compile(['$json', '$'], 'return (' + P.code.say_again_text + ');', 'Say it again');
  const out = { reads: String(reads({ results: [{ result: JSON.stringify(P.rescue || {}) }] }, $)) };
  if (P.output) {
    out.checks = {};
    for (const [id, v] of Object.entries(P.code.second_try || {})) {
      try { out.checks[id] = compile(['$json'], 'return (' + v + ');', id)({ output: P.output }) === true; } catch (e) { out.checks[id] = 'THREW ' + e.message; }
    }
    out.failed = Object.entries(out.checks).filter(([, v]) => v !== true).map(([k]) => k);
    if (!out.failed.length) {
      try { out.sent = JSON.parse(E.send({ output: P.output }, $)).content; } catch (e) { out.sent = 'THREW ' + e.message; }
    }
  }
  console.log(JSON.stringify(out));
} else {
  const res = (P.turns || []).map((t) => {
    try { return run(E, P.clock, t); } catch (e) { return { error: e.message, text: t.text }; }
  });
  console.log(JSON.stringify(res));
}
