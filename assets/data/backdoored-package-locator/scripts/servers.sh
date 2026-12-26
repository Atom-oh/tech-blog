#!/usr/bin/env bash
# Launch the servers, without the test package except on S9. Usage: servers.sh            all nine
#                                                                or: servers.sh S5 S9     only these (to replace one that failed to boot)
. "$(dirname "$0")/env.sh"
ami(){ aws ec2 describe-images --owners "$1" --filters "Name=name,Values=$2" Name=state,Values=available --query 'sort_by(Images,&CreationDate)[-1].[ImageId,Name]' --output text; }
U=099720109477 D=136693071363; SSM_DEB=https://s3.$AWS_REGION.amazonaws.com/amazon-ssm-$AWS_REGION/latest/debian_arm64/amazon-ssm-agent.deb
launch(){ # launch <id> <owner> <image name> <user-data file> [none = no role]   S6 is one size larger: dnf needs more than 1 GiB while the account's own agents install themselves
  local id name; read -r id name < <(ami "$2" "$3"); echo "$1 $name" >> "$OUT/amis.txt"
  local prof=(--iam-instance-profile Name=$P-ec2); [ "${5:-}" != none ] || prof=()
  put "$1" "$(aws ec2 run-instances --image-id "$id" --instance-type "$( [ "$1" = S6 ] && echo t4g.small || echo t4g.micro)" --subnet-id "$SUBNET" --security-group-ids "$SG" --no-associate-public-ip-address "${prof[@]}" \
    --metadata-options HttpTokens=required --user-data "file://$4" --tag-specifications "ResourceType=instance,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-$1}]" "ResourceType=volume,Tags=[{Key=Project,Value=$TAG}]" --query 'Instances[0].InstanceId' --output text)"; }
UD=$WORKDIR/ud; mkdir -p "$UD"; cp "$HERE/host/protect.sh" "$UD/ubuntu"
{ cat "$HERE/host/protect.sh"; echo "cd /root && curl -fsSLO $SSM_DEB && dpkg -i amazon-ssm-agent.deb && systemctl enable --now amazon-ssm-agent"; } > "$UD/debian"
{ cat "$HERE/host/protect.sh"; echo "make_empty_deb(){ ("; sed 1,4d "$HERE/host/make-empty-deb.sh"; echo ") }"; sed '1d;s/"\$1"/2.3-50/' "$HERE/host/install-empty.sh"; echo 'echo "PKGFIND $(dpkg-query -W anacron) $(systemctl is-active amazon-ssm-agent)" > /dev/console'; } > "$UD/s9"
printf '#!/bin/bash\ntrue\n' > "$UD/al2023"
one(){ case $1 in
  S1|S2) launch $1 $U 'ubuntu/images/hvm-ssd-gp3/ubuntu-stonking-26.10-arm64-server-*' "$UD/ubuntu";;
  S3|S7|S8) launch $1 $U 'ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-arm64-server-*' "$UD/ubuntu";;
  S5) launch $1 $U 'ubuntu/images/hvm-ssd-gp3/ubuntu-resolute-26.04-arm64-server-*' "$UD/ubuntu";;
  S4) launch $1 $D 'debian-13-arm64-*' "$UD/debian";; S9) launch $1 $D 'debian-13-arm64-*' "$UD/s9" none;;
  S6) launch $1 amazon 'al2023-ami-2023.*-kernel-6.1-arm64' "$UD/al2023";; esac; }
[ $# -gt 0 ] || set -- S1 S2 S3 S4 S5 S6 S7 S8 S9
for s in "$@"; do one "$s"; done
for s in "$@"; do [ "$s" = S9 ] || { online "${!s}"; echo "$s online"; }; done   # S9 has no agent on purpose
