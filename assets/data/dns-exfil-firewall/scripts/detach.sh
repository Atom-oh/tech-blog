#!/usr/bin/env bash
# detach.sh [keep-log]: remove OUR associations from the VPC and check ordinary lookups again. Existing associations are never touched.
# A failed lookup does not mean "nothing attached": it stops the script. Exit 4: everything is detached, but the last check of ordinary lookups could not run (the server is gone, for example).
. "$(dirname "$0")/env.sh"
ours(){ local g; for g in $(compgen -v RG_); do [ -z "${!g:-}" ] || r53r list-firewall-rule-group-associations --vpc-id "$VPC" --firewall-rule-group-id "${!g}" --query 'FirewallRuleGroupAssociations[].Id' --output text || exit 1; done | xargs; }
stop(){ echo "$(now) lookup failed: stopped, so something may still be attached" >&2; exit 1; }
ids=$(ours) || stop; for a in $ids; do r53r disassociate-firewall-rule-group --firewall-rule-group-association-id "$a" --query FirewallRuleGroupAssociation.Status --output text; done
while ids=$(ours) || stop; [ -n "$ids" ]; do sleep 3; done; echo "$(now) no rule group of ours is attached"
logs(){ r53r list-resolver-query-log-config-associations --filters "Name=ResourceId,Values=$VPC" "Name=ResolverQueryLogConfigId,Values=$QLC" --query 'length(ResolverQueryLogConfigAssociations)'; }
if [ "${1:-}" != keep-log ] && [ -n "${QLC:-}" ]; then
  n=$(logs) || stop; [ "$n" = 0 ] || r53r disassociate-resolver-query-log-config --resolver-query-log-config-id "$QLC" --resource-id "$VPC" --query ResolverQueryLogConfigAssociation.Status --output text
  while n=$(logs) || stop; [ "$n" != 0 ]; do sleep 3; done; echo "$(now) query log detached"; fi
{ echo "== $(now) detached"; on "$CLOSED" "$HERE/host/health.sh" ${CHECK_ALSO:-} | awk 'NF{sub(/answers=[1-9][0-9]*/,"answers=some"); print}'; } | tee -a "$OUT/health.txt" || { echo "detached, but ordinary lookups could not be checked" >&2; exit 4; }
