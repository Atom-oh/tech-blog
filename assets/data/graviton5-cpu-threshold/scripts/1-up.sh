#!/usr/bin/env bash
# Private bucket, instance role, two security groups, and the test binary for both CPU types.
. "$(dirname "$0")/env.sh"; network
put BUCKET "$P-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint=$AWS_REGION >/dev/null
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{Key=Project,Value=$TAG}]"
for a in arm64:aarch64 amd64:x86_64; do (cd "$HERE/loadlab" && CGO_ENABLED=0 GOOS=linux GOARCH=${a%:*} go build -trimpath -ldflags='-s -w' -o "$WORKDIR/bin/${a#*:}/loadlab" .); done
aws s3 cp --recursive --quiet "$WORKDIR/bin" "s3://$BUCKET/bin"; aws s3 cp --quiet "$HERE/measure.py" "s3://$BUCKET/measure.py"
aws iam create-role --role-name $P --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name $P --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name $P --policy-name lab-bucket --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"s3:GetObject\",\"Resource\":[\"arn:aws:s3:::$BUCKET/bin/*\",\"arn:aws:s3:::$BUCKET/measure.py\"]},{\"Effect\":\"Allow\",\"Action\":\"s3:PutObject\",\"Resource\":\"arn:aws:s3:::$BUCKET/out/*\"}]}"
aws iam create-instance-profile --instance-profile-name $P --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P --role-name $P
sg(){ aws ec2 create-security-group --group-name "$P-$1" --description "$2" --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,$(tags "$P-$1")" --query GroupId --output text; }
put SG_GEN "$(sg generator 'load generators, no ingress')"; put SG_SRV "$(sg server 'servers under test, only from the generators')"
for port in 5432 8080; do aws ec2 authorize-security-group-ingress --group-id "$SG_SRV" --protocol tcp --port $port --source-group "$SG_GEN" >/dev/null; done
ami(){ aws ssm get-parameter --name "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-$1" --query Parameter.Value --output text; }
put AMI_ARM "$(ami arm64)"; put AMI_X86 "$(ami x86_64)"; aws ec2 describe-images --image-ids "$AMI_ARM" "$AMI_X86" --query 'Images[].[Name]' --output text | tee "$OUT/amis.txt"
put PASSWORD "$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"; sleep 12; echo ready
