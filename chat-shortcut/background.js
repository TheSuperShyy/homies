// The shortcut's background: OXS's WhatsApp button, and the right-click item.
//
// OXS's WhatsApp icon opens WhatsApp Web on the office's own number (the meeting of 6 Dec). While the
// shortcut is on, a link to WhatsApp Web, api.whatsapp.com or wa.me that a page on oxs.co.il opens is sent
// to open.html instead, which opens the same tenant's chat in Chatwoot on 077. WhatsApp links opened
// anywhere else, or typed, are left alone. Nothing on the OXS page is read or changed: the browser only
// redirects the click.

import { phoneFromLink } from './phone.js';

const RULES = [1, 2];

async function applyRules() {
  const { enabled } = await chrome.storage.local.get('enabled');
  const open = chrome.runtime.getURL('open.html');
  const from = { initiatorDomains: ['oxs.co.il'], resourceTypes: ['main_frame'] };
  const addRules = enabled === false ? [] : [
    { id: 1, priority: 1,
      action: { type: 'redirect', redirect: { regexSubstitution: open + '?from=oxs&phone=\\1' } },
      condition: { ...from, regexFilter: '^https://(?:web|api)\\.whatsapp\\.com/send/?\\?(?:[^#]*&)?phone=([^&#]*).*$' } },
    { id: 2, priority: 1,
      action: { type: 'redirect', redirect: { regexSubstitution: open + '?from=oxs&phone=\\1' } },
      condition: { ...from, regexFilter: '^https://(?:www\\.)?wa\\.me/([^/?#]+).*$' } },
  ];
  await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: RULES, addRules });
}

function makeMenus() {
  chrome.contextMenus.removeAll(() => {
    // On OXS: right-click the WhatsApp icon (or any phone link) when the click itself goes elsewhere.
    chrome.contextMenus.create({ id: 'link', title: "פתיחה בצ'אט של הומי'ז", contexts: ['link'],
                                 documentUrlPatterns: ['https://*.oxs.co.il/*', 'http://*.oxs.co.il/*'] });
    // Anywhere: a number marked with the mouse.
    chrome.contextMenus.create({ id: 'text', title: "פתיחת %s בצ'אט של הומי'ז", contexts: ['selection'] });
  });
}

chrome.runtime.onInstalled.addListener(() => { applyRules(); makeMenus(); });
chrome.runtime.onStartup.addListener(() => { applyRules(); });
chrome.storage.onChanged.addListener((change) => { if ('enabled' in change) applyRules(); });

chrome.contextMenus.onClicked.addListener((info) => {
  const raw = info.menuItemId === 'link' ? phoneFromLink(info.linkUrl) : String(info.selectionText || '');
  chrome.tabs.create({ url: chrome.runtime.getURL('open.html') + '?phone=' + encodeURIComponent(raw) });
});
