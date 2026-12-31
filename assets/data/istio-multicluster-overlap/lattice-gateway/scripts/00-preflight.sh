#!/usr/bin/env bash
# [작업 host] 읽기 전용. 하나라도 어긋나면 exit 1. VPC는 만들지 않으며 못 찾으면 멈춘다.
set -euo pipefail; source "$(dirname "$0")/env.sh"
: "${CLIENT_VPC_NAME:?}" "${SERVER_VPC_NAME:?}" "${CLIENT_NAT_SUBNET_NAME:?}" "${SERVER_SUBNET_NAMES:?}"
CLIENT_SUBNET_CIDRS="${CLIENT_SUBNET_CIDRS:-10.0.3.0/24 10.0.4.0/24}"
CLIENT_SUBNET_AZS="${CLIENT_SUBNET_AZS:-${AWS_REGION}a ${AWS_REGION}b}"
failed=0; fail() { log "PRECONDITION: $*"; failed=1; }

V1=$(vpc_id "$CLIENT_VPC_NAME"); V2=$(vpc_id "$SERVER_VPC_NAME")
[[ $V1 == vpc-* && $V2 == vpc-* ]] || { log "VPC not found; stop (do not create one)"; exit 1; }
for v in "$V1" "$V2"; do
  log "VPC $(aws ec2 describe-vpcs --vpc-ids "$v" --query 'Vpcs[0].CidrBlock' --output text)"
  for attr in enableDnsSupport enableDnsHostnames; do
    on=$(aws ec2 describe-vpc-attribute --vpc-id "$v" --attribute "$attr" --query "${attr^}.Value" --output text)
    [[ ${on,,} == true ]] || fail "$attr is off in $v"
  done
  a=$(aws vpc-lattice list-service-network-vpc-associations --vpc-identifier "$v" --query 'items[].serviceNetworkName' --output text)
  [[ -z $a || $a == None ]] || fail "$v is already associated with a service network ($a)"
done
server_azs=""
for n in $SERVER_SUBNET_NAMES; do
  read -r cidr az free <<<"$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V2" "Name=tag:Name,Values=$n" \
    --query 'Subnets[0].[CidrBlock,AvailabilityZone,AvailableIpAddressCount]' --output text)"
  [[ $cidr != None && -n ${free:-} ]] || { fail "subnet $n not found"; continue; }
  log "$n $cidr $az free=$free"; server_azs="$server_azs $az"
  # 2 cluster x 2 node x (10 + 3 warm IP) 와 control plane ENI를 두 AZ에 나누면 AZ당 약 35개
  ((free >= 60)) || fail "$n has only $free free IPs (need 60)"
  # image pull과 SSM에 NAT 기본 경로가 필요하다
  sn=$(subnet_id "$V2" "$n")
  nat=$(aws ec2 describe-route-tables --filters "Name=association.subnet-id,Values=$sn" \
    --query "RouteTables[].Routes[?DestinationCidrBlock=='0.0.0.0/0'].NatGatewayId" --output text)
  [[ $nat == nat-* ]] || fail "$n has no NAT default route"
