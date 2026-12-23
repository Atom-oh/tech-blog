#!/usr/bin/env bash
# Create the post-quantum host key by hand, image all three servers, and see what the copies' first boot does with it.
. "$(dirname "$0")/env.sh"
H=$WORKDIR/hk.sh; cat > "$H" <<'R'
echo "before: $(ls /etc/ssh/ssh_host_*_key | xargs -n1 basename | tr '\n' ' ')"; ssh-keygen -A; echo "after:  $(ls /etc/ssh/ssh_host_*_key | xargs -n1 basename | tr '\n' ' ')"
systemctl restart ssh 2>/dev/null || systemctl restart sshd; ssh-keygen -lf /etc/ssh/ssh_host_mldsa44_ed25519_key.pub | cut -d' ' -f1,2,4
R
KEY=pq_dir "$HERE/on.sh" "$H" hostkey-made ub fc
for n in al fc ub; do v=I_$n NAME=$P-$n-ami; put "AMI_$n" "$(aws ec2 create-image --instance-id "${!v}" --name "$NAME" --tag-specifications $(tags image snapshot) --query ImageId --output text)"; done
aws ec2 wait image-available --image-ids "$AMI_al" "$AMI_fc" "$AMI_ub"
FIX=$WORKDIR/fix.yaml; printf '#cloud-config\nruncmd:\n  - ssh-keygen -A\n  - systemctl restart ssh\n' | tee "$FIX" > "$OUT/clone-fix-user-data.yaml"
put I_al2 "$(launch al2 "$AMI_al" - --key-name $P-ed --security-group-ids "$SSG")"
put I_fc2 "$(launch fc2 "$AMI_fc" - --key-name $P-ed --security-group-ids "$SSG")"
put I_ub2 "$(launch ub2 "$AMI_ub" - --key-name $P-ed --security-group-ids "$SSG")"
put I_ub3 "$(launch ub3 "$AMI_ub" "$FIX" --security-group-ids "$SSG")"
aws ec2 wait instance-status-ok --instance-ids "$I_al2" "$I_fc2" "$I_ub2" "$I_ub3"
for n in al2 fc2 ub2 ub3; do v=I_$n; put "IP_$n" "$(ip "${!v}")"; done
"$HERE/on.sh" "$HERE/remote/inspect.sh" clone al2; KEY=pq_dir "$HERE/on.sh" "$HERE/remote/inspect.sh" clone fc2 ub2 ub3
# What a client that insists on the post-quantum host key sees.
C=$WORKDIR/hkc.sh; { echo 'cd /opt/pqssh/keys'; for x in "ubuntu27.04:$IP_ub:22:ubuntu" "fedora45:$IP_fc:22:fedora" "al2023+10.6:$IP_al:2222:ec2-user" "ubuntu-copy:$IP_ub2:22:ubuntu" "ubuntu-copy+ssh-keygen-A:$IP_ub3:22:ubuntu" "fedora-copy:$IP_fc2:22:fedora" "al2023+10.6-copy:$IP_al2:2222:ec2-user"; do IFS=: read -r n h p u <<<"$x"
  for o in default ssh-mldsa44-ed25519; do a=; [ $o = default ] || a="-o HostKeyAlgorithms=$o"
  echo "echo \"$n [$o] \$(ssh -v -F /dev/null -i pq_dir $a -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -p $p $u@$h true 2>&1 | grep -oE 'kex: host key algorithm: .*|no matching host key type.*|Permission denied.*' | tr '\n' ' ')\""; done; done; } > "$C"; client "$C" | tee "$OUT/hostkey-client.txt"
# Which user keys open the copies? The old key had been removed before the image was made; ub2 was launched with --key-name, ub3 without.
for n in ub2 ub3; do v=IP_$n; IP_ub=${!v} matrix "clone-login-$n.jsonl" '["pq_dir","ed_kp","ed_dir"]' 'ubuntu*'; done
