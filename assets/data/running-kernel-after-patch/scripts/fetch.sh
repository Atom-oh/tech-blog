#!/usr/bin/env bash
# fetch.sh <instance-id> <remote file>   Print a remote file. Run Command cuts output at 24,000 characters, so it is read in pieces.
. "$(dirname "$0")/env.sh"; J=$(mktemp "$WORKDIR/fetch.XXXX"); B=""; n=0
while :; do echo "echo \"DATA \$(gzip -nc $2 | base64 -w0 | tail -c +$((n * 20000 + 1)) | head -c 20000)\"" > "$J"
  c=$(on "$1" "$J" | grep -o 'DATA .*' | cut -d' ' -f2 | tr -d '\t'); B=$B$c; [ ${#c} = 20000 ] || break; n=$((n + 1)); done
rm -f "$J"; base64 -d <<<"$B" | gunzip
