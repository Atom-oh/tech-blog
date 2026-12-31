#!/usr/bin/env bash
# A private instance in VPC2 runs kubectl/istioctl: the operator host has no route into VPC2 (same CIDR as VPC1).
source "$(dirname "$0")/env.sh"
fresh SG_OPS OPS
# Checked before anything is created: only one address may reach the VPC1 API.
[[ -z ${OPERATOR_CIDR:-} || $OPERATOR_CIDR =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}/32$ ]] ||
  { log "OPERATOR_CIDR must be a single address (x.x.x.x/32)"; exit 1; }
bind

save SG_OPS "$(new_sg "$V2" "$P-ops" "ops instance, no ingress")"
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
sleep 10  # instance profile propagation
save OPS "$(aws ec2 run-instances --image-id "$AMI" --instance-type t4g.small --subnet-id "$S2_1" \
  --security-group-ids "$SG_OPS" --no-associate-public-ip-address --iam-instance-profile "Name=$P-ops" \
  --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true}' \
  --tag-specifications "$(tagspec instance "$P-ops")" "$(tagspec volume "$P-ops")" \
  --query 'Instances[0].InstanceId' --output text)"
aws ec2 wait instance-running --instance-ids "$OPS"
until [[ $(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$OPS" --query 'InstanceInformationList[0].PingStatus' --output text) == Online ]]; do sleep 10; done
# The instance talks to the VPC2 cluster API directly.
allow_from_sg "$CSG2" 443 "$SG_OPS"
# Operator host access to the VPC1 cluster API (only when the host has a route to VPC1).
if [[ -n ${OPERATOR_CIDR:-} ]]; then
  aws ec2 authorize-security-group-ingress --group-id "$CSG1" --protocol tcp --port 443 --cidr "$OPERATOR_CIDR" >/dev/null
fi
