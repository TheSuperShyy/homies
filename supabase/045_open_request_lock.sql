-- open_request writes its ticket under a lock, so one fault reported twice at
-- once becomes one ticket (4 Dec 2026).
--
-- WHAT WENT WRONG. 4 Dec, 08:31:14 UTC, live: a tenant answered "כן" to
-- opening a ticket and "תודה" eleven seconds later. Each message ran the
-- WhatsApp bot, and the two runs called open_request 32 ms apart. The
-- function's duplicate guard (index.ts, "The duplicate guard") reads, and only
-- three lookups later writes, so both reads found nothing and both wrote:
-- 255-1469-26 and 255-1470-26, one lighting fault, two calls in OXS. The only
-- such pair since September.
--
-- THE FIX. This function repeats the guard's check in the same transaction as
-- the insert, after taking a lock keyed on exactly what the guard matches: the
-- building, the type and the unit. A second run for the same place and kind
-- waits until the first commits, then finds its row and returns it instead of
-- writing another. Runs for different places never wait on each other, and
-- the lock goes with the transaction, so nothing is left to clean up. The
-- guard in index.ts stays as the fast path; this is its last word, on the
-- guard's own rules: never for a complaint, the last 30 minutes, a status still
-- open, and an emergency is never folded into a ticket that is not one.
--
-- Called by debt-tools with the service key only (the grants below). Each
-- statement in a plpgsql function reads afresh under READ COMMITTED, so the
-- check after the lock sees the row the first run committed.
-- ---------------------------------------------------------------------------
create or replace function open_request_insert(
    p_resident_id       uuid,
    p_interaction_id    uuid,
    p_type              text,
    p_description       text,
    p_building          text,
    p_unit              text,
    p_reported_unit     text,
    p_reported_by_phone text,
    p_reported_by_name  text,
    p_urgency           text,
    p_opened_via        text)
returns table (id uuid, reference text, duplicate boolean, description text)
language plpgsql
set search_path = public, pg_temp
as $$
#variable_conflict use_column
declare
    held record;
    new_id uuid;
    new_ref text;
begin
    perform pg_advisory_xact_lock(hashtextextended(
        'open_request|' || coalesce(p_building, '') || '|' || coalesce(p_type, '')
        || '|' || coalesce(p_unit, ''), 0));

    if p_type is distinct from 'complaint' then
        select r.id, r.reference, r.description, r.urgency
          into held
          from requests r
         where r.building = p_building
           and r.type = p_type
           and r.unit is not distinct from p_unit
           and r.created_at >= now() - interval '30 minutes'
           and r.status in ('open', 'in_progress', 'needs_review')
         order by r.created_at desc
         limit 1;
        if found and not (p_urgency = 'emergency' and held.urgency is distinct from 'emergency') then
            return query select held.id, held.reference, true, held.description;
            return;
        end if;
    end if;

    insert into requests (resident_id, interaction_id, type, description, building, unit,
                          reported_unit, reported_by_phone, reported_by_name, urgency, opened_via)
    values (p_resident_id, p_interaction_id, p_type, p_description, p_building, p_unit,
            p_reported_unit, p_reported_by_phone, p_reported_by_name, p_urgency, p_opened_via)
    returning id, reference into new_id, new_ref;
    return query select new_id, new_ref, false, p_description;
end
$$;

revoke all on function open_request_insert(uuid, uuid, text, text, text, text, text, text, text, text, text)
    from public, anon, authenticated;
grant execute on function open_request_insert(uuid, uuid, text, text, text, text, text, text, text, text, text)
    to service_role;

notify pgrst, 'reload schema';
