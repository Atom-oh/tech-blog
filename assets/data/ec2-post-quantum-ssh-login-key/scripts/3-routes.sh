#!/usr/bin/env bash
# Route 4 (append to authorized_keys), then log in with every key on every server, then route 2 (EC2 Instance Connect).
. "$(dirname "$0")/env.sh"
J=$WORKDIR/direct.sh; { echo 'h=$(getent passwd 1000 | cut -d: -f6)'; for k in ed_dir pq_dir; do echo "grep -q 'lab-$k\$' \$h/.ssh/authorized_keys || echo '$(cat "$WORKDIR/pub/$k.pub")' >> \$h/.ssh/authorized_keys"; done
echo 'echo done'; } > "$J"
"$HERE/on.sh" "$J" direct al fc ub
"$HERE/on.sh" "$HERE/remote/build-openssh.sh" build al; cat "$OUT/build-al.txt"
matrix routes-login.jsonl '["ed_kp","ed_ud","pq_ud","pq_rc","ed_dir","pq_dir"]'
: > "$OUT/route2-eic-api.txt"
for k in ed_eic pq_eic; do for x in al:ec2-user fc:fedora ub:ubuntu; do v=I_${x%:*}
  echo "\$ send-ssh-public-key --instance-os-user ${x#*:} --ssh-public-key file://$k.pub   (server ${x%:*})"
  aws ec2-instance-connect send-ssh-public-key --instance-id "${!v}" --instance-os-user "${x#*:}" --ssh-public-key "file://$WORKDIR/pub/$k.pub" --query Success --output text 2>&1 | sed '/^$/d' || true; done >> "$OUT/route2-eic-api.txt"
  matrix "route2-eic-login-$k.jsonl" "[\"$k\"]"; done
cat "$OUT/route2-eic-api.txt"
