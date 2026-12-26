#!/bin/bash
# Server under test. The timer comes first: the instance deletes itself even if everything else fails.
shutdown -h +__MINUTES__
exec > /var/log/lab.log 2>&1; set -x
cd /opt; for i in 1 2 3 4 5; do aws s3 cp s3://__BUCKET__/bin/$(uname -m)/loadlab /opt/loadlab && break; sleep 2; done; chmod +x loadlab
nohup /opt/loadlab serve > /var/log/web.log 2>&1 &
[ "__ROLE__" = asg ] && exit 0
T=$(curl -sX PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 600'); ID=$(curl -s -H "X-aws-ec2-metadata-token: $T" http://169.254.169.254/latest/meta-data/instance-id)
dnf install -y -q postgresql18-server postgresql18-contrib ethtool
postgresql-setup --initdb; D=/var/lib/pgsql/data
cat >> $D/postgresql.conf <<C
listen_addresses = '*'
shared_buffers = 4GB
max_connections = 200
max_parallel_workers_per_gather = 0
C
echo 'host bench bench samenet scram-sha-256' >> $D/pg_hba.conf
systemctl start postgresql
sudo -u postgres psql <<'C'
CREATE ROLE bench LOGIN PASSWORD '__PASSWORD__';
CREATE DATABASE bench OWNER bench;
C
sudo -u postgres pgbench -i -q -s 50 bench
sudo -u postgres psql bench -c 'CREATE EXTENSION pg_prewarm' -c "SELECT pg_prewarm('pgbench_accounts'), pg_prewarm('pgbench_accounts_pkey')" -c 'GRANT SELECT ON ALL TABLES IN SCHEMA public TO bench' -c CHECKPOINT
# Two vCPUs of one core against two cores, with the web work of this experiment
pair(){ local p=(); for c in $1; do taskset -c $c /opt/loadlab bench -t 4s > /tmp/b$c & p+=($!); done; wait "${p[@]}"; local s=0; for c in $1; do s=$((s + $(cat /tmp/b$c))); done; echo "$s"; }
S=$(cat /sys/devices/system/cpu/cpu0/topology/thread_siblings_list | tr ',-' '  '); SIB=$(echo $S | awk '{print $2}'); OTHER=1; [ "$SIB" = 1 ] && OTHER=2
{ echo "id=$ID"; echo "arch=$(uname -m)"; echo "kernel=$(uname -r)"; echo "cpu=$(lscpu | sed -n 's/^Model name: *//p' | paste -sd/)"; echo "vcpus=$(nproc)"; echo "threads_per_core=$(lscpu | sed -n 's/^Thread(s) per core: *//p')"
  echo "postgres=$(psql --version)"; echo "siblings_of_cpu0=$S"; for i in 1 2 3; do echo "one_vcpu=$(pair 0)"; [ -n "$SIB" ] && echo "same_core=$(pair "0 $SIB")"; echo "two_cores=$(pair "0 $OTHER")"; done
  echo "processes:"; ps -eo comm,etimes,time,pcpu --sort=-time | head -25; } > /run/lab-info
aws s3 cp /run/lab-info s3://__BUCKET__/out/__NAME__.info; cp /run/lab-info /run/loadlab-ready
