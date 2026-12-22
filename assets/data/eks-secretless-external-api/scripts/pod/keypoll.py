"""keypoll.py <seconds>: every 0.5 s call the API with the key from the mounted Secret file and from the env var."""
import json, os, sys, time, hashlib
from common import *
a = Api(); end = time.time() + float(sys.argv[1]); H = lambda k: hashlib.sha256(k.encode()).hexdigest()[:8]
while time.time() < end:
    for s in ("volume", "env"):
        try: k = open("/key/api-key").read().strip() if s == "volume" else os.environ["PARTNER_API_KEY"]
        except OSError as e: print(json.dumps({"t": time.time(), "src": s, "err": type(e).__name__}), flush=True); continue
        r = a.key(k, "rotate-" + s); print(json.dumps({"t": r["t"], "src": s, "code": r["code"], "key_id": H(k)}), flush=True)
    time.sleep(.5)
