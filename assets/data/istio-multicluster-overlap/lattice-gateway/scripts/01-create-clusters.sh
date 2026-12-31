#!/usr/bin/env bash
# [작업 host] 기존 VPC 두 개에 private EKS 3개, ops instance, c01 API용 resource endpoint를 만든다. 비용이 발생한다.
# VPC는 만들지 않는다. client VPC에는 NAT gateway와 private subnet 2개를 더한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"
: "${CLIENT_VPC_NAME:?}" "${SERVER_VPC_NAME:?}" "${CLIENT_NAT_SUBNET_NAME:?}" "${SERVER_SUBNET_NAMES:?}"
CLIENT_SUBNET_CIDRS="${CLIENT_SUBNET_CIDRS:-10.0.3.0/24 10.0.4.0/24}"
CLIENT_SUBNET_AZS="${CLIENT_SUBNET_AZS:-${AWS_REGION}a ${AWS_REGION}b}"
fresh MADE_CLUSTER_ROLE NAT SG_OPS OPS
bind

V1=$(vpc_id "$CLIENT_VPC_NAME"); V2=$(vpc_id "$SERVER_VPC_NAME")
[[ $V1 == vpc-* && $V2 == vpc-* ]] || { log "VPC not found; stop (do not create one)"; exit 1; }
save V1 "$V1"; save V2 "$V2"
save VPC_COUNT "$(aws ec2 describe-vpcs --query 'length(Vpcs)')"   # 97-check-guardrails.sh가 비교한다
i=1; for n in $SERVER_SUBNET_NAMES; do save "S2_$i" "$(subnet_id "$V2" "$n")"; i=$((i+1)); done
NATSUB=$(subnet_id "$V1" "$CLIENT_NAT_SUBNET_NAME")
[[ $NATSUB == subnet-* ]] || { log "NAT subnet not found"; exit 1; }
ACCT=$(aws sts get-caller-identity --query Account --output text)

# IAM
trust() { printf '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"%s"},"Action":[%s]}]}' "$1" "$2"; }
role() { # mark name service actions policy-arn...
  local key=$1 name=$2 svc=$3 act=$4; shift 4
  aws iam create-role --role-name "$name" --tags "Key=$TAG_KEY,Value=$TAG_VALUE" --assume-role-policy-document "$(trust "$svc" "$act")" >/dev/null
  save "MADE_$key" "$name"
  for p in "$@"; do aws iam attach-role-policy --role-name "$name" --policy-arn "$p"; done
}
M=arn:aws:iam::aws:policy
role CLUSTER_ROLE "$P-cluster-role" eks.amazonaws.com '"sts:AssumeRole"' $M/AmazonEKSClusterPolicy
role NODE_ROLE "$P-node-role" ec2.amazonaws.com '"sts:AssumeRole"' \
  $M/AmazonEKSWorkerNodePolicy $M/AmazonEKS_CNI_Policy $M/AmazonEC2ContainerRegistryReadOnly
role OPS_ROLE "$P-ops-role" ec2.amazonaws.com '"sts:AssumeRole"' $M/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name "$P-ops-role" --policy-name lab-read --policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"eks:DescribeCluster\",\"Resource\":\"arn:aws:eks:$AWS_REGION:$ACCT:cluster/$P-*\"},{\"Effect\":\"Allow\",\"Action\":[\"vpc-lattice:ListTargetGroups\",\"vpc-lattice:ListTargets\",\"vpc-lattice:ListTagsForResource\"],\"Resource\":\"*\"}]}"
aws iam create-instance-profile --instance-profile-name "$P-ops" >/dev/null
save MADE_PROFILE "$P-ops"
aws iam add-role-to-instance-profile --instance-profile-name "$P-ops" --role-name "$P-ops-role"

