#!/usr/bin/env python3
"""Where is this package installed? Answers present / absent / unknown for EC2 servers, ECR images, and running Pods. Read only.

  find-package.py --name anacron --range '>=2.3-46,<2.3-53.1' --range-for ubuntu:26.10='>=2.3-46,<2.3-50ubuntu1.1' \\
                  --servers tag:Team=web --repos web/ --kube-context my-cluster --file anacron

Servers come from SSM Inventory, images from running Syft on every digest in ECR, Pods from their imageID.
"absent" is only said when a fresh, readable package list exists and the package is not in it. Everything else is "unknown", with the reason.
Needs: aws (ec2:DescribeInstances, ssm:DescribeInstanceInformation, ssm:ListInventoryEntries, ecr read and pull), syft for images, kubectl for Pods.
Exit status: 10 present somewhere, 30 not present but something is unknown, 0 absent everywhere, 2 wrong usage."""
import argparse, concurrent.futures, datetime, json, os, re, subprocess, sys

PRESENT, ABSENT, UNKNOWN = "있음", "없음", "확인 불가"


# ---------- version order: the distribution's rules, not string order ----------
def _order(c): return -1 if c == "~" else 0 if c == "" or c.isdigit() else ord(c) if c.isalpha() else ord(c) + 256


def _deb_part(a, b):
    i = j = 0
    while i < len(a) or j < len(b):
        while (i < len(a) and not a[i].isdigit()) or (j < len(b) and not b[j].isdigit()):
            x, y = _order(a[i:i + 1]), _order(b[j:j + 1])
            if x != y: return -1 if x < y else 1
            i += 1; j += 1
        m, n = re.match(r"\d*", a[i:])[0], re.match(r"\d*", b[j:])[0]; i += len(m); j += len(n)
        if int(m or 0) != int(n or 0): return -1 if int(m or 0) < int(n or 0) else 1
    return 0


def deb_cmp(a, b):
    def split(v):
        e, v = v.split(":", 1) if ":" in v else ("0", v); u, _, r = v.rpartition("-"); return (int(e), u, r) if u else (int(e), v, "0")
    (e1, u1, r1), (e2, u2, r2) = split(a), split(b)
    return (e1 > e2) - (e1 < e2) or _deb_part(u1, u2) or _deb_part(r1, r2)


def _rpm_part(a, b):
    ta, tb = (re.findall(r"~|\^|\d+|[a-zA-Z]+", s) for s in (a, b))
    for k in range(max(len(ta), len(tb))):
        x, y = ta[k] if k < len(ta) else None, tb[k] if k < len(tb) else None
        if x == y: continue
        if "~" in (x, y): return -1 if x == "~" else 1
        if x is None: return -1
        if y is None: return 1
        if "^" in (x, y): return -1 if x == "^" else 1
        if x.isdigit() != y.isdigit(): return 1 if x.isdigit() else -1
        if x.isdigit(): x, y = int(x), int(y)
        if x != y: return -1 if x < y else 1
    return 0


def rpm_cmp(a, b):
    def split(v):
        e, v = v.split(":", 1) if ":" in v else ("0", v); u, _, r = v.partition("-"); return int(e), u, r
    (e1, v1, r1), (e2, v2, r2) = split(a), split(b)
    return (e1 > e2) - (e1 < e2) or _rpm_part(v1, v2) or (_rpm_part(r1, r2) if r1 and r2 else 0)


OPS = {">=": lambda c: c >= 0, "<=": lambda c: c <= 0, ">": lambda c: c > 0, "<": lambda c: c < 0, "=": lambda c: c == 0}


def parse_range(s):
    out = []
    for part in s.split(","):
        m = re.fullmatch(r"\s*(>=|<=|>|<|=)\s*(\S+)\s*", part)
        if not m: raise SystemExit(f"범위를 읽지 못했습니다: {part!r} (예: '>=2.3-46,<2.3-53.1')")
        out.append((m[1], m[2]))
    return out


