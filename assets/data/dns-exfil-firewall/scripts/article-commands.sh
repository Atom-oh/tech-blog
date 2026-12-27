#!/usr/bin/env bash
# The commands printed in the article, run as written (variables filled in by env.sh), then undone. Run attach.sh LOGONLY first.
. "$(dirname "$0")/env.sh"; VPC_ID=$VPC
goes_last 9000 || exit 1
trap 'aws route53resolver disassociate-firewall-rule-group --firewall-rule-group-association-id "${A:-none}" >/dev/null 2>&1 || true' ERR
stop(){ echo "lookup failed, so the rule group may still be attached. Do not run this again (it would make a second group); run teardown.sh: $1" >&2; exit 1; }
echo "# 1. what is attached now"
aws route53resolver list-firewall-rule-group-associations --vpc-id "$VPC_ID" \
  --query 'length(FirewallRuleGroupAssociations)' --output text          # the article prints Name, Priority, Status; only the count is kept here (shared VPC)
echo "# 2. rule group with one tunneling rule, ALERT only"
G=$(aws route53resolver create-firewall-rule-group --name dns-tunnel-alert --tags "Key=Project,Value=$TAG" \
  --query FirewallRuleGroup.Id --output text); put RG_ARTICLE "$G"
T=$(aws route53resolver create-firewall-rule --firewall-rule-group-id "$G" \
  --name tunnel-low --priority 10 --action ALERT \
  --dns-threat-protection DNS_TUNNELING --confidence-threshold LOW --query FirewallRule.FirewallThreatProtectionId --output text); aws route53resolver list-firewall-rules --firewall-rule-group-id "$G" --query 'FirewallRules[].[Name,Action,ConfidenceThreshold]' --output text
echo "# 3. attach it after everything that is already there"
A=$(aws route53resolver associate-firewall-rule-group --firewall-rule-group-id "$G" \
  --vpc-id "$VPC_ID" --priority 9000 --name dns-tunnel-alert --query FirewallRuleGroupAssociation.Id --output text)
while s=$(aws route53resolver get-firewall-rule-group-association --firewall-rule-group-association-id "$A" --query FirewallRuleGroupAssociation.Status --output text) || stop "$A"; [ "$s" != COMPLETE ]; do sleep 3; done; echo COMPLETE; sleep 15
"$HERE/run.sh" demo-ARTICLE-1 "$HERE/../conditions.example.json" "$(date +%s)" >/dev/null
aws route53resolver disassociate-firewall-rule-group --firewall-rule-group-association-id "$A" --query FirewallRuleGroupAssociation.Status --output text
while o=$(aws route53resolver get-firewall-rule-group-association --firewall-rule-group-association-id "$A" 2>&1); do sleep 3; done   # only "not found" means detached
grep -q ResourceNotFound <<<"$o" || stop "$o"; echo "detached"
