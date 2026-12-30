#!/usr/bin/env bash
# ssh/scp to the ops instance through SSM (no inbound SG rule, nothing kept in SSM command history).
#   ./ssh-ops.sh run 'command'        ./ssh-ops.sh push local remote        ./ssh-ops.sh pull remote local
source "$(dirname "$0")/env.sh"
KEY="$(dirname "$STATE")/ops_key"
[[ -f $KEY ]] || ssh-keygen -q -t ed25519 -N '' -f "$KEY"
aws ec2-instance-connect send-ssh-public-key --instance-id "$OPS" --instance-os-user ec2-user \
  --ssh-public-key "file://$KEY.pub" >/dev/null
OPT=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$(dirname "$STATE")/known_hosts"
     -o LogLevel=ERROR -o ServerAliveInterval=30
     -o "ProxyCommand=aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p")
case "$1" in
  run)  ssh "${OPT[@]}" "ec2-user@$OPS" "$2" ;;
  push) scp -q -r "${OPT[@]}" "$2" "ec2-user@$OPS:$3" ;;
  pull) scp -q -r "${OPT[@]}" "ec2-user@$OPS:$2" "$3" ;;
esac
