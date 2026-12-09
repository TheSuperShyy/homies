-- 049 — the dialer tries again by itself when nobody answers (feature 23, 9 Dec 2026)
--
-- Yariv, in the Homies group (8 Dec), after a call from the Dialer reached nobody: "חייב שיהיה חיוג
-- אוטומטי, ז"א אם אנחנו בוחרים דייר חייב, שמיכאל ינסה להתקשר כמה וכמה פעמים במידה ואין מענה, המטרה
-- שמיכאל יגבה את החוב", and "לדעתי כל שעתיים". The owner, 9 Dec: "ok fix those not done yet".
--
-- THE RULE. A tenant a person pressed, whom the call did not reach (no answer, or an answering
-- machine), gets the next try two hours after the last one was sent, and so on until the debt's 4
-- tries are used: the same counter the page shows ("נוצלו 1 מתוך 4 ניסיונות"), so one press is
-- at most 4 calls. Only in calling hours: a try that falls outside them waits for the next window
-- (the tick holds it there, with the function's tested clock; SQL has none). It stops the moment
-- the tenant picks up, pays (the send re-reads OXS, as for every call), is put on do-not-call, or a
-- person presses Stop. dialer_state.redial switches it off at once (update dialer_state set
-- redial = false): what is scheduled is then cancelled at the next tick, and nothing new is.
--
-- WHAT THIS CHANGES OF 043. "NOTHING RINGS BY ITSELF" stays true of the first call: only a press
-- starts one. Its next tries ring by themselves. They go through the same queue, lock, line check
-- and eligibility as a press (they become 'waiting' when due), skip only 043's "already rang today"
-- (a second try the same day is the point), and count in the five-in-a-row pause only among all
-- leads, ten in a row: no-answers are what a next try is for, so five of them in a row is no sign
-- that Omni or 208 is down, while ten in a row of every lead still is.
--
-- Omni's own redial stays off (one attempt per lead): their dialer has no hours and List 2 rings
-- two leads per free agent, so it would break both rules this file keeps.
--
-- Applied by hand: python scripts/supabase_sql.py supabase/049_dialer_redial.sql --apply, BEFORE
-- the debt-tools that calls dialer_release_due / dialer_hold_redials is deployed (the old one just
-- never releases a try; the new one on an old database would fail every tick). Idempotent.
-- ---------------------------------------------------------------------------------------------------

alter table dialer_calls add column if not exists not_before timestamptz;   -- a next try: not before this
alter table dialer_calls add column if not exists redial_of  uuid references dialer_calls (id) on delete set null;

-- One next try per try, so two ticks or a re-run can never schedule two.
create unique index if not exists dialer_calls_redial_of_idx on dialer_calls (redial_of) where redial_of is not null;
create index if not exists dialer_calls_due_idx on dialer_calls (not_before) where status = 'scheduled';

-- 043's inline check, with 'scheduled'. Dropped by what it says, not by a guessed name.
do $$
declare c text;
begin
  for c in select conname from pg_constraint
            where conrelid = 'public.dialer_calls'::regclass and contype = 'c'
              and pg_get_constraintdef(oid) ilike '%status%' loop
    execute format('alter table public.dialer_calls drop constraint %I', c);
  end loop;
end $$;
alter table dialer_calls add constraint dialer_calls_status_check
  check (status in ('waiting', 'sending', 'ringing', 'answered', 'done',
                    'no_answer', 'skipped', 'failed', 'cancelled', 'scheduled'));

comment on table dialer_calls is
  'Feature 23: one row per tenant put on Omni''s dialer from the dashboard. waiting -> sending -> '
  'ringing -> answered -> done, or no_answer / skipped / failed / cancelled. Since 049 a call that '
  'reached nobody leaves a ''scheduled'' next try (redial_of, not_before) until the debt''s 4 tries are '
  'used. Written by the dialer_* functions only.';

alter table dialer_state add column if not exists redial       boolean  not null default true;
alter table dialer_state add column if not exists redial_after interval not null default interval '2 hours';

-- ---------------------------------------------------------------------------------------------------
-- The next try
-- ---------------------------------------------------------------------------------------------------

-- After a try that reached nobody: the next one, redial_after (2 hours) after it was sent, when the
-- number still owes with a try left, is not on do-not-call, and has nothing else queued or on the
-- line. Its pressed_at is when it is due, so the page shows it on that day and the queue takes it in
-- that order. Called under the dialer lock by dialer_expire and dialer_ended.
create or replace function dialer_schedule_redial(p_prev uuid)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  st  dialer_state;
  r   dialer_calls;
  ok  boolean;
  due timestamptz;
  nid uuid;
begin
  select * into st from dialer_state where id = 1;
  if not coalesce(st.redial, false) then
    return null;
  end if;
  select * into r from dialer_calls where id = p_prev;
  if not found or r.sent_at is null or r.resident_id is null then
    return null;
  end if;
  if exists (select 1 from dialer_calls where redial_of = r.id) then
    return null;
  end if;
  if exists (select 1 from dialer_calls
              where phone = r.phone and id <> r.id
                and status in ('waiting', 'sending', 'ringing', 'answered', 'scheduled')) then
    return null;
  end if;
  -- Everyone on this number, as dialer_queue reads it: some open debt with a try left, and nobody
  -- on it asked not to be called.
  select exists (select 1 from residents p join charges c on c.resident_id = p.id
                  where p.phone = r.phone and c.status = 'unpaid' and c.amount > 0
                    and (c.period is not null or c.kind = 'special') and c.attempts < 4)
         and not exists (select 1 from residents p where p.phone = r.phone and coalesce(p.do_not_call, false))
    into ok;
  if not coalesce(ok, false) then
    return null;
  end if;
  due := r.sent_at + coalesce(st.redial_after, interval '2 hours');
  insert into dialer_calls (resident_id, phone, name, amount, status, pressed_by, pressed_at,
                            not_before, attempt, redial_of)
  values (r.resident_id, r.phone, r.name, r.amount, 'scheduled', r.pressed_by, due,
          due, coalesce(r.attempt, 0) + 1, r.id)
  on conflict do nothing
  returning id into nid;
  return nid;
end;
$$;

-- Inside calling hours, every tick: the next tries that are due join the queue. With the switch
-- off, what is scheduled is cancelled instead.
create or replace function dialer_release_due()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  n integer;
begin
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));
  if not coalesce((select redial from dialer_state where id = 1), false) then
    update dialer_calls set status = 'cancelled', why = 'redial_off', ended_at = now()
     where status = 'scheduled';
    return 0;
  end if;
  update dialer_calls set status = 'waiting'
   where status = 'scheduled' and not_before <= now();
  get diagnostics n = row_count;
  return n;
