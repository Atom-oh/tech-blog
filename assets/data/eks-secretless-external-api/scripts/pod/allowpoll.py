"""allowpoll.py <seconds>: call the API with one valid 3600 s JWT every 20 ms; print only when the decision changes."""
import json, sys, time
from common import *
a, t = Api(), mint(sts(), dur=3600); end = time.time() + float(sys.argv[1]); last = None; prev = None
while time.time() < end:
    r = a.jwt(t, "allow")
    if r["code"] != last: print(json.dumps({"t": r["t"], "code": r["code"], "why": r["why"], "previous_call_t": prev, "exp_minus_now": r["exp_minus_now"]}), flush=True); last = r["code"]
    prev = r["t"]; time.sleep(.02)
