#!/usr/bin/env bash
# attach.sh <LOGONLY|DENYLIST|ALLOWLIST|TUNNEL|DGA|DICT>: attach the rule group(s) and the query log, and detach at once if ordinary lookups changed.
. "$(dirname "$0")/env.sh"; k=$1; H=$OUT/health.txt; mkdir -p "$OUT"
snap(){ on "$CLOSED" "$HERE/host/health.sh" ${CHECK_ALSO:-} | awk 'NF{sub(/answers=[1-9][0-9]*/,"answers=some"); print}'; }
[ "$k" = LOGONLY ] || goes_last "$PRIORITY" || exit 1
b=$(snap); { echo "== $(now) before $k"; echo "$b"; } >> "$H"
if [ "$(r53r list-resolver-query-log-config-associations --filters "Name=ResourceId,Values=$VPC" "Name=ResolverQueryLogConfigId,Values=$QLC" --query 'length(ResolverQueryLogConfigAssociations)')" = 0 ]; then
  r53r associate-resolver-query-log-config --resolver-query-log-config-id "$QLC" --resource-id "$VPC" --query ResolverQueryLogConfigAssociation.Status --output text; fi
until [ "$(r53r list-resolver-query-log-config-associations --filters "Name=ResourceId,Values=$VPC" "Name=ResolverQueryLogConfigId,Values=$QLC" --query 'ResolverQueryLogConfigAssociations[0].Status' --output text)" = ACTIVE ]; do sleep 3; done
trap 'echo "attach failed: detaching" >&2; "$HERE/detach.sh"' ERR
if [ "$k" != LOGONLY ]; then
  case $k in TUNNEL|DGA|DICT) gs="${k}_HIGH ${k}_MEDIUM ${k}_LOW";; *) gs=$k;; esac; ids=; p=$PRIORITY
  for x in $gs; do g=RG_$x; ids+=" $(r53r associate-firewall-rule-group --creator-request-id "$P-$x-$(date +%s)" --firewall-rule-group-id "${!g}" --vpc-id "$VPC" --priority "$p" --name "$P-$x" --mutation-protection DISABLED --tags "Key=Project,Value=$TAG" --query FirewallRuleGroupAssociation.Id --output text)"; p=$((p+1)); done
  for a in $ids; do until [ "$(r53r get-firewall-rule-group-association --firewall-rule-group-association-id "$a" --query FirewallRuleGroupAssociation.Status --output text)" = COMPLETE ]; do sleep 3; done; done; fi
sleep 20; n=$(snap); { echo "== $(now) attached $k"; echo "$n"; } >> "$H"
[ "$b" = "$n" ] || { diff <(echo "$b") <(echo "$n") || true; echo "ordinary lookups changed: detaching" >&2; "$HERE/detach.sh"; exit 1; }
echo "$(now) $k attached, ordinary lookups unchanged"
