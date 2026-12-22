"""Issuance and call latency from inside one long-lived process (no CLI start-up time)."""
import json, sys, time, uuid
from common import *
N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
def rec(kind, f, n):
    for i in range(n):
        p = time.perf_counter()
        try: r = f(i); e = None
        except Exception as x: r = None; e = err(x)
        d = {"kind": kind, "i": i, "ms": round((time.perf_counter() - p) * 1000, 3), "err": e}
        if isinstance(r, str) and r.count(".") == 2: c = claims(r); d.update(life=c["exp"] - c["iat"], jti=c["jti"], bytes=len(r))
        if isinstance(r, dict) and "verify_us" in r: d.update(code=r["code"], verify_us=r["verify_us"])
        print(json.dumps(d), flush=True)
mode = sys.argv[2] if len(sys.argv) > 2 else "sts"
a = Api()
def rec_paced(kind, f, n, gap):                                     # the agent rate-limits the socket
    for i in range(n): time.sleep(gap); rec(kind, lambda _: f(i), 1)
if mode == "sts":
    c = sts(); c.get_caller_identity()
    rec("baseline_get_caller_identity", lambda i: c.get_caller_identity() and None, N)
    rec("sts_rs256", lambda i: mint(c), N); rec("sts_es384", lambda i: mint(c, alg="ES384"), N); rec("sts_new_session", lambda i: mint(sts()), 20)
elif mode == "socket":                                              # at most 10 audiences per Pod: run in several fresh Pods
    sock(); rec_paced("socket_first", lambda i: sock(f"https://a{i}.ep07.example"), 9, 1)
    try: sock("https://eleventh.ep07.example")
    except Exception as x: print(json.dumps({"kind": "socket_11th_audience", "err": str(x)[:300]}))
    time.sleep(5); rec_paced("socket_cached", lambda i: sock(), N, 0.5)
elif mode == "burst": time.sleep(5); sock(); rec("socket_burst", lambda i: sock(), N)
elif mode == "api":
    c = sts(); key = open("/key/api-key").read().strip(); rs, es = mint(c), mint(c, alg="ES384"); a.jwt(rs)
    for i in range(N):                                              # interleaved so all three see the same conditions
        rec("api_jwt_rs256", lambda _: a.jwt(rs, "lat"), 1); rec("api_jwt_es384", lambda _: a.jwt(es, "lat"), 1); rec("api_key", lambda _: a.key(key, "lat"), 1)
