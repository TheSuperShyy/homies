# -*- coding: utf-8 -*-
"""What open tickets gained after they opened, into their OXS calls as notes (28 Nov 2026).

    python scripts/oxs_notes_backfill.py                    # dry run: what each call lacks
    python scripts/oxs_notes_backfill.py --ref 255-1454-26  # one ticket
    python scripts/oxs_notes_backfill.py --apply            # write the notes, read them back

WHY. Until 28 Nov the mirror filed a call in OXS once, at the opening, with the
first sentence, and nothing after it reached OXS: not add_request_detail, not a
second report folded into the first, not the photos (Yariv, 28 Nov, on
255-1454-26 / OXS 255-30793-26). The Edge Function now carries those into the
call as treatment notes as they happen (oxsNotesSync, oxsnotes.ts). This writes
the same notes for the tickets that grew before it, the open ones only.

Same rules as the function, and it must keep the same words, because each run
reads back what the call already holds: a part of our description that is in
the call's description or any note is not sent again, and the photos note is
written only when we hold more photos than the call's last photos note counted.
Our photos are counted from request_media, never image_count, which on an
imported call is OXS's own count. A test number's ticket is never touched.

Writes only treatment notes (POST /service-calls/:taskNumber/notes), which OXS
notifies nobody of. Everything else here is read only.
"""
import argparse
import datetime
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OXS = "https://api.oxs.co.il/api/external/v1"
DASHBOARD = "https://homies-dashboard.vercel.app"
TEST_PREFIXES = ("+972599", "+9725000000")
OXS_ID = re.compile(r"^[0-9a-f]{24}$")
SEP = " | "
PHOTOS_COUNT = re.compile(r"תמונות מהפונה בקריאה: (\d+)")
PACE = 0.4


def env():
    e = {}
    for line in io.open(os.path.join(ROOT, ".env"), encoding="utf-8"):
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            e[k.strip()] = v.strip().strip('"').strip("'")
    return e


E = env()


def http(method, url, headers, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read().decode("utf-8") or "null")
        except ValueError:
            return err.code, None


