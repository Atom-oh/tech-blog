"""Ledger writer: one autocommit INSERT per tick, re-resolving DNS on every reconnect.

acks.csv   id,t_send,t_ack,server_id      (commit acknowledged)
errors.csv id,t,kind,detail               (kind=unknown: connection lost before the ack)
"""
import argparse, csv, os, signal, socket, sys, threading, time

ap = argparse.ArgumentParser()
ap.add_argument("--engine", choices=["mysql", "pg"], required=True)
ap.add_argument("--host", default="db.example.internal")
ap.add_argument("--rate", type=float, default=200)
ap.add_argument("--out", required=True)
ap.add_argument("--start-id", type=int, default=None)
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
stop = False
signal.signal(signal.SIGTERM, lambda *_: globals().__setitem__("stop", True))
signal.signal(signal.SIGINT, lambda *_: globals().__setitem__("stop", True))

PW = os.environ.get("BENCH_DB_PASSWORD", "")


def connect():
    ip = socket.gethostbyname(a.host)  # fresh lookup, TTL 1
    if a.engine == "mysql":
        import pymysql
        conn = pymysql.connect(host=ip, user="bench", password=PW, database="bench", autocommit=True, connect_timeout=1, read_timeout=1, write_timeout=1)
        with conn.cursor() as cur:
            cur.execute("SELECT @@server_uuid")
            sid = cur.fetchone()[0]
    else:
        import psycopg
        conn = psycopg.connect(host=ip, user="bench", password=PW, dbname="bench", autocommit=True, connect_timeout=1, tcp_user_timeout=1000,
                               keepalives=1, keepalives_idle=1, keepalives_interval=1, keepalives_count=1, options="-c statement_timeout=1000")
        sid = conn.execute("SELECT system_identifier::text || '@' || inet_server_addr()::text FROM pg_control_system()").fetchone()[0]
    return conn, f"{sid}@{ip}"


LOST_MYSQL = {2003, 2006, 2013, 2055}


def classify(e) -> str:
    """unknown = the commit may or may not have happened; refused = server rejected it."""
    name = type(e).__name__
    if a.engine == "mysql":
        code = e.args[0] if getattr(e, "args", None) and isinstance(e.args[0], int) else None
        return "unknown" if code in LOST_MYSQL or code is None else "refused"
    return "unknown" if name in ("OperationalError", "InterfaceError", "TimeoutError") else "refused"


def write(conn, args):
    if a.engine == "mysql":  # pymysql read_timeout=1 already bounds the wait
        with conn.cursor() as cur:
            cur.execute(SQL, args)
        return
    box = {}

    def w():
        try:
            with conn.cursor() as cur:
                cur.execute(SQL, args)
        except Exception as e:
            box["e"] = e
    th = threading.Thread(target=w, daemon=True); th.start(); th.join(1.0)
    if th.is_alive():  # libpq has no read timeout; statement_timeout cannot fire while the backend is stuck in I/O
        raise TimeoutError("client-side timeout")
    if "e" in box:
        raise box["e"]


acks = open(f"{a.out}/acks.csv", "a", newline="", buffering=1); aw = csv.writer(acks)
errs = open(f"{a.out}/errors.csv", "a", newline="", buffering=1); ew = csv.writer(errs)
i = a.start_id if a.start_id is not None else int(time.time() * 1000) * 1000
period = 1.0 / a.rate
conn, sid = None, None
nxt = time.monotonic()
SQL = "INSERT INTO ledger(id, client_ts, server_id) VALUES (%s, %s, %s)"
while not stop:
    if conn is None:
        try:
            conn, sid = connect()
        except Exception as e:
            ew.writerow([None, f"{time.time():.6f}", "connect", type(e).__name__]); time.sleep(0.02); continue
    i += 1
    t_send = time.time()
    try:
        write(conn, (i, t_send, sid))
        aw.writerow([i, f"{t_send:.6f}", f"{time.time():.6f}", sid])
    except Exception as e:
        ew.writerow([i, f"{time.time():.6f}", classify(e), f"{type(e).__name__}:{getattr(e, 'args', [''])[0]}"])
        if not isinstance(e, TimeoutError):  # a timed-out connection is still in use by its thread: abandon it
            try:
                conn.close()
            except Exception:
                pass
        conn = None
    nxt += period
    d = nxt - time.monotonic()
    if d > 0:
        time.sleep(d)
    else:
        nxt = time.monotonic()
