#!/bin/bash
# repl.sh <engine> <role:primary|replica> <action> [primary_ip]
#   primary on|off   : require/stop requiring a synchronous replica (off = S config)
#   replica join IP  : start replicating from IP (data dir already a copy of the primary)
#   replica stop     : stop replicating
set -euo pipefail
E=$1; R=$2; A=$3; P=${4:-}; . /etc/bench/db.env
my() { mysql -uroot -N -e "$1"; }
pg() { sudo -u postgres psql -qAt -c "$1"; }
case "$E/$R/$A" in
mysql/primary/on)  my "SET PERSIST rpl_semi_sync_source_wait_point=AFTER_SYNC; SET PERSIST rpl_semi_sync_source_timeout=4294967295; SET PERSIST rpl_semi_sync_source_enabled=ON; SET PERSIST super_read_only=OFF; SET PERSIST read_only=OFF;" ;;
mysql/primary/off) my "SET PERSIST rpl_semi_sync_source_enabled=OFF;" ;;
mysql/replica/join)
  my "SET PERSIST rpl_semi_sync_source_enabled=OFF; SET PERSIST rpl_semi_sync_replica_enabled=ON; SET PERSIST read_only=ON; SET PERSIST super_read_only=ON; STOP REPLICA; SET PERSIST replica_parallel_workers=16; CHANGE REPLICATION SOURCE TO SOURCE_HOST='$P', SOURCE_USER='repl', SOURCE_PASSWORD='$REPL_PASSWORD', SOURCE_AUTO_POSITION=1, GET_SOURCE_PUBLIC_KEY=1, SOURCE_CONNECT_RETRY=1, SOURCE_RETRY_COUNT=86400; START REPLICA;" ;;
mysql/replica/stop) my "STOP REPLICA;" ;;
pg/primary/on)  pg "ALTER SYSTEM SET synchronous_standby_names='FIRST 1 (replica)'"; pg "SELECT pg_reload_conf()" ;;
pg/primary/off) pg "ALTER SYSTEM SET synchronous_standby_names=''"; pg "SELECT pg_reload_conf()" ;;
pg/replica/join)
  systemctl stop postgresql || true
  sudo -u postgres touch /data/pg/standby.signal
  sudo -u postgres bash -c "grep -v primary_conninfo /data/pg/postgresql.auto.conf > /tmp/a; mv /tmp/a /data/pg/postgresql.auto.conf"
  echo "primary_conninfo = 'host=$P user=repl password=$REPL_PASSWORD application_name=replica'" | sudo -u postgres tee -a /data/pg/postgresql.auto.conf >/dev/null
  systemctl start postgresql ;;
pg/replica/stop) systemctl stop postgresql ;;
*) echo "unknown $E/$R/$A"; exit 2 ;;
esac
echo ok
