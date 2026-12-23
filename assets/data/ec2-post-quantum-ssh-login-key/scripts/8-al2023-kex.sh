#!/usr/bin/env bash
# AL2023's packaged sshd: key exchange before and after the documented PQ subpolicy (run on the AL2023 copy).
. "$(dirname "$0")/env.sh"; C=$WORKDIR/kex.sh; F=$WORKDIR/kex-on.sh
echo "ssh -v -F /dev/null -i /opt/pqssh/keys/ed_kp -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null ec2-user@$IP_al2 'rpm -q openssh-server; update-crypto-policies --show' 2>&1 | grep -E 'kex: (algorithm|host key)|WARNING|^openssh|^DEFAULT'" > "$C"
echo 'dnf -qy install crypto-policies-scripts >/dev/null 2>&1; update-crypto-policies --set DEFAULT:PQ 2>/dev/null; systemctl restart sshd; echo "mldsa in PubkeyAcceptedAlgorithms: $(sshd -T | grep -i ^pubkeyaccepted | grep -c mldsa)"' > "$F"
{ echo "## before"; client "$C"; echo "## sudo update-crypto-policies --set DEFAULT:PQ; sudo systemctl restart sshd"; "$HERE/on.sh" "$F" kex al2; cat "$OUT/kex-al2.txt"; echo "## after"; client "$C"; } | tee "$OUT/al2023-kex.txt"; rm -f "$OUT/kex-al2.txt"
