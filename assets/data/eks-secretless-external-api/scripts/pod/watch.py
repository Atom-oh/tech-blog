"""Long poller: watch.py <seconds> <interval>. Every tick uses the API with
 sts      a token minted now (300 s) from a new boto3 session
 socket   whatever the Pod Identity Agent socket returns now
 heldN    tokens taken once and never refreshed (re-taken when /tmp/rehold appears: just before a revocation)
/tmp/slow (main only) lists audiences asked rarely, to see whether renewal happens without requests."""
import json, os, sys, time
from common import *
end, iv = time.time() + float(sys.argv[1]), float(sys.argv[2]); a = Api(); held = {}
slow = {f"https://slow-{m}m.ep07.example": [m * 60] for m in (20, 50, 70)} if os.path.exists("/tmp/slow") else {}
o = open("/tmp/watch.jsonl", "a", buffering=1)
def w(src, **k): o.write(json.dumps({"t": round(time.time(), 3), "src": src, **k}) + "\n")
def use(src, get):
    try: t = get()
    except Exception as x: return w(src, got=False, err=err(x))
    c = claims(t)
    try: r = a.jwt(t, src)
    except Exception as x: return w(src, got=True, jti=c["jti"], call_err=err(x))
    w(src, got=True, jti=c["jti"], iat=c["iat"], exp=c["exp"], code=r["code"], why=r["why"], t_api=r["t"])
def hold():
    held["held300"] = mint(sts()); held["held3600"] = mint(sts(), dur=3600); held["heldsock"] = sock()
    w("hold", exps={k: claims(v)["exp"] for k, v in held.items()})
hold(); t0 = time.time()
for x in slow: c = claims(sock(x)); w("slow", aud=x, iat=c["iat"], exp=c["exp"], jti=c["jti"], asked_after_s=0)
while time.time() < end:
    n = time.time()
    if os.path.exists("/tmp/rehold"): os.remove("/tmp/rehold"); hold(); open("/tmp/held-ok", "w").close()
    use("sts", lambda: mint(sts())); use("socket", sock)
    for k, v in list(held.items()): use(k, lambda v=v: v)
    for x, due in slow.items():
        if due and time.time() - t0 > due[0]:
            due.pop()
            try: c = claims(sock(x)); w("slow", aud=x, iat=c["iat"], exp=c["exp"], jti=c["jti"], asked_after_s=round(time.time() - t0))
            except Exception as e: w("slow", aud=x, err=err(e))
    time.sleep(max(0, iv - (time.time() - n)))