# ---------- running the tools ----------
def run(*cmd, env=None, timeout=300):
    """(parsed JSON, None) or (None, reason). A failed call is never treated as an empty answer."""
    try: r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env={**os.environ, "AWS_PAGER": "", "AWS_RETRY_MODE": "adaptive", "AWS_MAX_ATTEMPTS": "8", **(env or {})})
    except FileNotFoundError: return None, f"{cmd[0]} 명령이 없음"
    except subprocess.TimeoutExpired: return None, f"{cmd[0]} 시간 초과"
    if r.returncode:
        code = re.search(r"\((\w+)\)", r.stderr); return None, f"{cmd[0]} 실패: " + (code[1] if code else (r.stderr.strip().splitlines() or ["이유 없음"])[-1][:160])
    try: return json.loads(r.stdout), None
    except ValueError: return None, f"{cmd[0]} 응답을 읽지 못함"


def aws(*a): return run("aws", *a, "--output", "json")


class Finder:
    def __init__(self, a):
        self.a, self.rows, self.digests = a, [], {}
        self.default = parse_range(a.range); self.per_os = {k.lower(): parse_range(v) for k, v in (x.split("=", 1) for x in a.range_for)}
        self.cmp = rpm_cmp if a.type == "rpm" else deb_cmp

    def add(self, kind, target, verdict, why, **more): self.rows.append({"kind": kind, "target": target, "verdict": verdict, "why": why, **more})

    def affected(self, version, os_id):
        """os_id is like 'ubuntu:26.10'. A range for that release wins over one for the distribution, then the default."""
        rng = self.per_os.get(os_id) or self.per_os.get(os_id.split(":")[0]) or self.default
        return all(OPS[op](self.cmp(version, v)) for op, v in rng)

    def judge(self, versions, os_id):
        hit = [v for v in versions if self.affected(v, os_id)]
        return (PRESENT, f"{self.a.name} {', '.join(hit)}") if hit else (ABSENT, f"{self.a.name} {', '.join(versions)}은 범위 밖") if versions else (ABSENT, "목록에 없음")

    # ---------- servers ----------
    def servers(self, sel):
        q = [] if sel == "all" else ["--filters", f"Name={sel.split('=', 1)[0]},Values={sel.split('=', 1)[1]}"] if sel.startswith("tag:") else ["--instance-ids", *sel.split(",")]
        d, err = aws("ec2", "describe-instances", *q)
        if err: return self.add("server", sel, UNKNOWN, f"서버 목록을 얻지 못함 ({err})")
        info, info_err = aws("ssm", "describe-instance-information")
        info = {i["InstanceId"]: i for i in (info or {}).get("InstanceInformationList", [])}
        inst = [i for r in d["Reservations"] for i in r["Instances"] if i["State"]["Name"] not in ("terminated", "shutting-down")]
        if not inst: self.add("server", sel, UNKNOWN, "조건에 맞는 서버가 없음")
        with concurrent.futures.ThreadPoolExecutor(4) as p: list(p.map(lambda i: self.server(i, info.get(i["InstanceId"]), info_err), inst))

    def server(self, i, info, info_err):
        iid, state = i["InstanceId"], i["State"]["Name"]; name = next((t["Value"] for t in i.get("Tags", []) if t["Key"] == "Name"), ""); say = lambda v, w: self.add("server", iid, v, w, name=name)
        base = ("ssm", "list-inventory-entries", "--instance-id", iid, "--type-name", "AWS:Application")
        head, err = aws(*base, "--max-results", "1", "--no-paginate")
        if err: return say(UNKNOWN, f"목록 조회 실패 ({err})")
        if not head.get("Entries"): return say(UNKNOWN, "SSM Inventory 목록이 없음" + (", 꺼진 서버" if state != "running" else ", SSM에 등록되지 않은 서버" if not info and not info_err else ""))
        got, err = aws(*base, "--filters", f"Key=Name,Values={self.a.name},Type=Equal")
        if err: return say(UNKNOWN, f"목록 조회 실패 ({err})")
        t = head.get("CaptureTime", ""); age = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 60 if t else 1e9
        os_id = f"{(info or {}).get('PlatformName', '').lower().split(' ')[0]}:{(info or {}).get('PlatformVersion', '')}"
        ext = "." + self.a.type
        mine = [v for v in got.get("Entries", []) if not v.get("PackageId") or v["PackageId"].endswith(ext)]
        if any(not v.get("Version") for v in mine): return say(UNKNOWN, f"{self.a.name}이 목록에 있지만 버전이 적혀 있지 않음 · {t} 수집")
        rpm = self.a.type == "rpm"
        vers = [(f"{v['Epoch']}:" if rpm and v.get("Epoch") and ":" not in v["Version"] else "") + v["Version"] + (f"-{v['Release']}" if rpm and v.get("Release") else "") for v in mine]
        verdict, why = self.judge(vers, os_id); why += f" · {t} 수집"
        if verdict == PRESENT: return say(PRESENT, why + (f" · 지금 {state}" if state != "running" else ""))
        if state != "running": return say(UNKNOWN, f"{why}. 그 뒤 꺼져서 지금 상태를 모름")
        if info_err or not info or info.get("PingStatus") != "Online": return say(UNKNOWN, f"{why}. SSM 연결이 끊겨 지금 상태를 모름")
        if age > self.a.max_age: return say(UNKNOWN, f"{why}. {age:.0f}분 전 목록이라 오래됨")
        say(ABSENT, why)

    # ---------- images ----------
    def registry_env(self, host):
        m = re.fullmatch(r"\d+\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com(\.cn)?", host)
        if not m: return {}
        if host not in self.tokens:
            r = subprocess.run(["aws", "ecr", "get-login-password", "--region", m[1]], capture_output=True, text=True); self.tokens[host] = r.stdout.strip() if r.returncode == 0 else ""
        return {"SYFT_REGISTRY_AUTH_AUTHORITY": host, "SYFT_REGISTRY_AUTH_USERNAME": "AWS", "SYFT_REGISTRY_AUTH_PASSWORD": self.tokens[host]} if self.tokens[host] else {}
    tokens = {}

    def scan(self, ref, arch=None):
        """One image digest -> (verdict, why). arch: the platform to read when the digest is a multi-platform index."""
        d, err = run("syft", "-q", f"registry:{ref}", "-o", "syft-json", *(["--platform", f"linux/{arch}"] if arch else []), env={"SYFT_CHECK_FOR_APP_UPDATE": "false", **({"SYFT_FILE_METADATA_SELECTION": "all"} if self.a.file else {}), **self.registry_env(ref.split("/")[0])})
        if err: return UNKNOWN, f"이미지를 읽지 못함 ({err})"
        arts = d.get("artifacts") or []; dist = d.get("distro") or {}; dist = dist if isinstance(dist, dict) else {}
        verdict, why = self.judge([x["version"] for x in arts if x["name"] == self.a.name and x["type"] == self.a.type], f"{dist.get('id', '')}:{dist.get('versionID') or ''}")
        if verdict == PRESENT: return verdict, why
        read = ((d.get("source") or {}).get("metadata") or {}).get("manifestDigest")
        if not arch and read and read != ref.split("@")[-1]: return UNKNOWN, "멀티 플랫폼 이미지인데 실행한 노드의 아키텍처를 몰라 한 플랫폼만 읽음"
        if self.a.file:
            owned = {self._real(f["path"]) for x in arts for f in ((x.get("metadata") or {}).get("files") or []) if isinstance(f, dict) and f.get("path")}
            loose = [p for p, m in ((f["location"]["path"], f.get("metadata") or {}) for f in d.get("files") or []) if os.path.basename(p) in self.a.file and self._runs(m) and self._real(p) not in owned]
            if loose: return UNKNOWN, f"{loose[0]} 파일은 있지만 어느 패키지의 것인지 기록이 없음"
        if not any(x["type"] in ("deb", "rpm", "apk") for x in arts): return UNKNOWN, "이미지에 운영체제 패키지 기록이 없음"
        return verdict, why

    @staticmethod
    def _runs(m): return m.get("type") != "Directory" and ("mode" not in m or any(int(c) & 1 for c in str(m["mode"])))      # Syft writes 0755 as the number 755; no mode at all counts as runnable

    @staticmethod
    def _real(p): return re.sub(r"^/(bin|sbin|lib)/", r"/usr/\1/", p)      # /sbin is a link to /usr/sbin on today's distributions

    def index_children(self, repo, digest):
        d, err = aws("ecr", "batch-get-image", "--repository-name", repo, "--image-ids", f"imageDigest={digest}")
        try: return [m["digest"] for m in json.loads(d["images"][0]["imageManifest"])["manifests"] if (m.get("platform") or {}).get("os") != "unknown"], None
        except (TypeError, KeyError, IndexError, ValueError): return None, err or "index를 읽지 못함"

    def images(self, prefix):
        d, err = aws("ecr", "describe-repositories")
        if err: return self.add("image", prefix, UNKNOWN, f"저장소 목록을 얻지 못함 ({err})")
        repos = [r for r in d["repositories"] if r["repositoryName"].startswith(prefix)]
        if not repos: self.add("image", prefix, UNKNOWN, "조건에 맞는 저장소가 없음")
        jobs, indexes = [], []
        for r in repos:
            d, err = aws("ecr", "describe-images", "--repository-name", r["repositoryName"])
            if err: self.add("image", r["repositoryName"], UNKNOWN, f"이미지 목록을 얻지 못함 ({err})"); continue
            for im in d["imageDetails"]: (indexes if re.search("index|manifest.list", im.get("imageManifestMediaType", "")) else jobs).append((r, im))
        with concurrent.futures.ThreadPoolExecutor(self.a.jobs) as p: res = list(p.map(lambda x: self.scan(f"{x[0]['repositoryUri']}@{x[1]['imageDigest']}"), jobs))
        for (r, im), v in zip(jobs, res): self.image_row(r, im, v)
        for r, im in indexes:      # a multi-platform tag: its answer is the worst answer among its platforms
            kids, err = self.index_children(r["repositoryName"], im["imageDigest"])
            vs = [self.digests.get(k, (UNKNOWN, "플랫폼 이미지를 찾지 못함")) for k in kids or []]
            v = next((x for want in (PRESENT, UNKNOWN, ABSENT) for x in vs if x[0] == want), (UNKNOWN, err or "플랫폼 이미지가 없음")); self.image_row(r, im, (v[0], v[1] + f" · 멀티 플랫폼 {len(vs)}개"))

    def image_row(self, r, im, v):
        self.digests[im["imageDigest"]] = v; self.add("image", f"{r['repositoryName']}@{im['imageDigest']}", *v, tags=im.get("imageTags", []))

    # ---------- Pods ----------
    def pods(self, context):
        d, err = run("kubectl", *(["--context", context] if context != "current" else []), "get", "pods", "-A", "-o", "json")
        if err: return self.add("pod", context, UNKNOWN, f"Pod 목록을 얻지 못함 ({err})")
        n, _ = run("kubectl", *(["--context", context] if context != "current" else []), "get", "nodes", "-o", "json")
        arch = {x["metadata"]["name"]: x["status"]["nodeInfo"]["architecture"] for x in (n or {}).get("items", [])}; todo = []
        for p in d["items"]:
            s = p.get("status", {})
            if s.get("phase") in ("Succeeded", "Failed"): continue
            seen = {c["name"]: c for k in ("initContainerStatuses", "containerStatuses", "ephemeralContainerStatuses") for c in s.get(k, [])}
            for c in p["spec"].get("initContainers", []) + p["spec"]["containers"] + p["spec"].get("ephemeralContainers", []):
                ref = re.sub(r"^[a-z-]+://", "", seen.get(c["name"], {}).get("imageID", "")); where = f"{p['metadata']['namespace']}/{p['metadata']['name']}/{c['name']}"
                if "@sha256:" not in ref: self.add("pod", where, UNKNOWN, "imageID가 없거나 저장소 digest가 아님", image=c.get("image")); continue
                todo.append((where, ref, c.get("image"), arch.get(p["spec"].get("nodeName"))))
        new = sorted({(r, ar or "") for _, r, _, ar in todo if r.split("@")[1] not in self.digests})
        with concurrent.futures.ThreadPoolExecutor(self.a.jobs) as ex: got = dict(zip(new, ex.map(lambda x: self.scan(x[0], x[1] or None), new)))
        for where, ref, image, ar in todo: self.add("pod", where, *(self.digests.get(ref.split("@")[1]) or got[ref, ar or ""]), image=image, imageID=ref)
        if not d["items"]: self.add("pod", context, UNKNOWN, "Pod가 하나도 없음")


