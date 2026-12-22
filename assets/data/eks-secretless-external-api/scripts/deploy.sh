#!/usr/bin/env bash
# Usage: source env.sh; bash deploy.sh   (API server reachable through the SSM port forward)
set -euo pipefail
ISS=$(jq -r .OutboundSigners.OidcIssuerUri out/provider.json)
sub(){ echo "spiffe://$TD/$1/$AWS_REGION/eks/$CLUSTER/ns/ep07/sa/$1"; }
ALLOW=$(for g in $GROUPS_; do sub ${g%%:*}; done | jq -Rnc '[inputs]'); echo "$ALLOW" > out/allow.json
for n in ep07 ep07-ext; do kubectl create ns $n; kubectl create configmap code -n $n --from-file=pod/; done
for g in $GROUPS_ $GUEST; do kubectl create sa ${g%%:*} -n ep07; done
D=$(mktemp -d -p "$TMPDIR"); trap 'rm -rf "$D"' EXIT
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 7 -subj "/CN=partner-api" -addext "subjectAltName=DNS:partner-api.ep07-ext.svc" -keyout $D/tls.key -out $D/ca.crt 2>/dev/null
kubectl create secret tls partner-api-tls -n ep07-ext --cert=$D/ca.crt --key=$D/tls.key
kubectl create configmap partner-api-ca -n ep07 --from-file=ca.crt=$D/ca.crt
printf 'ep07key_%s' "$(openssl rand -hex 24)" > $D/api-key
kubectl create secret generic partner-api-key -n ep07 --from-file=api-key=$D/api-key
sed -e "s|__ISSUER__|$ISS|" -e "s|__AUD__|$AUD|" -e "s|__ALLOW__|$ALLOW|" manifests/api.yaml | kubectl apply -f -
for g in $GROUPS_ $GUEST; do s=${g%%:*}; sed -e "s|__NAME__|$s-1|;s|__SA__|$s|;s|__AUD__|$AUD|" manifests/client.tmpl.yaml | kubectl apply -f -; done
kubectl wait --for=condition=Ready pod --all -n ep07-ext --timeout=180s; kubectl wait --for=condition=Ready pod --all -n ep07 --timeout=180s
H=$(sha256sum < $D/api-key | cut -d' ' -f1); bash admin.sh "{\"key_sha256\":[\"$H\"]}"
