#!/usr/bin/env bash
# Key and signature sizes, then 30 alternated connections per key type on two servers. Nothing else runs meanwhile.
. "$(dirname "$0")/env.sh"; J=$WORKDIR/bench.sh
cat > "$J" <<R
cd /opt/pqssh; rm -f out/bench.jsonl; python3 client/sizes.py ed25519=keys/ed_dir mldsa44-ed25519=keys/pq_dir > out/sizes.jsonl
python3 client/bench.py $IP_ub 22 ubuntu keys/ed_dir keys/pq_dir ubuntu27.04 out/bench.jsonl
python3 client/bench.py $IP_al 2222 ec2-user keys/ed_dir keys/pq_dir al2023+10.6 out/bench.jsonl
cat out/sizes.jsonl out/bench.jsonl | gzip | base64 -w0
R
client "$J" | head -1 | tr -d '\t' | base64 -d | gunzip > "$OUT/bench.jsonl"; wc -l "$OUT/bench.jsonl"