end;
$$;

-- Outside calling hours: a next try that is due, or already back in the queue, waits for p_until,
-- the next calling window (the function's clock knows it). Before dialer_cancel_waiting('hours'),
-- which still cancels what a person pressed: nobody pressed waits for the morning.
create or replace function dialer_hold_redials(p_until timestamptz)
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  n integer;
begin
  if p_until is null or p_until <= now() then
    return 0;
  end if;
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));
  update dialer_calls set status = 'scheduled', not_before = p_until, pressed_at = p_until
   where redial_of is not null
     and (status = 'waiting' or (status = 'scheduled' and not_before < p_until));
  get diagnostics n = row_count;
  return n;
end;
$$;

-- ---------------------------------------------------------------------------------------------------
-- 043's functions, each with only what the next try needs (the comments say which lines)
-- ---------------------------------------------------------------------------------------------------

-- 043's, and a number with a next try scheduled is already queued.
create or replace function dialer_queue(p_phones text[])
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  who      text := nullif(auth.jwt() ->> 'email', '');
  p        text;
  queued   integer := 0;
  skipped  jsonb := '[]'::jsonb;
  t        record;
begin
  if who is null then
    return jsonb_build_object('error', 'not signed in');
  end if;
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));

  for p in select distinct x from unnest(coalesce(p_phones, '{}'::text[])) x where x is not null limit 300 loop
    if p !~ '^\+972[0-9]{8,9}$' then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'number');
      continue;
    end if;
    if exists (select 1 from dialer_calls
                where phone = p and status in ('waiting', 'sending', 'ringing', 'answered', 'scheduled')) then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'queued');
      continue;
    end if;
    if exists (select 1 from dialer_calls
                where phone = p and status in ('ringing', 'answered', 'done', 'no_answer')
                  and dialer_israel_day(sent_at) = dialer_israel_day(now())) then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'today');
      continue;
    end if;

    -- Everyone on this number, as one call: a couple on one phone is one ring, shown under the
    -- one who owes the most, and a do-not-call from either keeps the number off the dialer.
    with per as (
      select r.id, r.full_name, r.do_not_call,
             coalesce(sum(c.amount) filter (where c.status = 'unpaid' and c.amount > 0), 0) as owed,
             coalesce(sum(c.amount) filter (where c.status = 'unpaid' and c.amount > 0
                                              and c.attempts < 4), 0)    as callable,
             coalesce(max(c.attempts) filter (where c.status = 'unpaid' and c.amount > 0), 0) as tries
        from residents r
        left join charges c on c.resident_id = r.id
       where r.phone = p
       group by r.id, r.full_name, r.do_not_call
    )
    select (array_agg(id order by owed desc, id))[1]        as resident_id,
           (array_agg(full_name order by owed desc, id))[1] as name,
           coalesce(bool_or(do_not_call), false)            as dnc,
           coalesce(sum(owed), 0)                           as owed,
           coalesce(sum(callable), 0)                       as callable,
           coalesce(max(tries), 0)                          as tries,
           count(*)                                         as people
      into t
      from per;

    if t.people = 0 or t.resident_id is null then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'unknown');
    elsif t.dnc then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'dnc');
    elsif t.owed <= 0 then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'paid');
    elsif t.callable <= 0 then
      skipped := skipped || jsonb_build_object('phone', p, 'why', 'tries');
    else
      insert into dialer_calls (resident_id, phone, name, amount, pressed_by, attempt)
      values (t.resident_id, p, t.name, t.owed, who, t.tries + 1);
      queued := queued + 1;
    end if;
  end loop;

  return jsonb_build_object('queued', queued, 'skipped', skipped);
