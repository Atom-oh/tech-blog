#!/usr/bin/env python3
"""본 실험. lab.sh tunnel을 켠 상태에서 실행한다. 결과는 $WORKDIR/raw/에 JSONL로 쌓인다(노드는 n1, n2…로 바꿔 적는다).
  measure.py apps      시험 파드를 띄운다
  measure.py matrix    hop limit 2와 1. IMDSv1 허용은 계정이 막으면 거절된 것만 적는다
  measure.py neighbor  hop limit 1에서 다른 네임스페이스의 파드(노드 n3~n5)
  measure.py policy    네트워크 정책 네 가지 상태와, 걸고 푸는 데 걸리는 시간
  measure.py gap       정책이 걸린 뒤 새로 뜬 파드가 시작 직후에 메타데이터에 닿는지
  measure.py leaked    이미 받아 간 자격 증명이 네트워크 정책을 건 뒤에도 통하는지
  measure.py cut [횟수]  세션을 끊는 정책을 붙이고 떼기를 되풀이한다
  measure.py impact [시간]  정책을 붙인 채로 두고 노드의 피해와 회복을 본다"""
import concurrent.futures as cf, datetime, json, os, subprocess, sys, threading, time
from pathlib import Path

HERE, WORK = Path(__file__).resolve().parent, Path(os.environ["WORKDIR"])
RAW = WORK / "raw"; RAW.mkdir(exist_ok=True)
os.environ.setdefault("KUBECONFIG", str(WORK / "kubeconfig")); os.environ["AWS_PAGER"] = ""
CLUSTER, ROLE, POLICY = "re-28-lab", "re-28-node", "RevokeOlderSessions"
ENV = dict(l.split("=", 1) for l in (WORK / "lab.env").read_text().split()); BUCKET = ENV["BUCKET"]
REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")
IMAGE = "public.ecr.aws/lambda/python:3.13"
lock = threading.Lock()


def now(): return datetime.datetime.now(datetime.timezone.utc)
def iso(t=None): return (t or now()).isoformat(timespec="milliseconds")[:23] + "Z"


