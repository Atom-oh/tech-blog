#!/usr/bin/env python3
"""The "external API": knows only a public issuer URL. No AWS SDK, no AWS credentials.
JWT path    GET /v1/jwt   Authorization: Bearer <JWT-SVID>   (iss, aud, exp, signature, then sub allow-list)
one-time    GET /v1/once  same checks, and each jti is accepted once
API key     GET /v1/key   X-API-Key: <long-lived key>
admin       POST /admin   only from 127.0.0.1 (kubectl exec); changes the allow-list or the accepted key
Fixed policy: leeway 0 s, RS256/ES384 only, JWKS cached 600 s, refreshed early when a kid is unknown.
Tokens and keys are never logged; the log keeps jti, sub, aud, iat, exp and the decision."""
import hashlib, hmac, json, os, ssl, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import jwt

ISS, AUD, TTL = os.environ["ISSUER"], os.environ["AUDIENCE"], 600
S = {"allow": set(json.loads(os.environ["ALLOW"])), "keys": set()}
JW, SEEN, LOCK, LOG = {"t": 0, "keys": {}}, set(), threading.Lock(), open("/log/api.jsonl", "a", buffering=1)


def log(**k):
    with LOCK: LOG.write(json.dumps(k) + "\n")


def jwks(force=False):
    if force or time.time() - JW["t"] > TTL:
        t0 = time.time()
        d = json.load(urllib.request.urlopen(ISS + "/.well-known/openid-configuration", timeout=5))
        ks = json.load(urllib.request.urlopen(d["jwks_uri"], timeout=5))["keys"]
        JW.update(t=time.time(), keys={k["kid"]: jwt.PyJWK(k) for k in ks})
        log(ev="jwks_fetch", t=time.time(), ms=round((time.time() - t0) * 1000, 1), n=len(ks))
    return JW["keys"]


def check(tok, once):
    c = {}
    try:
        try: c = jwt.decode(tok, options={"verify_signature": False})
        except Exception: pass
        h = jwt.get_unverified_header(tok); kid = h.get("kid")
        if h.get("alg") not in ("RS256", "ES384"): raise jwt.InvalidAlgorithmError("alg " + str(h.get("alg")))
        k = jwks().get(kid) or jwks(True).get(kid)
        if not k: return 401, "UnknownKey", c
        c = jwt.decode(tok, k.key, algorithms=[k.algorithm_name], audience=AUD, issuer=ISS, leeway=0,
                       options={"require": ["exp", "iat", "aud", "iss", "sub", "jti"]})
    except Exception as e: return 401, type(e).__name__, c
    if c["sub"] not in S["allow"]: return 403, "SubjectNotAllowed", c
    if once:
        with LOCK:
            if c["jti"] in SEEN: return 401, "TokenReplayed", c
            SEEN.add(c["jti"])
    return 200, "ok", c


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"; wbufsize = -1; disable_nagle_algorithm = True   # one write per response
    def log_message(self, *a): pass
    def out(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); self.wfile.flush()
    def do_GET(self):
        if self.path == "/healthz": return self.out(200, {"ok": True})
        now, p0 = time.time(), time.perf_counter(); c = {}; label = self.headers.get("X-Label", "")
        if self.path == "/v1/key":
            d = hashlib.sha256(self.headers.get("X-API-Key", "").encode()).hexdigest()
            ok = any(hmac.compare_digest(d, k) for k in S["keys"]); code, why = (200, "ok") if ok else (401, "BadKey")
        elif self.path in ("/v1/jwt", "/v1/once"):
            code, why, c = check(self.headers.get("Authorization", "")[7:], self.path == "/v1/once")
        else: return self.out(404, {})
        us = round((time.perf_counter() - p0) * 1e6)
        r = dict(t=now, code=code, why=why, verify_us=us, exp_minus_now=round(c["exp"] - now, 3) if "exp" in c else None)
        log(ev="req", path=self.path, label=label, **r, **{k: c.get(k) for k in ("sub", "aud", "jti", "iat", "exp")})
        self.out(code, r)
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.client_address[0] != "127.0.0.1": return self.out(403, {})
        if "allow" in b: S["allow"] = set(b["allow"])
        if "key_sha256" in b: S["keys"] = set(b["key_sha256"])
        t = time.time(); log(ev="admin", t=t, changed=sorted(b)); self.out(200, {"t": t})


if __name__ == "__main__":
    jwks()
    s = ThreadingHTTPServer(("0.0.0.0", 8443), H); s.daemon_threads = True
    x = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); x.load_cert_chain("/tls/tls.crt", "/tls/tls.key")
    s.socket = x.wrap_socket(s.socket, server_side=True, do_handshake_on_connect=False); print("ready", flush=True); s.serve_forever()