end;
$$;

-- 043's, and Stop cancels the next tries that are scheduled too.
create or replace function dialer_stop()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  n   integer;
  who text := nullif(auth.jwt() ->> 'email', '');
begin
  if who is null then
    return 0;
  end if;
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));
  update dialer_calls set status = 'cancelled', why = 'stopped:' || who, ended_at = now()
   where status in ('waiting', 'scheduled');
  get diagnostics n = row_count;
  return n;
end;
$$;

-- 043's, and a lead that rang and reached nobody leaves its next try.
create or replace function dialer_expire(p_line_quiet_since timestamptz default null)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  r          dialer_calls;
  lost       integer := 0;
  unanswered integer := 0;
  capped     integer := 0;
begin
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));

  -- The worker died between taking the lead and Tokomni's answer. Not a try: it may never have gone.
  update dialer_calls set status = 'failed', why = 'lost', ended_at = now()
   where status = 'sending' and sent_at < now() - interval '2 minutes';
  get diagnostics lost = row_count;

  -- Rang, and nobody picked up: 2 minutes after the send, and 90 seconds after the line went quiet.
  if p_line_quiet_since is not null then
    for r in select * from dialer_calls
              where status = 'ringing'
                and now() > greatest(sent_at + interval '2 minutes',
                                     p_line_quiet_since + interval '90 seconds')
              for update loop
      update dialer_calls set status = 'no_answer', ended_at = now() where id = r.id;
      perform dialer_count_try(r.resident_id, 'no_answer');
      perform dialer_schedule_redial(r.id);   -- 049
      unanswered := unanswered + 1;
    end loop;
  end if;

  -- On the line far longer than a debt call runs, and no end-of-call report came: the line is
  -- free again. If the report comes later, dialer_ended still fills the row in.
  update dialer_calls set status = 'done', why = 'no_report', ended_at = now()
   where status = 'answered' and answered_at < now() - interval '20 minutes';
  get diagnostics capped = row_count;

  return jsonb_build_object('lost', lost, 'no_answer', unanswered, 'capped', capped);
