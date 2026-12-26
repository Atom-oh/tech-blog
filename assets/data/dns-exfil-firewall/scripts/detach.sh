#!/usr/bin/env bash
# detach.sh [keep-log]: remove OUR associations from the VPC and check ordinary lookups again. Existing associations are never touched.
. "$(dirname "$0")/env.sh"
ours(){ local g; for g in $(compgen -v RG_); do [ -z "${!g:-}" ] || r53r list-firewall-rule-group-associations --vpc-id "$VPC" --firewall-rule-group-id "${!g}" --query 'FirewallRuleGroupAssociations[].Id' --output text; done | xargs; }
for a in $(ours); do r53r disassociate-firewall-rule-group --firewall-rule-group-association-id "$a" --query FirewallRuleGroupAssociation.Status --output text; done
until [ -z "$(ours)" ]; do sleep 3; done; echo "$(now) no rule group of ours is attached"
logs(){ r53r list-resolver-query-log-config-associations --filters "Name=ResourceId,Values=$VPC" "Name=ResolverQueryLogConfigId,Values=$QLC" --query 'length(ResolverQueryLogConfigAssociations)'; }
if [ "${1:-}" != keep-log ] && [ -n "${QLC:-}" ]; then
  [ "$(logs)" = 0 ] || r53r disassociate-resolver-query-log-config --resolver-query-log-config-id "$QLC" --resource-id "$VPC" --query ResolverQueryLogConfigAssociation.Status --output text
  until [ "$(logs)" = 0 ]; do sleep 3; done; echo "$(now) query log detached"; fi
{ echo "== $(now) detached"; on "$CLOSED" "$HERE/host/health.sh" ${CHECK_ALSO:-} | awk 'NF{sub(/answers=[1-9][0-9]*/,"answers=some"); print}'; } | tee -a "$OUT/health.txt"