def width(s): return sum(2 if ord(c) > 0x1100 else 1 for c in s)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", required=True, help="정확한 패키지 이름"); p.add_argument("--type", choices=("deb", "rpm"), default="deb")
    p.add_argument("--range", required=True, help="영향 범위. 예: '>=2.3-46,<2.3-53.1'"); p.add_argument("--range-for", action="append", default=[], metavar="OS=RANGE", help="배포판별 범위. 예: ubuntu:26.10='>=2.3-46,<2.3-50ubuntu1.1'")
    p.add_argument("--servers", metavar="SEL", help="tag:키=값, 인스턴스 ID(쉼표로 구분), 또는 all"); p.add_argument("--repos", metavar="PREFIX", help="ECR 저장소 이름의 앞부분. 모든 저장소는 ''")
    p.add_argument("--kube-context", metavar="CTX", help="kubectl context 이름, 또는 current"); p.add_argument("--file", action="append", default=[], help="패키지 기록 없이 있으면 알릴 실행 파일 이름 (이미지)")
    p.add_argument("--max-age", type=float, default=45, help="이보다 오래된 서버 목록의 '없음'은 믿지 않음(분, 기본 45. Inventory 수집 주기보다 조금 길게)"); p.add_argument("--jobs", type=int, default=4); p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.servers is None and a.repos is None and a.kube_context is None: p.error("--servers, --repos, --kube-context 중 하나는 필요합니다")
    f = Finder(a)
    if a.servers is not None: f.servers(a.servers)
    if a.repos is not None: f.images(a.repos)
    if a.kube_context is not None: f.pods(a.kube_context)
    f.rows.sort(key=lambda r: (("server", "image", "pod").index(r["kind"]), (PRESENT, UNKNOWN, ABSENT).index(r["verdict"]), r["target"]))
    if a.json: print(json.dumps(f.rows, ensure_ascii=False, indent=1))
    else:
        for r in f.rows:
            t = re.sub(r"(sha256:[0-9a-f]{12})[0-9a-f]+", r"\1", r["target"]) + (f" ({r['name']})" if r.get("name") else f" [{', '.join(r['tags']) or '태그 없음'}]" if "tags" in r else "")
            print(f"{r['verdict']}{' ' * (10 - width(r['verdict']))}{r['kind']:7}{t}  {r['why']}")
        n = {v: sum(r["verdict"] == v for r in f.rows) for v in (PRESENT, UNKNOWN, ABSENT)}; print(f"\n있음 {n[PRESENT]} · 확인 불가 {n[UNKNOWN]} · 없음 {n[ABSENT]}")
        if any(r["kind"] == "server" and r["verdict"] == ABSENT for r in f.rows): print("서버의 '없음'은 적힌 수집 시각의 상태입니다. 그 뒤에 설치한 것은 다음 수집 전까지 보이지 않습니다.")
    vs = {r["verdict"] for r in f.rows}; sys.exit(10 if PRESENT in vs else 30 if UNKNOWN in vs or not vs else 0)


if __name__ == "__main__": main()
