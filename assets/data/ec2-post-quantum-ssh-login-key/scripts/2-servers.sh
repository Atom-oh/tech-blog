#!/usr/bin/env bash
# Route 1 (import-key-pair) and route 3 (user data), then three servers: AL2023, Fedora 45, Ubuntu 27.04 daily.
. "$(dirname "$0")/env.sh"; NAME=$P-kp
for t in ed pq; do echo "\$ aws ec2 import-key-pair --key-name $P-$t --public-key-material fileb://$t.pub   ($(stat -c %s "$WORKDIR/pub/${t}_kp.pub") bytes)"
  aws ec2 import-key-pair --key-name $P-$t --public-key-material "fileb://$WORKDIR/pub/${t}_kp.pub" --tag-specifications $(tags key-pair) --query '[KeyName,KeyFingerprint]' --output text 2>&1 | sed '/^$/d' || true; done | tee "$OUT/route1-import.txt"
UD=$WORKDIR/user-data.yaml
cat > "$UD" <<Y
#cloud-config
ssh_authorized_keys:
  - $(cat "$WORKDIR/pub/ed_ud.pub")
  - $(cat "$WORKDIR/pub/pq_ud.pub")
runcmd:
  - |
    u=\$(getent passwd 1000 | cut -d: -f1); h=\$(getent passwd 1000 | cut -d: -f6)
    echo '$(cat "$WORKDIR/pub/pq_rc.pub")' >> \$h/.ssh/authorized_keys
Y
wc -c < "$UD"
for s in al:AL fc:FC ub:UB; do n=${s%:*}; a=${s#*:}; put "I_$n" "$(launch "$n" "${!a}" "$UD" --key-name $P-ed --security-group-ids "$SSG")"; done
aws ec2 wait instance-status-ok --instance-ids "$I_al" "$I_fc" "$I_ub"
for n in al fc ub; do v=I_$n; put "IP_$n" "$(ip "${!v}")"; done
