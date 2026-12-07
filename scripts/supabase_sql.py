# -*- coding: utf-8 -*-
"""Send one SQL file to the live project through the Management API: a migration applied by hand.

    python scripts/supabase_sql.py FILE            # dry run: the file's size and first lines
    python scripts/supabase_sql.py FILE --apply    # send it, print the answer

WHY. The schema_migrations ledger stops at 038: 039 and 041-046 were applied by hand, so
`supabase_migrate.py --apply` would run all of them again (HANDOVER). This sends exactly one file and
records nothing. Each migration says in its header whether it is safe to run twice.
"""
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.supabase.com"


def env():
    out = {}
    with open(os.path.join(ROOT, ".env"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1 or not args[0].endswith(".sql"):
        sys.exit(__doc__)
    path = args[0]
    query = open(path, encoding="utf-8").read()
    if "--apply" not in sys.argv:
        print("%s: %d characters. Dry run; --apply sends it." % (path, len(query)))
        print("\n".join(query.splitlines()[:3]))
        return
    e = env()
    token, ref = e["SUPABASE_ACCESS_TOKEN"].strip(), e["SUPABASE_URL"].split("//")[-1].split(".")[0]
    req = urllib.request.Request("%s/v1/projects/%s/database/query" % (API, ref), method="POST",
                                 data=json.dumps({"query": query}).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            print("applied %s: %s" % (os.path.basename(path), r.read().decode("utf-8", "replace")[:300]))
    except urllib.error.HTTPError as ex:
        sys.exit("SQL failed: HTTP %s %s" % (ex.code, ex.read().decode("utf-8", "replace")[:300]))


if __name__ == "__main__":
    main()
