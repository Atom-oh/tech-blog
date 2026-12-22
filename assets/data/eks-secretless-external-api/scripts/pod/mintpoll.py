"""mintpoll.py <seconds>: ask STS for a JWT-SVID every 0.5 s with a fresh session; print t and the outcome."""
import json, sys, time
from common import *
end = time.time() + float(sys.argv[1])
while time.time() < end:
    n = time.time()
    try: mint(sts()); e = None
    except Exception as x: e = err(x)
    print(json.dumps({"t0": n, "t1": time.time(), "ok": e is None, "err": e}), flush=True); time.sleep(max(0, .5 - (time.time() - n)))
