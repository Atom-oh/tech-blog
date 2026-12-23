#!/usr/bin/env bash
# Run a script from remote/ on servers, hopping through the client with the imported ED25519 key (or KEY=<name>).
# Usage: on.sh <script> <out-prefix> <name>...      (name: al fc ub ...)
. "$(dirname "$0")/env.sh"; f=$1 o=$2; shift 2
for n in "$@"; do case $n in al*) u=ec2-user;; fc*) u=fedora;; *) u=ubuntu;; esac; v=IP_$n; J=$(mktemp "$WORKDIR/job.XXXX")
  { echo "base64 -d <<'B' | gunzip > /tmp/r-$n.sh"; gzip -c "$f" | base64; echo B
    echo "ssh -F /dev/null -i /opt/pqssh/keys/${KEY:-ed_kp} -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $u@${!v} 'cat > /tmp/r.sh; sudo bash /tmp/r.sh' < /tmp/r-$n.sh 2>&1"; } > "$J"
  { client "$J" > "$OUT/$o-$n.txt" || echo "exit nonzero: $n"; rm -f "$J"; } & done; wait
