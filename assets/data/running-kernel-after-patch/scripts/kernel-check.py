#!/usr/bin/python3
"""이 서버에서 실행 중인 커널이 특정 CVE의 수정을 포함하는지 판정합니다. (Amazon Linux 2023 전용)

사용법: sudo python3 -I kernel-check.py CVE-2026-145930 [--json] [--releasever latest]
종료 코드: 0 수정됨 / 10 재부팅 필요 / 20 업데이트 필요 / 30 판단 불가

-I는 같은 폴더에 놓인 다른 파이썬 파일을 root로 불러오지 않게 합니다.
패키지, 설정, 커널을 바꾸지 않습니다. dnf와 rpm이 스스로 남기는 캐시와 로그(/var/cache/dnf, /var/log 등)만 생깁니다.
확신할 근거가 하나라도 없으면 "수정됨"이 아니라 "판단 불가"로 답합니다.
"""
import argparse, json, os, re, subprocess, sys

ROOT = os.environ.get("KERNEL_CHECK_ROOT", "")          # 시험할 때만 바꿉니다
CODES = {"수정됨": 0, "재부팅 필요": 10, "업데이트 필요": 20, "판단 불가": 30}


class Unknown(Exception):
    """판정에 필요한 근거를 얻지 못함"""


def run(*cmd):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=180,
                           env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unknown(f"{cmd[0]} 실행 실패: {e}")
    return p.returncode, p.stdout, p.stderr


def read(path):
    try:
        with open(ROOT + path) as f: return f.read().strip()
    except OSError:
        return None


def raw(path):
    try:
        with open(ROOT + path, "rb") as f: return f.read()
    except OSError:
        return b""


def same_module(name, ko):
    """메모리에 걸린 모듈이 디스크의 파일과 같은 빌드인지. 확인하지 못하면 False.
    패키지를 올려도 이미 걸린 같은 이름의 모듈은 바뀌지 않습니다. srcversion은 서로 다른 라이브 패치끼리도 같아서 쓰지 않고 build ID를 봅니다."""
    note = raw(f"/sys/module/{name}/notes/.note.gnu.build-id")
    return len(note) >= 32 and note[12:16] == b"GNU\0" and note in raw(ko)


def vercmp(a, b):
    """rpm의 버전 비교 규칙. 숫자는 숫자로 비교합니다(244.99 < 244.422)."""
    if a == b: return 0
    x, y = (re.findall(r"\d+|[a-zA-Z]+|~|\^", s) for s in (a, b))
    for i in range(max(len(x), len(y))):
        p, q = (s[i] if i < len(s) else None for s in (x, y))
        if p == q: continue
        for m, less in (("~", True), ("^", False)):     # ~는 빈 문자열보다 작고, ^는 빈 문자열보다 크지만 다른 글자보다 작음
            if p == m: return -1 if less or q is not None else 1
            if q == m: return 1 if less or p is not None else -1
        if p is None: return -1
        if q is None: return 1
        if p.isdigit() != q.isdigit(): return 1 if p.isdigit() else -1
        if p.isdigit(): p, q = int(p), int(q)
        if p != q: return 1 if p > q else -1
    return 0


def evrcmp(a, b):
    for p, q in zip(a, b):
        c = vercmp(p, q)
        if c: return c
    return 0


def show(evr): return f"{evr[1]}-{evr[2]}"


def nevra(text):
    m = re.fullmatch(r"(.+)-(?:(\d+):)?([^-:]+)-([^-]+)\.([^.]+)", text)
    if not m: raise Unknown(f"패키지 이름을 해석하지 못함: {text}")
    return m[1], (m[2] or "0", m[3], m[4])


def packages(*query):
    """rpm 조회 결과를 (이름, EVR) 목록으로. 없으면 빈 목록."""
    rc, out, _ = run("rpm", "-q", "--qf", r"%{NAME} %{EPOCHNUM} %{VERSION} %{RELEASE}\n", *query)
    return [(f[0], tuple(f[1:])) for f in (l.split() for l in out.splitlines()) if len(f) == 4] if rc == 0 else []


def advisories(cve, releasever):
    """공지에 적힌 (공지 번호, 패키지 이름, 수정 EVR). 잠긴 저장소에는 새 공지가 없으므로 releasever를 꼭 넘깁니다."""
    rc, out, err = run("dnf", "-q", f"--releasever={releasever}", "updateinfo", "list", "all", "--cve", cve)
    if rc: raise Unknown("dnf에서 공지를 읽지 못함: " + (err.strip().splitlines() or ["원인 모름"])[-1][:200])
    rows = []
    for l in out.splitlines():
        f = l.split()
        if f and f[0] == "i": f = f[1:]                 # i = 설치된 적 있음. "실행 중"이라는 뜻이 아니므로 쓰지 않음
        if len(f) == 3 and f[0].startswith("ALAS"): rows.append((f[0], *nevra(f[2])))
    return rows


