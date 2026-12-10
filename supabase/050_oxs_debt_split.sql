-- 050 — a flat's special payments on an owner's phone, its monthly payment where it is (10 Dec 2026)
--
-- Yonatan (Homies), through the owner: the renter pays the monthly committee fee and the owner pays the
-- special payments (a renovation, a reserve fund), so each should be raised with the one who pays it.
-- Until now a flat's whole OXS debt was written on ONE phone (044's oxs_debt_apply, given a renter's
-- mobile first), so the Dialer, the debt agent and the WhatsApp balance raised a renovation with the
-- renter. Read on 10 Dec: 167 open special payments (107,490 NIS) on 159 flats sat on a renter's phone
-- while OXS lists an owner's; for 96 of those renters it was all they owed.
--
-- The owner: "ok go build the split in the sandbox". debt-tools (oxsdebts.ts, specialPayer) now names
-- two payers per flat: `phone` for the monthly payment, as before, and `special_phone` for the special
-- payments: an owner's; the monthly payer's own phone when that is an owner, or when OXS lists no owner.
-- This makes oxs_debt_apply write each part on its payer:
--   - the special payer's resident is found by phone, or added, as the monthly payer's always was;
--   - a special payment that moves to another resident starts again from no tries: the tries it had
--     were calls to someone else, and four would keep it off the Dialer and the agent;
--   - oxs_debt_flats.special_phone keeps the special payer when it is not `phone`, so the next pass
--     leaves the payments where they are, and the refresh before a ring finds them.
-- Everything else is 044's, word for word.
--
-- ORDER. With no special_phone in p (the function as it is live today) every item goes on `phone`, as
-- 044's did (a special payment that changes hands now starts from no tries, as a month always did), and
-- nothing reads the new column; so this is applied FIRST, then the PR is merged (the function reads
-- special_phone, and a sync without the column stops with an error). Its first runs move the 159 flats.
--
-- Applied by hand through the Management API (the schema_migrations ledger stops at 038):
--   python scripts/supabase_sql.py supabase/050_oxs_debt_split.sql --apply
-- create or replace keeps the function's grants. Safe to run again.
-- ---------------------------------------------------------------------------------------------------

alter table oxs_debt_flats add column if not exists special_phone text;
create index if not exists oxs_debt_flats_special_phone_idx on oxs_debt_flats (special_phone)
  where special_phone is not null;

comment on column oxs_debt_flats.special_phone is
  'The payer whose phone the flat''s special payments are on, when it is not `phone`: an owner''s (050). '
  'Null: they are on `phone` with the monthly payment.';

