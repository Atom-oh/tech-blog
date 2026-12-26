#!/usr/bin/env bash
# Inspector's own scanner runs on a server every 3 hours. Show its timer, then run it once now on the lab's running servers instead of waiting.
. "$(dirname "$0")/env.sh"; J=$(mktemp -p "$WORKDIR")
echo 'systemctl cat inspector-vm-scanner.timer | grep -E "^On"; systemctl list-timers --all inspector-vm-scanner.timer | head -2; date -u +"scan_started %FT%TZ"; systemctl start inspector-vm-scanner.service; systemctl show -p Result inspector-vm-scanner.service; date -u +"scan_finished %FT%TZ"' > "$J"
for s in S1 S2 S3 S4 S5 S6; do { r=$(on "${!s}" "$J" 2>&1 || true); printf '== %s\n%s\n' "$s" "$r"; } & done | tee "$OUT/inspector-scan.txt"; wait; rm -f "$J"
