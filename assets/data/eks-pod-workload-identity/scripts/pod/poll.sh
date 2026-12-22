#!/bin/sh
# poll.sh <label> <seconds> <fresh|cached>
# fresh : every call starts a new AWS CLI process that asks the Pod Identity Agent for credentials
# cached: credentials are fetched once at start and reused (like a long-lived SDK client)
L=$1; S=$2; M=${3:-fresh}
if [ "$M" = cached ]; then
  eval "$(curl -s -H "Authorization: $(cat $AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE)" $AWS_CONTAINER_CREDENTIALS_FULL_URI | python3 -c 'import json,sys;d=json.load(sys.stdin);print("export AWS_ACCESS_KEY_ID=%s AWS_SECRET_ACCESS_KEY=%s AWS_SESSION_TOKEN=%s"%(d["AccessKeyId"],d["SecretAccessKey"],d["Token"]))')"
  unset AWS_CONTAINER_CREDENTIALS_FULL_URI AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE
fi
end=$(( $(date +%s) + S ))
while [ $(date +%s) -lt $end ]; do sh /tmp/probe.sh "$L:$M"; done
