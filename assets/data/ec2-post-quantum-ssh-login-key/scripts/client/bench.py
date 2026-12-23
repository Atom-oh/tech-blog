#!/usr/bin/env python3
"""Wall time of `ssh host true`, two user keys alternated (AB, BA, AB ...). Key exchange and host key are pinned.
Usage: bench.py <host> <port> <user> <ed_key> <pq_key> <server_label> <out.jsonl> [n]"""
import json, re, subprocess, sys, tempfile, time

host, port, user, ed, pq, label, out = sys.argv[1:8]
n = int(sys.argv[8]) if len(sys.argv) > 8 else 30
KEX, HK = "mlkem768x25519-sha256", "ssh-ed25519"
kh = tempfile.NamedTemporaryFile("w", suffix=".kh"); 
kh.write(subprocess.run(["ssh-keyscan", "-p", port, "-t", "ed25519", host], capture_output=True, text=True).stdout); kh.flush()
def cmd(key, *extra):
    return ["ssh", *extra, "-F", "/dev/null", "-i", key, "-p", port, "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
            "-o", "BatchMode=yes", "-o", "PreferredAuthentications=publickey", "-o", f"KexAlgorithms={KEX}",
            "-o", f"HostKeyAlgorithms={HK}", "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={kh.name}", f"{user}@{host}", "true"]
keys = {"ed25519": ed, "mldsa44-ed25519": pq}
f = open(out, "a")
for name, key in keys.items():      # one verbose run each: proves the pinned algorithms and gives the byte counts
    e = subprocess.run(cmd(key, "-v"), capture_output=True, text=True).stderr
    m = re.search(r"Transferred: sent (\d+), received (\d+)", e)
    f.write(json.dumps({"kind": "check", "server": label, "key": name, "sent": int(m[1]), "received": int(m[2]),
        "kex": re.search(r"kex: algorithm: (\S+)", e)[1], "hostkey": re.search(r"kex: host key algorithm: (\S+)", e)[1]}) + "\n")
for k in keys.values():
    for _ in range(3): subprocess.run(cmd(k), capture_output=True)      # warm-up, not recorded
for i in range(n):
    for name in (list(keys) if i % 2 == 0 else list(keys)[::-1]):
        t = time.perf_counter(); r = subprocess.run(cmd(keys[name]), capture_output=True); ms = (time.perf_counter() - t) * 1000
        f.write(json.dumps({"kind": "sample", "server": label, "i": i, "key": name, "ms": round(ms, 3), "ok": r.returncode == 0}) + "\n")
