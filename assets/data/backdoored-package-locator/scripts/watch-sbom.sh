#!/usr/bin/env bash
# Export the servers' SBOMs again and again and write which servers list the package each time. Stops when the file $WORKDIR/stop-sbom exists.
. "$(dirname "$0")/env.sh"; i=0
while [ ! -e "$WORKDIR/stop-sbom" ]; do i=$((i+1)); d=$WORKDIR/sbom-watch/$i; r=$(python3 "$HERE/sbom-export.py" servers "$d" 2>&1) || true
  python3 - "$d" "$r" "$ST" <<'P' >> "$OUT/sbom-watch.jsonl"
import json, pathlib, re, sys
ids = {v: k for k, v in (l.strip().split("=", 1) for l in open(sys.argv[3]) if re.match(r"S\d=", l))}; seen = {}
for p in pathlib.Path(sys.argv[1]).rglob("*.json"):
    m = re.search(r"i-[0-9a-f]{17}", str(p))
    if m and m[0] in ids: d = json.loads(p.read_text()); seen[ids[m[0]]] = [c["purl"].split("?")[0] for c in d.get("components", []) if "anacron" in c.get("name", "")]
try: r = json.loads(sys.argv[2])
except ValueError: r = {"error": sys.argv[2][-300:]}
print(json.dumps({**r, "servers": dict(sorted(seen.items()))}))
P
done