def run(*a, stdin=None, check=True, timeout=120):
    r = subprocess.run(a, input=stdin, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode: raise RuntimeError(f"{a[:4]}: {r.stderr[-400:]}")
    return r.stdout


def k(*a, tries=4, **kw):
    for i in range(tries):   # 통로가 잠깐 끊겨도 이어 간다
        try: return run("kubectl", "--request-timeout=20s", *a, **kw)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            if i == tries - 1: raise
            time.sleep(2)


def aws(*a, **kw):
    out = run("aws", *a, "--output", "json", **kw)
    return json.loads(out) if out.strip() else None


def keep(name, **row):
    with lock, open(RAW / f"{name}.jsonl", "a") as f: f.write(json.dumps({"t": iso(), **row}, ensure_ascii=False) + "\n")


def nodes(group="re-28-hop2"):
    items = json.loads(k("get", "nodes", "-l", f"eks.amazonaws.com/nodegroup={group}", "-o", "json"))["items"]
    items.sort(key=lambda n: (n["metadata"]["creationTimestamp"], n["metadata"]["name"]))
    return [{"n": f"n{i+1}", "name": n["metadata"]["name"], "id": n["spec"]["providerID"].split("/")[-1],
             "ready": next(c["status"] for c in n["status"]["conditions"] if c["type"] == "Ready")} for i, n in enumerate(items)]


def render(text):
    acct = aws("sts", "get-caller-identity")["Account"]
    for a, b in (("${BUCKET}", BUCKET), ("${REGION}", REGION), ("${ACCOUNT}", acct)): text = text.replace(a, b)
    return text


def config(ns):
    y = run("kubectl", "create", "configmap", "probe", "-n", ns, f"--from-file={HERE/'probe.py'}", "--dry-run=client", "-o", "yaml")
    k("apply", "-f", "-", stdin=y)


def apps():
    k("apply", "-f", "-", stdin=render((HERE / "k8s/apps.yaml").read_text()))
    for ns in ("shop", "other"): config(ns)
    for ns, d in APPS: k("rollout", "status", f"ds/{d}", "-n", ns, "--timeout=150s", timeout=170)


APPS = [("shop", "plain"), ("shop", "hostnet"), ("shop", "withpodid"), ("shop", "withirsa"), ("other", "neighbor")]


def pods(use):
    names = {n["name"]: n["n"] for n in use}; out = []
    for ns, app in APPS:
        for p in json.loads(k("get", "pods", "-n", ns, "-l", f"app={app}", "-o", "json"))["items"]:
            if p["spec"]["nodeName"] in names: out.append((ns, app, p["metadata"]["name"], names[p["spec"]["nodeName"]]))
    return out


def once(test, use, times, only=None, **cond):
    def one(p):
        ns, app, name, n = p; folder = "app" if app.startswith("with") else "node"
        for i in range(times):
            r = json.loads(k("exec", "-n", ns, name, "--", "python3", "/probe/probe.py", "once", folder).strip().splitlines()[-1]); r.pop("t")
            keep(test, **cond, app=app, node=n, run=i + 1, **r)
    todo = [p for p in pods(use) if not only or p[1] in only]
    with cf.ThreadPoolExecutor(9) as ex: list(ex.map(one, todo))


def fresh_pod(name, node, image, ns="lab", sa="default", cmd=None, host=False, wait=45):
    """새 파드 하나를 노드에 띄워 결과를 본다. 이미지는 늘 저장소에 다시 묻는다(Always)"""
    spec = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "namespace": ns, "labels": {"re28": "test"}},
            "spec": {"nodeName": node, "hostNetwork": host, "restartPolicy": "Never", "serviceAccountName": sa, "terminationGracePeriodSeconds": 0, "tolerations": [{"operator": "Exists"}],
                     "containers": [{"name": "c", "image": image, "imagePullPolicy": "IfNotPresent" if cmd else "Always",
                                     "env": [{"name": "BUCKET", "value": BUCKET}, {"name": "AWS_DEFAULT_REGION", "value": REGION}, {"name": "AWS_EC2_METADATA_DISABLED", "value": "true"}],
                                     **({"command": cmd, "volumeMounts": [{"name": "probe", "mountPath": "/probe"}]} if cmd else {})}],
                     "volumes": [{"name": "probe", "configMap": {"name": "probe"}}] if cmd else []}}
    begun = time.time(); res = "pending"
    try:
        k("create", "-f", "-", stdin=json.dumps(spec))
        while time.time() - begun < wait:
            p = json.loads(k("get", "pod", name, "-n", ns, "-o", "json")); cs = p["status"].get("containerStatuses") or [{}]; st = cs[0].get("state", {})
            if cmd and "terminated" in st:
                res = json.loads(k("logs", name, "-n", ns).strip().splitlines()[-1])["s3"]; break
            if not cmd and ("running" in st or "terminated" in st): res = "ok"; break
            why = st.get("waiting", {}).get("reason", "")
            if why in ("ErrImagePull", "ImagePullBackOff"):
                res = why + (" 403" if "403" in st["waiting"].get("message", "") else ""); break
            time.sleep(1.5)
        else:
            ev = json.loads(k("get", "events", "-n", ns, "--field-selector", f"involvedObject.name={name}", "-o", "json"))["items"]
            if any("failed to assign an IP" in e.get("message", "") for e in ev): res = "no-ip"
    except Exception as e: res = "driver:" + type(e).__name__
    try: k("delete", "pod", name, "-n", ns, "--wait=false", "--grace-period=0", "--force")
    except Exception: pass
    return res, round(time.time() - begun, 1)


def eks_image(): return f"602401143452.dkr.ecr.{REGION}.amazonaws.com/eks/pause:3.10"


def lab_ns():
    for ns in ("lab",):
        k("apply", "-f", "-", stdin=json.dumps({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns}})); config(ns)


def healthy(test, use, **cond):
    """막은 뒤에도 노드가 할 일: Ready 유지, 새 파드 시작, 이미지 받기"""
    lab_ns()
    def one(n):
        r, s = fresh_pod(f"pull{n['n']}-{int(time.time())}", n["name"], eks_image()); keep(test, **cond, app="image-pull", node=n["n"], result=r, seconds=s)
    with cf.ThreadPoolExecutor(6) as ex: list(ex.map(one, use))
    for n in nodes(): keep(test, **cond, app="node-ready", node=n["n"], result=n["ready"])