end;
$$;

-- 043's, with two changes for the next tries: one doesn't count as "already rang today" (the
-- second try the same day is the point), and the five-in-a-row pause reads first tries only, with
-- ten in a row of every lead as the outage sign once next tries are in the mix.
create or replace function dialer_claim_next()
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  st      dialer_state;
  r       dialer_calls;
  q       jsonb;
  n       integer;
  last5   integer;
  nobody  integer;
  last10  integer;
  nobody10 integer;
  i       integer := 0;
begin
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));

  select * into st from dialer_state where id = 1;
  if st.paused_at is not null then
    return jsonb_build_object('state', 'paused');
  end if;
  if exists (select 1 from dialer_calls where status in ('sending', 'ringing', 'answered')) then
    return jsonb_build_object('state', 'busy');
  end if;
  if not exists (select 1 from dialer_calls where status = 'waiting') then
    return jsonb_build_object('state', 'idle');
  end if;

  -- Five first tries in a row that reached nobody, since the last Resume.
  select count(*), count(*) filter (where status = 'no_answer')
    into last5, nobody
    from (select status from dialer_calls
           where sent_at is not null and status in ('no_answer', 'done') and redial_of is null
             and sent_at > coalesce(st.resumed_at, '-infinity'::timestamptz)
           order by sent_at desc limit 5) s;
  -- Ten leads in a row, next tries included, that reached nobody.
  select count(*), count(*) filter (where status = 'no_answer')
    into last10, nobody10
    from (select status from dialer_calls
           where sent_at is not null and status in ('no_answer', 'done')
             and sent_at > coalesce(st.resumed_at, '-infinity'::timestamptz)
           order by sent_at desc limit 10) s;
  if (last5 = 5 and nobody = 5) or (last10 = 10 and nobody10 = 10) then
    update dialer_state set paused_at = now(), paused_why = 'streak' where id = 1;
    return jsonb_build_object('state', 'paused');
  end if;

  loop
    i := i + 1;
    exit when i > 50;
    select * into r from dialer_calls where status = 'waiting'
     order by pressed_at, id limit 1 for update skip locked;
    if not found then
      return jsonb_build_object('state', 'idle');
    end if;

    if r.redial_of is null and exists (select 1 from dialer_calls
                where phone = r.phone and id <> r.id
                  and status in ('ringing', 'answered', 'done', 'no_answer')
                  and dialer_israel_day(sent_at) = dialer_israel_day(now())) then
      update dialer_calls set status = 'skipped', why = 'today', ended_at = now() where id = r.id;
      continue;
    end if;

    -- The call's own gate (024): puts the tenant on the debt call list, so the router gives the
    -- debt agent, and answers NULL when they owe nothing, are on do-not-call or have had 4 tries.
    q := press_call(r.phone);
    if q is null then
      update dialer_calls set status = 'skipped', why = 'eligible', ended_at = now() where id = r.id;
      continue;
    end if;
    -- Two tenants owing on one number get the incoming agent from the router: the agent never
    -- guesses whose debt it is. So the dialer does not ring that number at all.
    select count(*) into n from v_debt_call_queue_person where phone = r.phone;
    if n > 1 then
      update dialer_calls set status = 'skipped', why = 'shared', ended_at = now() where id = r.id;
      continue;
    end if;

    update dialer_calls
       set status = 'sending', sent_at = now(),
           resident_id = coalesce((q ->> 'resident_id')::uuid, resident_id),
           amount = coalesce(nullif(q ->> 'amount', '')::numeric, amount),
           attempt = coalesce(nullif(q ->> 'attempt', '')::integer, attempt)
     where id = r.id;
    return jsonb_build_object(
      'state', 'send', 'id', r.id, 'phone', r.phone, 'resident_id', q ->> 'resident_id');
  end loop;

  return jsonb_build_object('state', 'idle');
