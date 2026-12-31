#!/usr/bin/env bash
# expose.sh NAME RESOURCE_GATEWAY FQDN PORT CONSUMER_VPC ENDPOINT_SG SUBNET1 SUBNET2 STATE_RC STATE_VPCE
# The custom domain name equals the target FQDN, so clients in the consumer VPC keep using the original name.
source "$(dirname "$0")/env.sh"
name=$1 rgw=$2 fqdn=$3 port=$4 vpc=$5 sg=$6 s1=$7 s2=$8 rc_var=$9 ep_var=${10}
fresh "$rc_var" "$ep_var"
bind

save "$rc_var" "$(aws vpc-lattice create-resource-configuration --name "$name" --type SINGLE \
  --resource-gateway-identifier "$rgw" --protocol TCP --port-ranges "$port" \
  --resource-configuration-definition "{\"dnsResource\":{\"domainName\":\"$fqdn\",\"ipAddressType\":\"IPV4\"}}" \
  --custom-domain-name "$fqdn" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
rc=${!rc_var}
until [[ $(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$rc" --query status --output text) == ACTIVE ]]; do sleep 5; done
arn=$(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$rc" --query arn --output text)

# SPECIFIED_DOMAINS_ONLY: the domain is not "verified" (we do not own it), so it has to be listed here.
# Set it at creation; a single-resource endpoint does not apply later DNS option changes.
save "$ep_var" "$(aws ec2 create-vpc-endpoint --vpc-endpoint-type Resource --vpc-id "$vpc" \
  --subnet-ids "$s1" "$s2" --security-group-ids "$sg" --resource-configuration-arn "$arn" \
  --private-dns-enabled \
  --dns-options "{\"PrivateDnsPreference\":\"SPECIFIED_DOMAINS_ONLY\",\"PrivateDnsSpecifiedDomains\":[\"$fqdn\"]}" \
  --tag-specifications "$(tagspec vpc-endpoint "$name")" --query VpcEndpoint.VpcEndpointId --output text)"
ep=${!ep_var}
# Resource endpoints report "Available" (capital A), unlike interface endpoints, so compare case-insensitively.
until s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$ep" --query 'VpcEndpoints[0].State' --output text) && [[ ${s,,} == available ]]; do
  [[ ${s,,} == failed || ${s,,} == rejected ]] && { echo "endpoint $ep: $s"; exit 1; }; sleep 10
done
