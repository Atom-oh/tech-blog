#!/usr/bin/env python3
"""시험 서버에서 도는 탐침. TLS 악수까지만 하고 끊으며 데이터를 보내지 않는다. 결과는 한 줄에 하나씩 JSON.
사용법: probe.py <config.json> <실험> [인자...]"""
import errno, hashlib, json, random, socket, ssl, struct, subprocess, sys, time
from datetime import datetime, timezone

names = {}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def resolve(name, server, src="", qtype=1, timeout=3):
    """DNS 서버에 직접 묻는다. 서버의 로컬 캐시를 거치지 않는다. (주소 목록, 가장 작은 TTL, 걸린 ms, CNAME 유무)"""
    qid = random.randrange(65536)
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack(">HH", qtype, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    if src: s.bind((src, 0))
    t = time.perf_counter()
    try:
        s.sendto(q, (server, 53))
        d = s.recv(4096)
    finally:
        s.close()
    ms = (time.perf_counter() - t) * 1000
    if struct.unpack(">H", d[:2])[0] != qid: raise OSError("다른 질문의 답")

    def skip(i):
        while d[i]:
            if d[i] & 0xC0: return i + 2
            i += d[i] + 1
        return i + 1

    i, ips, ttls, cname = skip(12) + 4, [], [], False
    for _ in range(struct.unpack(">H", d[6:8])[0]):
        i = skip(i)
        typ, _, ttl, n = struct.unpack(">HHIH", d[i:i + 10]); i += 10
        if typ == 1: ips.append(socket.inet_ntoa(d[i:i + 4])); ttls.append(ttl)
        cname = cname or typ == 5
        i += n
    return ips, min(ttls or [-1]), round(ms, 2), cname


def subject(der):
    k = hashlib.sha256(der).hexdigest()
    if k not in names:
        r = subprocess.run(["openssl", "x509", "-inform", "DER", "-noout", "-subject", "-nameopt", "multiline"], input=der, capture_output=True)
        names[k] = next((x.split("=", 1)[1].strip() for x in r.stdout.decode().splitlines() if "commonName" in x), "(이름 없음)")
    return names[k]


def tls(src, ip, sni, timeout=5):
    """한 번 연결한다. reached / blocked-syn / blocked-hello / timeout-* / error"""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # 이름이 다른 서버에 닿았는지 보려는 시험이라 검증을 끈다
    r = {"t": now(), "src": src, "ip": ip, "sni": sni}
    s = socket.socket(); s.settimeout(timeout)
    try:
        s.bind((src, 0))
        t = time.perf_counter()
        try:
            s.connect((ip, 443))
        except ConnectionRefusedError:
            return dict(r, out="blocked-syn", port=s.getsockname()[1])
        except socket.timeout:
            return dict(r, out="timeout-syn", port=s.getsockname()[1])
        r["port"], r["syn_ms"] = s.getsockname()[1], round((time.perf_counter() - t) * 1000, 1)
        try:
            with ctx.wrap_socket(s, server_hostname=sni) as w:
                return dict(r, out="reached", cert=subject(w.getpeercert(True)))
        except (ConnectionResetError, ssl.SSLEOFError, BrokenPipeError):
            return dict(r, out="blocked-hello")
        except socket.timeout:
            return dict(r, out="timeout-hello")
        except ssl.SSLError as e:
            if "ALERT" in str(e): return dict(r, out="reached", cert="(서버가 TLS 경고로 답함)")
            return dict(r, out="error", err=str(e)[:120])
    except OSError as e:
        return dict(r, out="error", err=errno.errorcode.get(e.errno, str(e))[:120])
    finally:
        s.close()


def main():
    cfg = json.load(open(sys.argv[1])); exp, args = sys.argv[2], sys.argv[3:]
    S, T = cfg["src"], cfg["targets"]
    dns = cfg.get("dns") or next(l.split()[1] for l in open("/run/systemd/resolve/resolv.conf") if l.startswith("nameserver"))

    def out(**k): print(json.dumps(dict(exp=exp, **k), ensure_ascii=False), flush=True)

    def ask(name, server=dns, **k):
        try: ips, ttl, ms, cname = resolve(name, server, **k)
        except OSError as e: ips, ttl, ms, cname = [], -1, -1, str(e)[:60]
        out(kind="dns", t=now(), name=name, server=server, ips=ips, ttl=ttl, ms=ms, cname=cname)
        return ips

    def each(case, ip, sni, n, conds=("open", "sni", "policy", "rule"), **k):
        for i in range(n):
            for c in random.sample(conds, len(conds)):
                out(kind="tls", case=case, cond=c, i=i, **k, **tls(S[c], ip, sni)); time.sleep(.05)

    n = int(args[0]) if args and args[0].isdigit() else 10
    if exp == "matrix":
        A = T["allowed"]
        for i in range(n):
            each("1 허용한 이름", ask(A)[0], A, 1)
            each("2 허용하지 않은 이름", ask(T["denied"])[0], T["denied"], 1)
        for name, ip in T["spoof"].items(): each("3 다른 서버, 조회 없음", ip, A, n, dest=name)
        for name, ip in T["spoof"].items():
            for _ in range(20):                      # 답이 돌아가며 바뀌는 이름은 시험할 IP가 답에 나올 때까지 묻는다
                if ip in ask(name): break
                time.sleep(3)
            else: out(kind="note", text=f"{name}: {ip}가 답에 나오지 않음"); continue
            time.sleep(1); each("4 다른 서버, 조회한 뒤", ip, A, n, dest=name)
    elif exp == "shared":                             # 허용한 이름과 같은 IP를 쓰는 다른 이름
        shared, other = T["shared"]; ip = ask(shared)[0]; ALL = ("open", "sni", "policy", "rule", "iponly")
        each("5a 허용한 이름", ip, shared, n, ALL); each("5b 같은 IP의 다른 이름", ip, other, n, ALL)
    elif exp == "fresh":                              # IP가 자주 바뀌는 서비스: 조회하자마자 연결
        seen = set()
        for i in range(n):
            t0 = time.perf_counter(); ips = ask(T["rotating"]); t1 = time.perf_counter()
            if not ips: continue
            new = [x for x in ips if x not in seen]; ip = (new or ips)[0]; seen.update(ips)
            for c in random.sample(("policy", "rule"), 2) + ["open"]:
                gap = round((time.perf_counter() - t1) * 1000, 2)
                out(kind="tls", case="fresh", cond=c, i=i, first_seen=bool(new), gap_ms=gap, **tls(S[c], ip, T["rotating"]))
            time.sleep(1.5)
    elif exp == "otherdns":
        for i in range(n):
            ips = ask(T["rotating"], "8.8.8.8", src=S["open"])
            if ips:
                ip = ips[0]
                for c in ("policy", "rule", "open"): out(kind="tls", case="otherdns", cond=c, i=i, **tls(S[c], ip, T["rotating"]))
                mine = ask(T["rotating"]); out(kind="note", i=i, ip=ip, overlap=ip in mine)
            time.sleep(2)
        each("otherdns-고정 IP", ask(T["allowed"], "8.8.8.8", src=S["open"])[0], T["allowed"], 5)
        ask(T["allowed"], "8.8.8.8", src=S["policy"])   # 검증을 켠 출발지에서 다른 리졸버로 묻는 것 자체는?
    elif exp == "hold":                               # hold <파일> <초>: 한 번만 조회하고 계속 새로 연결
        plan, end = json.load(open(args[0])), time.time() + int(args[1])
        for p in plan: p["ip"] = (ask(p["name"]) or [None])[0]; p["next"] = 0; p["t0"] = time.time()
        while time.time() < end:
            for p in plan:
                if p["ip"] and time.time() >= p["next"]:
                    p["next"] = time.time() + p["every"]
                    for c in ("policy", "iponly", "open"):
                        out(kind="tls", case="hold", cond=c, name=p["name"], ttl=p["ttl"], every=p["every"], age=round(time.time() - p["t0"]), **tls(S[c], p["ip"], T["quiet"]))
            time.sleep(1)
    elif exp == "conn":                               # conn <case> <횟수> <조건,조건> <ip|이름> <sni> [lookup]: 자유롭게 쓰는 한 줄
        case, k, conds, dest, sni = args[:5]
        ip = dest if dest[0].isdigit() else ask(dest)[0]
        each(case, ip, sni, int(k), tuple(conds.split(",")), dest=dest)
    elif exp == "ask":
        for a in args: ask(a)
    else: sys.exit(__doc__)


if __name__ == "__main__": main()
