#!/usr/bin/env python3
"""Measurement D: verify a JWT-SVID with only the provider's public OIDC discovery/JWKS (no AWS API call).
Reads the token from stdin (never written to disk) and prints claims and checks only."""
import sys, json, time, urllib.request, jwt
ISS=sys.argv[1]; AUD=sys.argv[2]
tok=sys.stdin.read().strip()
t0=time.time()
disc=json.load(urllib.request.urlopen(ISS+"/.well-known/openid-configuration"))
jwks=json.load(urllib.request.urlopen(disc["jwks_uri"]))
t1=time.time()
kid=jwt.get_unverified_header(tok)["kid"]
key=next(k for k in jwks["keys"] if k["kid"]==kid)
pk=jwt.PyJWK(key)
t2=time.time()
claims=jwt.decode(tok, pk.key, algorithms=[key.get("alg","RS256")], audience=AUD, issuer=ISS)
t3=time.time()
res={"verified":True,"kid":kid,"jwks_keys":len(jwks["keys"]),"sub":claims["sub"],"aud":claims["aud"],"lifetime_s":claims["exp"]-claims["iat"],
     "fetch_discovery_jwks_ms":round((t1-t0)*1000,1),"local_verify_ms":round((t3-t2)*1000,2)}
# negative checks
try: jwt.decode(tok, pk.key, algorithms=[key.get("alg","RS256")], audience="https://other.example", issuer=ISS); res["wrong_aud"]="accepted"
except jwt.InvalidAudienceError as e: res["wrong_aud"]="rejected: "+type(e).__name__
h,p,s=tok.split('.'); bad=h+'.'+p+'.'+('A' if s[0]!='A' else 'B')+s[1:]
try: jwt.decode(bad, pk.key, algorithms=[key.get("alg","RS256")], audience=AUD, issuer=ISS); res["tampered_sig"]="accepted"
except jwt.InvalidSignatureError as e: res["tampered_sig"]="rejected: "+type(e).__name__
print(json.dumps(res))
