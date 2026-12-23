#!/usr/bin/env bash
# Container rehearsal: which sshd accepts which user key, and what cloud-init does with the key lines.
# Usage: run.sh <workdir>   (needs docker; builds images pqssh-*)
set -euo pipefail
W=$(realpath "$1"); H=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$W/keys" "$W/out"; chmod 700 "$W/keys"
R=public.ecr.aws/docker/library N=pqssh-net
img(){ docker image inspect "pqssh-$1" >/dev/null 2>&1 || docker build -q -t "pqssh-$1" - >/dev/null; }
deb='RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -qq -y openssh-server openssh-client cloud-init openssl python3'
img ub2704 <<<"FROM $R/ubuntu:27.04
$deb" & img ub2610 <<<"FROM $R/ubuntu:26.10
$deb" & img fc45 <<<"FROM $R/fedora:45
RUN dnf -qy install openssh-server openssh-clients cloud-init openssl" & img al2023 <<<"FROM public.ecr.aws/amazonlinux/amazonlinux:2023
RUN dnf -qy install openssh-server openssh-clients cloud-init openssl shadow-utils" &
wait
if ! docker image inspect pqssh-al2023b >/dev/null 2>&1; then
  docker run --name pqssh-build -v "$H/remote:/r:ro" pqssh-al2023 bash /r/build-openssh.sh; docker commit pqssh-build pqssh-al2023b >/dev/null; docker rm pqssh-build >/dev/null; fi
docker network create $N >/dev/null 2>&1 || true
trap 'docker rm -f pqssh-c pqssh-s-{al2023,al2023b,fc45,ub2704,ub2610} >/dev/null 2>&1; docker network rm $N >/dev/null 2>&1' EXIT
docker run -d --name pqssh-c --network $N -v "$W:/w" -v "$H/client:/c:ro" pqssh-ub2704 sleep infinity >/dev/null
docker exec pqssh-c bash -c 'cd /w/keys; [ -f ed ] || ssh-keygen -q -t ed25519 -N "" -C lab-ed -f ed; [ -f pq ] || ssh-keygen -q -t mldsa44-ed25519 -N "" -C lab-pq -f pq; chmod 644 *.pub'
docker run --rm -v "$W/keys:/k" pqssh-ub2610 bash -c 'cd /k; [ -f pqold ] || ssh-keygen -q -t mldsa44-ed25519 -N "" -C lab-pqold -f pqold'
srv(){ docker run -d --name "pqssh-s-$1" --network $N -v "$W/keys:/k:ro" "pqssh-$1" bash -c "useradd -m -s /bin/bash lab; mkdir -p /run/sshd ~lab/.ssh; cat /k/{ed,pq,pqold}.pub > ~lab/.ssh/authorized_keys; chown -R lab: ~lab/.ssh; chmod 700 ~lab/.ssh; chmod 600 ~lab/.ssh/authorized_keys; ssh-keygen -A >/dev/null; $2" >/dev/null; }
D='/usr/sbin/sshd -D -e -o LogLevel=DEBUG1'
srv al2023 "$D"; srv fc45 "$D"; srv ub2704 "$D"; srv ub2610 "$D"; srv al2023b '/opt/openssh-10.6/sbin/sshd -D -e -o LogLevel=DEBUG1 -f /opt/openssh-10.6/etc/sshd_config'
sleep 2; : > "$W/out/local-matrix.jsonl"
for s in al2023:22 al2023b:2222 fc45:22 ub2704:22 ub2610:22; do n=${s%:*}
  echo "[{\"server\":\"$n\",\"host\":\"pqssh-s-$n\",\"port\":${s#*:},\"user\":\"lab\",\"keys\":[\"ed\",\"pq\",\"pqold\"]}]" > "$W/out/t-$n.json"
  docker exec pqssh-c python3 /c/matrix.py /w/out/t-$n.json /w/keys /w/out/m-$n.jsonl 4 & done; wait
cat "$W"/out/m-*.jsonl > "$W/out/local-matrix.jsonl"; rm "$W"/out/m-*.jsonl "$W"/out/t-*.json
for n in al2023 al2023b fc45 ub2704 ub2610; do echo "== $n"; docker logs "pqssh-s-$n" 2>&1 | grep -E "userauth_pubkey:|^Accepted" || true; done > "$W/out/local-sshd.txt"
for n in al2023 fc45 ub2704 ub2610; do echo "== $n"; docker run --rm -v "$W/keys:/k:ro" "pqssh-$n" bash -c 'cloud-init --version 2>&1; useradd -m t; python3 -c "
from cloudinit import ssh_util
ssh_util.setup_user_keys({open(\"/k/ed.pub\").read().strip(), open(\"/k/pq.pub\").read().strip()}, \"t\")"; cut -d" " -f1,3 ~t/.ssh/authorized_keys'; done > "$W/out/local-cloud-init.txt" 2>&1
# Fedora 45: client list, and whether sshd offers the new host key before and after the drop-in.
hk(){ docker exec pqssh-c bash -c 'ssh -v -F /dev/null -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o HostKeyAlgorithms=ssh-mldsa44-ed25519 lab@pqssh-s-fc45 true 2>&1 | grep -E "kex: host key algorithm|no matching host key"' || true; }
{ echo '== ssh -Q key'; docker exec pqssh-s-fc45 ssh -Q key; echo '== ssh -G (client)'; docker exec pqssh-s-fc45 ssh -G example.invalid | grep -i '^pubkeyacceptedalgorithms'
  echo '== host key file'; docker exec pqssh-s-fc45 ls /etc/ssh | grep mldsa; echo '== default policy'; hk
  docker exec pqssh-s-fc45 bash -c 'echo "HostKeyAlgorithms +ssh-mldsa44-ed25519" > /etc/ssh/sshd_config.d/10-pqssh.conf; kill -HUP 1'; sleep 2
  echo '== with HostKeyAlgorithms +ssh-mldsa44-ed25519'; hk; } > "$W/out/local-fedora-policy.txt" 2>&1
