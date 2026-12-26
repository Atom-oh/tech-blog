#!/usr/bin/env bash
# Create the rule groups. Nothing is attached to the VPC here. BLOCK rules match names under TEST_ZONE only; every DNS Firewall Advanced rule is ALERT.
. "$(dirname "$0")/env.sh"
[ "$TEST_ZONE" != "${TEST_ZONE#*.*.}" ] || { echo "TEST_ZONE must be a subdomain such as dnslab.example.com" >&2; exit 1; }
T=(--tags "Key=Project,Value=$TAG")
dl(){ local id; id=$(r53r create-firewall-domain-list --name "$P-$1" "${T[@]}" --query FirewallDomainList.Id --output text); r53r update-firewall-domains --firewall-domain-list-id "$id" --operation ADD --domains "${@:3}" --query Status --output text; put "$2" "$id"; }
rg(){ local id; id=$(r53r create-firewall-rule-group --name "$P-$1" "${T[@]}" --query FirewallRuleGroup.Id --output text); put "$2" "$id"; }
rule(){ r53r create-firewall-rule --query FirewallRule.Name --output text --firewall-rule-group-id "$@"; }
dl known DL_KNOWN "*.known.$TEST_ZONE"; dl approved DL_APPROVED "*.approved.$TEST_ZONE"; dl zone DL_ZONE "*.$TEST_ZONE"
for d in "$DL_KNOWN" "$DL_APPROVED" "$DL_ZONE"; do until [ "$(r53r get-firewall-domain-list --firewall-domain-list-id "$d" --query FirewallDomainList.Status --output text)" = COMPLETE ]; do sleep 2; done; done
rg denylist RG_DENYLIST;  rule "$RG_DENYLIST" --name block-known --priority 10 --action BLOCK --block-response NXDOMAIN --firewall-domain-list-id "$DL_KNOWN"
rg allowlist RG_ALLOWLIST; rule "$RG_ALLOWLIST" --name allow-approved --priority 10 --action ALLOW --firewall-domain-list-id "$DL_APPROVED"
                           rule "$RG_ALLOWLIST" --name block-rest-of-test-zone --priority 20 --action BLOCK --block-response NXDOMAIN --firewall-domain-list-id "$DL_ZONE"
# Same two rules, only the order differs. An ALERT match ends evaluation, so a BLOCK behind it is never reached.
rg order-alert RG_ORDER_ALERT; rule "$RG_ORDER_ALERT" --name alert-test-zone --priority 10 --action ALERT --firewall-domain-list-id "$DL_ZONE"
                               rule "$RG_ORDER_ALERT" --name block-known --priority 20 --action BLOCK --block-response NXDOMAIN --firewall-domain-list-id "$DL_KNOWN"
rg order-block RG_ORDER_BLOCK; rule "$RG_ORDER_BLOCK" --name block-known --priority 10 --action BLOCK --block-response NXDOMAIN --firewall-domain-list-id "$DL_KNOWN"
                               rule "$RG_ORDER_BLOCK" --name alert-test-zone --priority 20 --action ALERT --firewall-domain-list-id "$DL_ZONE"
# The query log names the protection type but not the confidence level, and evaluation stops at the first match. So every level gets its own
# rule group; attached in the order HIGH, MEDIUM, LOW, the group ID in the log tells at which level a lookup is first caught.
for k in TUNNEL:DNS_TUNNELING DGA:DGA DICT:DICTIONARY_DGA; do for c in HIGH MEDIUM LOW; do n=${k%%:*}_$c; l=${n,,}; rg "${l/_/-}" "RG_$n"
  g=RG_$n; rule "${!g}" --name "$c" --priority 10 --action ALERT --dns-threat-protection "${k##*:}" --confidence-threshold $c; done; done
aws logs create-log-group --log-group-name "/$P/dns" --tags Project=$TAG; aws logs put-retention-policy --log-group-name "/$P/dns" --retention-in-days 1
put QLC "$(r53r create-resolver-query-log-config --name $P-dns --destination-arn "arn:aws:logs:$AWS_REGION:$EXPECTED_ACCOUNT:log-group:/$P/dns" --creator-request-id "$P-$(date +%s)" "${T[@]}" --query ResolverQueryLogConfig.Id --output text)"
