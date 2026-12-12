"""Host-side take-over steps for the standby (M) or the replica (R)."""
import subprocess

import boto3

from ctl import controller as C
from ctl.events import emit

REGION = "ap-northeast-2"


def sh(cmd: str, check: bool = True) -> str:
    return subprocess.run(["bash", "-c", cmd], check=check, capture_output=True, text=True).stdout


def device(serial: str) -> str:
    name = sh(f"lsblk -dn -o NAME,SERIAL | awk '$2==\"{serial}\"{{print $1}}'").strip()
    return f"/dev/{name}"


def readable(dev: str) -> bool:
    return subprocess.run(["dd", f"if={dev}", "of=/dev/null", "bs=4k", "count=1", "iflag=direct"], capture_output=True).returncode == 0


def start_db(engine: str):
    sh("systemctl start mysqld" if engine == "mysql" else "systemctl start postgresql")


def update_dns(zone_id: str, ip: str, name: str = "db.example.internal"):
    r53 = boto3.client("route53")
    ch = r53.change_resource_record_sets(HostedZoneId=zone_id, ChangeBatch={"Changes": [{"Action": "UPSERT", "ResourceRecordSet": {
        "Name": name, "Type": "A", "TTL": 1, "ResourceRecords": [{"Value": ip}]}}]})
    return ch["ChangeInfo"]["Id"]


def promote(engine: str):
    if engine == "mysql":
        # Received-but-unapplied relay log holds acked commits: apply it before RESET REPLICA discards it.
        sh("mysql -e 'STOP REPLICA IO_THREAD'")
        got = sh("mysql -N -e 'SELECT RECEIVED_TRANSACTION_SET FROM performance_schema.replication_connection_status'").replace("\n", "").strip()
        # never promote past a timeout: RESET REPLICA ALL would drop acked commits (RPO 0 > RTO here)
        for _ in range(12):
            if not got or sh(f"mysql -N -e \"SELECT WAIT_FOR_EXECUTED_GTID_SET('{got}', 300)\"").strip() == "0":
                break
        else:
            raise RuntimeError("relay log not applied within 3600s; refusing to promote")
        sh("mysql -e \"STOP REPLICA; RESET REPLICA ALL; SET PERSIST rpl_semi_sync_replica_enabled=OFF; SET PERSIST rpl_semi_sync_source_enabled=OFF; SET PERSIST super_read_only=OFF; SET PERSIST read_only=OFF;\"")
    else:
        sh("sudo -u postgres psql -qAt -c 'SELECT pg_promote(true, 30)' -c \"ALTER SYSTEM SET synchronous_standby_names=''\" -c 'SELECT pg_reload_conf()'")


def maz_steps(cfg: dict) -> list:
    ec2 = boto3.client("ec2", REGION)
    dev = device(cfg["VOLUME_SERIAL"])
    def failover():
        r = C.maz_failover(ec2, cfg["PRIMARY_INSTANCE_ID"], cfg["SOURCE_AZ"])
        emit("failover_result", result=r, actor=cfg["ACTOR"])
        if r == "not_ready_timeout":
            raise RuntimeError("standby not ready")
    return [
        ("failover_done", failover),
        ("device_ready", lambda: C.wait_device_readable(lambda: readable(dev))),
        ("mounted", lambda: sh(f"mount -o noatime {dev} /data")),
        ("db_started", lambda: start_db(cfg["ENGINE"])),
        ("dns_updated", lambda: update_dns(cfg["ZONE_ID"], cfg["MY_IP"])),
    ]


def repl_steps(cfg: dict) -> list:
    return [
        ("promoted", lambda: promote(cfg["ENGINE"])),
        ("dns_updated", lambda: update_dns(cfg["ZONE_ID"], cfg["MY_IP"])),
    ]
