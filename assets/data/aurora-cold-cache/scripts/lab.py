#!/usr/bin/env python3
"""Drives the lab from your workstation. (after `. ./env.sh`)
  lab.py setup               upload $WORKDIR/loadgen, install psql and the load generator on the load servers, load the data
  lab.py null <cluster>      how much can the load generator do on its own? (SELECT 1 at three times the rate)
  lab.py trial <cluster> <condition> <name> [warm seconds] [seconds after]
  lab.py plan <cluster> <plan.tsv>   run every line of the plan that belongs to this cluster and has no result yet
  lab.py mismatch <cluster>  CCM on with a different and with the same shared_buffers on the reader: what does check-ccm.sql say?
Conditions: off, on (cluster cache management), off+same, on+other (the same two, with read load on the reader).
Each trial starts from the same state: the reader is emptied, the writer holds all of it."""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import boto3

E = os.environ
P, OUT = "re-22", Path(E["WORKDIR"]) / "out"
STATE = dict(l.split("=", 1) for l in (Path(E["WORKDIR"]) / "state.env").read_text().replace("'", "").split("\n") if "=" in l)
CLUSTERS = E.get("CLUSTERS", "a b").split()
S = boto3.Session(region_name=E.get("AWS_REGION", "ap-northeast-2"))
rds, ssm, s3 = S.client("rds"), S.client("ssm"), S.client("s3")
ROWS, RPS = 8_200_000, int(E.get("RPS", 3000))
WARM, AFTER = int(E.get("WARM", 180)), int(E.get("AFTER", 420))
READER = {"off": (0, "orders"), "on": (0, "orders"), "off+same": (RPS, "orders"), "on+other": (RPS, "history")}
utc = lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def say(c, *a): print(utc()[11:19], c, *a, flush=True)


def on(c, script, timeout=1800):
    """Run a script on the load server of cluster c, return its stdout."""
    i = STATE[f"HOST_{c}"]
    cid = ssm.send_command(InstanceIds=[i], DocumentName="AWS-RunShellScript",
                           Parameters={"commands": ["set -e", *script.split("\n")], "executionTimeout": [str(timeout)]})["Command"]["CommandId"]
    while True:
        time.sleep(1)
        try: r = ssm.get_command_invocation(CommandId=cid, InstanceId=i)
        except ssm.exceptions.InvocationDoesNotExist: continue
        if r["Status"] not in ("Pending", "InProgress", "Delayed"): break
    if r["Status"] != "Success": raise RuntimeError(f"{c}: {r['Status']}\n{r['StandardOutputContent'][-1500:]}\n{r['StandardErrorContent'][-1500:]}")
    return r["StandardOutputContent"].strip()


def sql(c, node, q, timeout=1800): return on(c, f"/opt/lab/sql {node} <<'SQL'\n{q}\nSQL", timeout)


def roles(c):
    m = {x["DBInstanceIdentifier"]: x["IsClusterWriter"] for x in rds.describe_db_clusters(DBClusterIdentifier=f"{P}-{c}")["DBClusters"][0]["DBClusterMembers"]}
    w = next(n for n, k in m.items() if k); r = next(n for n, k in m.items() if not k)
    return int(w[-1]), int(r[-1])


def available(c, i=None):
    ids = [f"{P}-{c}-{n}" for n in ([i] if i else (1, 2))]
    while not all(rds.describe_db_instances(DBInstanceIdentifier=d)["DBInstances"][0]["DBInstanceStatus"] == "available" for d in ids): time.sleep(3)


CACHED = """SELECT json_build_object('orders', count(*) FILTER (WHERE relfilenode = pg_relation_filenode('orders')),
 'orders_pkey', count(*) FILTER (WHERE relfilenode = pg_relation_filenode('orders_pkey')), 'history', count(*) FILTER (WHERE relfilenode = pg_relation_filenode('history')),
 'orders_usage_over_3', count(*) FILTER (WHERE relfilenode = pg_relation_filenode('orders') AND usagecount > 3), 'used', count(relfilenode), 'buffers', count(*),
 'orders_pages', pg_relation_size('orders')/8192, 'orders_pkey_pages', pg_relation_size('orders_pkey')/8192) FROM pg_buffercache"""
def cached(c, n): return json.loads(sql(c, n, CACHED))


def ccm_status(c, n):
    try: return json.loads(sql(c, n, "SELECT row_to_json(s) FROM aurora_ccm_status() s"))
    except RuntimeError as e: return re.search(r"ERROR:.*", str(e)).group(0)


