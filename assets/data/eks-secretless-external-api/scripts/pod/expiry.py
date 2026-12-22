"""Hold 60 s tokens past their expiry, one call every 50 ms around the boundary."""
import json, time
from concurrent.futures import ThreadPoolExecutor
from common import *
def one(i):
    time.sleep(i * 0.13); a = Api(); t = mint(sts(), dur=60); x = claims(t)["exp"]; ok = bad = None; m = None
    time.sleep(max(0, x - time.time() - 3))
    while time.time() < x + 3:
        r = a.jwt(t, f"expiry-{i}")
        if r["code"] == 200: ok = r["exp_minus_now"]
        elif bad is None: bad, m = r["exp_minus_now"], r["why"]
        time.sleep(0.05)
    return {"i": i, "last_ok_exp_minus_now": ok, "first_reject_exp_minus_now": bad, "why": m}
with ThreadPoolExecutor(10) as p:
    for r in p.map(one, range(10)): print(json.dumps(r), flush=True)
