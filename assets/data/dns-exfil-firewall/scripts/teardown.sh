#!/usr/bin/env bash
# Remove our associations first, then delete only what this lab created and tagged, and look each thing up until it is really gone. Safe to run again.
. "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(now) $*" | tee -a "$L"; }
none(){ local l=$1 o i; shift; for i in $(seq 60); do o=$("$@" --output text 2>&1) && { [ -z "$o" ] || [ "$o" = None ]; } && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING"; fail=1; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 60); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND"; return; }; }; sleep 5; done; say "$l STILL PRESENT"; fail=1; }
ours(){ [ "$(r53r list-tags-for-resource --resource-arn "arn:aws:route53resolver:$AWS_REGION:$EXPECTED_ACCOUNT:$1" --query "Tags[?Key=='Project'].Value | [0]" --output text 2>/dev/null)" = "$TAG" ]; }
tagged(){ [ "$("$@" --output text 2>/dev/null)" = "$TAG" ]; }
# Also checks ordinary lookups while a server still exists (exit 4 if that check fails, as it does when run again). Any other failure: delete nothing.
[ -z "${CLOSED:-}" ] || "$HERE/detach.sh" | tee -a "$L" || [ $? = 4 ] || { say "detach not confirmed: nothing deleted"; exit 1; }
ids=$(aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -z "$ids" ] || aws ec2 terminate-instances --instance-ids $ids >/dev/null
for v in $(compgen -v RG_); do g=${!v}; ours "firewall-rule-group/$g" || continue
  r53r list-firewall-rules --firewall-rule-group-id "$g" --query 'FirewallRules[].[FirewallDomainListId,FirewallThreatProtectionId]' --output text | while read -r d t; do
    if [ "$d" != None ]; then r53r delete-firewall-rule --firewall-rule-group-id "$g" --firewall-domain-list-id "$d" >/dev/null; else r53r delete-firewall-rule --firewall-rule-group-id "$g" --firewall-threat-protection-id "$t" >/dev/null; fi; done
  r53r delete-firewall-rule-group --firewall-rule-group-id "$g" >/dev/null; gone "rule group $v" ResourceNotFound r53r get-firewall-rule-group --firewall-rule-group-id "$g"; done
for v in $(compgen -v DL_); do ours "firewall-domain-list/${!v}" || continue; r53r delete-firewall-domain-list --firewall-domain-list-id "${!v}" >/dev/null; gone "domain list $v" ResourceNotFound r53r get-firewall-domain-list --firewall-domain-list-id "${!v}"; done
if [ -n "${QLC:-}" ] && ours "resolver-query-log-config/$QLC"; then r53r delete-resolver-query-log-config --resolver-query-log-config-id "$QLC" >/dev/null; gone "query log config" ResourceNotFound r53r get-resolver-query-log-config --resolver-query-log-config-id "$QLC"; fi
if tagged aws logs list-tags-for-resource --resource-arn "arn:aws:logs:$AWS_REGION:$EXPECTED_ACCOUNT:log-group:/$P/dns" --query tags.Project; then aws logs delete-log-group --log-group-name "/$P/dns"; fi
none "log group" aws logs describe-log-groups --log-group-name-prefix "/$P/dns" --query 'logGroups[].logGroupName'
if [ -n "${ZONE_A:-}" ] && tagged aws route53 list-tags-for-resource --resource-type hostedzone --resource-id "${ZONE_A##*/}" --query "ResourceTagSet.Tags[?Key=='Project'].Value | [0]"; then
  for t in A TXT; do aws route53 list-resource-record-sets --hosted-zone-id "$ZONE_A" --query "ResourceRecordSets[?Type=='$t']" --output json | python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps({"Changes":[{"Action":"DELETE","ResourceRecordSet":x} for x in r]}) if r else "")' > "$WORKDIR/z.json"
    [ ! -s "$WORKDIR/z.json" ] || [ -z "$(tr -d '\n' < "$WORKDIR/z.json")" ] || aws route53 change-resource-record-sets --hosted-zone-id "$ZONE_A" --change-batch "file://$WORKDIR/z.json" >/dev/null; done; rm -f "$WORKDIR/z.json"
  aws route53 delete-hosted-zone --id "$ZONE_A" >/dev/null; gone "private zone" NoSuchHostedZone aws route53 get-hosted-zone --id "$ZONE_A"; fi
none "servers" aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId'
for g in $(aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId' --output text); do aws ec2 delete-security-group --group-id "$g" >/dev/null; done
none "security groups" aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'; none "volumes" aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
r=$P-dns-ec2
if tagged aws iam list-instance-profile-tags --instance-profile-name $r --query "Tags[?Key=='Project'].Value | [0]"; then aws iam remove-role-from-instance-profile --instance-profile-name $r --role-name $r; aws iam delete-instance-profile --instance-profile-name $r; fi
if tagged aws iam list-role-tags --role-name $r --query "Tags[?Key=='Project'].Value | [0]"; then
  for p in $(aws iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $r --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name $r --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $r --policy-name "$p"; done; aws iam delete-role --role-name $r; fi
gone "role" NoSuchEntity aws iam get-role --role-name $r; gone "instance profile" NoSuchEntity aws iam get-instance-profile --instance-profile-name $r
exit $fail