def set_ccm(c, v):
    rds.modify_db_cluster_parameter_group(DBClusterParameterGroupName=f"{P}-{c}", Parameters=[{"ParameterName": "apg_ccm_enabled", "ParameterValue": str(v), "ApplyMethod": "immediate"}])
    w, _ = roles(c)   # SHOW apg_ccm_enabled needs a superuser, so ask the status function: it answers "Cluster Cache Manager is disabled" when CCM is off
    for _ in range(120):
        if isinstance(ccm_status(c, w), dict) == bool(v): return
        time.sleep(3)
    raise RuntimeError("apg_ccm_enabled did not change")


def restart(c, n, buffers):
    """Restart an instance with this shared_buffers (in 8 kB pages). A plain restart does NOT empty an Aurora cache: the pages survive it."""
    d = f"{P}-{c}-{n}"
    rds.modify_db_parameter_group(DBParameterGroupName=d, Parameters=[{"ParameterName": "shared_buffers", "ParameterValue": str(buffers), "ApplyMethod": "pending-reboot"}])
    for _ in range(4):
        # Usually the status turns to "pending-reboot" within a minute. A brand-new parameter group can stay "in-sync", so do not wait
        # for it forever: restart, look at the real value, and try again if the new one was not there yet.
        end = time.time() + 75
        while time.time() < end:
            x = rds.describe_db_instances(DBInstanceIdentifier=d)["DBInstances"][0]
            if x["DBInstanceStatus"] == "available" and x["DBParameterGroups"][0]["ParameterApplyStatus"] == "pending-reboot": break
            time.sleep(3)
        available(c, n); rds.reboot_db_instance(DBInstanceIdentifier=d); time.sleep(12); available(c, n)
        if int(sql(c, n, "SELECT setting FROM pg_settings WHERE name = 'shared_buffers'")) == buffers: return
    raise RuntimeError(f"{d}: shared_buffers did not become {buffers}")


def setup(c):
    cl = rds.describe_db_clusters(DBClusterIdentifier=f"{P}-{c}")["DBClusters"][0]
    host = cl["Endpoint"].split(".", 1)[1].removeprefix("cluster-")
    # The master login is used here only, by ARN: the Data API reads it itself and we never see it.
    data = S.client("rds-data")
    def master(q): return data.execute_statement(resourceArn=cl["DBClusterArn"], secretArn=cl["MasterUserSecret"]["SecretArn"], database="lab", sql=q)
    if not master("SELECT 1 FROM pg_roles WHERE rolname = 'lab_app'")["records"]:
        master("CREATE USER lab_app"); master("GRANT rds_iam, rds_superuser TO lab_app"); master("GRANT CREATE ON SCHEMA public TO lab_app")
    env = f"N1={P}-{c}-1.{host}\nN2={P}-{c}-2.{host}\nCL={cl['Endpoint']}\nBUCKET={STATE['BUCKET']}\n"
    on(c, f"""until dnf -q -y install postgresql17 >/dev/null 2>&1; do sleep 5; done
mkdir -p /opt/lab; cd /opt/lab; aws s3 cp --only-show-errors s3://{STATE['BUCKET']}/loadgen . ; chmod 755 loadgen
cat > env <<'X'
{env}export AWS_REGION={S.region_name} PGUSER=lab_app PGDATABASE=lab PGSSLMODE=require
X
cat > sql <<'X'
#!/bin/bash
# sql <1|2>: SQL from stdin on that instance, logged in with an IAM token that lives for 15 minutes
. /opt/lab/env; h=N$1; export PGPASSWORD=$(aws rds generate-db-auth-token --hostname ${{!h}} --port 5432 --username $PGUSER --region $AWS_REGION); exec psql -h ${{!h}} -XAtq -v ON_ERROR_STOP=1
X
chmod 755 sql""")
    w, _ = roles(c)
    if sql(c, w, "SELECT to_regclass('history_pkey') IS NOT NULL") == "t": return say(c, "data already loaded")
    t0 = time.time()
    make = "".join(f"CREATE TABLE {t} (id bigint, amount int, status int DEFAULT 0, updated timestamptz DEFAULT now(), filler text) WITH (fillfactor=90);" for t in ("orders", "history"))
    sql(c, w, "CREATE EXTENSION pg_buffercache; CREATE EXTENSION pg_prewarm; CREATE TABLE heartbeat(id bigserial, at timestamptz DEFAULT clock_timestamp(), via text);" + make)
    parts = 4; n = ROWS // parts
    jobs = "\n".join(f"""echo "INSERT INTO {t}(id, amount, filler) SELECT g, (g % 1000)::int, repeat(md5(g::text), 26) FROM generate_series({k*n+1}, {(k+1)*n}) g" | ./sql {w} &""" for t in ("orders", "history") for k in range(parts))
    on(c, f"cd /opt/lab\n{jobs}\nfor j in $(jobs -p); do wait $j; done")
    say(c, f"rows inserted in {time.time()-t0:.0f} s")
    on(c, "cd /opt/lab\n" + "\n".join(f"""echo "SET maintenance_work_mem='1GB'; ALTER TABLE {t} ADD PRIMARY KEY (id); VACUUM (FREEZE, ANALYZE) {t}" | ./sql {w} &""" for t in ("orders", "history")) + "\nfor j in $(jobs -p); do wait $j; done")
    say(c, f"loaded in {time.time()-t0:.0f} s:", sql(c, w, "SELECT relname, pg_size_pretty(pg_relation_size(oid)) FROM pg_class WHERE relname ~ '^(orders|history)'; SHOW shared_buffers; SELECT version()").replace("\n", ", "))


