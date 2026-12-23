#!/usr/bin/env python3
"""Sizes of the public key and of one signature. Usage: sizes.py <name>=<private key> ..."""
import base64, json, os, struct, subprocess, sys, tempfile

def fields(b):
    o = []
    while b:
        n = struct.unpack(">I", b[:4])[0]; o.append(b[4:4 + n]); b = b[4 + n:]
    return o
for a in sys.argv[1:]:
    name, key = a.split("=")
    line = open(key + ".pub").read().strip().split(); blob = base64.b64decode(line[1])
    with tempfile.TemporaryDirectory() as d:
        open(d + "/m", "w").write("size probe"); subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-n", "file", "-f", key, d + "/m"], check=True, capture_output=True)
        s = base64.b64decode("".join(l for l in open(d + "/m.sig").read().splitlines() if not l.startswith("-")))
    sig = fields(s[10:])[-1]                 # SSHSIG: 6-byte magic + uint32 version, then string fields
    alg, raw = fields(sig)
    print(json.dumps({"key": name, "type": line[0], "public_key_raw": len(fields(blob)[1]), "public_key_blob": len(blob),
        "public_key_line_no_comment": len(line[0]) + 1 + len(line[1]), "signature_raw": len(raw), "signature_blob": len(sig), "sig_alg": alg.decode()}))
