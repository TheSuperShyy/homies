// The split (050) in a local Postgres (PGlite), on a copy of the live tables, rows and function.
// Read-only towards live: the rows come from oxs_debt_split_export.py. Prints counts, never phones or names.
// PGlite is not a repo dependency: run it from a scratch folder where `npm install @electric-sql/pglite@0.6.3` ran.
//   node <repo>/scripts/oxs_debt_split_replay.mjs <export folder> <repo>/supabase/050_oxs_debt_split.sql \
//        <repo>/supabase/functions/debt-tools/oxsdebts.ts
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [DIR, SQL050, MOD] = process.argv.slice(2);
const { PGlite } = await import(pathToFileURL(
  createRequire(path.join(process.cwd(), "noop.js")).resolve("@electric-sql/pglite")).href);
const { choosePayer, specialPayer, specialsMove } = await import(pathToFileURL(MOD).href);
const J = (n) => JSON.parse(fs.readFileSync(`${DIR}/${n}.json`, "utf8"));
const cols = J("columns"), cons = J("constraints"), idx = J("indexes");
const flats = J("flats"), charges = J("charges"), residents = J("residents");
const db = new PGlite();
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };

// ---- the live schema ----
for (const t of ["residents", "oxs_debt_flats", "charges"]) {
  const defs = cols.filter((c) => c.tbl === t)
    .map((c) => `"${c.attname}" ${c.type}${c.notnull ? " not null" : ""}${c.def ? " default " + c.def : ""}`);
  await db.exec(`create table ${t} (${defs.join(", ")})`);
}
for (const k of ["p", "u", "c", "f"]) {
  for (const c of cons.filter((x) => x.contype === k)) await db.exec(`alter table ${c.tbl} add constraint ${c.conname} ${c.def}`);
}
const named = new Set(cons.map((c) => c.conname));
for (const i of idx) if (!named.has(i.indexname)) await db.exec(i.indexdef);
await db.exec(`create function touch_updated_at() returns trigger language plpgsql as $$
  begin new.updated_at := now(); return new; end $$;
  create trigger charges_touch_updated_at before update on charges for each row execute function touch_updated_at();`);
for (const [t, rows] of [["residents", residents], ["oxs_debt_flats", flats], ["charges", charges]]) {
  await db.query(`insert into ${t} select * from jsonb_populate_recordset(null::${t}, $1::jsonb)`, [JSON.stringify(rows)]);
}
await db.exec(J("function")[0].def);   // the live oxs_debt_apply, before 050
console.log(`loaded: ${residents.length} residents, ${flats.length} flats, ${charges.length} charges`);

// ---- helpers ----
const q = async (s, a = []) => (await db.query(s, a)).rows;
let hasSpecialCol = false;
async function snap() {
  return JSON.stringify({
    c: await q(`select id, resident_id, status, amount::text, attempts, kind, period::text, oxs_ref, unit, label
                  from charges order by id`),
    r: await q(`select id, phone, building, unit from residents order by id`),
    f: await q(`select apartment_ref, phone${hasSpecialCol ? ", special_phone" : ""}, detail_fp from oxs_debt_flats
                 order by apartment_ref`),
  });
}
const flatBy = new Map(flats.map((f) => [f.apartment_ref, f]));
const replayed = [...new Set(charges.map((c) => c.apartment_ref))].filter((r) => flatBy.has(r)).sort();
function itemsOf(ref) {
  return charges.filter((c) => c.apartment_ref === ref && c.status !== "paid" && c.source === "oxs").map((c) =>
    c.kind === "special" ? { kind: "special", ref: c.oxs_ref, label: c.label, amount: Number(c.amount) }
      : { kind: "monthly", period: c.period, amount: Number(c.amount) });
}
const oldPayload = (f, items = itemsOf(f.apartment_ref)) => ({
  ref: f.apartment_ref, phone: f.phone, name: "", building: f.address, unit: f.number, home: false,
  fp: f.detail_fp, items, overdue: Number(f.overdue), with_month: Number(f.with_month),
});
async function splitPayload(f, items) {
  const [now] = await q(`select phone, special_phone from oxs_debt_flats where apartment_ref = $1`, [f.apartment_ref]);
  const monthly = choosePayer(f.payers, now.phone, null);
  const special = specialPayer(f.payers, monthly, now.special_phone ?? null);
  return { ...oldPayload(f, items), phone: monthly?.phone ?? null, name: monthly?.name ?? "",
    special_phone: special?.phone ?? null, special_name: special?.name ?? "", special_home: false };
}
async function apply(p) {
  const [r] = await q(`select oxs_debt_apply($1::jsonb) as out`, [JSON.stringify(p)]);
  if (r.out?.error) throw new Error(r.out.error);
  return r.out;
}
const sum = (outs, k) => outs.reduce((s, o) => s + Number(o[k] ?? 0), 0);

