#!/bin/bash
# Load generator for one server.
shutdown -h +__MINUTES__
umask 077; exec > /var/log/lab.log 2>&1; set -x
mkdir -p /opt/lab; cd /opt/lab; aws s3 cp s3://__BUCKET__/bin/$(uname -m)/loadlab . && aws s3 cp s3://__BUCKET__/measure.py .; chmod +x loadlab
dnf install -y -q postgresql18-contrib postgresql18 ethtool; ulimit -n 65536
until curl -sf http://__SERVER__:8080/ready > ready; do sleep 3; done
cat > /root/.pgpass <<'C'
*:5432:bench:bench:__PASSWORD__
C
HOME=/root python3 measure.py --server __SERVER__ --out r.jsonl --seed __SEED__ --db __EXTRA__ > run.log 2>&1; echo "exit $?" >> run.log
for f in r.jsonl run.log; do aws s3 cp $f s3://__BUCKET__/out/__NAME__.$f; done
[ "__KEEP__" = 1 ] || shutdown -h now
