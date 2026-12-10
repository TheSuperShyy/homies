import { serverClient } from '@/lib/supabase-server';
import { getLocale, translator, type Key, type Locale } from '@/lib/i18n';
import { IconAlert, IconChat, IconInbox, IconInfo, IconSearch } from '@/components/icons';
import { byPlace, canWhatsApp, display, keep, orFor, roleKey, words, type Tenant } from '@/lib/tenants';

// Feature 27 (9 Dec), the Tenants page. Of the chat shortcut, which opens a tenant's chat in Chatwoot from
// OXS's WhatsApp icon, the owner said on 7 Dec: "no i want that in the voice agent dashboard".
//
// A person searches the tenants OXS knows (residents, copied from OXS every hour) by name, phone, building or
// flat, and presses "Message". The form posts to ./chat/route.ts in a new tab, which asks the system which
// Chatwoot page to open: the tenant's latest WhatsApp chat, or their contact page, where Chatwoot's "New
// message" offers 077's templates. A tenant Chatwoot does not know becomes a contact with the OXS name.
// Nothing is sent to anybody from here: the person writes, or picks a template, in Chatwoot.
//
// Each row says whether the person is the flat's renter or owner (or its manager), as OXS has them (051,
// 10 Dec; the owner: "ok show renter or owner on the tenants page of course").
//
// No client JavaScript, as on the search page: a GET form, the query in the URL, rows rendered here.

/** Rows read for one search before the exact match below; then at most SHOWN_ROWS listed. */
const READ = 400;
const SHOWN_ROWS = 30;

const ERRORS: Record<string, Key> = {
  notfound: 'tenants.err.notfound',
  number: 'tenants.err.number',
  chatwoot: 'tenants.err.chatwoot',
  setup: 'tenants.err.setup',
};

export default async function Tenants({ searchParams }: {
  searchParams?: { q?: string; e?: string; w?: string };
}) {
  const locale: Locale = getLocale();
  const t = translator(locale);

  const raw = (searchParams?.q ?? '').trim();
  const ws = words(raw);
  // Two characters, because one matches most of the 8,000 tenants.
  const ready = ws.join('').length >= 2;

  let rows: Tenant[] = [];
  let more = false;
  let failed: string | null = null;
  if (ready) {
    // Each word narrows the list: every `or` is applied, so "כהן הרצל" is a Cohen on a Herzl street.
    let q = serverClient().from('residents').select('id,full_name,phone,building,unit,payer_role');
    for (const w of ws) q = q.or(orFor(w));
    const { data, error } = await q.order('building').order('unit').limit(READ);
    if (error) failed = String(error.message ?? error).slice(0, 200);
    const all = ((data ?? []) as Tenant[]).filter((r) => keep(r, ws)).sort(byPlace);
    more = all.length > SHOWN_ROWS || (data?.length ?? 0) >= READ;
    rows = all.slice(0, SHOWN_ROWS);
  }

  const back = raw ? `/tenants?q=${encodeURIComponent(raw)}` : '/tenants';
  const code = String(searchParams?.e ?? '');
  const err = ERRORS[code] ? t(ERRORS[code], { why: String(searchParams?.w ?? '').slice(0, 40) }) : null;

  return (
    <>
      <div className="pagehead">
        <h1>{t('tenants.title')}</h1>
        <p>{t('tenants.blurb')}</p>
      </div>

      <form method="get" action="/tenants" className="search">
        <input name="q" defaultValue={raw} dir="auto" autoFocus
               aria-label={t('tenants.title')} placeholder={t('tenants.placeholder')} />
        <button type="submit"><IconSearch />{t('tenants.go')}</button>
      </form>

      {err && <div className="notice bad" role="alert"><IconAlert /><span>{err}</span></div>}
      {failed && <div className="notice bad" role="alert"><IconAlert /><span>{failed}</span></div>}

      {!ready ? (
        <div className="panel">
          <div className="empty">
            <IconSearch />
            <div>{raw ? t('tenants.short') : t('tenants.prompt')}</div>
            <div style={{ fontSize: 13, marginBlockStart: 4 }}>{t('tenants.promptHint')}</div>
          </div>
        </div>
      ) : rows.length === 0 && !failed ? (
        <div className="panel">
          <div className="empty">
            <IconInbox />
            <div>{t('tenants.none', { q: raw })}</div>
            <div style={{ fontSize: 13, marginBlockStart: 4 }}>{t('tenants.noneHint')}</div>
          </div>
        </div>
      ) : rows.length > 0 ? (
        // One form for the list, a button per row (the dialer's shape). target=_blank: Chatwoot opens in a
        // new tab and this list stays where it was.
        <form method="post" action="/tenants/chat" target="_blank">
          <input type="hidden" name="back" value={back} />
          <div className="panel">
            <div className="scrollx">
              <table>
                <thead><tr>
                  <th>{t('col.resident')}</th><th>{t('col.phone')}</th>
                  <th>{t('col.building')}</th><th>{t('col.unit')}</th><th>{t('tenants.role')}</th><th></th>
                </tr></thead>
                <tbody>
                  {rows.map((r) => {
                    const role = roleKey(r.payer_role);
                    return (
                    <tr key={r.id}>
                      <td dir="auto" data-label={t('col.resident')}>{r.full_name || '—'}</td>
                      <td className="mono" data-label={t('col.phone')}>
                        {r.phone ? <bdi dir="ltr">{display(r.phone)}</bdi> : '—'}
                      </td>
                      <td dir="auto" data-label={t('col.building')}>{r.building || '—'}</td>
                      <td className="mono" data-label={t('col.unit')}>{r.unit || '—'}</td>
                      <td data-label={t('tenants.role')}>{role ? t(role) : '—'}</td>
                      <td data-label="">
                        {/* A landline has no WhatsApp, so no button: the cell says why. */}
                        {r.phone && canWhatsApp(r.phone) ? (
                          <button type="submit" className="btn-sm" name="id" value={r.id}
                                  title={t('tenants.messageName', { name: r.full_name || display(r.phone) })}>
                            <IconChat />{t('tenants.message')}
                          </button>
                        ) : r.phone ? (
                          <span className="muted">{t('tenants.landline')}</span>
                        ) : null}
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="setnote">
              {more ? t('tenants.more', { shown: SHOWN_ROWS }) : t('tenants.found', { n: rows.length })}
            </p>
          </div>
        </form>
      ) : null}

      <div className="notice info" role="note" style={{ marginBlockStart: 16 }}>
        <IconInfo /><span>{t('tenants.how')}</span>
      </div>
    </>
  );
}
