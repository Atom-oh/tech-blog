#!/usr/bin/env bash
# Two servers without public IPs. CLOSED can only reach the VPC's own endpoints on 443; OPEN keeps the default outbound rule for comparison.
# One private hosted zone, to compare names answered inside the VPC with names that go out to your own public domain (PUBLIC_ZONE).
. "$(dirname "$0")/env.sh"; network; put VPC "$VPC"
CIDR=$(aws ec2 describe-vpcs --vpc-ids "$VPC" --query 'Vpcs[0].CidrBlock' --output text)
for s in closed open; do
  id=$(aws ec2 create-security-group --group-name $P-$s --description "DNS lab, no ingress" --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-$s}]" --query GroupId --output text)
  put "SG_${s^^}" "$id"; done
aws ec2 revoke-security-group-egress --group-id "$SG_CLOSED" --ip-permissions 'IpProtocol=-1,IpRanges=[{CidrIp=0.0.0.0/0}]' --query Return --output text
aws ec2 authorize-security-group-egress --group-id "$SG_CLOSED" --ip-permissions "IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=$CIDR}]" --query Return --output text
aws iam create-role --role-name $P-dns-ec2 --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name $P-dns-ec2 --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name $P-dns-ec2 --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-dns-ec2 --role-name $P-dns-ec2; sleep 12
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
for s in CLOSED OPEN; do sg=SG_$s
  id=$(aws ec2 run-instances --image-id "$AMI" --instance-type t4g.small --iam-instance-profile Name=$P-dns-ec2 --metadata-options HttpTokens=required \
    --network-interfaces "DeviceIndex=0,SubnetId=$SUBNET,Groups=${!sg},AssociatePublicIpAddress=false" \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-${s,,}}]" "ResourceType=volume,Tags=[{Key=Project,Value=$TAG}]" --query 'Instances[0].InstanceId' --output text)
  put "$s" "$id"; done
# TEST_ZONE answers everything with a documentation address, inside this VPC only.
zone(){ aws route53 create-hosted-zone --name "$1" --caller-reference "$P-$1-$(date +%s)" --vpc "VPCRegion=$AWS_REGION,VPCId=$VPC" --hosted-zone-config "Comment=$TAG,PrivateZone=true" --query HostedZone.Id --output text; }
put ZONE_A "$(zone "$TEST_ZONE")"
aws route53 change-tags-for-resource --resource-type hostedzone --resource-id "${ZONE_A##*/}" --add-tags Key=Project,Value=$TAG
aws route53 change-resource-record-sets --hosted-zone-id "$ZONE_A" --query ChangeInfo.Status --output text --change-batch "{\"Changes\":[
 {\"Action\":\"CREATE\",\"ResourceRecordSet\":{\"Name\":\"*.$TEST_ZONE\",\"Type\":\"A\",\"TTL\":5,\"ResourceRecords\":[{\"Value\":\"192.0.2.10\"}]}},
 {\"Action\":\"CREATE\",\"ResourceRecordSet\":{\"Name\":\"*.$TEST_ZONE\",\"Type\":\"TXT\",\"TTL\":5,\"ResourceRecords\":[{\"Value\":\"\\\"ok\\\"\"}]}}]}"
online "$CLOSED"; online "$OPEN"; echo "servers online"