def matrix():
    use = nodes()[:3]
    for tokens, hop in (("required", 2), ("required", 1), ("optional", 2), ("optional", 1), ("required", 2)):
        try:
            for n in use: aws("ec2", "modify-instance-metadata-options", "--instance-id", n["id"], "--http-tokens", tokens, "--http-put-response-hop-limit", str(hop))
        except RuntimeError as e:
            if "httpTokensEnforced" not in str(e): raise
            keep("matrix", tokens=tokens, hop=hop, app="setting", node="-", result="refused: httpTokensEnforced"); continue
        while any(o != [tokens, hop, "applied"] for o in aws("ec2", "describe-instances", "--instance-ids", *[n["id"] for n in use], "--query", "Reservations[].Instances[].MetadataOptions.[HttpTokens,HttpPutResponseHopLimit,State]")): time.sleep(1)
        time.sleep(5)
        c = dict(tokens=tokens, hop=hop); once("matrix", use, 5, ("plain", "hostnet"), **c)
        once("matrix", use, 1, ("withpodid", "withirsa"), **c); healthy("matrix", use, **c); print(c, "끝", flush=True)


def neighbor():
    use = nodes()[2:5]
    def hop(v):
        for n in use: aws("ec2", "modify-instance-metadata-options", "--instance-id", n["id"], "--http-put-response-hop-limit", str(v))
        while any(o != [v, "applied"] for o in aws("ec2", "describe-instances", "--instance-ids", *[n["id"] for n in use], "--query", "Reservations[].Instances[].MetadataOptions.[HttpPutResponseHopLimit,State]")): time.sleep(1)
        time.sleep(5)
    hop(1); once("matrix", use, 5, ("neighbor",), tokens="required", hop=1); hop(2)


def policy():
    use = nodes()[:3]; f = HERE / "k8s"
    for name in (None, "networkpolicy", "networkpolicy-too-wide", "clusternetworkpolicy"):
        if name: k("apply", "-f", str(f / f"{name}.yaml")); time.sleep(8)
        once("policy", use, 3, policy=name or "none"); healthy("policy", use, policy=name or "none")
        if name: k("delete", "-f", str(f / f"{name}.yaml")); time.sleep(8)
        print(name, "끝", flush=True)
    # 걸고 푸는 데 걸리는 시간: 파드 안에서 0.1초마다 본다
    for name in ("networkpolicy", "clusternetworkpolicy"):
        ns, _, pod, n = next(p for p in pods(use) if p[1] == "plain")
        w = subprocess.Popen(["kubectl", "exec", "-n", ns, pod, "--", "python3", "/probe/probe.py", "flips", "68"], stdout=subprocess.PIPE, text=True)
        time.sleep(4)
        for i in range(10):
            for verb in ("apply", "delete"):
                a = time.time(); k(verb, "-f", str(f / f"{name}.yaml")); keep("flips", policy=name, run=i + 1, verb=verb, begun=round(a, 3), done=round(time.time(), 3)); time.sleep(2.2)
        for l in w.communicate()[0].splitlines(): r = json.loads(l); keep("flips", policy=name, reach=r["reach"], at=r["at"])


def gap():
    use = nodes()[:3]; f = HERE / "k8s"
    def pod(name, node, cmd):
        k("create", "-f", "-", stdin=json.dumps({"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "namespace": "shop", "labels": {"re28": "gap"}}, "spec": {
            "nodeName": node, "restartPolicy": "Never", "terminationGracePeriodSeconds": 0, "containers": [{"name": "c", "image": IMAGE, "command": cmd, "volumeMounts": [{"name": "probe", "mountPath": "/probe"}]}],
            "volumes": [{"name": "probe", "configMap": {"name": "probe"}}]}}))
    for name in ("networkpolicy", "clusternetworkpolicy"):
        k("apply", "-f", str(f / f"{name}.yaml")); time.sleep(8)
        go = ["python3", "/probe/probe.py", "gap", "20"]
        for case, title in (("new", "g{0:02d}{1}-x"), ("same", "again{1}-{0:02d}")):   # same: 같은 이름의 파드가 이미 노드에 떠 있다
            tag = "n" if name == "networkpolicy" else "c"
            if case == "same": [pod(f"again{tag}-first{n['n']}", n["name"], ["sleep", "300"]) for n in use]; time.sleep(8)
            names = [(title.format(i, tag), use[i % 3]) for i in range(20 if case == "new" else 9)]
            for b in range(0, len(names), 6):
                part = names[b:b + 6]
                for p, n in part: pod(p, n["name"], go)
                for p, n in part:
                    k("wait", "--for=jsonpath={.status.phase}=Succeeded", f"pod/{p}", "-n", "shop", "--timeout=60s", tries=2, timeout=70)
                    r = json.loads(k("logs", p, "-n", "shop").strip().splitlines()[-1]); r.pop("t"); keep("gap", policy=name, case=case, pod=p, node=n["n"], **r)
                k("delete", "pod", "-n", "shop", *[p for p, _ in part], "--wait=true")
        k("delete", "pod", "-n", "shop", "-l", "re28=gap", "--ignore-not-found"); k("delete", "-f", str(f / f"{name}.yaml")); time.sleep(5)


