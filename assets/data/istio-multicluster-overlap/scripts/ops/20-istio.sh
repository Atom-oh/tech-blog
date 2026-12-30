#!/usr/bin/env bash
# Shared root CA, istiod (multi-primary, one network name per cluster) and the east-west gateways.
source "$(dirname "$0")/common.sh"
H="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/certs && cd ~/certs
make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" root-ca >/dev/null
make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" cluster1-cacerts cluster2-cacerts >/dev/null
for i in 1 2; do
  k="kubectl --context c$i"
  $k create namespace istio-system
  $k -n istio-system create secret generic cacerts \
    --from-file=cluster$i/ca-cert.pem --from-file=cluster$i/ca-key.pem \
    --from-file=cluster$i/root-cert.pem --from-file=cluster$i/cert-chain.pem
  $k label namespace istio-system topology.istio.io/network=network$i
  istioctl install --context "c$i" -y --set profile=minimal --set values.global.meshID=mesh1 \
    --set values.global.multiCluster.clusterName=cluster$i --set values.global.network=network$i \
    --set meshConfig.accessLogFile=/dev/stdout
  s1="S${i}_1" s2="S${i}_2" sg="SG_GW$i"
  "$H/eastwest.sh" network$i "$P-c$i-eastwest" "${!s1},${!s2}" "${!sg}" | istioctl install --context "c$i" -y -f -
  $k apply -n istio-system -f "$ISTIO_DIR/samples/multicluster/expose-services.yaml"
done
