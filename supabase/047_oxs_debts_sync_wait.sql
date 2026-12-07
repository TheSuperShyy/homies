-- 047 — the debt sync runs while pg_cron waits, so every pass reaches its finish (7 Dec 2026)
--
-- The owner: "go fix the sync cut off too". 044's job posted `oxs-debts-sync`; the function answered at
-- once and worked on in the background (EdgeRuntime.waitUntil). A pass with a backlog re-reads flats for
-- its 95 s budget, and that background work was cut off at about 85-90 s. On 7 Dec the 15:00 and 15:10
-- passes wrote rows until 82 s and 87 s and never ran oxs_debt_finish, so last_run_at stood still and
-- paid flats were not closed until the backlog was small. The same pass with "wait": true (the request
-- held open) finished every time: eleven passes that afternoon, 96-98 s each, finish ran in all.
--
-- So the job asks for "wait": true and waits up to 150 s. A pass ends by about 100 s: its budget is 95 s
-- from its own start, and the function's code is unchanged (it already answered "wait" with the result).
-- net.http_post still returns at once: pg_net makes the request in its own worker, not pg_cron's.
-- net._http_response keeps the answer for a few hours: the pass's own result, `finish` included.
--
-- Applied by hand through the Management API, like 039-046 (the schema_migrations ledger stops at 038):
--   python scripts/supabase_sql.py supabase/047_oxs_debts_sync_wait.sql --apply
-- cron.schedule with a name replaces the job of that name, so this can run again.
select cron.schedule(
  'oxs-debts-sync',
  '*/10 * * * *',
  $job$
  select net.http_post(
    url := 'https://nmxlhlmcnnggnnuxyelt.supabase.co/functions/v1/debt-tools',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-homies-secret', (select decrypted_secret from vault.decrypted_secrets
                          where name = 'debt_tools_tool_secret' limit 1)),
    body := '{"message":{"type":"oxs-debts-sync","wait":true}}'::jsonb,
    timeout_milliseconds := 150000
  );
  $job$
);
