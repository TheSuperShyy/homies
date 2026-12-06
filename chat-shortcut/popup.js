// The window under the shortcut's toolbar icon: a number to open, and whether OXS's WhatsApp button opens
// the Homies chat.
import { toE164 } from './phone.js';
import { settings } from './chatwoot.js';

const $ = (id) => document.getElementById(id);

(async () => {
  const cfg = await settings();
  $('enabled').checked = cfg.enabled;
  if (!cfg.token) {
    $('msg').textContent = "הקיצור עוד לא מוגדר: פתחו את ההגדרות והדביקו את קוד הגישה מ-Chatwoot.";
  }
  $('phone').focus();
})();

$('enabled').addEventListener('change', () => chrome.storage.local.set({ enabled: $('enabled').checked }));

$('open').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const raw = $('phone').value;
  if (!toE164(raw)) {
    $('msg').textContent = 'זה לא נראה כמו מספר טלפון.';
    return;
  }
  chrome.tabs.create({ url: chrome.runtime.getURL('open.html') + '?phone=' + encodeURIComponent(raw) });
  window.close();
});
