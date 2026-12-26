#!/usr/bin/env bash
# Security group without ingress, instance role, KMS key and private bucket for SBOM export, and private ECR repositories.
. "$(dirname "$0")/env.sh"; network; put SUBNET "${SUBNETS[1]}"; echo "free IPs before: $(free_ips "${SUBNETS[@]}")" | tee "$OUT/free-ips.txt"
SG=$(aws ec2 create-security-group --group-name $P-server --description 'pkgfind lab servers, no ingress' --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-server}]" --query GroupId --output text); put SG "$SG"
role $P-ec2 ec2.amazonaws.com AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name $P-ec2 --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2
COND="\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"$EXPECTED_ACCOUNT\"},\"ArnLike\":{\"aws:SourceArn\":\"arn:aws:inspector2:$AWS_REGION:$EXPECTED_ACCOUNT:report/*\"}}"
KEY=$(aws kms create-key --description "$P SBOM export" --tags TagKey=Project,TagValue=$TAG --query KeyMetadata.Arn --output text --policy "{\"Version\":\"2012-10-17\",\"Statement\":[
 {\"Effect\":\"Allow\",\"Principal\":{\"AWS\":\"arn:aws:iam::$EXPECTED_ACCOUNT:root\"},\"Action\":\"kms:*\",\"Resource\":\"*\"},
 {\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"inspector2.amazonaws.com\"},\"Action\":[\"kms:Decrypt\",\"kms:GenerateDataKey*\"],\"Resource\":\"*\",$COND}]}"); put KEY "$KEY"
aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint=$AWS_REGION --query Location --output text >/dev/null
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{Key=Project,Value=$TAG}]"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "{\"Version\":\"2012-10-17\",\"Statement\":[
 {\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"inspector2.amazonaws.com\"},\"Action\":[\"s3:PutObject\",\"s3:PutObjectAcl\",\"s3:AbortMultipartUpload\"],\"Resource\":\"arn:aws:s3:::$BUCKET/*\",$COND},
 {\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",\"Resource\":[\"arn:aws:s3:::$BUCKET\",\"arn:aws:s3:::$BUCKET/*\"],\"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"
for r in $REPOS; do aws ecr create-repository --repository-name $P/$r --tags Key=Project,Value=$TAG --query repository.repositoryName --output text; done
sleep 10   # IAM propagation
"$HERE/servers.sh"
