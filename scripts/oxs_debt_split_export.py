"""The split (050), read only: the live schema, function and rows oxs_debt_split_replay.mjs needs, each SELECT into a
JSON file in the folder given. Prints counts only. The rows hold phones and names: delete them after the replay.
    python scripts/oxs_debt_split_export.py <folder>"""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import supabase_sql as Q
OUT = sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: oxs_debt_split_export.py <folder for the rows>")
os.makedirs(OUT, exist_ok=True)
e = Q.env()
token, ref = e["SUPABASE_ACCESS_TOKEN"].strip(), e["SUPABASE_URL"].split("//")[-1].split(".")[0]
T = "('residents','charges','oxs_debt_flats')"
REG = "('public.residents'::regclass,'public.charges'::regclass,'public.oxs_debt_flats'::regclass)"
LATEST = "(select max(seen_at) from oxs_debt_flats)"
SPECIAL_FLATS = ("(select distinct c.apartment_ref from charges c join oxs_debt_flats f on f.apartment_ref = c.apartment_ref "
                 "where c.kind = 'special' and c.status <> 'paid' and c.source = 'oxs' and f.seen_at = %s and f.with_month > 0)" % LATEST)
QUERIES = {
  "columns": "select c.relname as tbl, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod) as type, a.attnotnull as notnull, "
             "pg_get_expr(d.adbin, d.adrelid) as def from pg_attribute a join pg_class c on c.oid = a.attrelid "
             "join pg_namespace n on n.oid = c.relnamespace left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum "
             "where n.nspname = 'public' and c.relname in %s and a.attnum > 0 and not a.attisdropped order by 1, 2" % T,
  "constraints": "select conrelid::regclass::text as tbl, conname, contype, pg_get_constraintdef(oid) as def "
                 "from pg_constraint where conrelid in %s order by 1, 3, 2" % REG,
  "indexes": "select tablename as tbl, indexname, indexdef from pg_indexes where schemaname = 'public' and tablename in %s order by 1, 2" % T,
  "triggers": "select tgrelid::regclass::text as tbl, tgname, pg_get_triggerdef(oid) as def from pg_trigger "
              "where not tgisinternal and tgrelid in %s" % REG,
  "function": "select pg_get_functiondef('public.oxs_debt_apply(jsonb)'::regprocedure) as def",
  "flats": "select * from oxs_debt_flats where seen_at = %s and with_month > 0" % LATEST,
  "charges": "select * from charges where apartment_ref in %s" % SPECIAL_FLATS,
  "residents": "select * from residents r where r.id in (select resident_id from charges where apartment_ref in %s) "
               "or r.phone in (select jsonb_array_elements(f.payers) ->> 'phone' from oxs_debt_flats f where f.apartment_ref in %s)"
               % (SPECIAL_FLATS, SPECIAL_FLATS),
}
for name, q in QUERIES.items():
    assert q.lstrip().lower().startswith(("select", "with"))
    req = urllib.request.Request("%s/v1/projects/%s/database/query" % (Q.API, ref), method="POST",
                                 data=json.dumps({"query": q}).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    rows = json.loads(urllib.request.urlopen(req, timeout=180).read())
    json.dump(rows, open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("%-12s %6d rows" % (name, len(rows)))
