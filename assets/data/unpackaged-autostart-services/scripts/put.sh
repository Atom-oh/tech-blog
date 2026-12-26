#!/usr/bin/env bash
# Put host-side files on one lab server as plain text under /opt/lab-tools. Usage: put.sh A1 host/plant.sh check-autostart.py ...
. "$(dirname "$0")/env.sh"; s=$1; shift; t=$(mktemp -p "$WORKDIR"); echo 'mkdir -p /opt/lab-tools' > "$t"
for f in "$@"; do printf "cat > /opt/lab-tools/%s <<'FILE_EOF'\n%s\nFILE_EOF\n" "$(basename "$f")" "$(cat "$f")" >> "$t"; done
on "${!s}" "$t" && rm "$t"
