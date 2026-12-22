# fetch JWT-SVID twice from the Pod Identity Agent socket; print only jti/iat/exp
for i in 1 2; do /tmp/spire-agent api fetch jwt -audience https://ep06.example.internal -socketPath /var/run/secrets/pods.eks.amazonaws.com/workloadidentity/agent.sock -output json 2>&1 | python3 -c '
import sys,json,base64,time
d=json.loads(sys.stdin.readline()); s=d[0]["svids"][0] if isinstance(d,list) else d["svids"][0]
t=s["svid"].split("."); c=json.loads(base64.urlsafe_b64decode(t[1]+"="*(-len(t[1])%4)))
print(json.dumps({"fetch":'$i',"now":int(time.time()),"sub":c["sub"],"jti":c["jti"],"iat":c["iat"],"exp":c["exp"],"lifetime_s":c["exp"]-c["iat"]}))'; sleep 3; done
