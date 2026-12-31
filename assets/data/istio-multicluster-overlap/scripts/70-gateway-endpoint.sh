#!/usr/bin/env bash
# Each east-west gateway NLB, reachable from the other VPC under the NLB's own DNS name.
# istiod resolves that name itself, so no Istio setting changes.
source "$(dirname "$0")/env.sh"
fresh RC_GW1 VPCE_GW1 RC_GW2 VPCE_GW2
bind
for i in 1 2; do
  save "NLB$i" "$(aws elbv2 describe-load-balancers --names "$P-c$i-eastwest" --query 'LoadBalancers[0].DNSName' --output text)"
done
allow_from_sg "$SG_GW1" 15443 "$SG_RGW1"   # each NLB accepts only the resource gateway in its own VPC
allow_from_sg "$SG_GW2" 15443 "$SG_RGW2"
allow_from_sg "$SG_EP1" 15443 "$CSG1"   # cluster 1 pods dial gateway 2 through the endpoint in VPC1
allow_from_sg "$SG_EP2" 15443 "$CSG2"
"$(dirname "$0")/expose.sh" "$P-gw1" "$RGW1" "$NLB1" 15443 "$V2" "$SG_EP2" "$S2_1" "$S2_2" RC_GW1 VPCE_GW1
"$(dirname "$0")/expose.sh" "$P-gw2" "$RGW2" "$NLB2" 15443 "$V1" "$SG_EP1" "$S1_1" "$S1_2" RC_GW2 VPCE_GW2
