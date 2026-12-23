#!/usr/bin/env python3
"""Try each (target, key) pair once and record what the client saw.
Usage: matrix.py <targets.json> <keydir> <out.jsonl> [gap_seconds]
targets.json: [{"server":"al2023","host":"...","port":22,"user":"ec2-user","keys":["ed_kp","pq_ud"]}]
Only the named key is offered; config files and agents are ignored. The gap keeps sshd's
PerSourcePenalties (OpenSSH 9.8+) from turning earlier failures into later ones."""
import json, re, subprocess, sys, time

targets, keydir, out = json.load(open(sys.argv[1])), sys.argv[2], open(sys.argv[3], "a")
gap = float(sys.argv[4]) if len(sys.argv) > 4 else 6
KEEP = re.compile(r"kex: algorithm|host key algorithm|Offering public key|Server accepts key|no mutual signature|"
                  r"Authentications that can continue|Authenticated to|Permission denied|remote software version|"
                  r"Connection (closed|reset)|Not allowed|Server host key")
for t in targets:
    for k in t["keys"]:
        r = subprocess.run(["ssh", "-v", "-F", "/dev/null", "-i", f"{keydir}/{k}", "-p", str(t["port"]),
            "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "PreferredAuthentications=publickey", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
            f'{t["user"]}@{t["host"]}', "true"], capture_output=True, text=True)
        lines = [re.sub(r"^debug1: ", "", l.strip()) for l in r.stderr.splitlines() if KEEP.search(l)]
        row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "server": t["server"], "port": t["port"],
               "user": t["user"], "key": k, "login": r.returncode == 0, "exit": r.returncode, "client": lines}
        out.write(json.dumps(row, ensure_ascii=False) + "\n"); out.flush()
        print(f'{t["server"]}:{t["port"]} {t["user"]} {k} {"OK" if row["login"] else "FAIL"}')
        if not row["login"]: time.sleep(gap)
