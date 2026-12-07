# -*- coding: utf-8 -*-
"""Send WhatsApp attachments from Chatwoot by upload, not by a link Meta must fetch (7 Dec 2026).

    python scripts/chatwoot_media_upload.py            # dry run: says what would change
    python scripts/chatwoot_media_upload.py --apply    # uploads, recreates sidekiq, checks

WHY
The owner: "i want the pdf to be seen and i want to send files as well". Or's PDF in
#169 (msg 4887, 7 Dec) failed with Meta's 131053 "Your server hosting media content
did not respond back in time". Chatwoot 4.16 sends an attachment as a LINK to its own
storage, and since 6 Dec Meta has fetched none of them: no request reached Rails,
though the link answers in 0.1 s, and nothing on the box blocks it. Meta's own
upload (/<phone id>/media) needs no fetch, so the file is uploaded first and the
message carries Meta's id. deploy/chatwoot/overrides/homies_whatsapp_media_upload.rb
explains the code; the link stays whenever the upload fails, as before.

WHAT IT WRITES (on the VPS, under /opt/chatwoot)
  overrides/homies_whatsapp_media_upload.rb   from deploy/chatwoot/overrides/
  docker-compose.override.yml                 from deploy/chatwoot/ (adds the mount)
A file already there that differs is kept as .bak-<time> first. `docker compose
config` must pass, or the change is rolled back. Then only sidekiq is recreated
(--no-deps, a graceful stop): SendReplyJob sends from there, and rails (the
dashboard, Meta's webhooks) keeps running. Jobs wait in Redis meanwhile.

NEVER run `rails runner` inside chatwoot-sidekiq-1: its cap is 1 GB, and on 7 Dec a
second Rails process there was OOM-killed together with sidekiq (back in ~18 s,
nothing lost). Test in chatwoot-rails-1 (2 GB); this script's own checks need no runner.

CHECKS after --apply: the file inside sidekiq has the repo's sha256; sidekiq's boot
log says "[homies media upload] on"; sidekiq is processing. The first real
attachment logs "[homies media upload] blob N ... uploaded".

UNDO: remove the mount line from /opt/chatwoot/docker-compose.override.yml (or put
its .bak back) and the overrides/ file, then
`cd /opt/chatwoot && docker compose up -d --no-deps --force-recreate sidekiq`.
"""
import hashlib
import os
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HOST = "root@186.240.147.235"
KEY = os.path.expanduser("~/.ssh/homies_vps")
REMOTE = "/opt/chatwoot"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = ("deploy/chatwoot/overrides/homies_whatsapp_media_upload.rb", "overrides/homies_whatsapp_media_upload.rb")
FILES = [CODE, ("deploy/chatwoot/docker-compose.override.yml", "docker-compose.override.yml")]
CONTAINER = "chatwoot-sidekiq-1"
IN_CONTAINER = "/app/config/initializers/zz_homies_whatsapp_media_upload.rb"
BOOT_LINE = "[homies media upload] on"


def ssh(cmd, data=None, timeout=180):
    p = subprocess.run(
        ["ssh", "-i", KEY, "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", HOST, cmd],
        input=data, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def local_bytes(path):
    with open(os.path.join(ROOT, path), "rb") as f:
        return f.read().replace(b"\r\n", b"\n")  # a Windows checkout must not change the hash


def sha(data):
    return hashlib.sha256(data).hexdigest()


def remote_sha(cmd):
    rc, out, _ = ssh(cmd)
    return out.split()[0] if rc == 0 and out.strip() else None


def main():
    apply_ = "--apply" in sys.argv
    stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime())
    plan = []
    for local, remote in FILES:
        data = local_bytes(local)
        there = remote_sha("sha256sum %s/%s 2>/dev/null" % (REMOTE, remote))
        state = "same" if there == sha(data) else ("differs" if there else "missing")
        print("%-46s %s" % (remote, state))
        if state != "same":
            plan.append((remote, data, state))
    code = local_bytes(CODE[0])
    inside = remote_sha("docker exec %s sha256sum %s 2>/dev/null" % (CONTAINER, IN_CONTAINER))
    live = inside == sha(code)
    print("%-46s %s" % ("inside " + CONTAINER, "same" if live else ("differs" if inside else "missing")))
    if not plan and live:
        print("\nNothing to do: attachments already go by upload.")
        return
    if not apply_:
        print("\n(dry run -- pass --apply to upload and recreate sidekiq)")
        return

    rc, _, err = ssh("mkdir -p %s/overrides" % REMOTE)
    if rc:
        sys.exit("mkdir failed: %s" % err)
    undo = []
    for remote, data, state in plan:
        path = "%s/%s" % (REMOTE, remote)
        if state == "differs":
            rc, _, err = ssh("cp -p %s %s.bak-%s" % (path, path, stamp))
            if rc:
                sys.exit("backup of %s failed: %s" % (remote, err))
            undo.append("cp -p %s.bak-%s %s" % (path, stamp, path))
            print("backed up %s as .bak-%s" % (remote, stamp))
        else:
            undo.append("rm -f %s" % path)
        rc, _, err = ssh("cat > %s" % path, data=data)
        if rc:
            sys.exit("upload of %s failed: %s" % (remote, err))
        print("uploaded %s" % remote)

    rc, _, err = ssh("cd %s && docker compose config --quiet" % REMOTE)
    if rc:
        for cmd in undo:
            ssh(cmd)
        sys.exit("docker compose config refused the change, rolled back:\n%s" % err)
    rc, out, _ = ssh("cd %s && docker compose config sidekiq 2>/dev/null | grep -c zz_homies_whatsapp_media_upload" % REMOTE)
    print("compose config: valid; the mount is in sidekiq's config (%s line)" % out.strip())

    print("recreating sidekiq (rails keeps running) ...")
    rc, out, err = ssh("cd %s && docker compose up -d --no-deps --force-recreate sidekiq" % REMOTE, timeout=300)
    if rc:
        sys.exit("recreate failed: %s\n%s" % (out, err))

    deadline = time.time() + 180
    on = processing = False
    while time.time() < deadline and not (on and processing):
        rc, out, _ = ssh("docker logs %s 2>&1 | grep -cF '%s'" % (CONTAINER, BOOT_LINE))
        on = rc == 0 and out.strip() not in ("", "0")
        rc, out, _ = ssh("docker logs %s 2>&1 | grep -cE 'Starting processing|Performed '" % CONTAINER)
        processing = rc == 0 and out.strip() not in ("", "0")
        if not (on and processing):
            time.sleep(5)
    rc, state, _ = ssh("docker inspect -f '{{.State.Status}} since {{.State.StartedAt}}' %s" % CONTAINER)
    print("sidekiq: %s; boot line: %s; processing: %s"
          % (state.strip(), "yes" if on else "NOT SEEN", "yes" if processing else "NOT YET SEEN"))
    inside = remote_sha("docker exec %s sha256sum %s 2>/dev/null" % (CONTAINER, IN_CONTAINER))
    print("code inside sidekiq: %s" % ("same as the repo" if inside == sha(code) else "MISSING OR DIFFERENT"))
    if inside != sha(code) or not on or not processing:
        sys.exit(1)


if __name__ == "__main__":
    main()
