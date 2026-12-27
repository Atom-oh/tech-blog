#!/usr/bin/env python3
"""EKS 노드의 메타데이터 설정을 읽기만 해서, 일반 파드가 노드의 자격 증명에 닿을 수 있는지 점검한다.

  python3 check-imds.py <클러스터 이름>              AWS CLI v2만 필요. 리전과 프로필은 AWS CLI 설정을 따른다
  python3 check-imds.py <클러스터 이름> --kubectl    hostNetwork 파드와 네트워크 정책 기능도 본다(현재 kubectl 연결 사용)

필요한 권한: eks:DescribeCluster, eks:ListNodegroups, eks:DescribeNodegroup, ec2:DescribeInstances, ec2:DescribeLaunchTemplateVersions
종료 코드: 0 확인한 노드와 설정이 모두 막힘, 10 열린 노드나 설정이 있음, 30 확인하지 못했거나 모르는 것이 있음
켜진 노드가 하나도 없는 Karpenter NodePool과 직접 만든 노드 그룹은 찾지 못한다.
네트워크 정책이 메타데이터 주소를 막고 있는지는 판정하지 않는다."""
import json, subprocess, sys


def read(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError((r.stderr.strip().splitlines() or ["알 수 없는 오류"])[-1])
    return json.loads(r.stdout or "null")


def aws(*a): return read("aws", *a, "--output", "json", "--no-cli-pager")


def judge(o):
    """MetadataOptions 하나를 (상태, 이유)로 바꾼다. 상태는 막힘, 열림, 모름"""
    if o.get("HttpEndpoint") == "disabled": return "막힘", "메타데이터를 꺼 둠"
    tokens, hop = o.get("HttpTokens"), o.get("HttpPutResponseHopLimit")
    if tokens == "optional": return "열림", f"토큰 없는 IMDSv1을 받음(hop limit {hop or '기본값'}이어도 소용없음)"
    if hop and hop > 1: return "열림", f"hop limit {hop}"
    if tokens is None or hop is None: return "모름", "값이 다 적혀 있지 않음. 켜진 서버의 값으로 확인"
    return "막힘", "IMDSv2 필수, hop limit 1"


def judge_group(ami, template):
    """관리형 노드 그룹이 앞으로 켤 노드. template은 시작 템플릿의 내용이고, 템플릿 없이 만든 그룹이면 None"""
    # 기본값 1이 문서로 정해진 것은 템플릿 없는 AL2023뿐이다. https://docs.aws.amazon.com/eks/latest/userguide/al2023.html
    if template is None:
        if (ami or "").startswith("AL2023_"): return "막힘", "시작 템플릿 없음. AL2023의 문서 기본값은 IMDSv2 필수, hop limit 1"
        return "모름", f"시작 템플릿 없음. {ami or '이 AMI'}의 기본값은 문서에서 확인하지 못함"
    state, why = judge(template.get("MetadataOptions", {}))
    if state == "모름": why = "시작 템플릿에 값이 없거나 일부만 있음. 새 노드가 열릴 수 있으니 HttpTokens=required와 HttpPutResponseHopLimit=1을 모두 적어 둘 것"
    return state, why


def main(argv):
    args = [a for a in argv if not a.startswith("-")]
    if len(args) != 1 or set(argv) - set(args) - {"--kubectl"}: print(__doc__); return 2
    name, seen, unknown, others = args[0], [], 0, set()
    try:
        aws("eks", "describe-cluster", "--name", name)
        found = aws("ec2", "describe-instances", "--filters", f"Name=tag-key,Values=kubernetes.io/cluster/{name}", "Name=instance-state-name,Values=running")
        groups = aws("eks", "list-nodegroups", "--cluster-name", name)["nodegroups"]
    except (RuntimeError, OSError) as e: print("확인하지 못함:", e); return 30
    print("지금 켜져 있는 노드")
    nodes = [i for r in found["Reservations"] for i in r["Instances"]]
    for i in nodes:
        tags = {t["Key"]: t["Value"] for t in i.get("Tags", [])}
        state, why = judge(i.get("MetadataOptions", {})); seen.append(state)
        managed, pool = tags.get("eks:nodegroup-name"), tags.get("karpenter.sh/nodepool")
        if not managed: others.add((pool or "직접 관리", "Karpenter EC2NodeClass의 metadataOptions" if pool else "노드를 켜는 시작 템플릿"))
        print(f"  {state}  {i['InstanceId']}  {managed or pool or '직접 관리'}  {why}")
    if not nodes: print("  없음. EKS Auto Mode 노드는 기본으로 목록에 숨겨지며, hop limit이 1로 고정돼 있다"); unknown = 1
    print("앞으로 켤 노드(관리형 노드 그룹의 시작 템플릿)")
    for g in groups:
        try:
            group = aws("eks", "describe-nodegroup", "--cluster-name", name, "--nodegroup-name", g)["nodegroup"]
            lt, role = group.get("launchTemplate"), "노드 역할 " + group.get("nodeRole", "?").split("/")[-1]
            v = aws("ec2", "describe-launch-template-versions", "--launch-template-id", lt["id"], "--versions", lt["version"])["LaunchTemplateVersions"][0]["LaunchTemplateData"] if lt else None
            state, why = judge_group(group.get("amiType"), v)
            print(f"  {state}  {g}  {why}  {role}"); seen.append(state)
        except RuntimeError as e: print(f"  확인하지 못함  {g}: {e}"); unknown = 1
    if not groups: print("  관리형 노드 그룹 없음")
    for pool, where in sorted(others): print(f"  모름  {pool}  관리형 노드 그룹이 아님. {where}에서 확인(EKS Auto Mode 노드라면 1로 고정)"); seen.append("모름")
    print("  Karpenter를 쓰면 EC2NodeClass의 metadataOptions도 확인")
    if "--kubectl" in argv:
        try:
            pods = read("kubectl", "get", "pods", "-A", "-o", "json")["items"]
            host = sorted({(p["metadata"]["namespace"], p["metadata"].get("ownerReferences", [{"name": p["metadata"]["name"]}])[0]["name"]) for p in pods if p["spec"].get("hostNetwork")})
            print("hostNetwork 파드(설정과 상관없이 메타데이터에 닿는다)")
            for ns, owner in host: print(f"  {ns}/{owner}")
            cni = read("kubectl", "get", "daemonset", "aws-node", "-n", "kube-system", "-o", "json")["spec"]["template"]["spec"]["containers"]
            on = any("--enable-network-policy=true" in c.get("args", []) for c in cni)
            print("VPC CNI의 네트워크 정책 기능:", "켜짐" if on else "꺼짐. NetworkPolicy를 만들어도 VPC CNI는 적용하지 않는다")
        except (RuntimeError, OSError) as e: print("kubectl로 확인하지 못함:", e); unknown = 1
    print(f"요약: 막힘 {seen.count('막힘')} · 열림 {seen.count('열림')} · 모름 {seen.count('모름')}")
    return 10 if "열림" in seen else 30 if unknown or "모름" in seen else 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
