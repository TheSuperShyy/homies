// one chat v2 (7 Dec 2026; scripts/n8n_whatsapp_onechat.py pastes this into "Others to close", and
// scripts/check_onechat.test.ts runs it). A staff template just went out in this chat. Chatwoot puts the tenant's
// answer in the newest unresolved chat of the contact, not in the chat the template went from (Or, 7 Dec: her answer
// landed in #162 while she watched #159). So the tenant's other open chats in this inbox that nobody handles are
// closed, and the answer comes back under the template. Nobody handles a chat that has no person, no team and no
// label: a person's chat, a team's hand-over and a labelled chat (after hours, the bot off) stay open. The bot is
// nobody: a chat the bot handles is assigned to the bot itself, told from a person the way Sort and template release
// v1 tell them apart (the sandbox run of 7 Dec: every chat assigned to the bot, so "any assignee" closed nothing).
// v2: the unrecognised label (לא-מזוהה, scripts/chatwoot_contact_details.py) says who wrote, not that anybody
// handles the chat, so it does not keep a chat open.
// One item per chat to close, { id }. None: the branch ends here.
const NOT_HANDLING = ['לא-מזוהה'];
const person = (meta) => {
  const a = meta.assignee;
  return !!a && (meta.assignee_type ? meta.assignee_type === 'User' : (a.type ? a.type === 'user' : !a.outgoing_url));
};
const handled = (c) => person(c.meta || {}) || !!(c.meta || {}).team
  || (c.labels || []).some((l) => !NOT_HANDLING.includes(l));
const toClose = (convs, here) => (Array.isArray(convs) ? convs : [])
  .filter((c) => c && c.id && here.convId && Number(c.id) !== Number(here.convId)
    && Number(c.inbox_id) === Number(here.inboxId) && c.status !== 'resolved' && !handled(c))
  .map((c) => ({ json: { id: c.id } }));
// The webhook answers on two outputs, GET first and POST second, and Chatwoot's event arrives on the second.
let here = {};
for (const b of [1, 0]) {
  try {
    const conv = $('WhatsApp').first(b).json.body.conversation || {};
    if (conv.id) { here = { convId: conv.id, inboxId: conv.inbox_id }; break; }
  } catch (e) { here = {}; }
}
return toClose(($input.first().json || {}).payload, here);
