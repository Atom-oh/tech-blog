#!/usr/bin/env bash
# change the external API's own state (allow-list or accepted key hash) from inside its Pod
kubectl exec -i -n ep07-ext partner-api -- python -c '
import sys,ssl,http.client
c=http.client.HTTPSConnection("127.0.0.1",8443,context=ssl._create_unverified_context());b=sys.stdin.read()
c.request("POST","/admin",body=b,headers={"Content-Type":"application/json"});print(c.getresponse().read().decode())' <<<"$1"