def leaked():
    use = nodes()[:3]; watcher("leak", use, 1, 70, ns="shop"); time.sleep(15); f = str(HERE / "k8s/networkpolicy.yaml")
    a = iso(); k("apply", "-f", f); keep("leaked-actions", do="apply", begun=a, done=iso()); time.sleep(45)
    collect("leak", use, "leaked", ns="shop"); k("delete", "-f", f); k("delete", "pod", "-n", "shop", *[f"leak{n['n']}-w" for n in use])


def attach():
    cut = now().strftime("%Y-%m-%dT%H:%M:%SZ"); a = now()
    run("aws", "iam", "put-role-policy", "--role-name", ROLE, "--policy-name", POLICY, "--policy-document", json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Deny", "Action": "*", "Resource": "*", "Condition": {"DateLessThan": {"aws:TokenIssueTime": cut}}}]}))
    return cut, iso(a), iso()


def detach():
    a = now(); run("aws", "iam", "delete-role-policy", "--role-name", ROLE, "--policy-name", POLICY); return iso(a), iso()


def watcher(name, use, every, seconds, ns="lab"):
    lab_ns()
    for n in use:
        k("apply", "-f", "-", stdin=json.dumps({"apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"{name}{n['n']}-w", "namespace": ns}, "spec": {"nodeName": n["name"], "terminationGracePeriodSeconds": 0,
            "containers": [{"name": "c", "image": IMAGE, "command": ["python3", "/probe/probe.py", "watch", str(every), str(seconds)], "env": [{"name": "BUCKET", "value": BUCKET}, {"name": "AWS_DEFAULT_REGION", "value": REGION}],
                            "volumeMounts": [{"name": "probe", "mountPath": "/probe"}]}], "volumes": [{"name": "probe", "configMap": {"name": "probe"}}]}}))
    k("wait", "--for=condition=Ready", "pod", "-n", ns, *[f"{name}{n['n']}-w" for n in use], "--timeout=60s", timeout=70)


def collect(name, use, out, ns="lab"):
    for n in use:
        for prev in (["--previous"], []):
            try: text = run("kubectl", "logs", "-n", ns, f"{name}{n['n']}-w", *prev, timeout=180)
            except Exception: continue
            have = set((RAW / f"{out}.jsonl").read_text().splitlines()) if (RAW / f"{out}.jsonl").exists() else set()
            with open(RAW / f"{out}.jsonl", "a") as f:
                for l in text.splitlines():
                    if l.startswith("{"):
                        row = json.dumps({"node": n["n"], **json.loads(l)}, ensure_ascii=False)
                        if row not in have: f.write(row + "\n")


def cut(times="10", hold="150", off="150", name="cut"):   # 60초, 150초로는 S3의 꼬리가 끝까지 보이지 않아 720초도 쟀다(plan.md)
    use = nodes()[:2]; times, hold, off = int(times), int(hold), int(off); watcher("cut", use, .5, times * (hold + off + 3) + 60); time.sleep(15)
    for i in range(times):
        c, a, b = attach(); keep(f"{name}-actions", run=i + 1, do="attach", cutoff=c, begun=a, done=b); time.sleep(hold)
        a, b = detach(); keep(f"{name}-actions", run=i + 1, do="detach", begun=a, done=b); time.sleep(off); print(i + 1, flush=True)
    collect("cut", use, name); k("delete", "pod", "-n", "lab", *[f"cut{n['n']}-w" for n in use])


ARMS = {"n1": "wait", "n2": "wait", "n3": "swap", "n4": "swap", "n5": "reboot", "n6": "reboot"}
FILL = {"n2", "n4", "n6"}   # 이 노드에서는 파드를 IP보다 많이 띄워 IP가 새로 필요하게 만든다. 다른 시험 파드는 노드의 네트워크를 쓴다


