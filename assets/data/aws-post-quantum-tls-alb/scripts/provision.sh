#!/bin/bash
set -euo pipefail
export AWS_REGION=ap-northeast-2 AWS_PAGER=""
cd "$(dirname "$0")"; S=state.env; touch $S; . ./$S
put(){ echo "$1=$2" >> $S; export "$1=$2"; echo "$1 ok"; }
P=pqc-tls-post
T="Key=Project,Value=$P"
[ "$(aws sts get-caller-identity --query Account --output text)" = <ACCOUNT_ID> ]
VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=<VPC_NAME>" --query 'Vpcs[0].VpcId' --output text); [[ $VPC == vpc-* ]]
sub(){ aws ec2 describe-subnets --filters Name=vpc-id,Values=$VPC "Name=tag:Name,Values=<PRIVATE_SUBNET_NAME>$1" --query 'Subnets[0].SubnetId' --output text; }
S1=$(sub 1); S2=$(sub 2); [[ $S1 == subnet-* && $S2 == subnet-* ]]
put VPC $VPC; put S1 $S1; put S2 $S2
RND=$(openssl rand -hex 4); put BUCKET pqc-tls-lab-$RND
# --- security groups: SG references only
LABSG=$(aws ec2 create-security-group --group-name $P-lab --description "pqc tls lab host" --vpc-id $VPC --tag-specifications "ResourceType=security-group,Tags=[{$T}]" --query GroupId --output text); put LABSG $LABSG
ALBSG=$(aws ec2 create-security-group --group-name $P-alb --description "pqc tls lab internal alb" --vpc-id $VPC --tag-specifications "ResourceType=security-group,Tags=[{$T}]" --query GroupId --output text); put ALBSG $ALBSG
for p in 443 8443 9443; do aws ec2 authorize-security-group-ingress --group-id $ALBSG --protocol tcp --port $p --source-group $LABSG >/dev/null; done
for p in 10443 11443; do aws ec2 authorize-security-group-ingress --group-id $LABSG --protocol tcp --port $p --source-group $ALBSG >/dev/null; done
# --- bucket for connection logs
aws s3api create-bucket --bucket $BUCKET --create-bucket-configuration LocationConstraint=$AWS_REGION >/dev/null
aws s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-tagging --bucket $BUCKET --tagging "TagSet=[{$T}]"
aws s3api put-bucket-policy --bucket $BUCKET --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"logdelivery.elasticloadbalancing.amazonaws.com\"},\"Action\":\"s3:PutObject\",\"Resource\":\"arn:aws:s3:::$BUCKET/*\"}]}"
# --- role
echo '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' > trust.json
aws iam create-role --role-name $P-lab --assume-role-policy-document file://trust.json --tags $T >/dev/null
aws iam attach-role-policy --role-name $P-lab --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name $P-lab --policy-name lab --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"s3:ListAllMyBuckets\",\"kms:ListKeys\",\"kms:GenerateRandom\"],\"Resource\":\"*\"},{\"Effect\":\"Allow\",\"Action\":[\"s3:PutObject\",\"s3:GetObject\"],\"Resource\":\"arn:aws:s3:::$BUCKET/lab/*\"}]}"
aws iam create-instance-profile --instance-profile-name $P-lab --tags $T >/dev/null
aws iam add-role-to-instance-profile --instance-profile-name $P-lab --role-name $P-lab; put ROLE $P-lab
sleep 12
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
IID=$(aws ec2 run-instances --image-id $AMI --instance-type t4g.large --subnet-id $S1 --security-group-ids $LABSG --no-associate-public-ip-address --iam-instance-profile Name=$P-lab --metadata-options HttpTokens=required,HttpPutResponseHopLimit=2 --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":30,"VolumeType":"gp3","DeleteOnTermination":true}}]' --tag-specifications "ResourceType=instance,Tags=[{$T},{Key=Name,Value=$P-lab}]" "ResourceType=volume,Tags=[{$T}]" "ResourceType=network-interface,Tags=[{$T}]" --query 'Instances[0].InstanceId' --output text); put IID $IID
# --- self-signed cert -> ACM
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 30 -subj /CN=pqc-lab.internal -addext subjectAltName=DNS:pqc-lab.internal 2>/dev/null
CERT=$(aws acm import-certificate --certificate fileb://cert.pem --private-key fileb://key.pem --tags $T --query CertificateArn --output text); put CERT $CERT
# --- target groups (HTTPS to targets)
tg(){ aws elbv2 create-target-group --name $1 --protocol HTTPS --port $2 --vpc-id $VPC --target-type instance --health-check-protocol HTTPS --health-check-path /health --tags $T --query 'TargetGroups[0].TargetGroupArn' --output text; }
put TG_A_NEW $(tg pqc-a-new 10443); put TG_A_OLD $(tg pqc-a-old 11443); put TG_B_NEW $(tg pqc-b-new 10443)
# --- two internal ALBs
alb(){ aws elbv2 create-load-balancer --name $1 --scheme internal --type application --subnets $S1 $S2 --security-groups $ALBSG --tags $T --query 'LoadBalancers[0].LoadBalancerArn' --output text; }
put ALB_A $(alb pqc-lab-a); put ALB_B $(alb pqc-lab-b)
aws elbv2 describe-load-balancers --load-balancer-arns $ALB_A $ALB_B --query 'LoadBalancers[].[LoadBalancerName,Scheme]' --output text
for a in $ALB_A $ALB_B; do aws elbv2 modify-load-balancer-attributes --load-balancer-arn $a --attributes Key=connection_logs.s3.enabled,Value=true Key=connection_logs.s3.bucket,Value=$BUCKET Key=connection_logs.s3.prefix,Value=conn >/dev/null; done
