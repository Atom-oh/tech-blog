#!/usr/bin/env python3
"""아무도 조회한 적 없는 IP를 가리키는 이름을 하나씩 묻고, 답을 받자마자 TCP 연결을 건다. 거부되면 20ms마다 다시 걸어 언제부터 통과하는지 본다.
make <개수>: 이름과 IP를 정해 zone.json에 더하고 바뀐 부분만 출력한다(작업용 서버) / run <개수>: 잰다(시험 서버)"""
import json, os, socket, subprocess, sys, time
from pathlib import Path
Z = "re-14.internal"


def make(n):
    W = Path(os.environ["WORKDIR"]); seen = "".join(p.read_text() for p in (W / "raw").glob("*.jsonl")) + (W / "targets.json").read_text() + (W / "zone.json").read_text()
    ips = [f"3.5.{b}.{c}" for c in range(1, 255) for b in (252, 253, 254)]; ips = [i for i in ips if f'"{i}"' not in seen][:n]
    ch = [{"Action": "CREATE", "ResourceRecordSet": {"Name": f"r{k}.race.{Z}", "Type": "A", "TTL": 60, "ResourceRecords": [{"Value": ip}]}} for k, ip in enumerate(ips)]
    z = json.loads((W / "zone.json").read_text()); z["Changes"] += ch; (W / "zone.json").write_text(json.dumps(z)); json.dump({"Changes": ch}, sys.stdout)


def tcp(ip):
    s = socket.socket(); s.settimeout(2); t = time.time()
    try: s.connect((ip, 443)); return "reached", t
    except ConnectionRefusedError: return "blocked-syn", t
    except OSError: return "timeout", t
    finally: s.close()


def run(n):
    for k in range(n):
        name = f"r{k}.race.{Z}"
        ip = socket.gethostbyname(name); t0 = time.time(); tries = []
        while time.time() - t0 < 5:
            o, t = tcp(ip); tries.append([round((t - t0) * 1000, 2), o])
            if o != "blocked-syn": break
            time.sleep(.02)
        print(json.dumps({"exp": "race", "t": time.strftime("%FT%TZ", time.gmtime(t0)), "name": name, "ip": ip, "tries": tries}), flush=True)


if __name__ == "__main__": {"make": make, "run": run}[sys.argv[1]](int(sys.argv[2]))
