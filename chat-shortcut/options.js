// The one-time setup: the staff member's own Chatwoot access token, checked before it is kept.
import { NoAccess, settings, whoAmI } from './chatwoot.js';

const $ = (id) => document.getElementById(id);

function show(text, ok) {
  $('msg').textContent = text;
  $('msg').className = ok ? 'good' : 'bad';
}

(async () => {
  const cfg = await settings();
  if (cfg.token) {
    $('token').value = cfg.token;
    try {
      const me = await whoAmI(cfg);
      show(me.inAccount ? `מחובר בתור ${me.name}.` : 'הקוד תקין, אבל לא בחשבון של הומי\'ז.', me.inAccount);
    } catch {
      show('הקוד השמור לא עובד יותר. כדאי להדביק אותו שוב.', false);
    }
  }
})();

$('form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const token = $('token').value.trim();
  if (!token) return show('צריך להדביק קוד.', false);
  $('save').disabled = true;
  try {
    const cfg = { ...(await settings()), token };
    const me = await whoAmI(cfg);
    if (!me.inAccount) return show("הקוד תקין, אבל המשתמש הזה לא בחשבון של הומי'ז ב-Chatwoot.", false);
    await chrome.storage.local.set({ token });
    show(`נשמר. מחובר בתור ${me.name}. אפשר לסגור את העמוד.`, true);
  } catch (err) {
    show(err instanceof NoAccess ? 'Chatwoot לא מכיר את הקוד הזה. כדאי להעתיק אותו שוב.'
                                 : "לא הצלחתי להגיע ל-Chatwoot. כדאי לבדוק את החיבור לאינטרנט.", false);
  } finally {
    $('save').disabled = false;
  }
});
