#!/usr/bin/env python3
"""Make and send LOOKUPS for testing a DNS detector. Python standard library only.
  dnsq.py plan <conditions.json> <seed>   print the answer key (one JSON object per lookup)
  dnsq.py send <conditions.json> <seed>   send the same lookups to this machine's resolver, print response codes in order
The payload is random letters made on the spot, never a file or input from you, and there is no receiver that puts pieces together.
Every name must end with a zone listed under "zones" in the conditions file, or be a real name listed as-is under "names"."""
import json, random, socket, struct, sys, threading, time

TYPES = {"A": 1, "NS": 2, "CNAME": 5, "PTR": 12, "MX": 15, "TXT": 16, "AAAA": 28}
CODES = {0: "NOERROR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


def plan(conf, seed):
    r = random.Random(str(seed)); out = []
    for c in conf["cells"]:
        rnd = lambda n, abc="abcdefghijklmnopqrstuvwxyz234567": "".join(r.choice(abc) for _ in range(n))
        if c["kind"] != "names" and not any(("." + c["zone"]).endswith("." + z) for z in conf["zones"]): sys.exit(f"{c['cell']}: zone is not in zones")
        for i in range(len(c["names"]) if c["kind"] == "names" else c["n"]):
            if c["kind"] == "names": name = c["names"][i]
            elif c["kind"] == "payload": name = ".".join([rnd(n, c.get("abc", "abcdefghijklmnopqrstuvwxyz234567")) for n in c["labels"]] + [c["zone"]])
            elif c["kind"] == "random-domain": name = rnd(r.randint(*c["len"]), "abcdefghijklmnopqrstuvwxyz") + "." + c["zone"]
            elif c["kind"] == "word-domain": name = "".join(r.choice(conf["words"][w]) for w in c["words"]) + "." + c["zone"]
            elif c["kind"] == "template": name = "".join(rnd(int(p[1:]), "abcdef0123456789" if p[0] == "x" else "bcdfghjklmnpqrstvwxz2456789") if p[:1] in "xk" and p[1:].isdigit() else p for p in r.choice(c["templates"]).split("|")) + "." + c["zone"]
            else: sys.exit("unknown kind")
            out.append({"i": len(out), "cell": c["cell"], "name": name, "type": c.get("type", "A"), "gap": c["gap"]})
    return out


def ask(server, name, qtype, timeout=5):
    q = struct.pack(">HHHHHH", random.getrandbits(16), 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack(">HH", TYPES[qtype], 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(timeout)
    try:
        s.sendto(q, (server, 53))
        while True:
            a = s.recv(4096)
            if a[:2] == q[:2]: return CODES.get(a[3] & 15, str(a[3] & 15))
    except socket.timeout: return "TIMEOUT"
    finally: s.close()


def send(rows):
    server = next(l.split()[1] for l in open("/etc/resolv.conf") if l.startswith("nameserver")); got = {}
    def cell(rs):
        for q in rs:
            t = time.time(); got[q["i"]] = ask(server, q["name"], q["type"]); time.sleep(max(0, q["gap"] - (time.time() - t)))
    cells = {}
    for q in rows: cells.setdefault(q["cell"], []).append(q)
    ts = [threading.Thread(target=cell, args=(v,)) for v in cells.values()]; t0 = int(time.time())
    for t in ts: t.start()
    for t in ts: t.join()
    short = {"NOERROR": "0", "NXDOMAIN": "3", "SERVFAIL": "2", "REFUSED": "5", "TIMEOUT": "T"}
    print(json.dumps({"start": t0, "end": int(time.time()), "codes": "".join(short.get(got[q["i"]], "?") for q in rows)}))


if __name__ == "__main__":
    mode, path, seed = sys.argv[1:4]; rows = plan(json.load(open(path)), seed)
    send(rows) if mode == "send" else [print(json.dumps(q)) for q in rows]
