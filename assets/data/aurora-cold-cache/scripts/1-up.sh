#!/usr/bin/env bash
# Creates, in this order: the automatic deletion (EventBridge Scheduler), network rules, one Aurora PostgreSQL cluster
# (writer + reader, same size, same AZ) and one load server per name in CLUSTERS. Everything carries the Project tag.
. "$(dirname "$0")/env.sh"
VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
[[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
SUBNETS=(); for n in $SUBNET_NAMES; do
  read -r id az pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" "Name=tag:Name,Values=$n" --query 'Subnets[0].[SubnetId,AvailabilityZone,MapPublicIpOnLaunch]' --output text)
  [[ $id == subnet-* && $pub == False ]] || { echo "subnet $n missing or public" >&2; exit 1; }
  SUBNETS+=("$id"); AZ=${AZ:-$az}; done
CIDR=$(aws ec2 describe-vpcs --vpc-ids "$VPC" --query 'Vpcs[0].CidrBlock' --output text)
S3PL=$(aws ec2 describe-managed-prefix-lists --filters "Name=prefix-list-name,Values=com.amazonaws.$AWS_REGION.s3" --query 'PrefixLists[0].PrefixListId' --output text)

# 1. Automatic deletion first. The schedules call the RDS API by name, so they can exist before the databases do.
aws iam create-role --role-name $P-reaper --tags "$T" --query Role.RoleName --output text --assume-role-policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"scheduler.amazonaws.com\"},\"Action\":\"sts:AssumeRole\",\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"$EXPECTED_ACCOUNT\"}}}]}"
aws iam put-role-policy --role-name $P-reaper --policy-name delete-lab-databases --policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"rds:DeleteDBInstance\",\"rds:DeleteDBCluster\"],\"Resource\":[\"arn:aws:rds:$AWS_REGION:$EXPECTED_ACCOUNT:db:$P-*\",\"arn:aws:rds:$AWS_REGION:$EXPECTED_ACCOUNT:cluster:$P-*\"]}]}"
sleep 10
REAPER=arn:aws:iam::$EXPECTED_ACCOUNT:role/$P-reaper
aws scheduler create-schedule-group --name $P --tags "$T" --query ScheduleGroupArn --output text
reap(){ # reap <name> <minutes from now> <api action> <json input>
  aws scheduler create-schedule --group-name $P --name "$1" --schedule-expression "at($(date -u -d "+$2 minutes" +%FT%T))" --flexible-time-window Mode=OFF --action-after-completion NONE \
    --target "$(python3 -c 'import json,sys;print(json.dumps({"Arn":"arn:aws:scheduler:::aws-sdk:rds:"+sys.argv[1],"RoleArn":sys.argv[2],"Input":sys.argv[3],"RetryPolicy":{"MaximumRetryAttempts":60,"MaximumEventAgeInSeconds":7200}}))' "$3" $REAPER "$4")" --query ScheduleArn --output text; }
for c in $CLUSTERS; do
  for i in 1 2; do reap $P-$c-$i $((HOURS*60)) deleteDBInstance "{\"DbInstanceIdentifier\":\"$P-$c-$i\",\"SkipFinalSnapshot\":true}"; done
  reap $P-$c $((HOURS*60+2)) deleteDBCluster "{\"DbClusterIdentifier\":\"$P-$c\",\"SkipFinalSnapshot\":true,\"DeleteAutomatedBackups\":true}"; done

# 2. Two security groups that refer to each other. No CIDR ingress anywhere.
sg(){ aws ec2 create-security-group --group-name "$1" --description "$2" --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{$T},{Key=Name,Value=$1}]" --query GroupId --output text; }
SG_LOAD=$(sg $P-load "load servers, no ingress"); SG_DB=$(sg $P-db "Aurora, only from the load servers"); put SG_LOAD "$SG_LOAD"; put SG_DB "$SG_DB"
for g in $SG_LOAD $SG_DB; do aws ec2 revoke-security-group-egress --group-id "$g" --ip-permissions 'IpProtocol=-1,IpRanges=[{CidrIp=0.0.0.0/0}]' --query Return --output text; done
aws ec2 authorize-security-group-ingress --group-id "$SG_DB" --protocol tcp --port 5432 --source-group "$SG_LOAD" --query Return --output text
aws ec2 authorize-security-group-egress --group-id "$SG_LOAD" --query Return --output text --ip-permissions "IpProtocol=tcp,FromPort=5432,ToPort=5432,UserIdGroupPairs=[{GroupId=$SG_DB}]" \
  "IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=$CIDR}],PrefixListIds=[{PrefixListId=$S3PL}]"

# 3. Bucket for the load generator binary and the result files.
BUCKET=$P-ccm-$(od -An -N5 -tx1 /dev/urandom | tr -d ' \n'); put BUCKET "$BUCKET"
aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration "LocationConstraint=$AWS_REGION" --query Location --output text
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{$T}]"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

# 4. Databases. RDS creates and keeps the master password; nobody reads it. lab.py uses it once, by ARN, through the Data API
# to create lab_app, and lab_app logs in with IAM authentication (no password at all).
aws rds create-db-subnet-group --db-subnet-group-name $P --db-subnet-group-description "$TAG" --subnet-ids "${SUBNETS[@]}" --tags "$T" --query DBSubnetGroup.DBSubnetGroupName --output text
for c in $CLUSTERS; do
  aws rds create-db-cluster-parameter-group --db-cluster-parameter-group-name $P-$c --db-parameter-group-family aurora-postgresql${ENGINE_VERSION%%.*} --description "$TAG" --tags "$T" --query DBClusterParameterGroup.DBClusterParameterGroupName --output text
  aws rds create-db-cluster --db-cluster-identifier $P-$c --engine aurora-postgresql --engine-version "$ENGINE_VERSION" --storage-type aurora-iopt1 --database-name lab \
    --master-username labadmin --manage-master-user-password --db-subnet-group-name $P --vpc-security-group-ids "$SG_DB" --db-cluster-parameter-group-name $P-$c \
    --enable-iam-database-authentication --enable-http-endpoint --storage-encrypted --backup-retention-period 1 --no-deletion-protection --tags "$T" --query DBCluster.Status --output text
  for i in 1 2; do   # its own parameter group, because lab.py empties a cache by changing shared_buffers for one restart
    aws rds create-db-parameter-group --db-parameter-group-name $P-$c-$i --db-parameter-group-family aurora-postgresql${ENGINE_VERSION%%.*} --description "$TAG" --tags "$T" --query DBParameterGroup.DBParameterGroupName --output text
    aws rds create-db-instance --db-instance-identifier $P-$c-$i --db-cluster-identifier $P-$c --engine aurora-postgresql --db-instance-class "$DB_CLASS" --availability-zone "$AZ" \
      --db-parameter-group-name $P-$c-$i --promotion-tier 0 --no-publicly-accessible --no-auto-minor-version-upgrade --tags "$T" --query DBInstance.DBInstanceStatus --output text; done
done

# 5. Load servers. No public IP, no key, Session Manager only. They power off and terminate by themselves.
aws iam create-role --role-name $P-load --tags "$T" --query Role.RoleName --output text --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name $P-load --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
DBUSERS=$(for c in $CLUSTERS; do aws rds describe-db-clusters --db-cluster-identifier $P-$c --query 'DBClusters[0].DbClusterResourceId' --output text; done | sed "s|.*|arn:aws:rds-db:$AWS_REGION:$EXPECTED_ACCOUNT:dbuser:&/lab_app|" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read().split()))')
aws iam put-role-policy --role-name $P-load --policy-name lab --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
  {\"Effect\":\"Allow\",\"Action\":\"rds-db:connect\",\"Resource\":$DBUSERS},{\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],\"Resource\":\"arn:aws:s3:::$BUCKET/*\"}]}"
aws iam create-instance-profile --instance-profile-name $P-load --tags "$T" --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-load --role-name $P-load; sleep 12
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
for c in $CLUSTERS; do
  id=$(aws ec2 run-instances --image-id "$AMI" --instance-type "$HOST_TYPE" --iam-instance-profile Name=$P-load --metadata-options HttpTokens=required \
    --network-interfaces "DeviceIndex=0,SubnetId=${SUBNETS[0]},Groups=$SG_LOAD,AssociatePublicIpAddress=false" --instance-initiated-shutdown-behavior terminate \
    --user-data "$(printf '#!/bin/bash\nshutdown -h +%d\n' $((HOURS*60)))" \
    --tag-specifications "ResourceType=instance,Tags=[{$T},{Key=Name,Value=$P-$c}]" "ResourceType=volume,Tags=[{$T}]" --query 'Instances[0].InstanceId' --output text)
  put "HOST_$c" "$id"; done
for c in $CLUSTERS; do for i in 1 2; do aws rds wait db-instance-available --db-instance-identifier $P-$c-$i & done; done; wait
say "ready: $CLUSTERS. Automatic deletion in $HOURS h"
