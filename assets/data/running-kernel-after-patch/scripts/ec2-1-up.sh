#!/usr/bin/env bash
# Role, two security groups (servers accept 8080 only from the prober's group), and the prober instance.
. "$(dirname "$0")/env.sh"; network; put SUBNET "${SUBNETS[1]}"
sg(){ aws ec2 create-security-group --group-name "$P-$1" --description "$2" --vpc-id "$VPC" --tag-specifications $(tags $P-$1 security-group) --query GroupId --output text; }
put PSG "$(sg prober 'kernelpatch lab prober, no ingress')"; put SSG "$(sg server 'kernelpatch lab servers, 8080 from prober group')"
aws ec2 authorize-security-group-ingress --group-id "$SSG" --protocol tcp --port 8080 --source-group "$PSG" --query Return --output text
role $P-ec2 ec2.amazonaws.com AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name $P-ec2 --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2; sleep 12
put PROBER "$("$HERE/launch.sh" prober "al2023-ami-$FIXED_RELEASE.0-kernel-6.1-arm64" "$PSG")"
online "$PROBER"; echo prober online