def sb(path):
    key = E["SUPABASE_SERVICE_ROLE_KEY"].strip()
    code, d = http("GET", E["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + path,
                   {"apikey": key, "Authorization": "Bearer " + key})
    if code != 200:
        sys.exit("Supabase %s -> HTTP %s" % (path.split("?")[0], code))
    return d


def oxs(method, path, params=None, body=None):
    time.sleep(PACE)
    url = OXS + path + ("?" + urllib.parse.urlencode(params) if params else "")
    hdr = {"x-api-key": E["OXS_KEY_REQUESTS"].strip(), "User-Agent": "curl/8.0", "Accept": "application/json"}
    if body is not None:
        hdr["Content-Type"] = "application/json"
    return http(method, url, hdr, body)


# --- the same rules as supabase/functions/debt-tools/oxsnotes.ts -------------

def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def parts(description):
    return [p for p in (norm(x) for x in str(description or "").split(SEP)) if p]


def entry_text(e):
    if isinstance(e, str):
        return e
    if isinstance(e, dict):
        return " ".join(entry_text(v) for v in e.values())
    if isinstance(e, list):
        return " ".join(entry_text(v) for v in e)
    return ""


def call_texts(call):
    log = list(call.get("treatmentLog") or []) + list((call.get("treatment") or {}).get("log") or [])
    texts = [(call.get("serviceCallData") or {}).get("description")] + [entry_text(e) for e in log]
    return [t for t in (norm(x) for x in texts) if t]


def missing_parts(description, call):
    held, seen, out = call_texts(call), set(), []
    for p in parts(description):
        if p in seen:
            continue
        seen.add(p)
        if not any(p in h for h in held):
            out.append(p)
    return out


def photos_noted(call):
    counts = [int(m.group(1)) for t in call_texts(call) for m in [PHOTOS_COUNT.search(t)] if m]
    return max(counts or [0])


def detail_note(ps):
    return "[בוט] נוסף לקריאה: " + SEP.join(p for p in (norm(x) for x in ps) if p)


def photos_note(total, link):
    return "[בוט] תמונות מהפונה בקריאה: %d. לצפייה: %s" % (total, link)


def ticket_link(reference):
    return DASHBOARD.rstrip("/") + "/tickets?ref=" + urllib.parse.quote(str(reference), safe="")


# --- finding the call ---------------------------------------------------------

def listed(params):
    code, d = oxs("GET", "/service-calls", params)
    if code != 200 or d is None:
        print("    OXS list refused (HTTP %s)" % code)
        return []
    data = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(data, dict):
        data = data.get("finalList", [])
    return data if isinstance(data, list) else []


def call_of(row, buildings):
    """(call, taskNumber, buildingId) for an open call, as oxsCallOf() finds it, or None."""
    if row["opened_via"] == "oxs":
        task = str(row.get("reference") or "")
        call = next((c for c in listed({"taskNumber": task, "status": "open,handling"})
                     if str(c.get("taskNumber")) == task), None)
        fallback = ""
    else:
        fallback = buildings.get(row.get("building") or "")
        if not fallback or not OXS_ID.match(str(row.get("oxs_ref") or "")):
            return None
        # A day either side of our row's UTC date, as oxsCallOf() asks.
        day = datetime.date.fromisoformat(row["created_at"][:10])
        around = ((day - datetime.timedelta(days=1)).isoformat(), (day + datetime.timedelta(days=1)).isoformat())
        call = next((c for c in listed({"buildingId": fallback, "status": "open,handling",
                                        "dateStart": around[0], "dateEnd": around[1]})
                     if str(c.get("_id")) == row["oxs_ref"]), None)
    if not call:
        return None
    b = call.get("buildingId")
    building = (b if isinstance(b, str) else str((b or {}).get("_id") or "")) or fallback
    task = str(call.get("taskNumber") or "")
    return (call, task, building) if task and building else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="write the notes (default: dry run)")
    ap.add_argument("--ref", help="one ticket, by our reference")
    args = ap.parse_args()

    q = ("requests?select=id,reference,description,status,building,oxs_ref,opened_via,created_at,"
         "reported_by_phone,request_media(id)&status=in.(open,in_progress,needs_review)"
         "&oxs_ref=not.is.null&order=created_at.asc&limit=5000")
    if args.ref:
        q += "&reference=eq." + urllib.parse.quote(args.ref, safe="")
    rows = sb(q)
    buildings = {b["address"]: b["id"] for b in sb("buildings?select=id,address&limit=5000")}

    todo = []
    for r in rows:
        mine = r["opened_via"] == "oxs" or OXS_ID.match(str(r.get("oxs_ref") or ""))
        test = str(r.get("reported_by_phone") or "").startswith(TEST_PREFIXES)
        r["photos"] = len(r.get("request_media") or [])
        if mine and not test and (SEP in (r.get("description") or "") or r["photos"]):
            todo.append(r)
    print("%s: %d open tickets with an OXS call that grew after opening%s\n"
          % ("APPLY" if args.apply else "dry run", len(todo), " (--ref %s)" % args.ref if args.ref else ""))

    wrote = 0
    for r in todo:
        found = call_of(r, buildings)
        if not found:
            print("%s  no open OXS call found, left alone" % r["reference"])
            continue
        call, task, building = found
        lack = missing_parts(r["description"], call)
        more_photos = r["photos"] > photos_noted(call)
        if not lack and not more_photos:
            print("%s  OXS %s already holds everything" % (r["reference"], task))
            continue
        notes = ([detail_note(lack)] if lack else []) + \
                ([photos_note(r["photos"], ticket_link(r["reference"]))] if more_photos else [])
        print("%s  OXS %s  %d part(s) missing, photos %d (noted %d)"
              % (r["reference"], task, len(lack), r["photos"], photos_noted(call)))
        for n in notes:
            print("    note: %s" % n)
        if not args.apply:
            continue
        for n in notes:
            code, d = oxs("POST", "/service-calls/%s/notes" % urllib.parse.quote(task, safe=""),
                          body={"buildingId": building, "text": n})
            ok = code == 200 and isinstance(d, dict) and d.get("status") == 1
            print("    %s (HTTP %s)" % ("written" if ok else "REFUSED " + json.dumps(d, ensure_ascii=False)[:160], code))
            wrote += ok
        again = call_of(r, buildings)
        if again:
            print("    read back: %d part(s) still missing, photos noted %d"
                  % (len(missing_parts(r["description"], again[0])), photos_noted(again[0])))
    print("\n%s" % ("notes written: %d" % wrote if args.apply else "Dry run. --apply writes the notes above."))


if __name__ == "__main__":
    main()
