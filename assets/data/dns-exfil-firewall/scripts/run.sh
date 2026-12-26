#!/usr/bin/env bash
# run.sh <label> <conditions.json> <seed>: send one round from the CLOSED server and keep the answer key and response codes in WORKDIR (private: names are in it).
. "$(dirname "$0")/env.sh"; l=$1; mkdir -p "$OUT/rounds"
c=$(mktemp); trap 'rm -f "$c" "${job:-}"' EXIT; sed "s/__TEST_ZONE__/$TEST_ZONE/g; s/__PUBLIC_ZONE__/${PUBLIC_ZONE:?}/g" "$2" > "$c"
python3 "$HERE/dnsq.py" plan "$c" "$3" > "$OUT/rounds/$l.key.jsonl"
job=$(mktemp); { echo 'd=$(mktemp -d)'; echo "echo $(gzip -9c "$HERE/dnsq.py" | base64 -w0) | base64 -d | gunzip > \$d/q.py"; echo "echo $(gzip -9c "$c" | base64 -w0) | base64 -d | gunzip > \$d/c.json"; echo "python3 -I \$d/q.py send \$d/c.json '$3'; rm -r \$d"; } > "$job"
python3 -c 'import json,sys; print(json.dumps({c["cell"]: c.get("group", c["cell"]) for c in json.load(open(sys.argv[1]))["cells"]}))' "$c" > "$OUT/rounds/$l.groups.json"
on "$CLOSED" "$job" | tee "$OUT/rounds/$l.sent.json"
