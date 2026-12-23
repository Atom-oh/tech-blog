#!/usr/bin/env bash
# Client instance, two security groups (servers accept SSH only from the client's group), and the lab keys.
. "$(dirname "$0")/env.sh"
V=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text); [[ $V =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
read -r N PUB < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V" "Name=tag:Name,Values=$SUBNET_NAME" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
[[ $N == subnet-* && $PUB == False ]] || { echo "need one private subnet" >&2; exit 1; }; put SUBNET "$N"
sg(){ local NAME=$P-$1; aws ec2 create-security-group --group-name "$NAME" --description "$2" --vpc-id "$V" --tag-specifications $(tags security-group) --query GroupId --output text; }
put CSG "$(sg client 'pqssh lab client, no ingress')"; put SSG "$(sg server 'pqssh lab servers, ssh from client group')"
for p in 22 2222; do aws ec2 authorize-security-group-ingress --group-id "$SSG" --protocol tcp --port $p --source-group "$CSG" --query Return --output text; done
aws iam create-role --role-name $P-client --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name $P-client --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name $P-client --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-client --role-name $P-client; sleep 12
read -r UB UBN < <(newest 099720109477 'ubuntu/images-testing/hvm-ssd-gp3/ubuntu-tenacious-daily-arm64-server-*')
read -r FC FCN < <(newest 125523088429 'Fedora-Cloud-Base-AmazonEC2.aarch64-45-*')
read -r AL ALN < <(newest amazon 'al2023-ami-2023.*-kernel-6.12-arm64')
put UB "$UB"; put FC "$FC"; put AL "$AL"; printf '%s\n' "$UBN" "$FCN" "$ALN" | tee "$OUT/images.txt"
put CLIENT "$(launch client "$UB" - --security-group-ids "$CSG" --iam-instance-profile Name=$P-client)"
until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$CLIENT" --query 'InstanceInformationList[0].PingStatus' --output text)" = Online ]; do sleep 5; done
# Ship the client tools, then create the keys ON the client. Only public keys ever leave it.
J=$WORKDIR/job.sh; { echo 'mkdir -p /opt/pqssh/keys /opt/pqssh/out; chmod 700 /opt/pqssh/keys; cd /opt/pqssh'; echo "echo $(tar -C "$HERE" -czf - client remote | base64 -w0) | base64 -d | tar xzf -"; cat <<'R'
cd keys; for r in kp eic ud rc dir; do for t in ed:ed25519 pq:mldsa44-ed25519; do k=${t%:*}_$r; [ -f $k ] || ssh-keygen -q -t ${t#*:} -N '' -C "lab-$k" -f $k; done; done
. /etc/os-release; echo "$PRETTY_NAME $VERSION_CODENAME"; ssh -V 2>&1; dpkg-query -W openssh-client
for f in *.pub; do echo "PUB $f $(cat $f)"; done
R
} > "$J"; client "$J" | tee "$WORKDIR/keys.txt" | grep -v ^PUB | tee "$OUT/client-version.txt"
grep ^PUB "$WORKDIR/keys.txt" | while read -r _ f k; do echo "$k" > "$WORKDIR/pub/$f"; done; ls "$WORKDIR/pub" | wc -l
