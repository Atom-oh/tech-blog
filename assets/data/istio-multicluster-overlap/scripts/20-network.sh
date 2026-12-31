#!/usr/bin/env bash
# VPC2: one NAT gateway, two private lab subnets, one route table. Existing subnets and route tables are not touched.
source "$(dirname "$0")/env.sh"
fresh EIP NAT RTB2 S2_1 S2_2
bind

V1=$(vpc_id "$C1_VPC_NAME"); V2=$(vpc_id "$C2_VPC_NAME")
[[ $V1 != None && $V2 != None ]] || exit 1
save V1 "$V1"; save V2 "$V2"
i=1; for n in $C1_SUBNET_NAMES; do save "S1_$i" "$(subnet_id "$V1" "$n")"; i=$((i+1)); done

NATSUB=$(subnet_id "$V2" "$C2_NAT_SUBNET_NAME")
save EIP "$(aws ec2 allocate-address --domain vpc --tag-specifications "$(tagspec elastic-ip "$P-nat")" --query AllocationId --output text)"
save NAT "$(aws ec2 create-nat-gateway --subnet-id "$NATSUB" --allocation-id "$EIP" \
  --tag-specifications "$(tagspec natgateway "$P-nat")" --query NatGateway.NatGatewayId --output text)"
aws ec2 wait nat-gateway-available --nat-gateway-ids "$NAT"

read -ra CIDRS <<<"$C2_SUBNET_CIDRS"; read -ra AZS <<<"$C2_SUBNET_AZS"
save RTB2 "$(aws ec2 create-route-table --vpc-id "$V2" --tag-specifications "$(tagspec route-table "$P-private")" --query RouteTable.RouteTableId --output text)"
aws ec2 create-route --route-table-id "$RTB2" --destination-cidr-block 0.0.0.0/0 --nat-gateway-id "$NAT" >/dev/null
for i in 0 1; do
  save "S2_$((i+1))" "$(aws ec2 create-subnet --vpc-id "$V2" --cidr-block "${CIDRS[$i]}" --availability-zone "${AZS[$i]}" \
    --tag-specifications "$(tagspec subnet "$P-private-$((i+1))")" --query Subnet.SubnetId --output text)"
  v="S2_$((i+1))"; aws ec2 associate-route-table --route-table-id "$RTB2" --subnet-id "${!v}" >/dev/null
done