-- One flat, from its month-by-month detail, in one transaction:
--   p = {ref, phone, name, building, unit, home, special_phone, special_name, special_home, fp,
--        overdue, with_month,
--        items: [{kind:'monthly', period, amount} | {kind:'special', ref, label, amount}]}
-- Each payer's resident is found by phone, or added. Each month is written as an unpaid charge on the
-- monthly payer, each special payment on the special payer (the monthly payer when there is none); a
-- row of this flat that OXS no longer counts is closed (status 'paid'), on whichever phone it was.
-- A row a person or the agent put in review (disputed, pending_charge, waived) keeps its status. So
-- does an 'agent' row: the test building's demo charges are never touched. `home` (`special_home`)
-- moves that resident's building and flat to this one (the payer's largest debt), which is where the
-- payment link and the balance lookup look.
create or replace function oxs_debt_apply(p jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  rid           uuid;
  srid          uuid;
  it            jsonb;
  kept_month    date[] := '{}';
  kept_special  text[] := '{}';
  apt           text := p ->> 'ref';
  unit_         text := coalesce(p ->> 'unit', '');
  sphone        text := nullif(btrim(coalesce(p ->> 'special_phone', '')), '');
  written       integer := 0;
  moved         integer := 0;
  closed        integer := 0;
  legacy        integer := 0;
begin
  if coalesce(apt, '') = '' then
    return jsonb_build_object('error', 'no ref');
  end if;
  perform pg_advisory_xact_lock(hashtext('homies-oxs-debts'), hashtext(apt));

  if coalesce(p ->> 'phone', '') ~ '^\+972[0-9]{8,9}$' then
    select id into rid from residents where phone = p ->> 'phone';
    if rid is null then
      insert into residents (full_name, phone, building, unit, source, handed_over, do_not_call)
      values (coalesce(nullif(btrim(p ->> 'name'), ''), 'דייר'), p ->> 'phone', coalesce(p ->> 'building', ''),
              unit_, 'oxs', false, false)
      returning id into rid;
    elsif coalesce((p ->> 'home')::boolean, false) and coalesce(p ->> 'building', '') <> '' then
      update residents set building = p ->> 'building', unit = unit_
       where id = rid and (building is distinct from p ->> 'building' or unit is distinct from unit_);
    end if;
  end if;

  -- 050: the special payer, found or added the same way. None given (or the same phone): the monthly payer.
  if rid is not null and sphone ~ '^\+972[0-9]{8,9}$' and sphone is distinct from p ->> 'phone' then
    select id into srid from residents where phone = sphone;
    if srid is null then
      insert into residents (full_name, phone, building, unit, source, handed_over, do_not_call)
      values (coalesce(nullif(btrim(p ->> 'special_name'), ''), 'דייר'), sphone, coalesce(p ->> 'building', ''),
              unit_, 'oxs', false, false)
      returning id into srid;
    elsif coalesce((p ->> 'special_home')::boolean, false) and coalesce(p ->> 'building', '') <> '' then
      update residents set building = p ->> 'building', unit = unit_
       where id = srid and (building is distinct from p ->> 'building' or unit is distinct from unit_);
    end if;
  end if;
  srid := coalesce(srid, rid);

  if rid is not null then
    for it in select * from jsonb_array_elements(coalesce(p -> 'items', '[]'::jsonb)) loop
      continue when coalesce((it ->> 'amount')::numeric, 0) <= 0;
      if it ->> 'kind' = 'monthly' then
        insert into charges (resident_id, period, amount, status, source, unit, kind, apartment_ref)
        values (rid, (it ->> 'period')::date, (it ->> 'amount')::numeric, 'unpaid', 'oxs', unit_, 'monthly', apt)
        on conflict (resident_id, period, unit) do update
          set amount = excluded.amount, apartment_ref = excluded.apartment_ref, kind = 'monthly',
              label = null, updated_at = now(),
              status = case when charges.status = 'paid' then 'unpaid' else charges.status end
          where charges.source = 'oxs'
            and (charges.apartment_ref is null or charges.apartment_ref = excluded.apartment_ref);
        kept_month := kept_month || (it ->> 'period')::date;
      else
        update charges
           set amount = (it ->> 'amount')::numeric, label = it ->> 'label', unit = unit_,
               updated_at = now(), status = case when status = 'paid' then 'unpaid' else status end
         where kind = 'special' and apartment_ref = apt and oxs_ref = it ->> 'ref';
        if not found then
          insert into charges (resident_id, period, amount, status, source, unit, kind, label,
                               apartment_ref, oxs_ref)
          values (srid, null, (it ->> 'amount')::numeric, 'unpaid', 'oxs', unit_, 'special',
                  it ->> 'label', apt, it ->> 'ref');
        end if;
        kept_special := kept_special || (it ->> 'ref');
      end if;
      written := written + 1;
    end loop;

    -- 050: the flat's special payments on the special payer, wherever they were. One that moves starts
    -- from no tries: the tries it had were calls to someone else.
    update charges c
       set resident_id = srid, attempts = 0, last_call_at = null, updated_at = now()
     where c.apartment_ref = apt and c.kind = 'special' and c.source = 'oxs'
       and c.oxs_ref = any(kept_special) and c.resident_id is distinct from srid;
    get diagnostics moved = row_count;
  end if;

  -- What OXS no longer counts on this flat, on any phone.
  update charges c set status = 'paid', updated_at = now()
   where c.apartment_ref = apt and c.source = 'oxs' and c.status = 'unpaid'
     and not coalesce(
           (c.kind = 'monthly' and c.resident_id = rid and c.period = any(kept_month))
        or (c.kind = 'special' and c.oxs_ref = any(kept_special)), false);
  get diagnostics closed = row_count;

  -- The old estimate's rows for this flat that the writes above did not take over.
  update charges c set status = 'paid', updated_at = now()
    from residents r
   where c.resident_id = r.id and c.apartment_ref is null and c.source = 'oxs' and c.status = 'unpaid'
     and r.building = p ->> 'building' and c.unit = unit_;
  get diagnostics legacy = row_count;

  insert into oxs_debt_flats (apartment_ref, address, number, phone, special_phone, overdue, with_month,
                              detail_fp, detail_at)
  values (apt, p ->> 'building', unit_, nullif(p ->> 'phone', ''),
          case when srid is distinct from rid then sphone end,
          coalesce((p ->> 'overdue')::numeric, 0), coalesce((p ->> 'with_month')::numeric, 0),
          p ->> 'fp', now())
  on conflict (apartment_ref) do update
    set phone = excluded.phone, special_phone = excluded.special_phone,
        detail_fp = excluded.detail_fp, detail_at = excluded.detail_at,
        overdue = case when p ? 'overdue' then excluded.overdue else oxs_debt_flats.overdue end,
        with_month = case when p ? 'with_month' then excluded.with_month else oxs_debt_flats.with_month end;

  return jsonb_build_object('resident_id', rid, 'special_resident_id', srid, 'written', written,
                            'moved', moved, 'closed', closed, 'legacy', legacy);
end;
$$;
