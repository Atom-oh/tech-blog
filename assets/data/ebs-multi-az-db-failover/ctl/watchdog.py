"""Standby-side failure detector: 1s probe of the primary + witness quorum, then a one-shot take-over."""
import hashlib, hmac, json, os, secrets, socket, time, urllib.request
from pathlib import Path

from ctl import actions, controller as C
from ctl.events import emit
from ctl.health import db_ok

def _load(*paths):
    out = {}
    for p in paths:
        out.update(dict(l.strip().split("=", 1) for l in open(p) if "=" in l and not l.startswith("#")))
    return out


CFG = _load(os.environ.get("BENCH_CFG", "/etc/bench/watchdog.env"), "/etc/bench/db.env")
ENABLED = Path("/etc/bench/watchdog.enabled")
LOCK = Path("/run/bench-takeover.lock")
PORT = 3306 if CFG["ENGINE"] == "mysql" else 5432


def primary_ok() -> bool:
    return db_ok(CFG["ENGINE"], CFG["PRIMARY_IP"])


def witness_down() -> bool:
    """Signed, fresh 'primary down' only; anything else (unreachable, stale, forged, malformed) never votes down."""
    nonce = secrets.token_hex(16)  # challenge: a replayed response carries an old nonce
    try:
        with urllib.request.urlopen(f'{CFG["WITNESS_URL"]}?n={nonce}', timeout=0.5) as r:
            body, sig = r.read(), r.headers.get("X-Sig", "")
        if not hmac.compare_digest(sig, hmac.new(CFG["WITNESS_KEY"].encode(), body, hashlib.sha256).hexdigest()):
            return False
        st = json.loads(body)
        return st.get("nonce") == nonce and 0 <= time.time() - float(st["ts"]) <= 2.0 and st["primary_ok"] is False
    except Exception:
        return False


def main():
    fails = 0
    while True:
        t = time.monotonic()
        ok = primary_ok()
        fails = 0 if ok else fails + 1
        if not ok and ENABLED.exists():
            # WITNESS_REQUIRED=0 exists only for the false-positive scenario (G6).
            quorum = witness_down() if CFG.get("WITNESS_REQUIRED", "1") == "1" else True
            if C.should_fail_over(fails, quorum, int(CFG.get("THRESHOLD", "3"))):
                emit("detect", actor=CFG["ACTOR"], fails=fails)
                steps = actions.maz_steps(CFG) if CFG["ROLE"] == "m_standby" else actions.repl_steps(CFG)
                C.run_once(LOCK, steps, lambda name: emit(name, actor=CFG["ACTOR"]))
                ENABLED.unlink(missing_ok=True)
        time.sleep(max(0, 1 - (time.monotonic() - t)))


if __name__ == "__main__":
    main()
