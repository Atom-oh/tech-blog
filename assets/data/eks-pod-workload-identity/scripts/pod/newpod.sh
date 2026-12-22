# run inside a freshly created pod: what did it receive?
H=$(cat /etc/hostname)
tl=$(curl -s -m 5 -H "Authorization: $(cat $AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE)" $AWS_CONTAINER_CREDENTIALS_FULL_URI | python3 -c 'import json,sys
try: print(len(json.load(sys.stdin)["Token"]))
except Exception as e: print(-1)')
arn=$(aws sts get-caller-identity --query Arn --output text 2>&1 | tr '\n"' '  ' | cut -c1-120)
sub=$(aws sts get-web-identity-token --token-type JWT_SVID --audience https://ep06.example.internal --signing-algorithm RS256 --query WebIdentityToken --output text 2>&1 | python3 -c 'import sys,json,base64
t=sys.stdin.read().strip()
try:
  p=t.split(".")[1]; print(json.loads(base64.urlsafe_b64decode(p+"="*(-len(p)%4)))["sub"])
except Exception: print("ERR:"+t.replace(chr(34)," ")[:140])')
s3=$(aws s3api list-objects-v2 --bucket "$BUCKET" --max-keys 1 --query KeyCount --output text 2>&1 | grep -q AccessDenied && echo denied || echo ok_or_error)
sock=$( [ -S /var/run/secrets/pods.eks.amazonaws.com/workloadidentity/agent.sock ] && echo yes || echo no)
printf '{"pod":"%s","t":%s,"session_token_len":%s,"caller":"%s","jwt_sub":"%s","socket":"%s","s3":"%s"}\n' "$H" "$(date +%s.%N)" "$tl" "$arn" "$sub" "$sock" "$s3"