def loadgen(c, name, secs, *args):
    """Start the load in the background on the load server; the result goes to the bucket when it ends."""
    s3.delete_object(Bucket=STATE["BUCKET"], Key=f"out/{name}.log")   # fetch() waits for this file, so an older run must not answer
    on(c, f"""cat > /opt/lab/{name}.sh <<'X'
. /opt/lab/env; cd /opt/lab; ulimit -n 65536; export HOME=/root
./loadgen -nodes $N1,$N2 -cluster $CL -rps {RPS} -rows {ROWS} -dur {secs}s {' '.join(args)} -out {name}.jsonl > {name}.log 2>&1
gzip -f {name}.jsonl; for f in {name}.jsonl.gz {name}.log; do aws s3 cp --only-show-errors $f s3://$BUCKET/out/; done
X
systemd-run --quiet --collect bash /opt/lab/{name}.sh""")


def fetch(name, timeout):
    end = time.time() + timeout
    while True:
        try: s3.head_object(Bucket=STATE["BUCKET"], Key=f"out/{name}.log"); break
        except s3.exceptions.ClientError:
            if time.time() > end: raise RuntimeError(f"no result for {name}")
            time.sleep(3)
    s3.download_file(STATE["BUCKET"], f"out/{name}.jsonl.gz", str(OUT / f"{name}.jsonl.gz"))


def null(c):
    loadgen(c, f"null-{c}", 60, "-null", f"-rps {RPS*3}"); fetch(f"null-{c}", 120); say(c, "null run saved")


def trial(c, cond, name, warm=WARM, after=AFTER):
    m = {"name": name, "cluster": c, "condition": cond, "warm_s": warm, "after_s": after, "rps": RPS}
    available(c); w, r = roles(c); m["writer"], m["reader"] = w, r
    say(c, name, cond, f"writer={w} reader={r}")
    # 1. Same start: CCM off, reader empty, writer full with every page marked as often used.
    set_ccm(c, 0); m["reader_before_reset"] = cached(c, r)
    size = int(sql(c, w, "SELECT setting FROM pg_settings WHERE name = 'shared_buffers'"))
    # Another size empties the cache. The second restart brings back the writer's size: with different sizes CCM looked enabled but sent nothing in 6 of 7 checks.
    restart(c, r, size - 2000); restart(c, r, size)
    # pg_prewarm loads pages but does not raise their usage count; five index scans do (CCM only sends pages used more than three times).
    sql(c, w, "SELECT pg_prewarm('orders'), pg_prewarm('orders_pkey'); SET enable_seqscan = off; SET enable_bitmapscan = off; SET max_parallel_workers_per_gather = 0;" + "SELECT count(amount) FROM orders WHERE id > 0;" * 5)
    m["shared_buffers"] = [int(sql(c, n, "SELECT setting FROM pg_settings WHERE name = 'shared_buffers'")) for n in (w, r)]
    m["start"] = {"writer": cached(c, w), "reader": cached(c, r)}
    sw, sr = m["start"]["writer"], m["start"]["reader"]
    m["start_ok"] = sr["orders"] < .01 * sr["orders_pages"] and sw["orders"] > .99 * sw["orders_pages"] and sw["orders_usage_over_3"] > .99 * sw["orders_pages"]
    say(c, name, "start state", "ok" if m["start_ok"] else f"NOT MET {m['start']}")
    # 2. The condition, then load.
    if cond.startswith("on"): set_ccm(c, 1)
    rrps, table = READER[cond]
    loadgen(c, name, warm + after, f"-reader-rps {rrps} -reader-table {table}"); t0 = time.time()
    m["fill"] = []
    while time.time() - t0 < warm - 45:   # how the reader's cache fills
        time.sleep(30 - (time.time() - t0) % 30); b = cached(c, r); m["fill"].append([round(time.time() - t0), b["orders"], b["history"]])
    m["before"] = {"writer": cached(c, w), "reader": cached(c, r), "ccm_status": ccm_status(c, w)}
    time.sleep(max(0, warm - (time.time() - t0)))
    # 3. Failover, and keep the load running.
    m["failover_at"] = utc(); rds.failover_db_cluster(DBClusterIdentifier=f"{P}-{c}", TargetDBInstanceIdentifier=f"{P}-{c}-{r}"); m["failover_returned"] = utc()
    b = m["before"]["reader"]; say(c, name, f"failover called; reader held {100 * b['orders'] / b['orders_pages']:.1f}% of the table")
    fetch(name, after + 180)
    available(c); m["roles_after"] = roles(c); m["end"] = {"writer": cached(c, r), "demoted": cached(c, w)}
    ev = rds.describe_events(SourceIdentifier=f"{P}-{c}", SourceType="db-cluster", Duration=30)["Events"]
    m["events"] = [[e["Date"].isoformat(), e["Message"]] for e in ev if e["Date"].isoformat() >= m["failover_at"][:19]]
    (OUT / f"{name}.meta.json").write_text(json.dumps(m, indent=1)); say(c, name, "saved")