def livepatch(release, rows):
    """이 CVE를 고친다고 공지된 라이브 패치가 지금 커널에 실제로 걸려 있는지. (적용됨, 설명). 걸린 모듈의 빌드를 확인하지 못하면 적용됨은 None"""
    name = "kernel-livepatch-" + re.sub(r"\.amzn2023\.[^.]+$", "", release)
    have = packages(name)
    # 커널 공지에도 그 빌드용 빈 라이브 패치(1.0-0)가 함께 적혀 있음. 수정으로 세지 않도록 라이브 패치 공지만 봄
    fixes = [(a, evr) for a, n, evr in rows if n == name and a.startswith("ALAS2023LIVEPATCH-")]
    if not have: return False, "이 커널용 라이브 패치가 설치돼 있지 않음"
    evr = max_evr([e for _, e in have])
    if evr[2].split(".")[0] == "0": return False, f"{name} {show(evr)}는 패치가 들어 있지 않은 빈 패키지"
    if not fixes: return False, f"{name} 설치됨, 그러나 이 CVE를 고친다는 공지는 없음"
    adv, need = next(f for f in fixes if f[1] == max_evr([e for _, e in fixes]))
    if evrcmp(evr, need) < 0: return False, f"{name} {show(evr)}는 {adv}의 {show(need)}보다 낮음"
    _, out, _ = run("rpm", "-ql", name)
    mods = {os.path.basename(p)[:-3].replace("-", "_"): p for p in out.split() if p.endswith(".ko")}
    off = [m for m in mods if (read(f"/sys/kernel/livepatch/{m}/enabled"), read(f"/sys/kernel/livepatch/{m}/transition")) != ("1", "0")]
    if not mods or off: return False, f"{adv} 패키지는 있지만 커널에 걸려 있지 않음: {', '.join(off) or name}"
    stale = [m for m, ko in mods.items() if not same_module(m, ko)]
    if stale: return None, f"{name} {show(evr)}가 설치돼 있지만, 메모리에 걸린 모듈이 이 패키지의 것인지 확인하지 못함: {', '.join(stale)}"
    return True, f"{adv} 적용 중 ({', '.join(mods)})"


def max_evr(evrs):
    best = evrs[0]
    for e in evrs[1:]:
        if evrcmp(e, best) > 0: best = e
    return best


def next_boot(stream, need):
    """다음 부팅에 쓸 커널이 수정 빌드인지. (True/False, 경로), 확인하지 못하면 (None, "")"""
    try: rc, out, _ = run("grubby", "--default-kernel") if os.geteuid() == 0 or ROOT else (1, "", "")
    except Unknown: rc, out = 1, ""
    path = out.strip(); own = packages("-f", path) if rc == 0 and path else []
    return (own[0][0] == stream and evrcmp(own[0][1], need) >= 0, path) if own else (None, "")


