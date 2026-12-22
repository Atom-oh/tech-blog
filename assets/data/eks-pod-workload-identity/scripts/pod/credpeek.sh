# prints the shape of the Pod Identity Agent credential response without secret values
curl -s -H "Authorization: $(cat $AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE)" $AWS_CONTAINER_CREDENTIALS_FULL_URI | python3 -c '
import json,sys,datetime
d=json.load(sys.stdin)
red={k:(v if k in ("Expiration","AccountId") else ("<redacted len=%d>"%len(v) if isinstance(v,str) else v)) for k,v in d.items()}
print(json.dumps(red))
exp=datetime.datetime.fromisoformat(d["Expiration"].replace("Z","+00:00")); now=datetime.datetime.now(datetime.timezone.utc)
print("seconds_to_expiry", int((exp-now).total_seconds()))'
