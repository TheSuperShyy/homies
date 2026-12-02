# -*- coding: utf-8 -*-
"""The tenant's photos on tickets from before 2 Dec, into their OXS calls as files (2 Dec 2026).

    python scripts/oxs_photos_backfill.py                       # dry run: what each call lacks
    python scripts/oxs_photos_backfill.py --ref 255-1454-26     # one ticket
    python scripts/oxs_photos_backfill.py --closed              # closed tickets and calls too
    python scripts/oxs_photos_backfill.py --apply --limit 1     # send for one call, read it back
    python scripts/oxs_photos_backfill.py --apply               # send the rest

WHY. Since PR #41 (2 Dec, debt-tools v179) the Edge Function sends a ticket's
photos into its OXS call as files (OXS API rev 1.12, POST
/service-calls/:taskNumber/attachments), 20 s after they reach the ticket. A
ticket whose photos came before that only got a note with their count and a link
(28 Nov), and its photos go only if the ticket changes again. The owner, 2 Dec:
"push the old tickets' photos to oxs too BUT MAKE SURE NOTHING BREAK".

THE SAME RULES AS supabase/functions/debt-tools/oxsnotes.ts, so the two never
send a photo twice: the name is the bucket's file name without the phone that
heads its path ("tenant-photo-<message id>-<n>.<ext>"); a photo is sent once
OXS's log has "קובץ צורף: <name>", which stays after someone removes the file;
JPG and PNG only (OXS takes no WEBP), 10 MB, and never past 10 files on a call.

SAFE BY CONSTRUCTION
  - Dry run by default. Nothing on our side is written, ever: the bucket and the
    tables are only read.
  - The only write is the attachment, which OXS notifies nobody of and which
    does not change a call's status (rev 1.12). Each call is read back after
    its photos: the files must be on it, each with its log line, and its status
    must be the one it had. Any surprise stops the run before the next call.
  - A ticket with a photo from the last 15 minutes is left to the live sync.
  - A photo someone already attached by hand is not sent again. The log knows
    only the files we sent, and since 28 Nov the count-and-link note sent staff
    to the dashboard, where they could download a photo and attach it in OXS.
    It happened once (2 Dec, 255-30956-26: "…_File.jpg", no log line of ours, the
    same bytes as our photo), and the first run sent a second copy, which was
    removed. So a call holding files that are not ours has them read and
    compared by SHA-256 first.
  - A test number's ticket is never touched, as in the function.
  - One OXS request a second at most: the requests key is shared with the live
    function and the requests import.
Prints references, OXS task numbers and counts only: no name, no phone, no photo.
"""
import argparse
import base64
import datetime
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OXS = "https://api.oxs.co.il/api/external/v1"
BUCKET = "ticket-media"
TEST_PREFIXES = ("+972599", "+9725000000")
OXS_ID = re.compile(r"^[0-9a-f]{24}$")
OPEN = ("open", "in_progress", "needs_review")
PHOTO_TYPES = {"image/jpeg", "image/png"}
FILE_MAX = 10 * 1024 * 1024
FILES_PER_CALL = 10
FRESH_MINUTES = 15
PACE = 1.0


def env():
    e = {}
    for line in io.open(os.path.join(ROOT, ".env"), encoding="utf-8"):
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            e[k.strip()] = v.strip().strip('"').strip("'")
    return e


E = env()


class Stop(Exception):
    """Something this run did not expect: nothing more is sent."""


