// template release v1 (7 Dec 2026; scripts/n8n_whatsapp_template_release.py pastes this into Sort, and
// scripts/check_template_release.test.ts runs it). Who a person's outgoing message hands the chat to.
//
// A typed public reply is a takeover, as since 1 Sep: the sender is assigned, the bot goes quiet, and the
// 15-minute handback gives it back. A TEMPLATE is outreach, not a takeover (the owner, 7 Dec: "when i click
// yes the bot is not responding fix this pls"): it hands the chat to Michael. Before this, the sender of a
// template was assigned (by this branch, or by Chatwoot's own new-conversation flow), so the tenant's "yes"
// met a silent bot, and in a pending chat for good, since the ticker reads open chats only. Now the sender
// comes off a chat they hold, and a chat someone else holds is left alone. Private notes and the bot's own
// messages are not claims (null: Sort carries on and drops them).
function claimFor(body) {
  if (body.message_type !== 'outgoing' || body.private === true || (body.sender || {}).type !== 'user') return null;
  const conv = body.conversation || {};
  const sender = (body.sender || {}).id;
  const tpl = ((body.additional_attributes || {}).template_params || {}).name;
  if (!tpl) return { _reply: '', _work: false, _claim: true, conv_id: conv.id, claim_user: sender };
  const meta = conv.meta || {};
  const a = meta.assignee;
  const person = !!a && (meta.assignee_type ? meta.assignee_type === 'User'
    : (a.type ? a.type === 'user' : !a.outgoing_url));
  if (person && a.id === sender) {
    return { _reply: '', _work: false, _claim: true, conv_id: conv.id, claim_user: null, _template: tpl };
  }
  return { _reply: '', _work: false, _template: tpl };
}
