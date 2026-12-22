import base64, http.client, json, os, ssl, time, boto3
from spiffe import WorkloadApiClient
AUD = os.environ["AUDIENCE"]; HOST = "partner-api.ep07-ext.svc"; IP = os.environ.get("API_IP", HOST); CTX = ssl.create_default_context(cafile="/ca/ca.crt")

def claims(t): p = t.split(".")[1]; return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
def sts(): return boto3.session.Session(region_name=os.environ["AWS_REGION"]).client("sts")   # new session: asks the Pod Identity Agent again; boto3 itself ignores AWS_REGION
def mint(c, aud=AUD, dur=300, alg="RS256"):
    return c.get_web_identity_token(TokenType="JWT_SVID", Audience=[aud], SigningAlgorithm=alg, DurationSeconds=dur)["WebIdentityToken"]
_w = None
def sock(aud=AUD):
    global _w
    if _w is None: _w = WorkloadApiClient()
    return _w.fetch_jwt_svid(audience={aud}).token

def conn():                                             # API_IP: latency-only second instance, same certificate name
    c = http.client.HTTPSConnection(IP, 8443, context=CTX, timeout=5)
    if IP != HOST: raw = CTX.wrap_socket; c._context = type("C", (), {"wrap_socket": lambda _, k, server_hostname: raw(k, server_hostname=HOST)})()
    return c

class Api:
    def __init__(s): s.c = None
    def get(s, path, hdr, label=""):
        for a in (0, 1):
            try:
                if s.c is None: s.c = conn(); s.c.connect()
                s.c.request("GET", path, headers={**hdr, "X-Label": label}); r = s.c.getresponse(); return json.loads(r.read())
            except (http.client.HTTPException, OSError):
                s.c = None
                if a: raise
    def jwt(s, t, label="", path="/v1/jwt"): return s.get(path, {"Authorization": "Bearer " + t}, label)
    def key(s, k, label=""): return s.get("/v1/key", {"X-API-Key": k}, label)

def err(e): return (getattr(e, "response", {}) or {}).get("Error", {}).get("Code") or (type(e).__name__ + ": " + str(e)[:160])