// ---- 1. the live function changes nothing when given the flats as they are (the copy is faithful) ----
const s0 = await snap();
const before = [];
for (const ref of replayed) before.push(await apply(oldPayload(flatBy.get(ref))));
check((await snap()) === s0 && sum(before, "closed") === 0 && sum(before, "legacy") === 0,
  `live function, ${replayed.length} flats with special payments as they are: nothing changes`);

// ---- 2. 050, with today's payload (no special_phone): still nothing changes ----
await db.exec(fs.readFileSync(SQL050, "utf8"));
hasSpecialCol = true;
const s1 = await snap();
const compat = [];
for (const ref of replayed) compat.push(await apply(oldPayload(flatBy.get(ref))));
check((await snap()) === s1 && sum(compat, "moved") === 0 && sum(compat, "closed") === 0,
  "050 with today's function (no special_phone): nothing changes");

// ---- 3. which flats the sync's first run picks (all 1,610, as the function would) ----
const picked = flats.filter((f) => {
  let special = 0;
  try { special = Number(JSON.parse(f.fingerprint)[2]) || 0; } catch { /* no fingerprint */ }
  const monthly = choosePayer(f.payers, f.phone, null);
  return specialsMove({ special, with_month: Number(f.with_month) }, { phone: f.phone, special: null },
    specialPayer(f.payers, monthly, null)?.phone);
}).map((f) => f.apartment_ref);
console.log(`the first run picks ${picked.length} flats; ${picked.filter((r) => !replayed.includes(r)).length} of them have no open special row here`);

// ---- 4. the split: every flat with special payments, as the function writes it ----
const residentsBefore = Number((await q(`select count(*)::int as n from residents`))[0].n);
const specialsBefore = await q(`select c.id, c.amount::numeric as amount, r.phone from charges c join residents r on r.id = c.resident_id
                                 where c.kind = 'special' and c.status <> 'paid'`);
const monthlyBefore = await q(`select id, resident_id, status from charges where kind = 'monthly' order by id`);
const outs = new Map();
for (const ref of replayed) outs.set(ref, await apply(await splitPayload(flatBy.get(ref), itemsOf(ref))));
const movedFlats = [...outs].filter(([, o]) => o.moved > 0).map(([r]) => r);
const specialsAfter = new Map((await q(`select c.id, r.phone, c.attempts, c.status from charges c
  join residents r on r.id = c.resident_id where c.kind = 'special'`)).map((x) => [x.id, x]));
const moved = specialsBefore.filter((s) => specialsAfter.get(s.id)?.phone !== s.phone);
const amount = moved.reduce((s, x) => s + Number(x.amount), 0);
console.log(`split: ${sum([...outs.values()], "moved")} special payments moved (${Math.round(amount)} NIS) on ${movedFlats.length} flats; `
  + `${Number((await q(`select count(*)::int as n from residents`))[0].n) - residentsBefore} people added`);
check(sum([...outs.values()], "closed") === 0 && sum([...outs.values()], "legacy") === 0, "the split closes nothing");
check(JSON.stringify(await q(`select id, resident_id, status from charges where kind = 'monthly' order by id`))
  === JSON.stringify(monthlyBefore), "every month stays where it was, with its status");
check(movedFlats.length === picked.filter((r) => replayed.includes(r)).length
  && movedFlats.every((r) => picked.includes(r)), "the flats that moved are exactly the ones the first run picks");
check(moved.every((s) => specialsAfter.get(s.id).attempts === 0), "a special payment that moved starts from no tries");
let onRule = 0, offRule = 0;
for (const ref of replayed) {
  const sp = (await q(`select special_phone, phone from oxs_debt_flats where apartment_ref = $1`, [ref]))[0];
  const want = sp.special_phone ?? sp.phone;
  const rows = await q(`select r.phone from charges c join residents r on r.id = c.resident_id
                         where c.apartment_ref = $1 and c.kind = 'special' and c.status <> 'paid'`, [ref]);
  for (const x of rows) {
    if (x.phone === want) onRule++;
    else offRule++;
  }
}
check(offRule === 0, `every open special payment is on its flat's special payer (${onRule} of ${onRule + offRule})`);
const owners = await q(`select count(*)::int as n from oxs_debt_flats where special_phone is not null`);
console.log(`flats with their special payments on another phone than the monthly payment: ${owners[0].n}`);

