#!/usr/bin/env bash
# Run host/methods.sh once on each named server (in parallel) and save the JSON lines. Usage: measure.sh <label> A1 A2 ...
# Run Command shows at most 24,000 characters, so the result is written to a file there and read back in pieces.
. "$(dirname "$0")/env.sh"; l=$1; shift; mkdir -p "$OUT/m"
printf 'bash /opt/lab-tools/methods.sh | gzip > /opt/lab-tools/out.gz; stat -c %%s /opt/lab-tools/out.gz\n' > "$WORKDIR/m-run.sh"; printf 'tail -c +$1 /opt/lab-tools/out.gz | head -c 15000 | base64 -w0\n' > "$WORKDIR/m-get.sh"
one(){ local s=$1 n o=1 f=$WORKDIR/$l-$1.gz; n=$(on "${!s}" "$WORKDIR/m-run.sh" | grep -oE '^[0-9]+' | head -1); : > "$f"
  while [ $o -le "$n" ]; do on "${!s}" "$WORKDIR/m-get.sh" $o | grep -oE '^[A-Za-z0-9+/=]{4,}' | head -1 | base64 -d >> "$f"; o=$((o+15000)); done
  [ "$(stat -c %s "$f")" = "$n" ] && gunzip -c "$f" > "$OUT/m/$l-$s.jsonl" && echo "$(now) $l $s $(wc -l < "$OUT/m/$l-$s.jsonl") methods"; }
for s in "$@"; do one "$s" & done; wait
