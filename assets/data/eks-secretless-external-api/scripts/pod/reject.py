"""Send real tokens that should be refused. Prints the API's decision, never the token."""
import base64, hashlib, hmac, json, sys, time
from common import *
R = int(sys.argv[1]) if len(sys.argv) > 1 else 3
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode(); dec = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
c, a = sts(), Api()
def show(case, i, r): print(json.dumps({"case": case, "i": i, **r}), flush=True)
def edit(t, **k): h, p, s = t.split("."); return ".".join([h, b64(json.dumps({**json.loads(dec(p)), **k}).encode()), s])
for i in range(R):
    t = mint(c); h, p, s = t.split("."); hd = json.loads(dec(h))
    show("valid_rs256", i, a.jwt(t)); show("valid_es384", i, a.jwt(mint(c, alg="ES384")))
    show("other_audience", i, a.jwt(mint(c, aud="https://other-api.ep07.example")))
    show("payload_sub_changed", i, a.jwt(edit(t, sub=claims(t)["sub"].replace("/sa/", "/sa/admin-"))))
    show("payload_exp_extended", i, a.jwt(edit(t, exp=claims(t)["exp"] + 86400)))
    sg = bytearray(dec(s)); sg[10] ^= 1; show("signature_bit_flipped", i, a.jwt(f"{h}.{p}.{b64(bytes(sg))}"))
    show("alg_none", i, a.jwt(b64(json.dumps({**hd, "alg": "none"}).encode()) + f".{p}."))
    n = b64(json.dumps({**hd, "alg": "HS256"}).encode()) + "." + p; show("alg_hs256", i, a.jwt(n + "." + b64(hmac.new(b"public-key", n.encode(), hashlib.sha256).digest())))
    show("other_issuer_k8s_sa_token", i, a.jwt(open("/k8s-token/token").read().strip()))
    show("once_sts_first", i, a.jwt(t, path="/v1/once")); show("once_sts_replay", i, a.jwt(t, path="/v1/once")); show("once_sts_new_token", i, a.jwt(mint(c), path="/v1/once"))
    k = sock(); show("once_socket_fetch1", i, a.jwt(k, path="/v1/once")); show("once_socket_fetch2", i, a.jwt(sock(), path="/v1/once"))
for d in (59, 60, 3600, 3601):
    try: q = claims(mint(c, dur=d)); print(json.dumps({"case": "duration", "asked": d, "got": q["exp"] - q["iat"]}))
    except Exception as x: print(json.dumps({"case": "duration", "asked": d, "err": err(x), "msg": str(x)[:200]}))