// ---- 5. the next run leaves them where they are ----
const s2 = await snap();
const again = [];
for (const ref of replayed) again.push(await apply(await splitPayload(flatBy.get(ref), itemsOf(ref))));
check((await snap()) === s2 && sum(again, "moved") === 0, "the next run moves nothing and changes nothing");

// ---- 6. one flat, every turn it can take ----
const F = flatBy.get(movedFlats[0]);
const R = choosePayer(F.payers, F.phone, null), O = specialPayer(F.payers, R, null);
const items = itemsOf(F.apartment_ref);
const on = async (kind) => (await q(`select r.phone, c.status, c.attempts from charges c join residents r on r.id = c.resident_id
  where c.apartment_ref = $1 and c.kind = $2 and c.status <> 'paid' order by c.period nulls last, c.oxs_ref`, [F.apartment_ref, kind]));
const nMonths = (await on("monthly")).length, nSpecial = (await on("special")).length;
console.log(`one flat: ${nMonths} months on the renter, ${nSpecial} special payment(s) on the owner`);
// a. Staff type the owner's number: the whole flat goes to the owner.
let o = await apply({ ...oldPayload(F, items), phone: O.phone, name: O.name, special_phone: O.phone, special_name: O.name, special_home: false });
check((await on("monthly")).every((x) => x.phone === O.phone) && (await on("special")).every((x) => x.phone === O.phone)
  && o.closed === nMonths, "typed owner: months and special payments on the owner, the renter's months closed");
check((await q(`select special_phone from oxs_debt_flats where apartment_ref = $1`, [F.apartment_ref]))[0].special_phone === null,
  "typed owner: special_phone empty (they are on `phone`)");
// b. Staff type the renter's number: months back on the renter (reopened), special payments stay with the owner.
o = await apply({ ...oldPayload(F, items), phone: R.phone, name: R.name,
  special_phone: specialPayer(F.payers, R, null).phone, special_name: O.name, special_home: false });
check((await on("monthly")).every((x) => x.phone === R.phone) && (await on("monthly")).length === nMonths
  && (await on("special")).every((x) => x.phone === O.phone) && o.moved === 0 && o.closed === nMonths,
  "typed renter: months back on the renter, the owner's closed, special payments stay with the owner");
// c. OXS no longer counts one special payment: it is closed, wherever it is.
const drop = items.find((i) => i.kind === "special");
o = await apply({ ...(await splitPayload(F, items.filter((i) => i !== drop))) });
check(o.closed === 1 && (await on("special")).length === nSpecial - 1, "a special payment OXS no longer counts is closed");
// d. A special payment in review moves with its status; OXS lists no owner: back on the renter.
await apply(await splitPayload(F, items));
await db.query(`update charges set status = 'disputed', attempts = 3 where apartment_ref = $1 and kind = 'special' and oxs_ref = $2`,
  [F.apartment_ref, drop.ref]);
const noOwner = { ...F, payers: F.payers.filter((p) => p.role !== "owner") };
o = await apply(await splitPayload(noOwner, items));
const disputed = (await q(`select r.phone, c.status, c.attempts from charges c join residents r on r.id = c.resident_id
  where c.apartment_ref = $1 and c.oxs_ref = $2`, [F.apartment_ref, drop.ref]))[0];
check(disputed.phone === R.phone && disputed.status === "disputed" && disputed.attempts === 0
  && (await on("special")).every((x) => x.phone === R.phone), "no owner listed: special payments on the renter; one in review keeps its status");
// e. The function reverted with 050 kept: today's payload puts everything back on the monthly payer.
await apply(await splitPayload(F, items));
o = await apply(oldPayload({ ...F, phone: R.phone }, items));
check((await on("special")).every((x) => x.phone === R.phone) && o.moved >= 1, "the function reverted: today's payload brings them back to the renter");

console.log(failures ? `\n${failures} FAILED` : "\nall passed");
process.exit(failures ? 1 : 0);
