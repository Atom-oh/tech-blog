#!/usr/bin/env bash
# Security groups of the east-west NLBs, created empty. 70-gateway-endpoint.sh adds their only ingress rule.
source "$(dirname "$0")/env.sh"
fresh SG_GW1 SG_GW2
bind
for i in 1 2; do
  v="V$i"
  save "SG_GW$i" "$(new_sg "${!v}" "$P-gw$i" "east-west NLB of cluster $i")"
done