done
# EKS는 서로 다른 AZ의 subnet 2개가 필요하고, c01 API의 resource endpoint(server VPC)와 resource gateway(client VPC)는 AZ가 겹쳐야 한다
distinct() { tr ' ' '\n' <<<"$*" | grep . | sort -u | wc -l; }
(($(distinct "$server_azs") >= 2)) || fail "server subnets are not in two AZs (${server_azs# })"
(($(distinct "$CLIENT_SUBNET_AZS") >= 2)) || fail "CLIENT_SUBNET_AZS needs two different AZs ($CLIENT_SUBNET_AZS)"
shared=0; for az in $CLIENT_SUBNET_AZS; do [[ " $server_azs " == *" $az "* ]] && shared=1; done
((shared)) || fail "CLIENT_SUBNET_AZS ($CLIENT_SUBNET_AZS) shares no AZ with the server subnets (${server_azs# })"
NATSUB=$(subnet_id "$V1" "$CLIENT_NAT_SUBNET_NAME")
if [[ $NATSUB == subnet-* ]]; then
  # NAT gateway를 둘 subnet에는 IGW 경로가 있어야 한다. 연결이 없으면 main route table을 본다.
  rt=$(aws ec2 describe-route-tables --filters "Name=association.subnet-id,Values=$NATSUB" --query 'RouteTables[].RouteTableId' --output text)
  [[ $rt == rtb-* ]] || rt=$(aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$V1" Name=association.main,Values=true --query 'RouteTables[].RouteTableId' --output text)
  igw=$(aws ec2 describe-route-tables --route-table-ids "$rt" --query "RouteTables[].Routes[?DestinationCidrBlock=='0.0.0.0/0'].GatewayId" --output text)
  [[ $igw == igw-* ]] || fail "$CLIENT_NAT_SUBNET_NAME has no internet gateway route"
else
  fail "subnet $CLIENT_NAT_SUBNET_NAME not found"
fi
vpccidr=$(aws ec2 describe-vpcs --vpc-ids "$V1" --query "Vpcs[0].CidrBlockAssociationSet[?CidrBlockState.State=='associated'].CidrBlock" --output text)
python3 -c 'import ipaddress as ip,sys
lab,vpc=[[ip.ip_network(c) for c in a.split()] for a in sys.argv[1:]]
sys.exit(not all(any(x.subnet_of(y) for y in vpc) for x in lab))' "$CLIENT_SUBNET_CIDRS" "$vpccidr" ||
  fail "CLIENT_SUBNET_CIDRS ($CLIENT_SUBNET_CIDRS) is outside the client VPC ($vpccidr)"
used=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V1" --query 'Subnets[].CidrBlock' --output text)
python3 -c 'import ipaddress as ip,sys
lab,used=[[ip.ip_network(c) for c in a.split()] for a in sys.argv[1:]]
sys.exit(any(x.overlaps(y) for x in lab for y in used))' "$CLIENT_SUBNET_CIDRS" "$used" || fail "CLIENT_SUBNET_CIDRS overlaps a subnet"
log "EIP in use: $(aws ec2 describe-addresses --query 'length(Addresses)') / $(aws service-quotas get-service-quota --service-code ec2 --quota-code L-0263D0A3 --query Quota.Value)"

taken() { local what=$1 found; shift; found=$("$@") || { log "cannot list $what"; exit 1; }
  [[ -z $found || $found == None ]] || fail "$what already exists: $found"; }
taken "EKS cluster" aws eks list-clusters --query "clusters[?starts_with(@,'$P-')]" --output text
taken "IAM role" aws iam list-roles --query "Roles[?starts_with(RoleName,'$P-')].RoleName" --output text
taken "IAM policy" aws iam list-policies --scope Local --query "Policies[?starts_with(PolicyName,'$P-')].PolicyName" --output text
taken "instance profile" aws iam list-instance-profiles --query "InstanceProfiles[?starts_with(InstanceProfileName,'$P-')].InstanceProfileName" --output text
taken "service network" aws vpc-lattice list-service-networks --query "items[?name=='$SERVICE_NETWORK'].id" --output text

# 생성 전에 version이 실제로 있는지 확인한다
for u in "https://github.com/kubernetes-sigs/gateway-api/releases/download/$GATEWAY_API_VERSION/standard-install.yaml" \
  "https://github.com/argoproj/argo-rollouts/releases/download/$ROLLOUTS_VERSION/install.yaml" \
  "https://raw.githubusercontent.com/aws/aws-application-networking-k8s/$LATTICE_CONTROLLER_VERSION/files/controller-installation/recommended-inline-policy.json" \
  "https://raw.githubusercontent.com/aws/aws-application-networking-k8s/$LATTICE_CONTROLLER_VERSION/files/controller-installation/gatewayclass.yaml" \
  "https://raw.githubusercontent.com/istio/istio/$ISTIO_VERSION/samples/addons/prometheus.yaml" \
  "https://dl.k8s.io/release/$KUBECTL_VERSION/bin/linux/arm64/kubectl" "https://get.helm.sh/helm-$HELM_VERSION-linux-arm64.tar.gz" \
  "https://github.com/istio/istio/releases/download/$ISTIO_VERSION/istio-$ISTIO_VERSION-linux-arm64.tar.gz"; do
  curl -fsSLI -o /dev/null "$u" || fail "not found: $u"
done
helm show chart oci://public.ecr.aws/aws-application-networking-k8s/aws-gateway-controller-chart \
  --version "$LATTICE_CONTROLLER_VERSION" >/dev/null 2>&1 || fail "controller chart $LATTICE_CONTROLLER_VERSION not found"
((failed == 0)) || { log "preflight failed"; exit 1; }
log "preflight OK"
