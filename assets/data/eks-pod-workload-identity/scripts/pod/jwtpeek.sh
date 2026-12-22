# get a JWT-SVID via STS and print header+claims only (never the token)
TOKEN=$(aws sts get-web-identity-token --token-type JWT_SVID --audience https://ep06.example.internal --signing-algorithm RS256 --duration-seconds ${DUR:-300} --query WebIdentityToken --output text 2>/tmp/jwt.err) || { echo "{\"pod\":\"$(cat /etc/hostname)\",\"error\":\"$(tr '\n"' '  ' </tmp/jwt.err | cut -c1-200)\"}"; exit 0; }
python3 - "$TOKEN" <<'PY'
import sys,json,base64,socket
t=sys.argv[1].split('.')
dec=lambda s: json.loads(base64.urlsafe_b64decode(s+'='*(-len(s)%4)))
h,c=dec(t[0]),dec(t[1])
print(json.dumps({"pod":open('/etc/hostname').read().strip(),"header":h,"claims":c,"lifetime_s":c["exp"]-c["iat"]}))
PY
