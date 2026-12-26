#!/usr/bin/env python3
"""Poll SSM Inventory and Inspector coverage for this lab's servers and write one line per change (read only).
Usage: watch-inventory.py <out.jsonl> <seconds> S1=i-... S2=i-...   """
import datetime, json, subprocess, sys, time


def aws(*a):
    r = subprocess.run(["aws", *a, "--output", "json"], capture_output=True, text=True)
    return json.loads(r.stdout or "{}") if r.returncode == 0 else {"error": r.stderr.strip()[-200:]}


out, seconds = sys.argv[1], float(sys.argv[2]); ids = dict(a.split("=") for a in sys.argv[3:]); last = {}; end = time.time() + seconds
while time.time() < end:
    for s, i in ids.items():
        e = aws("ssm", "list-inventory-entries", "--instance-id", i, "--type-name", "AWS:Application", "--filters", "Key=Name,Values=anacron,cronie-anacron,Type=Equal")
        c = aws("inspector2", "list-coverage", "--filter-criteria", json.dumps({"resourceId": [{"comparison": "EQUALS", "value": i}]})).get("coveredResources") or [{}]
        row = {"capture": e.get("CaptureTime"), "entries": [[x.get("Name"), x.get("Version")] for x in e.get("Entries", [])], "error": e.get("error"),
               "inspector": c[0].get("scanStatus"), "mode": c[0].get("scanMode"), "scanned": c[0].get("lastScannedAt")}
        if row != last.get(s):
            last[s] = row
            with open(out, "a") as f: f.write(json.dumps({"seen": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "server": s, **row}) + "\n")
    time.sleep(8)