# Client VPC: NAT gateway, private subnet 2개, route table
save EIP "$(aws ec2 allocate-address --domain vpc --tag-specifications "$(tagspec elastic-ip "$P-nat")" --query AllocationId --output text)"
save NAT "$(aws ec2 create-nat-gateway --subnet-id "$NATSUB" --allocation-id "$EIP" \
  --tag-specifications "$(tagspec natgateway "$P-nat")" --query NatGateway.NatGatewayId --output text)"
aws ec2 wait nat-gateway-available --nat-gateway-ids "$NAT"
read -ra CIDRS <<<"$CLIENT_SUBNET_CIDRS"; read -ra AZS <<<"$CLIENT_SUBNET_AZS"
save RTB1 "$(aws ec2 create-route-table --vpc-id "$V1" --tag-specifications "$(tagspec route-table "$P-private")" --query RouteTable.RouteTableId --output text)"
aws ec2 create-route --route-table-id "$RTB1" --destination-cidr-block 0.0.0.0/0 --nat-gateway-id "$NAT" >/dev/null
for i in 0 1; do
  save "S1_$((i+1))" "$(aws ec2 create-subnet --vpc-id "$V1" --cidr-block "${CIDRS[$i]}" --availability-zone "${AZS[$i]}" \
    --tag-specifications "$(tagspec subnet "$P-private-$((i+1))")" --query Subnet.SubnetId --output text)"
  v="S1_$((i+1))"; aws ec2 associate-route-table --route-table-id "$RTB1" --subnet-id "${!v}" >/dev/null
done

# EKS: public endpoint는 처음부터 끈다
role_arn() { echo "arn:aws:iam::$ACCT:role/$1"; }
subnets_of() { if [[ $1 == c01 ]]; then echo "$S1_1 $S1_2"; else echo "$S2_1 $S2_2"; fi; }
for c in $CLUSTERS; do
  read -r s1 s2 <<<"$(subnets_of "$c")"
  aws eks create-cluster --name "$(eks_name "$c")" --kubernetes-version "$K8S_VERSION" --role-arn "$(role_arn "$P-cluster-role")" \
    --resources-vpc-config "subnetIds=$s1,$s2,endpointPublicAccess=false,endpointPrivateAccess=true" \
    --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true \
    --upgrade-policy supportType=STANDARD --tags "$TAG_KEY=$TAG_VALUE" >/dev/null
  save "MADE_${c^^}" "$(eks_name "$c")"
done
for c in $CLUSTERS; do aws eks wait cluster-active --name "$(eks_name "$c")"; done
for c in $CLUSTERS; do
  n=$(eks_name "$c"); read -r s1 s2 <<<"$(subnets_of "$c")"
  # IP를 적게 잡는다: node당 warm IP 3, 최소 10
  aws eks create-addon --cluster-name "$n" --addon-name vpc-cni \
    --configuration-values '{"env":{"WARM_IP_TARGET":"3","MINIMUM_IP_TARGET":"10"}}' >/dev/null
  aws eks create-addon --cluster-name "$n" --addon-name kube-proxy >/dev/null
  aws eks create-addon --cluster-name "$n" --addon-name eks-pod-identity-agent >/dev/null
  aws eks create-nodegroup --cluster-name "$n" --nodegroup-name ng --node-role "$(role_arn "$P-node-role")" \
    --subnets "$s1" "$s2" --instance-types "$NODE_TYPE" --ami-type AL2023_ARM_64_STANDARD \
    --scaling-config minSize=2,maxSize=2,desiredSize=2 --tags "$TAG_KEY=$TAG_VALUE" >/dev/null
  aws eks create-access-entry --cluster-name "$n" --principal-arn "$(role_arn "$P-ops-role")" >/dev/null
  aws eks associate-access-policy --cluster-name "$n" --principal-arn "$(role_arn "$P-ops-role")" \
    --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy --access-scope type=cluster >/dev/null