end;
$$;

-- 043's, and the tenant picking up a dialer call ends any next try scheduled for the number (a
-- late pickup after the 2-minute mark, too).
create or replace function dialer_answered(p_phone text, p_call_id text)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  hit uuid;
begin
  update dialer_calls
     set status = 'answered', answered_at = now(), vapi_call_id = p_call_id
   where id = (select id from dialer_calls
                where phone = p_phone and status in ('sending', 'ringing')
                  and sent_at > now() - interval '15 minutes'
                order by sent_at desc limit 1)
  returning id into hit;
  update dialer_calls set status = 'cancelled', why = 'answered', ended_at = now()
   where phone = p_phone and status = 'scheduled';   -- 049
  return hit;
end;
$$;

-- 043's, and an answering machine (the agent's outcome 'voicemail') leaves a next try as a
-- no-answer does: nobody was reached.
create or replace function dialer_ended(p_call_id text, p_phone text, p_interaction uuid)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  r dialer_calls;
  o text;
begin
  perform pg_advisory_xact_lock(hashtext('homies-dialer'));
  select * into r from dialer_calls where vapi_call_id = p_call_id order by sent_at desc limit 1;
  if not found and p_phone is not null then
    -- The router's mark did not land: the newest lead on this number still ringing.
    select * into r from dialer_calls
     where phone = p_phone and status in ('sending', 'ringing', 'answered')
       and sent_at > now() - interval '30 minutes'
     order by sent_at desc limit 1;
  end if;
  if r.id is null then
    return null;
  end if;
  if p_interaction is not null then
    select outcome into o from call_outcomes
     where interaction_id = p_interaction order by created_at desc limit 1;
  end if;
  update dialer_calls
     set status = 'done', ended_at = now(), answered_at = coalesce(answered_at, now()),
         vapi_call_id = coalesce(vapi_call_id, p_call_id),
         interaction_id = coalesce(p_interaction, interaction_id),
         outcome = coalesce(o, outcome),
         why = case when why = 'no_report' then null else why end
   where id = r.id;
  -- Once: the first report for this lead (a lead capped as no_report had not been counted yet).
  if o is null and r.interaction_id is null and (r.status <> 'done' or r.why = 'no_report') then
    perform dialer_count_try(r.resident_id, null);
  end if;
  if o = 'voicemail' then
    perform dialer_schedule_redial(r.id);   -- 049
  end if;
  return r.id;
end;
$$;

-- ---------------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------------

revoke all on function dialer_schedule_redial(uuid)         from public, anon, authenticated;
revoke all on function dialer_release_due()                 from public, anon, authenticated;
revoke all on function dialer_hold_redials(timestamptz)     from public, anon, authenticated;
grant execute on function dialer_schedule_redial(uuid)      to service_role;
grant execute on function dialer_release_due()              to service_role;
grant execute on function dialer_hold_redials(timestamptz)  to service_role;

-- ---------------------------------------------------------------------------------------------------
-- The tick: 043's, and it also runs when a next try is due (a scheduled one costs nothing before)
-- ---------------------------------------------------------------------------------------------------
select cron.schedule(
  'dialer-tick',
  '15 seconds',
  $job$
  select net.http_post(
    url := 'https://nmxlhlmcnnggnnuxyelt.supabase.co/functions/v1/debt-tools',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-homies-secret', (select decrypted_secret from vault.decrypted_secrets
                          where name = 'debt_tools_tool_secret' limit 1)),
    body := '{"message":{"type":"dialer-tick"}}'::jsonb,
    timeout_milliseconds := 30000
  )
  where exists (select 1 from public.dialer_calls
                 where status in ('waiting', 'sending', 'ringing', 'answered')
                    or (status = 'scheduled' and not_before <= now()));
  $job$
);
