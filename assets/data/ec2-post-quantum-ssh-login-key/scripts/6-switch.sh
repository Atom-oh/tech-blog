#!/usr/bin/env bash
# The safe order on the Ubuntu server: add new -> log in with only the new key -> remove old. Then a reboot.
. "$(dirname "$0")/env.sh"; L=$OUT/switch.txt; : > "$L"
say(){ echo "## $*" | tee -a "$L"; }
edit(){ echo "h=\$(getent passwd 1000 | cut -d: -f6); f=\$h/.ssh/authorized_keys; $1; awk '{print \"  \"\$1\" \"\$NF}' \$f" > "$WORKDIR/e.sh"; KEY=$2 "$HERE/on.sh" "$WORKDIR/e.sh" sw ub; grep '^  ' "$OUT/sw-ub.txt" | tee -a "$L"; rm "$OUT/sw-ub.txt"; }
try(){ matrix sw.jsonl "$1" 'ubuntu*'; python3 -c 'import json,sys
for l in open(sys.argv[1]): r=json.loads(l); print("  login with only",r["key"],"->","OK" if r["login"] else "Permission denied")' "$OUT/sw.jsonl" | tee -a "$L"; rm "$OUT/sw.jsonl"; }
say "0. only the old key (ed_dir)"; edit "sed -i '/lab-ed_dir\$/!d' \$f" ed_kp
say "1. add the new key (pq_dir)"; edit "echo '$(cat "$WORKDIR/pub/pq_dir.pub")' >> \$f" ed_dir
say "2. new session, one key at a time"; try '["pq_dir","ed_dir"]'
say "3. remove the old key, from a session opened with the new key"; edit "cp \$f \$f.bak; sed -i '/lab-ed_dir\$/d' \$f" pq_dir
say "4. new session, one key at a time"; try '["pq_dir","ed_dir"]'
say "5. after a reboot"; aws ec2 reboot-instances --instance-ids "$I_ub"; sleep 20; aws ec2 wait instance-status-ok --instance-ids "$I_ub"; try '["pq_dir","ed_dir","ed_kp"]'
