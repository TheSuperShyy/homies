-- 048 — a flat that owes only this month is read and written too, so it is on the Dialer (7-8 Dec 2026)
--
-- The owner: "go add the December-only flats to the dialer too", after this month started to count as
-- debt for flats with late months (PR #53, Yariv: "גם חודש נוכחי באם לא שולם - הוא חוב"). 044 read a
-- flat's month-by-month detail only when it had something overdue (`overdue > 0`, OXS's totalDebt), and
-- the end of a run closed the rows of a flat with nothing overdue. So a flat owing only this month was
-- never written, and the Dialer never showed it, while its balance answer counted the month.
--
-- Both now go by `with_month` (OXS's totalDebtWithCurrentMonth): a flat that owes anything, this month
-- included, is read (late debts still first: the order is unchanged) and keeps its rows. Everything else
-- in the two functions is 044's, word for word. The function's homeFlats() makes the same change.
--
-- Applied by hand through the Management API (the schema_migrations ledger stops at 038):
--   python scripts/supabase_sql.py supabase/048_oxs_debts_this_month_flats.sql --apply
-- create or replace keeps each function's grants. Safe to run again.

create or replace function oxs_debt_seen(p_flats jsonb, p_run timestamptz)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  f   jsonb;
  out jsonb;
begin
  for f in select * from jsonb_array_elements(coalesce(p_flats, '[]'::jsonb)) loop
    insert into oxs_debt_flats (apartment_ref, building_ref, address, number, phones, payers,
                                overdue, with_month, fingerprint, seen_at)
    values (f ->> 'ref', f ->> 'building_ref', f ->> 'address', f ->> 'number',
            coalesce(array(select jsonb_array_elements_text(f -> 'phones')), '{}'),
            coalesce(f -> 'payers', '[]'::jsonb),
            coalesce((f ->> 'overdue')::numeric, 0), coalesce((f ->> 'with_month')::numeric, 0),
            f ->> 'fp', p_run)
    on conflict (apartment_ref) do update
      set building_ref = excluded.building_ref, address = excluded.address, number = excluded.number,
          phones = excluded.phones, payers = excluded.payers, overdue = excluded.overdue,
          with_month = excluded.with_month, fingerprint = excluded.fingerprint, seen_at = excluded.seen_at;
  end loop;

  select coalesce(jsonb_agg(jsonb_build_object(
           'ref', b.apartment_ref, 'phone', b.phone, 'legacy_phone', b.legacy_phone)
         order by b.dialling desc, b.overdue desc, b.apartment_ref), '[]'::jsonb)
    into out
    from (
      select fl.apartment_ref, fl.phone, fl.overdue,
             exists (select 1 from dialer_calls d
                      where d.status in ('waiting', 'sending')
                        and (d.phone = fl.phone or d.phone = any(fl.phones))) as dialling,
             (select r.phone from charges c join residents r on r.id = c.resident_id
               where c.apartment_ref is null and c.source = 'oxs' and c.status = 'unpaid'
                 and r.building = fl.address and c.unit = coalesce(fl.number, '')
               order by c.amount desc limit 1) as legacy_phone
        from oxs_debt_flats fl
       where fl.seen_at = p_run and fl.with_month > 0
         and fl.detail_fp is distinct from fl.fingerprint
    ) b;
  return out;
end;
$$;

create or replace function oxs_debt_finish(p_run timestamptz, p_clear boolean, p_backlog integer,
                                           p_owing integer, p_overdue integer, p_error text)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  gone    integer := 0;
  strays  integer := 0;
  legacy  integer := 0;
begin
  if p_clear then
    update charges c set status = 'paid', updated_at = now()
      from oxs_debt_flats f
     where c.apartment_ref = f.apartment_ref and c.source = 'oxs' and c.status = 'unpaid'
       and (f.seen_at is distinct from p_run or f.with_month <= 0);
    get diagnostics gone = row_count;
    update oxs_debt_flats set detail_fp = null
     where (seen_at is distinct from p_run or with_month <= 0) and detail_fp is not null;
    update charges c set status = 'paid', updated_at = now()
     where c.apartment_ref is not null and c.source = 'oxs' and c.status = 'unpaid'
       and not exists (select 1 from oxs_debt_flats f where f.apartment_ref = c.apartment_ref);
    get diagnostics strays = row_count;
    if p_backlog = 0 then
      update charges set status = 'paid', updated_at = now()
       where apartment_ref is null and source = 'oxs' and status = 'unpaid';
      get diagnostics legacy = row_count;
      update oxs_debt_state set complete_at = coalesce(complete_at, now()) where id = 1;
    end if;
  end if;
  update oxs_debt_state
     set last_run_at = now(),
         last_ok_at = case when p_clear then now() else last_ok_at end,
         last_error = p_error,
         owing = coalesce(p_owing, owing), overdue_flats = coalesce(p_overdue, overdue_flats),
         backlog = coalesce(p_backlog, backlog), run_started_at = null
   where id = 1;
  return jsonb_build_object('closed', gone, 'strays', strays, 'legacy', legacy);
end;
$$;