done
for c in $CLUSTERS; do
  n=$(eks_name "$c")
  aws eks wait nodegroup-active --cluster-name "$n" --nodegroup-name ng
  aws eks create-addon --cluster-name "$n" --addon-name coredns >/dev/null
  read -r ep sg <<<"$(aws eks describe-cluster --name "$n" --query 'cluster.[endpoint,resourcesVpcConfig.clusterSecurityGroupId]' --output text)"
  save "EP_${c}" "${ep#https://}"; save "CSG_${c}" "$sg"
done

# ops instance (server VPC, public IP 없음, ingress 없음)
save SG_OPS "$(new_sg "$V2" "$P-ops" "ops instance, no ingress")"
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
sleep 10  # instance profile 전파
save OPS "$(aws ec2 run-instances --image-id "$AMI" --instance-type t4g.small --subnet-id "$S2_1" \
  --security-group-ids "$SG_OPS" --no-associate-public-ip-address --iam-instance-profile "Name=$P-ops" \
  --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true}' \
  --tag-specifications "$(tagspec instance "$P-ops")" "$(tagspec volume "$P-ops")" --query 'Instances[0].InstanceId' --output text)"
aws ec2 wait instance-running --instance-ids "$OPS"
ping() { aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$OPS" --query 'InstanceInformationList[0].PingStatus' --output text; }
for _ in $(seq 60); do [[ $(ping) == Online ]] && break; sleep 10; done
[[ $(ping) == Online ]] || { log "ops instance is not online in SSM"; exit 1; }
allow OPS_C02 "$CSG_c02" 443 "$SG_OPS"; allow OPS_C03 "$CSG_c03" 443 "$SG_OPS"

# c01 API: client VPC의 resource gateway -> server VPC의 resource endpoint (원래 DNS 이름 그대로)
save SG_RGW "$(new_sg "$V1" "$P-rgw" "resource gateway for the c01 API")"
save SG_EP "$(new_sg "$V2" "$P-ep" "resource endpoint for the c01 API")"
allow RGW_C01 "$CSG_c01" 443 "$SG_RGW"; allow OPS_EP "$SG_EP" 443 "$SG_OPS"
save RGW "$(aws vpc-lattice create-resource-gateway --name "$P-rgw" --vpc-identifier "$V1" --subnet-ids "$S1_1" "$S1_2" \
  --security-group-ids "$SG_RGW" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
until [[ $(aws vpc-lattice get-resource-gateway --resource-gateway-identifier "$RGW" --query status --output text) == ACTIVE ]]; do sleep 5; done
save RC "$(aws vpc-lattice create-resource-configuration --name "$P-api" --type SINGLE --resource-gateway-identifier "$RGW" \
  --protocol TCP --port-ranges 443 --resource-configuration-definition "{\"dnsResource\":{\"domainName\":\"$EP_c01\",\"ipAddressType\":\"IPV4\"}}" \
  --custom-domain-name "$EP_c01" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
until [[ $(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$RC" --query status --output text) == ACTIVE ]]; do sleep 5; done
save VPCE "$(aws ec2 create-vpc-endpoint --vpc-endpoint-type Resource --vpc-id "$V2" --subnet-ids "$S2_1" "$S2_2" --security-group-ids "$SG_EP" \
  --resource-configuration-arn "$(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$RC" --query arn --output text)" \
  --private-dns-enabled --dns-options "{\"PrivateDnsPreference\":\"SPECIFIED_DOMAINS_ONLY\",\"PrivateDnsSpecifiedDomains\":[\"$EP_c01\"]}" \
  --tag-specifications "$(tagspec vpc-endpoint "$P-api")" --query VpcEndpoint.VpcEndpointId --output text)"
until s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$VPCE" --query 'VpcEndpoints[0].State' --output text) && [[ ${s,,} == available ]]; do
  [[ ${s,,} == failed || ${s,,} == rejected ]] && { log "endpoint $s"; exit 1; }; sleep 10
done
log "created"