def mismatch(c):
    """What do the status function and the reader's real cache say when shared_buffers of the two servers is
    different from the start, then equal, then different again while CCM is running?"""
    q1, q23 = (Path(__file__).parent / "check-ccm.sql").read_text().split("-- 2.")
    q23 = "-- 2." + q23
    pretty = lambda n, q: on(c, f"cd /opt/lab; sed 's/-XAtq/-X/' sql > sql-table; chmod 755 sql-table; ./sql-table {n} <<'SQL'\n{q}\nSQL")
    w, r = roles(c); size = int(sql(c, w, "SELECT setting FROM pg_settings WHERE name = 'shared_buffers'")); res, text = {}, []
    set_ccm(c, 0); restart(c, r, size - 2000)
    sql(c, w, "SELECT pg_prewarm('orders'), pg_prewarm('orders_pkey'); SET enable_seqscan = off; SET enable_bitmapscan = off; SET max_parallel_workers_per_gather = 0;" + "SELECT count(amount) FROM orders WHERE id > 0;" * 5)
    set_ccm(c, 1)
    for case, buffers in (("different_from_start", None), ("same", size), ("changed_later", size - 2000)):
        if buffers: restart(c, r, buffers)
        time.sleep(90)    # more than one full pass over the writer's cache
        x = [pretty(w, q1), pretty(w, q23), pretty(r, q23)]; b = cached(c, r); s = ccm_status(c, w); found = s["buffers_found_last_scan"]
        res[case] = {"warm_percent": round(100 * (1 - s["buffers_sent_last_scan"] / found), 2) if found else None, "held_percent": round(100 * b["orders"] / b["orders_pages"], 1), "status": s, "reader": b}
        text += [f"===== shared_buffers: {case} ({utc()[:19]}Z)", "--- query 1 on the writer", x[0], "--- queries 2 and 3 on the writer", x[1], "--- queries 2 and 3 on the reader", x[2], ""]; say(c, case, res[case])
        (OUT / "mismatch.json").write_text(json.dumps(res, indent=1)); (OUT / "check-ccm.txt").write_text("\n".join(text))


def plan(c, path):
    for line in Path(path).read_text().splitlines():
        if not line or line[0] == "#": continue
        cl, name, cond = line.split("\t")
        if cl == c and not (OUT / f"{name}.meta.json").exists(): trial(c, cond, name)


if __name__ == "__main__":
    a = sys.argv[1:] or [""]
    if a[0] == "setup":
        s3.upload_file(str(Path(E["WORKDIR"]) / "loadgen"), STATE["BUCKET"], "loadgen")   # built from loadgen/ (README)
        with ThreadPoolExecutor() as p: list(p.map(setup, CLUSTERS))
    elif a[0] == "null": null(a[1])
    elif a[0] == "trial": trial(a[1], a[2], a[3], *map(int, a[4:]))
    elif a[0] == "mismatch": mismatch(a[1])
    elif a[0] == "plan": plan(a[1], a[2])
    else: sys.exit(__doc__)
