#!/usr/bin/env bash
# Container checks of what the system-wide crypto policy does to SSH. Keys are created inside the containers and vanish with them.
# Usage: policy-checks.sh <out.txt>   (needs docker)
set -euo pipefail
R=public.ecr.aws
run(){ docker run --rm -i "$1" bash -s; }
{ run $R/docker/library/fedora:45 <<'F'
dnf -qy install openssh-server openssh-clients crypto-policies-scripts >/dev/null 2>&1
echo "== Fedora 45"; rpm -q openssh-server crypto-policies
useradd -m lab; mkdir -p /run/sshd ~lab/.ssh; ssh-keygen -A >/dev/null; ssh-keygen -q -t mldsa44-ed25519 -N '' -f /root/pq
cp /root/pq.pub ~lab/.ssh/authorized_keys; chown -R lab: ~lab/.ssh; chmod 700 ~lab/.ssh; chmod 600 ~lab/.ssh/authorized_keys
D=/etc/ssh/sshd_config.d/10-pqssh.conf; echo 'PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519' > $D; /usr/sbin/sshd -p 2200
try(){ ssh -v "$@" -i /root/pq -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o PreferredAuthentications=publickey -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null -p 2200 lab@127.0.0.1 true 2>&1 </dev/null | grep -E 'Skipping|Offering|Server accepts|Authenticated|Permission denied' | sed 's/SHA256:[^ ]*/SHA256:<FINGERPRINT>/'; }
echo "-- server allows the new user key (PubkeyAcceptedAlgorithms line only); client with -F /dev/null"; try -F /dev/null
echo "-- same server, client with its normal configuration"; try
echo "-- same, client adds PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519"; try -o PubkeyAcceptedAlgorithms=+ssh-mldsa44-ed25519
a(){ sshd -T 2>/dev/null | grep -i '^pubkeyacceptedalgorithms ' | cut -d' ' -f2 | tr , '\n' | sort; }
for p in DEFAULT FUTURE FIPS; do update-crypto-policies --set $p >/dev/null 2>&1; rm -f $D; a > /tmp/a; echo 'PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519' > $D; a > /tmp/b
  echo "-- policy $p: user key types that the + line adds"; comm -13 /tmp/a /tmp/b; done
F
run $R/amazonlinux/amazonlinux:2023 <<'A'
dnf -qy install openssh-server crypto-policies-scripts >/dev/null 2>&1; ssh-keygen -A >/dev/null; mkdir -p /run/sshd
echo "== $(. /etc/os-release; echo $PRETTY_NAME)"; rpm -q openssh-server crypto-policies
d(){ sshd -T | sort | sed 's/[ ,]/\n  /g'; }; s(){ update-crypto-policies --set $1 >/dev/null 2>&1; echo "set $1 -> show: $(update-crypto-policies --show)"; }
echo "-- sshd -T, DEFAULT vs DEFAULT:PQ"; d > /tmp/0; s DEFAULT:PQ; d > /tmp/1; diff /tmp/0 /tmp/1 | grep '^[<>]' || true
echo "-- --set replaces the base policy"; s FUTURE; s DEFAULT:PQ; s FUTURE; s FUTURE:PQ; sshd -T | grep -i ^kexalgorithms | cut -c1-60
A
} > "$1"
