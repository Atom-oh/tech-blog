#!/usr/bin/env bash
# launch.sh <name> <AMI name> <security group>   prints the instance ID. Private subnet, no public IP, IMDSv2 only.
. "$(dirname "$0")/env.sh"
ami=$(aws ec2 describe-images --owners amazon --filters "Name=name,Values=$2" --query 'Images[0].ImageId' --output text); [[ $ami == ami-* ]] || { echo "AMI $2 not found" >&2; exit 1; }
ud=$(mktemp "$WORKDIR/ud.XXXX"); { echo '#!/bin/bash'; echo "cat > /opt/app.py <<'PY'"; cat "$HERE/host/app.py"; echo PY
  printf '%s\n' "cat > /etc/systemd/system/lab-app.service <<'U'" [Unit] After=network-online.target Wants=network-online.target [Service] 'ExecStart=/usr/bin/python3 /opt/app.py' Restart=always DynamicUser=yes [Install] WantedBy=multi-user.target U
  echo 'systemctl daemon-reload; systemctl enable --now lab-app'; } > "$ud"
aws ec2 run-instances --image-id "$ami" --instance-type t4g.small --subnet-id "$SUBNET" --no-associate-public-ip-address --security-group-ids "$3" \
  --iam-instance-profile Name=$P-ec2 --metadata-options HttpTokens=required,HttpPutResponseHopLimit=1 --user-data "file://$ud" \
  --tag-specifications $(tags $P-$1 instance volume network-interface) --query 'Instances[0].InstanceId' --output text
rm -f "$ud"
