#!/bin/bash
# Run detection methods 1-4 and 6 once on this server and print one JSON line per method. Read-only apart from its own temp files.
set -u; W=$(mktemp -d); trap 'rm -rf $W' EXIT; export LC_ALL=C
DIRS="/etc/systemd/system /etc/systemd/user /usr/lib/systemd/system /usr/lib/systemd/user /usr/local/lib/systemd /root/.config/systemd/user /home/*/.config/systemd/user /var/lib/systemd/linger
 /etc/crontab /etc/cron.d /etc/cron.hourly /etc/cron.daily /etc/cron.weekly /etc/cron.monthly /var/spool/cron /etc/rc.d /var/lib/cloud/scripts"
files(){ for d in $DIRS; do [ -e "$d" ] && find "$d" -type f; done; }
m1(){ systemctl list-unit-files --no-legend --no-pager; systemctl list-timers --all --no-legend --no-pager; }
m2(){ rpm -Va; }
m3(){ { files; systemctl show '*' --property=ExecStart --value | grep -o 'path=[^ ;]*' | cut -d= -f2; } | sort -u | while read -r f; do rpm -qf "$f" 2>&1; done | grep 'not owned'; }
m4(){ files | sort -u | xargs -d '\n' sha256sum; }      # compared with the normal server's list later
m6(){ python3 -I /opt/lab-tools/check-autostart.py --json; }
for m in m1 m2 m3 m4 m6; do a=$(date +%s.%N); $m > $W/$m 2> $W/$m.err; e=$?; b=$(date +%s.%N)
  python3 -I - "$m" "$a" "$b" "$e" $W/$m $W/$m.err <<'PY'
import json, sys
m, a, b, e, o, r = sys.argv[1:]
print(json.dumps({"method": m, "seconds": round(float(b) - float(a), 2), "exit": int(e), "stderr": open(r, errors="replace").read()[-400:], "output": open(o, errors="replace").read()}, ensure_ascii=False))
PY
done
