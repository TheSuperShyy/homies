-- 051 — each tenant's role in OXS: renter, owner or manager (10 Dec 2026)
--
-- The owner: "ok show renter or owner on the tenants page of course". OXS's GET /buildings/:id/tenants,
-- which the hourly import reads (scripts/oxs_api_import.py), gives each person a payerType: 1 tenant (a
-- renter), 2 owner, 3 manager, the coding the spec gives for the payment link. Checked on 10 Dec in the 8
-- buildings with the most owing flats: every 1 was in /debts' renters lists (98), every 2 in its owners
-- lists (254), and the nine 3s in neither. The import kept no role until now; it writes this column from
-- now on, and the dashboard's Tenants page shows it.
--
-- Applied by hand through the Management API (the schema_migrations ledger stops at 038), BEFORE the PR
-- that writes and reads it is merged:
--   python scripts/supabase_sql.py supabase/051_residents_payer_role.sql --apply
-- One nullable column and its check: no row is rewritten. Safe to run again.

alter table residents add column if not exists payer_role text;

alter table residents drop constraint if exists residents_payer_role_check;
alter table residents add  constraint residents_payer_role_check
  check (payer_role is null or payer_role in ('renter', 'owner', 'manager'));

comment on column residents.payer_role is
  'The person''s payerType in OXS (/buildings/:id/tenants): 1 renter, 2 owner, 3 manager. Null when OXS gives none or the row did not come from OXS. Written every hour by scripts/oxs_api_import.py; shown on the dashboard''s Tenants page.';
