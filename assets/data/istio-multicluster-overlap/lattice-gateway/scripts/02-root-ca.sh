#!/usr/bin/env bash
# 공통 root CA 1개와 cluster별 intermediate CA를 만들어 cacerts로 넣는다. Istio 설치 전에 실행한다.
# 샘플용이다. 운영에서는 root key를 AWS Private CA나 HSM에 둔다.
set -euo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"   # [ops instance]
CA=$(dirname "$STATE")/ca; mkdir -p "$CA"; umask 077
if [ ! -f "$CA/root-key.pem" ]; then
  log "root CA 생성"
  openssl req -x509 -newkey rsa:4096 -nodes -sha256 -days 3650 -subj "/O=mesh-sample/CN=Root CA" \
    -addext "basicConstraints=critical,CA:true" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout "$CA/root-key.pem" -out "$CA/root-cert.pem" 2>/dev/null
fi
for c in $CLUSTERS; do
  D=$CA/$c; mkdir -p "$D"
  if [ ! -f "$D/ca-key.pem" ]; then
    log "$c: intermediate CA 생성"
    openssl req -newkey rsa:4096 -nodes -sha256 -subj "/O=mesh-sample/CN=Intermediate CA/L=$c" \
      -keyout "$D/ca-key.pem" -out "$D/ca.csr" 2>/dev/null
    openssl x509 -req -sha256 -days 730 -in "$D/ca.csr" -CA "$CA/root-cert.pem" -CAkey "$CA/root-key.pem" -CAcreateserial \
      -extfile <(printf 'basicConstraints=critical,CA:true,pathlen:0\nkeyUsage=critical,digitalSignature,keyCertSign,cRLSign\nsubjectAltName=DNS:istiod.istio-system.svc\n') \
      -out "$D/ca-cert.pem" 2>/dev/null
    cat "$D/ca-cert.pem" "$CA/root-cert.pem" > "$D/cert-chain.pem"
    cp "$CA/root-cert.pem" "$D/root-cert.pem"
  fi
  openssl verify -CAfile "$CA/root-cert.pem" "$D/ca-cert.pem"
  [ "${CA_ONLY:-}" = 1 ] && continue
  if k "$c" -n istio-system get deploy istiod >/dev/null 2>&1 && ! k "$c" -n istio-system get secret cacerts >/dev/null 2>&1; then
    echo "$c: Istio가 이미 다른 CA로 동작 중입니다. 운영 중인 CA 교체는 이 스크립트로 하지 마세요." >&2; exit 1
  fi
  k "$c" create namespace istio-system --dry-run=client -o yaml | k "$c" apply -f -
  k "$c" -n istio-system get secret cacerts >/dev/null 2>&1 ||
    k "$c" -n istio-system create secret generic cacerts --from-file="$D/ca-cert.pem" --from-file="$D/ca-key.pem" \
      --from-file="$D/root-cert.pem" --from-file="$D/cert-chain.pem"
done
