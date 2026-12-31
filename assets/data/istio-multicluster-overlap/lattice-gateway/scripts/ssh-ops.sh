#!/usr/bin/env bash
# [작업 host] SSM을 통한 ssh. inbound SG rule이 없고 명령은 SSM 기록에 남지 않는다.
#   ./ssh-ops.sh run 'command'      ./ssh-ops.sh push local remote      ./ssh-ops.sh pull remote local
set -euo pipefail; source "$(dirname "$0")/env.sh"
KEY="$(dirname "$STATE")/ops_key"
[[ -f $KEY ]] || ssh-keygen -q -t ed25519 -N '' -f "$KEY"
aws ec2-instance-connect send-ssh-public-key --instance-id "$OPS" --instance-os-user ec2-user --ssh-public-key "file://$KEY.pub" >/dev/null
OPT=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$(dirname "$STATE")/known_hosts"
     -o LogLevel=ERROR -o ServerAliveInterval=30
     -o "ProxyCommand=aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p")
case "$1" in
  run)  ssh "${OPT[@]}" "ec2-user@$OPS" "$2" ;;
  push) scp -q -r "${OPT[@]}" "$2" "ec2-user@$OPS:$3" ;;
  pull) scp -q -r "${OPT[@]}" "ec2-user@$OPS:$2" "$3" ;;
esac