def impact(hours="7.5"):
    end = time.time() + float(hours) * 3600; use = nodes()[:6]; own = f"{aws('sts','get-caller-identity')['Account']}.dkr.ecr.{REGION}.amazonaws.com/re-28-pull:1"
    watcher("long", use, 10, float(hours) * 3600 + 900)
    kinds = {"eks-image": dict(image=eks_image()), "own-image": dict(image=own),
             "podid": dict(image=IMAGE, ns="shop", sa="podid", cmd=["python3", "/probe/probe.py", "once", "app"]),
             "irsa": dict(image=IMAGE, ns="shop", sa="irsa", cmd=["python3", "/probe/probe.py", "once", "app"])}
    def cycle(c, which, skip=()):
        def one(job):
            n, kind = job; r, s = fresh_pod(f"{kind}{n['n']}c{c}-t", n["name"], host=n["n"] in FILL, **kinds[kind]); keep("impact", cycle=c, node=n["n"], arm=ARMS.get(n["n"], "new-node"), kind=kind, result=r, seconds=s)
        with cf.ThreadPoolExecutor(14) as ex: list(ex.map(one, [(n, kd) for n in which for kd in kinds if kd not in skip]))
        for n in nodes(): keep("impact", cycle=c, node=n["n"], arm=ARMS.get(n["n"], "new-node"), kind="ready", result=n["ready"])
        try:
            got = {}
            for p in json.loads(k("get", "pods", "-n", "lab", "-l", "re28=fill", "-o", "json"))["items"]:
                got.setdefault(p["metadata"]["labels"]["node"], []).append(p["status"]["phase"] == "Running")
            for n, v in got.items(): keep("impact", cycle=c, node=n, arm=ARMS[n], kind="fill", result=f"{sum(v)}/{len(v)}")
        except Exception: pass
    cycle(0, use, ("own-image",)); time.sleep(20); cycle(1, use, ("own-image",))   # 끊기 전. own-image는 노드가 로그인 정보를 갖지 않게 남겨 둔다
    cutoff, a, b = attach(); t0 = time.time(); keep("impact-actions", do="attach", cutoff=cutoff, begun=a, done=b)
    done, c = set(), 2
    def at(minute, name, fn):
        if name not in done and time.time() - t0 >= minute * 60:
            done.add(name); x = iso(); fn(); keep("impact-actions", do=name, begun=x, done=iso()); print(name, flush=True)
    def fill():
        for n in use:
            if n["n"] in FILL:
                k("apply", "-f", "-", stdin=json.dumps({"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": f"fill{n['n']}", "namespace": "lab"}, "spec": {"replicas": 11, "selector": {"matchLabels": {"node": n["n"]}},
                    "template": {"metadata": {"labels": {"node": n["n"], "re28": "fill"}}, "spec": {"nodeSelector": {"kubernetes.io/hostname": n["name"]}, "terminationGracePeriodSeconds": 0,
                        "containers": [{"name": "c", "image": IMAGE, "command": ["sleep", "infinity"]}]}}}}))
    def swap():
        for n in use:
            if ARMS[n["n"]] == "swap":
                s = aws("ec2", "describe-iam-instance-profile-associations", "--filters", f"Name=instance-id,Values={n['id']}")["IamInstanceProfileAssociations"][0]
                aws("ec2", "replace-iam-instance-profile-association", "--association-id", s["AssociationId"], "--iam-instance-profile", "Arn=" + s["IamInstanceProfile"]["Arn"])
    def reboot(): run("aws", "ec2", "reboot-instances", "--instance-ids", *[n["id"] for n in use if ARMS[n["n"]] == "reboot"])
    def restart(node):   # 노드에서 노드 역할을 쓰는 시스템 파드를 다시 띄운다
        name = next(n["name"] for n in use if n["n"] == node)
        for app in ("k8s-app=aws-node", "app.kubernetes.io/name=eks-pod-identity-agent"): k("delete", "pod", "-n", "kube-system", "-l", app, "--field-selector", f"spec.nodeName={name}")
    def grow(): run("aws", "eks", "update-nodegroup-config", "--cluster-name", CLUSTER, "--nodegroup-name", "re-28-hop2", "--scaling-config", "desiredSize=7")
    while time.time() < end:
        at(0.2, "fill", fill); at(10, "swap", swap); at(10, "reboot", reboot); at(10, "new-node", grow); at(45, "restart-n3", lambda: restart("n3"))
        begun = time.time(); which = nodes(); cycle(c, which); c += 1
        if c % 10 == 0: collect("long", use, "long")
        time.sleep(max(0, (90 if time.time() - t0 < 5400 else 240) - (time.time() - begun)))
    collect("long", use, "long")


if __name__ == "__main__":
    f, *rest = sys.argv[1:] or ["help"]
    fn = {"apps": apps, "matrix": matrix, "neighbor": neighbor, "policy": policy, "gap": gap, "leaked": leaked, "cut": cut, "impact": impact}.get(f)
    sys.exit(__doc__) if not fn else fn(*rest)