def http(method, url, headers, data=None, raw=False):
    req = urllib.request.Request(url, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            body = r.read()
            return r.status, (body if raw else json.loads(body.decode("utf-8") or "null"))
    except urllib.error.HTTPError as err:
        body = err.read()
        try:
            return err.code, (body if raw else json.loads(body.decode("utf-8") or "null"))
        except ValueError:
            return err.code, None


def sb(path):
    key = E["SUPABASE_SERVICE_ROLE_KEY"].strip()
    code, d = http("GET", E["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + path,
                   {"apikey": key, "Authorization": "Bearer " + key})
    if code != 200:
        sys.exit("Supabase %s -> HTTP %s" % (path.split("?")[0], code))
    return d


def photo_bytes(path):
    """One photo from our private bucket (read only)."""
    key = E["SUPABASE_SERVICE_ROLE_KEY"].strip()
    url = "%s/storage/v1/object/%s/%s" % (E["SUPABASE_URL"].rstrip("/"), BUCKET, urllib.parse.quote(path))
    code, data = http("GET", url, {"apikey": key, "Authorization": "Bearer " + key}, raw=True)
    if code != 200 or not data:
        raise Stop("a photo could not be read from our bucket (HTTP %s)" % code)
    return data


def oxs(method, path, params=None, data=None, content_type=None):
    time.sleep(PACE)
    url = OXS + path + ("?" + urllib.parse.urlencode(params) if params else "")
    hdr = {"x-api-key": E["OXS_KEY_REQUESTS"].strip(), "User-Agent": "curl/8.0", "Accept": "application/json"}
    if content_type:
        hdr["Content-Type"] = content_type
    return http(method, url, hdr, data)


# --- the same rules as oxsnotes.ts -------------------------------------------

def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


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


def photo_file_name(storage_path):
    return "tenant-photo-" + str(storage_path or "").split("/")[-1]


def photo_sent(call, name):
    return bool(name) and any(name in t for t in call_texts(call))


def photos_to_send(photos, call):
    room = max(0, FILES_PER_CALL - len(call.get("attachments") or []))
    return [p for p in photos
            if p["mime"] in PHOTO_TYPES
            and not (p.get("file_size") or 0) > FILE_MAX
            and not photo_sent(call, photo_file_name(p["storage_path"]))][:room]


# --- finding the call, as oxsCallOf() does --------------------------------------

def listed(params):
    code, d = oxs("GET", "/service-calls", params)
    if code != 200 or d is None:
        raise Stop("OXS refused a list of calls (HTTP %s)" % code)
    data = d.get("data", d) if isinstance(d, dict) else d
    if isinstance(data, dict):
        data = data.get("finalList", [])
    return data if isinstance(data, list) else []


def call_of(row, buildings, statuses):
    """(taskNumber, buildingId) of the ticket's call in OXS, or None."""
    if row["opened_via"] == "oxs":
        task = str(row.get("reference") or "")
        call = next((c for c in listed({"taskNumber": task, "status": statuses})
                     if str(c.get("taskNumber")) == task), None)
        fallback = ""
    else:
        fallback = buildings.get(row.get("building") or "")
        if not fallback or not OXS_ID.match(str(row.get("oxs_ref") or "")):
            return None
        day = datetime.date.fromisoformat(row["created_at"][:10])
        around = ((day - datetime.timedelta(days=1)).isoformat(), (day + datetime.timedelta(days=1)).isoformat())
        call = next((c for c in listed({"buildingId": fallback, "status": statuses,
                                        "dateStart": around[0], "dateEnd": around[1]})
                     if str(c.get("_id")) == row["oxs_ref"]), None)
    if not call:
        return None
    b = call.get("buildingId")
    building = (b if isinstance(b, str) else str((b or {}).get("_id") or "")) or fallback
    task = str(call.get("taskNumber") or "")
    return (task, building) if task and building else None


def read_call(task, building):
    """The call as GET /service-calls/:taskNumber gives it, with `attachments` and the log."""
    code, d = oxs("GET", "/service-calls/" + urllib.parse.quote(task, safe=""), {"buildingId": building})
    if code != 200 or not isinstance(d, dict) or d.get("status") != 1:
        raise Stop("OXS refused to read call %s (HTTP %s)" % (task, code))
    call = d["data"][0] if isinstance(d.get("data"), list) else d.get("data")
    if not isinstance(call, dict):
        raise Stop("OXS gave no call for %s" % task)
    return call


def by_hand(call):
    """The files on the call that we did not send: OXS names ours <task>_<8 hex>tenantphoto<…>."""
    return [a for a in call.get("attachments") or [] if "tenantphoto" not in str(a.get("name") or "")]


def file_hashes(task, files):
    """SHA-256 of each of these files on the call (read only)."""
    out = set()
    for a in files:
        code, d = oxs("GET", "/service-calls/%s/attachments/%s"
                      % (urllib.parse.quote(task, safe=""), urllib.parse.quote(str(a.get("name")), safe="")))
        if code != 200 or not isinstance(d, dict) or d.get("status") != 1:
            raise Stop("OXS refused to read a file on %s (HTTP %s)" % (task, code))
        out.add(hashlib.sha256(base64.b64decode(d["data"]["base64"])).hexdigest())
    return out


def status_of(call):
    s = call.get("status")
    return str(s.get("status") if isinstance(s, dict) else s)


def attach(task, building, photo):
    """One photo onto the call, one file a request; a 409 is tried once more. True when OXS took it."""
    data = photo_bytes(photo["storage_path"])
    if len(data) > FILE_MAX:
        return False
    for attempt in range(2):
        boundary = "----homies" + uuid.uuid4().hex
        body = io.BytesIO()
        body.write(("--%s\r\nContent-Disposition: form-data; name=\"buildingId\"\r\n\r\n%s\r\n"
                    % (boundary, building)).encode("utf-8"))
        body.write(("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
                    "Content-Type: %s\r\n\r\n" % (boundary, photo_file_name(photo["storage_path"]), photo["mime"]))
                   .encode("utf-8"))
        body.write(data)
        body.write(("\r\n--%s--\r\n" % boundary).encode("utf-8"))
        code, d = oxs("POST", "/service-calls/%s/attachments" % urllib.parse.quote(task, safe=""),
                      data=body.getvalue(), content_type="multipart/form-data; boundary=" + boundary)
        if code == 200 and isinstance(d, dict) and d.get("status") == 1:
            return True
        if code == 409 and attempt == 0:
            time.sleep(1.5)
            continue
        raise Stop("OXS refused a photo on %s (HTTP %s): %s" % (task, code, json.dumps(d, ensure_ascii=False)[:160]))
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="send the photos (default: dry run)")
    ap.add_argument("--ref", help="one ticket, by our reference")
    ap.add_argument("--closed", action="store_true", help="closed tickets and calls too (default: open only)")
    ap.add_argument("--limit", type=int, default=0, help="--apply: at most this many calls get photos")
    args = ap.parse_args()

    # Only tickets that have photos (!inner) and a call in OXS. The project answers
    # at most 1,000 rows a request, so a wider ask would quietly stop at the oldest.
    q = ("requests?select=id,reference,status,building,oxs_ref,opened_via,created_at,reported_by_phone,"
         "request_media!inner(storage_path,mime,file_size,created_at)"
         "&or=(oxs_ref.not.is.null,opened_via.eq.oxs)&order=created_at.asc&limit=1000")
    if not args.closed:
        q += "&status=in.(%s)" % ",".join(OPEN)
    if args.ref:
        q += "&reference=eq." + urllib.parse.quote(args.ref, safe="")
    rows = sb(q)
    if len(rows) >= 1000:
        sys.exit("1,000 tickets or more came back: page this query before trusting it.")
    buildings = {b["address"]: b["id"] for b in sb("buildings?select=id,address&limit=5000")}
    statuses = "open,handling,close" if args.closed else "open,handling"
    fresh_after = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=FRESH_MINUTES)

    todo = []
    for r in rows:
        media = sorted(r.get("request_media") or [], key=lambda m: m["created_at"])
        mine = r["opened_via"] == "oxs" or OXS_ID.match(str(r.get("oxs_ref") or ""))
        test = str(r.get("reported_by_phone") or "").startswith(TEST_PREFIXES)
        if media and mine and not test:
            r["media"] = media
            todo.append(r)
    print("%s: %d %stickets with an OXS call and photos of ours%s\n"
          % ("APPLY" if args.apply else "dry run", len(todo), "" if args.closed else "open ",
             " (--ref %s)" % args.ref if args.ref else ""))

    totals = dict(calls=0, photos=0, sent_before=0, to_send=0, by_hand=0, webp=0, no_room=0, no_call=0, fresh=0)
    done_calls = sent = 0
    try:
        for r in todo:
            ref = r["reference"]
            newest = max(datetime.datetime.fromisoformat(m["created_at"].replace("Z", "+00:00")) for m in r["media"])
            if newest > fresh_after:
                print("%s  a photo from the last %d minutes: left to the live sync" % (ref, FRESH_MINUTES))
                totals["fresh"] += 1
                continue
            found = call_of(r, buildings, statuses)
            if not found:
                print("%s  no %sOXS call found, left alone" % (ref, "" if args.closed else "open "))
                totals["no_call"] += 1
                continue
            task, building = found
            call = read_call(task, building)
            photos = r["media"]
            before = [p for p in photos if photo_sent(call, photo_file_name(p["storage_path"]))]
            go = photos_to_send(photos, call)
            hand = []
            if go and by_hand(call):
                held = file_hashes(task, by_hand(call))
                hand = [p for p in go if hashlib.sha256(photo_bytes(p["storage_path"])).hexdigest() in held]
                go = [p for p in go if p not in hand]
            webp = sum(1 for p in photos if p["mime"] not in PHOTO_TYPES)
            totals["calls"] += 1
            totals["photos"] += len(photos)
            totals["sent_before"] += len(before)
            totals["to_send"] += len(go)
            totals["webp"] += webp
            totals["by_hand"] += len(hand)
            left = len(photos) - len(before) - len(go) - len(hand) - webp
            totals["no_room"] += max(0, left)
            print("%s  OXS %s (%s)  photos %d: on the call %d, to send %d%s%s%s; files on the call %d"
                  % (ref, task, status_of(call), len(photos), len(before), len(go),
                     ", already attached by hand %d" % len(hand) if hand else "",
                     ", WEBP %d" % webp if webp else "", ", no room %d" % left if left > 0 else "",
                     len(call.get("attachments") or [])))
            if not args.apply or not go:
                continue
            if args.limit and done_calls >= args.limit:
                continue
            status_before, files_before = status_of(call), len(call.get("attachments") or [])
            for p in go:
                attach(task, building, p)
                sent += 1
            done_calls += 1
            again = read_call(task, building)
            missing = [p for p in go if not photo_sent(again, photo_file_name(p["storage_path"]))]
            files_after = len(again.get("attachments") or [])
            print("    sent %d; read back: files %d -> %d, log lines missing %d, status %s -> %s"
                  % (len(go), files_before, files_after, len(missing), status_before, status_of(again)))
            if missing or files_after != files_before + len(go) or status_of(again) != status_before:
                raise Stop("the read-back of %s does not match what was sent" % task)
    except Stop as why:
        print("\nSTOPPED: %s. Nothing more was sent. Photos sent before the stop: %d." % (why, sent))
        sys.exit(1)

    print("\ncalls %(calls)d, photos %(photos)d: already on their call %(sent_before)d, to send %(to_send)d, "
          "attached by hand %(by_hand)d, WEBP %(webp)d, past a call's 10 files %(no_room)d; "
          "no call found %(no_call)d, left to the live sync %(fresh)d" % totals)
    print("APPLIED: %d photos sent to %d calls." % (sent, done_calls) if args.apply
          else "Dry run. --apply --limit 1 sends for one call and reads it back.")


if __name__ == "__main__":
    main()
