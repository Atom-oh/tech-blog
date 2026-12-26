#!/usr/bin/env bash
# Install the test package on one server and record when. Usage: 3-install.sh S1 | S2 | ... | S8   (version comes from targets.tsv)
. "$(dirname "$0")/env.sh"; s=$1; v=$(awk -F'\t' -v s="$s" '$1==s{print $5}' "$HERE/../targets.tsv"); J=$(mktemp -p "$WORKDIR")
if [ "$s" = S6 ]; then echo 'dnf -y -q install cronie-anacron >/dev/null 2>&1; echo "installed_at $(date -u +%FT%TZ)"; rpm -q cronie-anacron' > "$J"
else { echo '#!/bin/bash'; echo 'make_empty_deb(){ ('; sed 1,3d "$HERE/host/make-empty-deb.sh"; echo ') }'; sed 1d "$HERE/host/install-empty.sh"; } > "$J"; fi
on "${!s}" "$J" "$v" | tee "$OUT/install-$s.txt"; rm -f "$J"