def check(cve, releasever):
    r = {"cve": cve, "running": os.uname().release if not ROOT else run("uname", "-r")[1].strip(), "installed": [], "fixed_build": None,
         "advisory": None, "livepatch": None, "notes": []}
    try:
        osr = read("/etc/os-release") or ""
        if not (re.search(r'^ID="?amzn"?$', osr, re.M) and re.search(r'^VERSION_ID="?2023"?$', osr, re.M)):
            raise Unknown("Amazon Linux 2023이 아님 (컨테이너 안이라면 노드에서 실행하세요)")
        owner = packages("-f", f"/boot/vmlinuz-{r['running']}")
        if len(owner) != 1: raise Unknown("실행 중인 커널이 이 시스템의 rpm 패키지가 아님 (컨테이너 안이거나, 직접 만든 커널이거나, 패키지가 지워짐)")
        stream, running = owner[0]                      # kernel, kernel6.12, kernel6.18 중 하나. 서로 다른 줄기는 비교하지 않음
        r["stream"] = stream
        installed = [e for _, e in packages(stream)]
        r["installed"] = [show(e) for e in installed]
        rows = advisories(cve, releasever)
        fix = [(a, evr) for a, n, evr in rows if n == stream]
        if not fix:
            r["notes"].append(f"방금 나온 공지라면 dnf 캐시가 오래됐을 수 있음 (AL2023 기본 설정은 최대 48시간 동안 다시 씀). sudo dnf --refresh --releasever={releasever} makecache 뒤 다시 실행하세요")
            raise Unknown(f"{stream} 패키지에 대한 {cve} 공지를 찾지 못함. 영향이 없다는 뜻이 아님 "
                          "(네트워크 문제로 공지를 받지 못했거나, CVE 번호가 틀렸거나, 아직 공지 전이거나, 영향이 없음)")   # dnf는 저장소에 닿지 못해도 rc 0과 빈 목록을 냄
        need = max_evr([e for _, e in fix])
        r["advisory"], r["fixed_build"] = next(a for a, e in fix if e == need), show(need)
        patched, r["livepatch"] = livepatch(r["running"], rows)
        if evrcmp(running, need) >= 0: 
            r["verdict"] = "수정됨"; r["reason"] = "실행 중인 커널이 공지의 수정 빌드와 같거나 더 새 빌드"
            good, path = next_boot(stream, need)
            if good is False: r["notes"].append(f"주의: 지금은 수정됐지만 다음에 재부팅하면 수정 빌드가 아닌 커널로 돌아감: {path}")
        elif patched: r["verdict"] = "수정됨"; r["reason"] = "커널 빌드는 옛것이지만 이 CVE의 라이브 패치가 적용 중"
        elif patched is None:
            r["notes"].append("확인 방법: readelf -n <디스크의 .ko>의 Build ID와 sudo xxd -p /sys/module/<모듈>/notes/.note.gnu.build-id의 끝 20바이트를 비교하세요. "
                              "다르면 옛 모듈이 걸려 있는 것이고, 재부팅해야 바뀝니다. kpatch list로는 구분되지 않습니다")
            if installed and evrcmp(max_evr(installed), need) >= 0: r["notes"].append("수정 빌드가 디스크에 있으니, 그 커널로 재부팅하면 이 확인 없이도 해결됩니다")
            raise Unknown("라이브 패치 모듈의 이름은 맞지만, 메모리에 걸린 것이 설치된 개정판인지 확인하지 못함")
        elif installed and evrcmp(max_evr(installed), need) >= 0:
            r["verdict"] = "재부팅 필요"; r["reason"] = "수정 빌드는 디스크에 있지만 메모리에서는 옛 커널이 실행 중"
            good, path = next_boot(stream, need)
            if good is None: r["notes"].append("다음 부팅에 쓸 커널을 확인하지 못함 (root 권한과 grubby가 필요). 재부팅 전에 직접 확인하세요")
            elif not good: r["notes"].append(f"주의: 다음 부팅에 쓸 커널이 수정 빌드가 아님: {path}")
        else: r["verdict"] = "업데이트 필요"; r["reason"] = "수정 빌드가 디스크에도 없음"
        if r["verdict"] == "업데이트 필요":
            if os.path.isdir(ROOT + "/etc/eks"): r["notes"].append("EKS 노드입니다. 노드 안에서 dnf로 올리지 말고 수정된 AMI로 노드를 교체하세요")
            elif read("/etc/dnf/vars/releasever") != "latest":
                r["notes"].append("저장소 버전이 고정돼 있으면 dnf update만으로는 수정 빌드가 보이지 않음. dnf upgrade --releasever=<새 버전>을 쓰세요")
    except Unknown as e:
        r["verdict"], r["reason"] = "판단 불가", str(e)
    return r


def main():
    p = argparse.ArgumentParser(description="실행 중인 커널이 CVE 수정을 포함하는지 판정 (Amazon Linux 2023)")
    p.add_argument("cve"); p.add_argument("--json", action="store_true"); p.add_argument("--releasever", default="latest")
    a = p.parse_args()
    if not re.fullmatch(r"CVE-\d{4}-\d{4,}", a.cve): p.error("CVE-2026-145930 형식으로 적어 주세요")
    r = check(a.cve, a.releasever)
    if a.json: print(json.dumps(r, ensure_ascii=False))
    else:
        for k, v in (("실행 중인 커널", r["running"]), ("설치된 커널", ", ".join(r["installed"]) or "-"), ("공지의 수정 빌드", f"{r['fixed_build']} ({r['advisory']})" if r["fixed_build"] else "-"),
                     ("라이브 패치", r["livepatch"] or "-")): print(f"{k}: {v}")
        print(f"\n판정: {r['verdict']}\n이유: {r['reason']}")
        for n in r["notes"]: print("참고:", n)
    return CODES[r["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
