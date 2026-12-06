// A PDF for the document template: stored privately, and the link to paste into Chatwoot copied.
import { NoAccess, settings, uploadDocument } from './chatwoot.js';

const $ = (id) => document.getElementById(id);
const MAX = 16 * 1024 * 1024;

function show(text, ok) {
  $('msg').textContent = text;
  $('msg').className = ok ? 'good' : 'bad';
}

async function copy() {
  try {
    await navigator.clipboard.writeText($('link').value);
    return true;
  } catch {
    $('link').select();
    return document.execCommand('copy');
  }
}

$('file').addEventListener('change', async () => {
  const file = $('file').files[0];
  $('done').hidden = true;
  if (!file) return;
  if (!/\.pdf$/i.test(file.name) && file.type !== 'application/pdf') return show('רק קובץ PDF.', false);
  if (file.size > MAX) return show('הקובץ גדול מ-16MB.', false);
  const cfg = await settings();
  if (!cfg.token) return show('הקיצור עוד לא מוגדר: פתחו את ההגדרות והדביקו את קוד הגישה מ-Chatwoot.', false);
  show('מעלה…', true);
  $('file').disabled = true;
  try {
    const out = await uploadDocument(cfg, file);
    $('link').value = out.url;
    $('done').hidden = false;
    show((await copy()) ? 'הקישור הועתק. עכשיו מדביקים אותו בתבנית ב-Chatwoot.' : 'הקישור מוכן. לוחצים "העתקה".', true);
  } catch (err) {
    show(err instanceof NoAccess ? 'Chatwoot לא קיבל את קוד הגישה. כדאי להדביק אותו שוב בהגדרות.'
      : err.message === 'pdf' ? 'הקובץ הזה לא נראה כמו PDF.'
      : 'ההעלאה לא הצליחה. כדאי לנסות שוב.', false);
  } finally {
    $('file').disabled = false;
  }
});

$('copy').addEventListener('click', async () => {
  show((await copy()) ? 'הקישור הועתק.' : 'לא הצלחתי להעתיק. מסמנים את הקישור ומעתיקים ידנית.', true);
});
