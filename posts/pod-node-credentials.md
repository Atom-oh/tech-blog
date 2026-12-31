---
title: "파드가 가져간 노드 권한의 차단과 회수"
date: 2026-12-26
updated: 2026-12-31
order: 28
description: "EKS 파드 하나가 노드의 권한을 통째로 쓸 수 있을까요? 확인하는 방법, 막는 방법 네 가지의 한계, 이미 유출된 자격 증명을 끊는 데 걸린 시간과 그때 정상 노드가 겪는 일을 서울 리전에서 쟀습니다."
tags: eks, security, iam, kubernetes, reinvent
---

# 파드가 가져간 노드 권한의 차단과 회수

<p class="lead">EKS(AWS의 관리형 Kubernetes) 노드는 메타데이터 서비스 <code>169.254.169.254</code>에서 노드 역할의 임시 자격 증명을 받습니다. 같은 서버에서 도는 파드도 이 주소에 닿으면 <strong>노드와 똑같은 자격 증명을 받습니다.</strong> 앱에 권한을 주지 않았어도 그렇습니다. 내 클러스터의 파드가 메타데이터 서비스에 닿는지, hop limit과 네트워크 정책으로 어떻게 막는지, 이미 가져간 자격 증명은 어떻게 못 쓰게 만드는지를 직접 만든 시험 클러스터에서 쟀습니다.</p>

<div class="callout"><strong>먼저 결론</strong><ul>
<li><b>확인</b>: 노드의 메타데이터 hop limit이 2면 일반 파드가 노드의 권한을 그대로 받습니다. EKS API로 만든 노드는 1이었지만 eksctl로 만든 노드는 2였습니다.</li>
<li><b>막기</b>: hop limit을 1로 바꾸세요. 네트워크 정책은 추가 방어 용도입니다. 새 파드 20개 중 17개는 정책이 걸리기 전 약 1초 사이에 메타데이터에 닿았습니다.</li>
<li><b>끊기</b>: 막아도 이미 가져간 자격 증명은 계속 통합니다. 노드 역할의 세션을 따로 끊어야 합니다. S3는 10분 가까이까지 이따금 통했습니다.</li>
<li><b>회복</b>: 끊으면 정상 노드도 고장 납니다. 이미지 받기는 그대로 두자 4시간 넘게 실패했고, 재부팅한 노드와 새 노드는 바로 정상이었습니다.</li>
</ul></div>

<nav class="toc" markdown="1">

**목차**

1. [파드가 노드 역할을 얻는 경로](#key)
2. [응답이 가는 거리, hop limit](#hop)
3. [만든 방법마다 다른 기본값](#defaults)
4. [내 클러스터 점검하기](#check)
5. [막는 방법과 각각의 한계](#block)
6. [이미 가져갔다면: 세션 끊기](#revoke)
7. [끊은 뒤 정상 노드가 겪는 일](#impact)
8. [사고 때의 순서](#order)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="key">1. 파드가 노드 역할을 얻는 경로</h2>

먼저 이 글에 나오는 말입니다.

- **파드**: Kubernetes에서 앱이 도는 가장 작은 단위. 컨테이너 하나 이상을 묶습니다
- **노드**: 파드들이 올라가는 서버. EKS에서는 보통 EC2 서버입니다
- **네임스페이스**: 클러스터의 리소스를 이름으로 나누는 단위. 표준 NetworkPolicy는 네임스페이스 단위로 적용됩니다
- **노드 역할**: 노드가 AWS를 쓸 때의 신분. 컨테이너 이미지를 받고 파드에 IP를 나눠 줄 권한이 들어 있습니다
- **메타데이터 서비스(IMDS)**: 서버 안에서만 열리는 주소 `169.254.169.254`. 노드 역할의 **임시 자격 증명**(액세스 키 ID, 비밀 액세스 키, 세션 토큰 한 벌이고 몇 시간 뒤 만료됩니다)을 여기서 받습니다

노드의 프로그램은 필요할 때마다 메타데이터 서비스에 요청해 자격 증명을 받아 옵니다. 정상적인 동작입니다. 문제는 **파드도 같은 서버 안에 있다**는 것입니다. 파드가 이 주소에 닿으면 노드와 똑같은 자격 증명을 받습니다.

특별한 기술도 필요 없습니다. AWS SDK는 쓸 수 있는 자격 증명이 없으면 [마지막에 메타데이터 서비스에 물어봅니다](https://docs.aws.amazon.com/sdkref/latest/guide/standardized-credentials.html). 아무 권한도 주지 않은 시험 파드에서 "나는 누구인가"를 물었습니다.

```bash
kubectl run imds-check --rm -i --restart=Never --image=public.ecr.aws/aws-cli/aws-cli:2.35.11 \
  -- sts get-caller-identity --query Arn --output text
```

```text
arn:aws:sts::111122223333:assumed-role/re-28-node/i-EXAMPLE
```

앱에 준 적 없는 노드 역할이 나왔습니다. 시험용 버킷의 가짜 파일도 이 권한으로 읽혔습니다.

re:Invent 2026의 [IND3350 발표](https://youtu.be/U-u1nGpLzyY)에서 Visa가 보여 준 공격 시연이 이 경로를 썼습니다. 허점이 있는 웹 앱이 메타데이터를 대신 읽어 주고, 공격자는 그렇게 얻은 노드의 자격 증명으로 버킷의 파일을 복사했습니다(가짜 데이터). 발표자는 이 공격이 가능한 이유로 설정 하나를 짚었습니다.

> Both the nodes are run with a metadata hop limit of two.
>
> 두 노드 모두 메타데이터 hop limit이 2로 돌고 있습니다.

이 글은 Visa의 시스템을 재현한 것이 아닙니다. 앱을 공격해 침입하는 과정도 다루지 않습니다. 그 설정이 내 클러스터에도 있는지, 있으면 무엇을 해야 하는지만 봅니다.

<h2 id="hop">2. 응답이 가는 거리, hop limit</h2>

요즘 메타데이터 서비스(IMDSv2)는 두 단계로 답합니다. 먼저 `PUT /latest/api/token`으로 **IMDSv2 토큰**을 받고, 그 토큰을 `X-aws-ec2-metadata-token` 헤더에 넣어 요청해야 자격 증명을 줍니다. **hop limit**은 토큰을 담은 응답 패킷이 [네트워크를 몇 구간까지 갈 수 있는지](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html)를 정합니다.

<figure class="diagram" id="fig-hop">
  <a href="/assets/node-cred-hop.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-hop-mobile.svg" width="360" height="500">
    <img class="node-cred-figure" src="/assets/node-cred-hop.svg" width="960" height="472" loading="lazy" alt="파드가 메타데이터 서비스에 토큰을 달라고 한다. hop limit이 1이면 응답이 노드에서 멈춰 일반 파드는 받지 못한다. hop limit이 2면 응답이 노드를 지나 파드까지 간다. hostNetwork 파드는 노드의 네트워크를 그대로 쓰므로 hop limit이 1이어도 받는다.">
  </picture></a>
  <figcaption>응답이 지나는 구간이 hop limit보다 많으면 중간에 버려집니다. IMDSv2가 필수일 때의 그림입니다. <a href="/assets/node-cred-hop.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-hop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

일반 파드는 노드 안에 자기만의 네트워크를 따로 가집니다. 그래서 노드까지 1구간, 파드까지 2구간입니다. 노드 3대에서 확인했습니다.

| 노드 설정 | 일반 파드 | hostNetwork 파드 |
|---|---|---|
| IMDSv2 필수, hop limit 2 | 노드 역할로 버킷을 읽음 (30/30) | 읽음 (30/30) |
| IMDSv2 필수, hop limit 1 | **자격 증명을 못 받음 (15/15)** | 읽음 (15/15) |
| IMDSv1도 허용 | 재지 못함 | 재지 못함 |

**hostNetwork 파드**는 노드의 네트워크를 그대로 쓰는 파드입니다. 응답이 노드에서 끝나 구간이 1이므로 hop limit으로는 막히지 않습니다.

마지막 줄은 이 계정이 막아서 재지 못했습니다. 설정을 바꾸려 하자 `httpTokensEnforced is enabled for this account`라며 거절됐습니다. 계정에서 IMDSv1을 아예 금지하는 [안전장치](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html)이고, 켜 두면 좋은 설정이라 그대로 뒀습니다. 문서로 짐작하면 이렇습니다. IMDSv1은 토큰 없이 바로 답하는데, 문서는 hop limit을 **토큰 응답**의 제한으로 설명합니다. 그래서 IMDSv1을 허용한 노드는 hop limit이 1이어도 막힌다고 믿으면 안 됩니다. 뒤에 나오는 점검 스크립트도 이런 노드를 "열림"으로 셉니다.

### 어느 요청이 막혔는지 나눠 보기

시험 파드의 [probe.py](/assets/data/pod-node-credentials/scripts/probe.py)는 두 요청을 따로 보내고 답을 적습니다. 토큰을 달라는 PUT과, 토큰 없이 보내는 GET입니다. 이 글의 코드에서 `…`는 줄인 곳이고, 한국어 주석은 덧붙인 것입니다.

```python
def token(timeout=2.0):
    return call("api/token", "PUT", {"X-aws-ec2-metadata-token-ttl-seconds": "60"}, timeout)
…
def once(folder):
    v2, tok = token()                 # IMDSv2: 토큰 요청
    v1, _ = call(ROLES)               # IMDSv1 방식: 토큰 없이 역할 이름을 묻는다
```

| 노드와 정책 | 토큰 PUT | 토큰 없는 GET | SDK로 버킷 읽기 |
|---|---|---|---|
| hop limit 2, 정책 없음 | 200 | 401 | 성공 |
| **hop limit 1** | **답 없음** | **401** | `NoCredentialsError` |
| hop limit 2, 네트워크 정책 | 답 없음 | 답 없음 | `NoCredentialsError` |

일반 파드의 결과이고, 같은 칸에서 답이 갈린 적은 없습니다. 401은 [토큰이 없거나 만료됐다는 답](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html)입니다.

가운데 줄이 hop limit의 성격을 보여 줍니다. hop limit을 1로 줄여도 **토큰 없는 GET의 답은 파드까지 왔습니다.** 막힌 것은 PUT의 답뿐이고, 문서의 설명과 같습니다. 문서대로라면 IMDSv1을 허용한 노드에서는 이렇게 토큰 없는 GET으로 역할 이름과 자격 증명을 차례로 받을 수 있습니다(재지 못했습니다). 그래서 `--http-tokens required`와 hop limit 1은 **둘을 함께** 적어야 합니다. 네트워크 정책은 주소 자체를 막으므로 두 요청 모두 답이 없습니다.

답이 없으면 앱은 기다립니다. [문서](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instancedata-data-retrieval.html)는 일부 SDK가 답 없는 IMDSv2 호출을 되풀이한 뒤 IMDSv1로 바꿔 시도하느라 컨테이너에서 늦어질 수 있다고 설명합니다. 앱이 멈춘 듯 느려졌다면 이 대기를 의심해 볼 만합니다.

<div class="callout"><strong>확인 문제 1</strong>앱마다 Pod Identity나 IRSA(둘 다 파드에 전용 역할을 주는 기능)로 권한을 따로 줬습니다. 이제 이 앱은 노드의 자격 증명을 못 받을까요?
<details><summary>답 보기</summary>받을 수 있습니다. SDK가 전용 역할을 <b>먼저</b> 쓸 뿐이고, 메타데이터로 가는 경로는 그대로 열려 있습니다. hop limit 2인 노드에서는 Pod Identity 앱과 IRSA 앱에서도 메타데이터가 IMDSv2 토큰을 내줬습니다(15번씩 모두). 전용 역할을 주는 일과 경로를 막는 일은 따로 해야 합니다.</details></div>

<h2 id="defaults">3. 만든 방법마다 다른 기본값</h2>

"요즘 노드는 기본이 1이라던데요?" 반만 맞습니다. 같은 AL2023(Amazon Linux 2023) 이미지로 세 가지 방법을 써서 노드를 만들어 봤습니다.

<figure class="diagram" id="fig-defaults">
  <a href="/assets/node-cred-defaults.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-defaults-mobile.svg" width="360" height="532">
    <img class="node-cred-figure" src="/assets/node-cred-defaults.svg" width="960" height="392" loading="lazy" alt="AL2023 노드의 hop limit 기본값. EKS API, 시작 템플릿 없음: 1(실측). EKS API, 값이 없는 시작 템플릿: 1(실측). eksctl 0.231.0의 기본값: 2(실측). 시작 템플릿에 커스텀 AMI 지정: 2(문서). Karpenter EC2NodeClass 기본값: 1(문서). EKS Auto Mode: 1(문서, 고정). 모두 IMDSv2 필수다.">
  </picture></a>
  <figcaption>"실측"은 2026년 12월 26일에 EKS 1.37, AMI 1.37.4-20261220으로 방법마다 노드 1대를 만들어 읽은 값입니다. "문서"는 공식 문서의 값입니다. <a href="/assets/node-cred-defaults.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-defaults-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

EKS API로 만들면 시작 템플릿(서버를 켤 때 쓰는 설정 묶음)이 없든, 있는데 값을 안 적었든 **1**이었습니다. 같은 클러스터에 **eksctl**로 만들자 **2**였습니다. eksctl이 템플릿에 2를 직접 적기 때문입니다([소스](https://github.com/eksctl-io/eksctl/blob/v0.231.0/pkg/cfn/builder/nodegroup.go)).

[문서](https://docs.aws.amazon.com/eks/latest/userguide/al2023.html)에 따르면 시작 템플릿에 커스텀 AMI를 지정해도 2가 됩니다. [Karpenter](https://karpenter.sh/docs/concepts/nodeclasses/)의 기본값은 1이고, [EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/automode-learn-instances.html)는 1로 고정돼 바꿀 수 없습니다. Auto Mode가 아니라면 누군가 설정에 2를 적어 뒀을 때 그 값이 적용됩니다. **기본값을 외우기보다 지금 켜진 노드를 보는 편이 빠릅니다.**

<h2 id="check">4. 내 클러스터 점검하기</h2>

[check-imds.py](/assets/data/pod-node-credentials/scripts/check-imds.py)는 읽기만 합니다. AWS CLI v2와 Python이 있으면 됩니다.

```bash
python3 check-imds.py <클러스터 이름> --kubectl
```

시험 클러스터의 실제 출력입니다. 노드 6대 중 2대만 남기고 줄였습니다.

```text
지금 켜져 있는 노드
  열림  i-EXAMPLE1  re-28-hop2  hop limit 2
  열림  i-EXAMPLE2  re-28-hop2  hop limit 2
앞으로 켤 노드(관리형 노드 그룹의 시작 템플릿)
  열림  re-28-hop2  hop limit 2  노드 역할 re-28-node
hostNetwork 파드(설정과 상관없이 메타데이터에 닿는다)
  amazon-guardduty/aws-guardduty-agent
  kube-system/aws-node
  kube-system/eks-pod-identity-agent
  kube-system/kube-proxy
VPC CNI의 네트워크 정책 기능: 켜짐
요약: 막힘 0 · 열림 7 · 모름 0
```

**지금 켜진 노드**와 **앞으로 켤 노드**를 나눠 봅니다. 켜진 노드만 고치면, 노드가 교체될 때 템플릿의 값으로 되돌아갑니다. 종료 코드는 확인한 것이 모두 막혔으면 0, 하나라도 열렸으면 10, 확인하지 못했거나 모르는 것이 있으면 30입니다. 네트워크 정책이 막고 있는지는 판정하지 않습니다.

노드 하나의 판정은 `describe-instances`가 돌려주는 `MetadataOptions`로 정합니다.

```python
def judge(o):
    if o.get("HttpEndpoint") == "disabled": return "막힘", …
    tokens, hop = o.get("HttpTokens"), o.get("HttpPutResponseHopLimit")
    if tokens == "optional": return "열림", …      # hop limit이 1이어도 IMDSv1로 열린다고 본다
    if hop and hop > 1: return "열림", f"hop limit {hop}"
    if tokens is None or hop is None: return "모름", …
    return "막힘", "IMDSv2 필수, hop limit 1"
```

메타데이터를 아예 꺼 둔 경우가 아니라면, **막혔다고 말하려면 두 값이 모두 적혀 있어야 합니다.** 시작 템플릿에 값이 빠져 있으면 기본값을 짐작하지 않고 "모름"으로 둡니다. 예외는 템플릿 없이 만든 AL2023 노드 그룹입니다. 문서에 적힌 기본값(IMDSv2 필수, hop limit 1)을 믿고 "막힘"으로 셉니다.

**2026년 12월 27일에 스크립트를 고쳤습니다.** 처음 공개한 버전은 시작 템플릿에 메타데이터 값이 없어도, 켜진 노드만 막혀 있으면 0을 돌려줬습니다. 새 노드는 다시 열릴 수 있으므로 이제 "모름"으로 세고 30을 돌려줍니다. Karpenter 노드나 직접 관리하는 노드가 켜져 있을 때도 새 노드의 설정은 읽지 못하므로 "모름"입니다. **켜진 노드가 하나도 없는 Karpenter NodePool과 직접 만든 노드 그룹은 찾지 못합니다.** 이런 곳이 있다면 0이 나와도 따로 확인하세요.

위 출력은 고치기 전에 기록한 것입니다. 지금 버전은 `앞으로 켤 노드` 끝에 `Karpenter를 쓰면 EC2NodeClass의 metadataOptions도 확인`이라는 줄을 더 찍습니다. 이 글에 실은 나머지 줄과 합계는 그대로입니다.

스크립트 없이 파드 쪽에서 확인하려면 임시 파드로 "나는 누구인가"를 물어봅니다. 노드 역할의 이름이 나오면 열린 것이고, `Unable to locate credentials`가 나오면 막힌 것입니다. 파드가 어느 노드에 뜨느냐에 따라 답이 다를 수 있습니다.

```bash
kubectl run imds-check --rm -i --restart=Never --image=public.ecr.aws/aws-cli/aws-cli:2.35.11 \
  -- sts get-caller-identity --query Arn --output text
```

<h2 id="block">5. 막는 방법과 각각의 한계</h2>

막는 지점은 두 곳입니다. **노드의 설정**(hop limit)과 **파드의 네트워크**(네트워크 정책, 파드가 통신할 상대를 정하는 규칙)입니다. 노드 3대에서 방법마다 시험했습니다.

<figure class="diagram" id="fig-block">
  <a href="/assets/node-cred-block.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-block-mobile.svg" width="360" height="980">
    <img class="node-cred-figure" src="/assets/node-cred-block.svg" width="960" height="540" loading="lazy" alt="막기 전과 막는 방법 네 가지의 비교. 그대로(hop limit 2): 메타데이터에 닿는 파드는 일반 파드(정책을 건 네임스페이스), 일반 파드(다른 네임스페이스), hostNetwork 파드. hop limit 1(노드 설정): 메타데이터에 닿는 파드는 hostNetwork 파드. NetworkPolicy(주소 하나만): 메타데이터에 닿는 파드는 일반 파드(다른 네임스페이스), hostNetwork 파드. NetworkPolicy(169.254 전체): 메타데이터에 닿는 파드는 일반 파드(다른 네임스페이스), hostNetwork 파드, 고장 난 기능은 Pod Identity 앱. ClusterNetworkPolicy: 메타데이터에 닿는 파드는 hostNetwork 파드.">
  </picture></a>
  <figcaption>정책 네 칸은 hop limit 2인 노드에서 쟀습니다. 같은 조건을 9번(hop limit 1은 메타데이터 15번, 앱 3번. 이미지 받기는 3번 이상) 되풀이했고 결과가 갈린 칸은 없습니다. <a href="/assets/node-cred-block.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-block-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### 먼저 할 것: hop limit 1

노드 설정 하나로 그 노드의 모든 네임스페이스가 막힙니다. Pod Identity 앱, IRSA 앱, 이미지 받기는 모두 그대로 됐습니다. 켜진 노드에는 바로 적용할 수 있습니다.

```bash
aws ec2 modify-instance-metadata-options --instance-id <인스턴스 ID> \
  --http-tokens required --http-put-response-hop-limit 1
```

앞으로 켤 노드를 위해 시작 템플릿의 새 버전에도 적습니다. 관리형 노드 그룹은 새 버전으로 업데이트하면 노드를 차례로 교체합니다. 이 방법은 **시작 템플릿을 지정해 만든 그룹**에서만 됩니다. 템플릿 없이 만든 그룹은 [이렇게 바꿀 수 없어](https://docs.aws.amazon.com/eks/latest/userguide/launch-templates.html) 새 그룹을 만들어 옮겨야 합니다. eksctl로 새 그룹을 만들 때는 설정에 `disablePodIMDS: true`를 적습니다. eksctl로 이미 만든 그룹을 고치는 것은 시험하지 않았습니다.

```bash
aws ec2 create-launch-template-version --launch-template-name <템플릿> --source-version <지금 쓰는 버전> \
  --launch-template-data '{"MetadataOptions":{"HttpTokens":"required","HttpPutResponseHopLimit":1}}'
aws eks update-nodegroup-version --cluster-name <클러스터> --nodegroup-name <노드 그룹> \
  --launch-template name=<템플릿>,version=<새 버전>
```

시험 클러스터에서 이 순서로 노드를 모두 교체하는 데 약 20분이 걸렸습니다(7대). 4장의 두 가지 점검을 다시 했습니다. 시험 중에 노드가 6대에서 7대로 늘어 합계가 하나 많습니다.

```text
고치기 전  arn:aws:sts::111122223333:assumed-role/re-28-node/i-EXAMPLE
           요약: 막힘 0 · 열림 7 · 모름 0
고친 뒤    Unable to locate credentials
           요약: 막힘 8 · 열림 0 · 모름 0
```

바꾸기 전에 **메타데이터를 쓰던 앱**이 있는지 보세요. 노드 역할을 쓰던 앱은 이 순간 권한을 잃습니다. 권한은 따로 받았어도 리전이나 VPC ID를 메타데이터에서 읽는 앱은 멈출 수 있습니다. 예를 들어 AWS Load Balancer Controller는 [hop limit을 2 이상으로 두거나 `--aws-region`과 `--aws-vpc-id`를 직접 주라고](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/deploy/installation/) 안내합니다. 제 시험 파드는 리전을 미리 받아서 이런 고장은 보이지 않았습니다. 앱의 권한을 옮기는 방법은 [노드 역할에 붙인 앱 권한을 IRSA와 Pod Identity로 옮긴 글](/eks-workload-identity-migration/)에 있습니다.

### 더할 것: 네트워크 정책

노드 설정을 당장 바꿀 수 없거나 방어를 하나 더 두고 싶을 때 씁니다. 메타데이터 주소만 빼고 모두 허용합니다. IPv4 클러스터용 예시입니다.

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: block-imds, namespace: shop}
spec:
  podSelector: {}
  policyTypes: [Egress]
  egress:
  - to:
    - ipBlock: {cidr: 0.0.0.0/0, except: [169.254.169.254/32]}
```

<div class="callout warn"><strong>이미 다른 정책이 있다면 그대로 붙이지 마세요</strong>NetworkPolicy는 <a href="https://kubernetes.io/docs/concepts/services-networking/network-policies/">허용을 모두 더한 것</a>이 결과가 됩니다. 나가는 통신을 막아 둔 네임스페이스에 이 예시를 붙이면 <b>메타데이터만 빼고 전부 열립니다.</b> 거꾸로 모두 허용하는 정책이 따로 있으면 메타데이터도 막히지 않습니다.</div>

이미 떠 있는 파드에는 명령을 내린 지 0.6~0.7초(10번) 만에 걸렸습니다. 이 시간의 대부분은 `kubectl apply`가 끝나기까지이고, 명령이 끝난 뒤로는 0.1초 안팎이었습니다(계산값의 중앙값 0.07초, 0.02~0.10초). 정책을 지워 다시 열리기까지는 중앙값 0.88초였습니다. 파드 안에서 토큰을 되풀이해 요청하며 바뀐 순간을 적었습니다. 열려 있을 때는 간격이 0.1초쯤이지만, 막혀 있을 때는 답을 0.4초 기다리느라 0.5초쯤입니다. 그래서 다시 열린 때는 이보다 최대 0.5초 빨랐을 수 있습니다.

VPC CNI(파드에 VPC의 IP를 주는 기본 플러그인)는 이 규칙을 노드의 커널에서 도는 작은 프로그램인 [eBPF로 적용합니다](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html). 노드 설정을 바꾸는 hop limit과 달리 파드마다 걸립니다. 그래서 "언제, 어느 파드에 걸렸나"가 문제가 됩니다. 한계는 넷입니다.

**기능이 꺼져 있으면 아무 일도 하지 않습니다.** VPC CNI의 네트워크 정책은 [따로 켜야](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) 합니다. 점검 스크립트의 `--kubectl`이 켜졌는지 보여 줍니다.

**네임스페이스 하나에만 걸립니다.** 다른 네임스페이스의 파드는 그대로 노드의 자격 증명을 받았습니다. 전체에 한 번에 거는 것은 EKS의 `ClusterNetworkPolicy`입니다. AWS가 [바로 이 용도의 예시](https://aws.amazon.com/blogs/containers/enhance-amazon-eks-network-security-posture-with-dns-and-admin-network-policies/)를 공개했습니다. VPC CNI 1.21.1 이상이 필요합니다.

```yaml
apiVersion: networking.k8s.aws/v1alpha1
kind: ClusterNetworkPolicy
metadata: {name: block-imds}
spec:
  tier: Admin
  priority: 10
  subject: {namespaces: {}}
  egress:
  - name: deny-imds
    action: Deny
    to:
    - networks: [169.254.169.254/32]
```

**넓게 막으면 정상 앱이 고장 납니다.** `169.254.0.0/16`을 통째로 막자 Pod Identity 앱이 자격 증명을 못 받았습니다(9/9). Pod Identity는 노드 안의 다른 주소 `169.254.170.23`에서 자격 증명을 나눠 주기 때문입니다.

**새 파드에는 정책이 적용되기 전의 시간이 있습니다.** VPC CNI의 기본 방식(standard)은 파드를 [모두 허용으로 시작하고](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) 정책을 뒤따라 겁니다. 정책을 미리 걸어 두고 새 파드 20개를 띄우자 **17개가 메타데이터에 닿았습니다.** 시작하고 약 0.9초 동안입니다. `ClusterNetworkPolicy`도 20개 중 18개로 비슷했습니다. 같은 앱의 파드가 이미 그 노드에 떠 있으면 9개 중 하나도 닿지 못했습니다. 차단된 채로 시작하는 `strict` 방식도 있습니다. 필요한 통신을 모두 정책으로 열어 줘야 하고, 이 글에서는 재지 않았습니다.

정책이 적용되기 전의 시간은 파드의 첫 명령으로 [probe.py](/assets/data/pod-node-credentials/scripts/probe.py)를 실행해 쟀습니다. 뜨자마자 0.1초 간격으로 20초 동안 토큰을 요청하고, 처음과 마지막으로 성공한 때를 적습니다.

```python
while time.time() - START < seconds:
    at = time.time() - START
    s, _ = token(.4); n += 1
    if s == 200: ok += 1; first = at if first is None else first; last = at
    time.sleep(.1)
```

닿은 17개는 결과가 같았습니다. 시작하자마자 성공해 10번 연달아 토큰을 받았고, 마지막 성공은 0.93~0.96초였습니다. 나머지 3개는 처음부터 한 번도 닿지 못했습니다. 시작하자마자 자격 증명을 찾는 앱이라면 이 1초 안에 토큰을 받을 수 있습니다.

`strict`는 `aws-node` 컨테이너의 환경 변수로 켭니다. [문서](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html)에 따르면 CoreDNS를 포함해 파드가 통신할 **모든 상대**에 정책이 있어야 하고, hostNetwork 파드에는 적용되지 않습니다.

```yaml
env:
- name: NETWORK_POLICY_ENFORCING_MODE
  value: "strict"
```

이 시험에서는 IMDSv2 토큰까지만 받아 봤지만, 이어서 자격 증명도 받을 수 있다고 봐야 합니다. 그리고 한번 받은 자격 증명은 정책이 걸린 뒤에도 통했습니다. 정책을 건 뒤 약 45초 동안 메타데이터에 새로 가는 요청은 68번 모두 막혔지만, 미리 받아 둔 자격 증명으로 버킷을 읽는 요청은 **135번 모두 성공했습니다.**

<div class="callout"><strong>확인 문제 2</strong>클러스터 전체에 네트워크 정책을 걸었습니다. hop limit은 2로 둬도 될까요?
<details><summary>답 보기</summary>권하지 않습니다. 새 파드는 정책이 걸리기 전의 짧은 시간에 자격 증명을 받을 수 있고, 한번 받은 자격 증명은 정책이 걸린 뒤에도 통합니다. hop limit 1을 기본 조치로 하고 네트워크 정책은 추가 방어 용도로 쓰세요.</details></div>

<h2 id="revoke">6. 이미 가져갔다면: 세션 끊기</h2>

메타데이터로 가는 경로를 막아도 이미 복사해 간 자격 증명은 만료될 때까지 유효합니다. 그래서 IAM 정책으로 **"이 시각보다 먼저 발급한 자격 증명은 거부"**라고 정해야 합니다. 메타데이터 서비스가 내주는 임시 자격 증명 한 벌을 **세션**이라고 부릅니다. 세션에는 발급 시각(`aws:TokenIssueTime`)이 붙어 있어서 그렇게 할 수 있습니다. IND3350 발표에서는 "denies any session issued before now"(지금보다 먼저 발급된 세션을 모두 거부한다)라고 설명합니다.

노드 역할에 이 정책을 붙이면 **정상 노드의 자격 증명도 함께 끊깁니다.** 7장을 읽고 실행하세요.

```bash
cutoff=$(date -u +%Y-%m-%dT%H:%M:%SZ)
aws iam put-role-policy --role-name <노드 역할> --policy-name RevokeOlderSessions \
  --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Deny","Action":"*","Resource":"*",
    "Condition":{"DateLessThan":{"aws:TokenIssueTime":"'$cutoff'"}}}]}'
```

IAM 콘솔의 **활성 세션 취소** 버튼도 [같은 방식의 정책](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_revoke-sessions.html)을 붙입니다. 다만 콘솔은 퍼지는 시간을 생각해 약 30초 뒤에 발급될 세션까지 거부합니다. 같은 파드에서 ECR(컨테이너 이미지 저장소)의 로그인을 불러 본 앞뒤입니다. `1`은 로그인 정보를 1개 받았다는 뜻이고, 오류의 뒷부분은 줄였습니다.

```text
끊기 전      1
끊고 2분 뒤  AccessDeniedException: User: arn:aws:sts::111122223333:assumed-role/re-28-node/i-EXAMPLE
             is not authorized to perform: ecr:GetAuthorizationToken on resource: *
             with an explicit deny in an identity-based policy.
```

### 명령이 끝나도 바로 끊기지는 않습니다

<figure class="diagram" id="fig-cut">
  <a href="/assets/node-cred-cut.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-cut-mobile.svg" width="360" height="380">
    <img class="node-cred-figure" src="/assets/node-cred-cut.svg" width="960" height="440" loading="lazy" alt="노드 역할에 세션 끊기 정책을 붙인 뒤 옛 자격 증명으로 부른 호출이 성공한 비율. 4번, 노드 2대, 30초 묶음. S3는 세 클라이언트 합산, EC2 조회는 연결을 유지한 호출. S3 읽기: 처음 30초 81%, 30초~1분 30%, 2분~2분 30초 12%, 5분~5분 30초 5%, 10분~10분 30초 0%. EC2 조회: 처음 30초 93%, 30초~1분 22%, 2분~2분 30초 0%, 5분~5분 30초 0%, 10분~10분 30초 0%.">
  </picture></a>
  <figcaption>정책을 붙인 채 12분씩 4번, 노드 2대에서 0.5초마다 불렀습니다. S3는 연결을 유지한 호출과 매번 새로 연결한 호출을 합쳤고, EC2 조회는 연결을 유지한 호출만이라 두 선의 조건은 같지 않습니다. <a href="/assets/node-cred-cut.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-cut-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

정책을 붙이고 12분씩 지켜보기를 4번 했습니다. 노드 2대에서 각각 재서 관찰은 모두 8개입니다. EC2와 ECR은 처음 받은 자격 증명을 연결을 유지한 채 쓰는 클라이언트로만 불렀습니다. S3는 이 클라이언트, SDK가 자격 증명을 관리하는 클라이언트, 매번 메타데이터에서 자격 증명을 읽어 새로 연결한 클라이언트 중 가장 늦은 성공을 적었습니다. 새 연결 클라이언트의 호출은 끊기 전에 발급된 자격 증명을 쓴 것만 셌습니다. S3의 마지막 성공 중앙값은 차례로 36초, 1분 52초, 9분 41초입니다.

| 마지막으로 통한 때 | 중앙값 | 가장 늦게 |
|---|---|---|
| EC2 조회 | 34초 | 1분 27초 |
| ECR 로그인 | 35초 | 4분 37초 |
| **S3 읽기** | **9분 41초** | **9분 46초** |

S3는 1분 안에 대부분 막혔지만 **거부와 성공이 뒤섞였습니다.** 1분쯤에는 다섯 번에 한 번, 5분쯤에는 스무 번에 한 번꼴로 통했습니다. 10분이 지난 뒤에는 한 번도 통하지 않았습니다.

관찰마다 마지막으로 통한 때를 늘어놓으면 다음과 같습니다. S3는 세 클라이언트를 합친 값이라 EC2·ECR과 조건이 같지 않습니다.

| 호출 | 관찰 8개의 마지막 성공(초) |
|---|---|
| EC2 조회 | 21, 22, 32, 34, 35, 36, 36, 87 |
| ECR 로그인 | 22, 32, 34, 35, 36, 36, 240, 277 |
| S3 읽기 | 379, 392, 578, 580, 581, 582, 583, 586 |

EC2와 ECR은 대개 30초대에 끝나지만 ECR 두 번은 4분 안팎(240초, 277초)까지 통했습니다. S3는 세 클라이언트를 합치면 8번 모두 6분을 넘겼습니다. 새 연결만 보면 옛 자격 증명으로 10분 넘게 부른 6번은 모두 9분을 넘겨 통했습니다. 나머지 2번은 메타데이터가 새 자격 증명을 내주면서 옛 자격 증명의 기록이 46초와 64초에 멈춰, 언제까지 통했을지 알 수 없습니다. 세 클라이언트를 합친 S3 호출이 통한 비율은 시간대별로 이렇게 줄었습니다.

| 끊은 뒤 | 통한 비율 | 호출 수 |
|---|---|---|
| 0~30초 | 81.1% | 1,415 |
| 30~60초 | 29.7% | 1,393 |
| 1분~1분 30초 | 18.1% | 1,304 |
| 3분~3분 30초 | 9.8% | 1,297 |
| 5분~5분 30초 | 4.5% | 1,301 |
| 9분 30초~10분 | 0.5% | 1,288 |
| 10분~12분 | 0% | 5,020 |

**연결을 유지한 호출은 거부됐다가 다시 성공하기도 했습니다.** 노드 하나에서는 같은 자격 증명으로 같은 연결을 쓰는 호출이 30초부터 2분 30초까지 모두 거부됐는데, 3분부터 30초 동안은 한 번도 거부되지 않았고, 4분부터 다시 모두 거부됐습니다. 60초만 지켜봤다면 끊겼다고 적었을 것입니다. 실제로 처음에는 60초씩, 다음에는 150초씩 봤는데 관찰이 끝날 때까지도 성공하는 호출이 있어 [12분으로 늘렸습니다](/assets/data/pod-node-credentials/plan.md).

IAM의 변경은 여러 서버에 [퍼지는 데 시간이 걸립니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/troubleshoot.html#troubleshoot_general_eventual-consistency). 그래서 **한 번 거부된 것을 보고 다 끊겼다고 판단하면 안 됩니다.** 끊은 뒤 20분쯤은 그 역할의 호출을 AWS 호출 기록인 [CloudTrail](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/logging-data-events-with-cloudtrail.html)에서 계속 보세요. 통하는 시간이 10분 가까이 되고, 기록도 [평균 약 5분 늦게](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/how-cloudtrail-works.html) 나타납니다. S3 객체 읽기는 데이터 이벤트를 켜 둔 경우에만 남습니다.

### 이 정책이 막지 못하는 경로

`sts:GetCallerIdentity`는 [거부 정책을 붙여도 호출이 성공합니다](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html). 시험에서도 끊은 지 한 시간 가까이 지난 뒤 옛 세션의 이 호출이 성공했습니다. 문제는 EKS가 [이 호출로 노드의 신분을 확인한다](https://docs.aws.amazon.com/eks/latest/best-practices/identity-and-access-management.html#_controlling_access_to_eks_clusters)는 것입니다. 그래서 훔친 자격 증명으로 AWS는 못 써도, **만료될 때까지 노드의 신분으로 클러스터 API에 로그인하는 경로는 남을 수 있습니다.** 이 경로는 재지 않았고 문서로 짐작한 것입니다. 끊기만으로 끝내지 말고 클러스터의 감사 로그도 함께 보세요. 감사 로그는 [기본으로 꺼져 있어](https://docs.aws.amazon.com/eks/latest/userguide/control-plane-logs.html) 미리 켜 둔 경우에만 남습니다.

노드 역할에 **다른 역할을 맡을 권한**이 있었다면 그쪽도 봐야 합니다. 이 정책은 붙인 역할의 세션에만 걸리므로, 훔친 자격 증명으로 이미 맡은 다른 역할의 세션은 그 역할에서 따로 끊어야 합니다. 시험용 노드 역할에 `sts:AssumeRole` 권한은 주지 않았습니다. 다만 EKS의 [표준 노드 정책](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AmazonEKSWorkerNodePolicy.html)에는 파드의 토큰을 함께 내면 Pod Identity 역할의 자격 증명을 받는 권한이 들어 있습니다. IRSA는 노드 역할을 거치지 않지만, 파드의 토큰으로 역할의 자격 증명을 받는 것은 같습니다. **문제의 파드가 Pod Identity나 IRSA를 썼다면 그 역할의 세션도 끊으세요.**

### 메타데이터를 막지 않고 끊으면 다시 받아 갑니다

메타데이터 서비스는 약 1시간마다 새 자격 증명을 내줬습니다. 새 자격 증명은 발급 시각이 끊은 시각보다 늦어서 거절되지 않습니다. hop limit을 2로 둔 채 끊어 봤더니, 노드 6대 중 5대의 파드가 **5분 안에** 새 자격 증명을 받아 다시 버킷을 읽었습니다. 갱신할 때가 마침 가까웠기 때문이고, 나머지 1대는 약 54분 걸렸습니다. **막기가 먼저, 끊기가 다음입니다.**

<h2 id="impact">7. 끊은 뒤 정상 노드가 겪는 일</h2>

이 정책은 훔친 자격 증명과 정상 자격 증명을 구분하지 못합니다. 같은 역할을 쓰는 **모든 노드의 자격 증명**이 함께 끊깁니다. 정책을 붙인 채로 노드 6대를 나눠 회복을 보고, 10분 뒤에 새 노드 1대를 더했습니다.

<figure class="diagram" id="fig-recover">
  <a href="/assets/node-cred-recover.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-recover-mobile.svg" width="360" height="930">
    <img class="node-cred-figure" src="/assets/node-cred-recover.svg" width="960" height="446" loading="lazy" alt="끊은 뒤 기능이 돌아온 때를 조치 다섯 가지로 견준 표. 그대로 둔 노드는 새 파드 IP 22분 뒤, Pod Identity 60분 뒤, 이미지 받기 4.3시간 뒤. 프로파일 재연결도 비슷하고, 시스템 파드 재시작은 Pod Identity가 4.4시간 뒤로 더 늦다(새 파드 IP는 재지 않음). 재부팅은 재부팅한 때부터 세어 모두 3분 안에 돌아왔고 새 노드는 처음부터 정상이다. 노드 Ready와 IRSA 앱은 모두 정상이었다.">
  </picture></a>
  <figcaption>그대로 둔 노드 2대, 재부팅 2대, 새 노드 1대입니다. 인스턴스 프로파일(EC2 서버에 IAM 역할을 전달하는 리소스) 재연결과 시스템 파드 재시작은 1대씩이고, 재시작한 노드는 그 전에 프로파일도 다시 연결했습니다. 1.5~4분 간격으로 새 파드를 띄워 확인했습니다. <a href="/assets/node-cred-recover.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-recover-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**겉으로는 멀쩡해 보입니다.** 노드는 내내 `Ready`였습니다. 노드 역할을 쓰지 않는 IRSA 앱도 계속 버킷을 읽었습니다. 고장은 **새 파드를 띄울 때** 드러났습니다.

- **새 IP**: 노드가 미리 받아 둔 IP가 떨어지자 `failed to assign an IP address to container`가 나왔습니다. 그대로 둔 노드는 22분, 인스턴스 프로파일을 다시 연결한 노드는 24분 뒤에 스스로 돌아왔습니다. CloudTrail을 보니 IP를 관리하는 프로그램이 옛 세션으로 계속 거부당하다가, 새 세션으로 바꾼 바로 다음 1초에 네트워크 인터페이스를 만들었습니다([아래](#sessions)에서 자세히 봅니다)
- **Pod Identity**: 노드의 에이전트가 노드 역할로 자격 증명을 대신 받아 오기 때문에 함께 멈췄습니다. 약 60분 뒤 돌아왔습니다
- **노드 역할을 쓰는 앱**: SDK로 버킷을 읽던 시험 앱은 처음 몇 분만 이따금 통했고, 그 뒤로 관찰을 마친 4시간 22분까지 거부됐습니다. SDK도 받아 둔 자격 증명을 만료가 가까워질 때까지 다시 쓰기 때문입니다
- **이미지 받기**: 시스템 기능 가운데 가장 오래갔습니다. 그대로 둔 노드에서는 `403`으로 실패하다가 **4시간 18분 뒤**에야 돌아왔습니다. 끊기 전에 받은 적이 없는 다른 저장소의 이미지도 있습니다. 재부팅하지 않은 노드 4대는 끊은 직후 이 이미지를 한두 번 받았지만, 그 뒤로는 `403`으로 실패해 관찰을 마친 4시간 22분까지 받지 못했습니다. 끊은 직후, 거부가 퍼지기 전에 로그인한 것으로 보입니다(추정)

메타데이터가 새 자격 증명을 내줘도 소용이 없었습니다. 프로그램들이 **예전 자격 증명을 메모리에 저장해 두고 쓰기** 때문입니다. 노드에서 파드를 띄우는 프로그램인 kubelet은 ECR 로그인을 [남은 유효 시간의 절반](https://github.com/kubernetes/cloud-provider-aws/blob/cbc2725e94a7b3fcf79fe51ef7636762526e229f/cmd/ecr-credential-provider/main.go) 동안 다시 씁니다. ECR 로그인은 12시간짜리라 길면 6시간입니다. 끊은 때는 노드가 처음 로그인하고 약 1시간 45분 뒤였으니, 4시간 18분은 이 6시간과 맞습니다. 끊기 직전이나 거부가 퍼지기 전에 로그인한 노드는 6시간 가까이 걸릴 수 있습니다. IP와 Pod Identity의 프로그램은 약 1시간에 한 번 새 자격 증명을 다시 읽는 것으로 보입니다(추정). 그렇다면 22분과 60분은 끊은 때가 그 주기의 어디였는지에 따라 달라지는 값입니다.

<h3 id="sessions">CloudTrail로 본 세션이 바뀐 순간</h3>

CloudTrail 기록에는 호출한 세션이 **언제 발급됐는지**(`sessionContext.attributes.creationDate`)가 남습니다. 이것으로 같은 노드의 호출을 옛 세션과 새 세션으로 나눌 수 있습니다. 그대로 둔 노드 한 대(n2)의 기록이고, 시각은 UTC입니다. 끊은 때는 13:32:52입니다.

| 호출 | 세션 발급 | 결과 | 처음~마지막 | 횟수 |
|---|---|---|---|---|
| `DescribeSubnets` | 12:32:10 | 거부 | 13:34:29~13:53:21 | 452 |
| `DescribeSubnets` | **13:33:38** | 성공 | 13:53:26~13:53:29 | 2 |
| `CreateNetworkInterface` | **13:33:38** | 성공 | 13:53:27 | 1 |
| `AssumeRoleForPodIdentity` | 12:32:10 | 거부 | 13:52:34~14:30:12 | 78 |
| `AssumeRoleForPodIdentity` | **13:33:38** | 성공 | 14:33:07~14:34:37 | 2 |

쓸 수 있는 새 세션은 끊은 지 **46초 뒤**에 이미 발급돼 있었습니다. 하지만 IP를 관리하는 프로그램은 그것을 약 20분 뒤에(새 파드를 띄워 확인한 때보다 조금 이릅니다), Pod Identity 에이전트는 약 한 시간 뒤에야 쓰기 시작했습니다. 이 노드에서 회복이 늦은 까닭은 새 자격 증명이 없어서가 아니라 **프로그램이 새 자격 증명으로 바꾸지 않아서**입니다. 다른 한 대(n1)는 달랐습니다. 새 세션이 약 54분 뒤에야 발급됐고, Pod Identity는 그로부터 약 6분 뒤에 성공했습니다. 사고 때 노드별로 이 표를 만들어 보면 어떤 프로그램이 아직 옛 세션을 쓰는지 알 수 있습니다. 집계한 [표 전체](/assets/data/pod-node-credentials/measured/cloudtrail-sessions.tsv)와 [스크립트](/assets/data/pod-node-credentials/scripts/cloudtrail.py)도 올려 두었습니다.

### 통한 방법과 통하지 않은 방법

**인스턴스 프로파일을 다시 연결하는 것은 소용이 없었습니다.** 같은 프로파일을 다시 연결해도 메타데이터는 새 자격 증명을 내주지 않았고, 회복도 그대로 둔 노드와 같았습니다.

**시스템 파드를 다시 시작하는 것은 더 나빴습니다.** 새 자격 증명을 읽게 하려고 45분째에 노드 한 대에서 VPC CNI와 Pod Identity 에이전트의 파드를 지웠습니다. VPC CNI는 노드에 있는 이미지로 바로 다시 떴습니다. 에이전트는 다시 뜨면서 이미지를 저장소에 확인하는데, 그 로그인이 끊긴 상태였습니다. 두 결과의 차이는 `imagePullPolicy` 때문입니다. VPC CNI의 컨테이너는 `IfNotPresent`(노드에 있으면 그대로 씀)이고, 에이전트의 컨테이너는 `Always`(매번 저장소에 확인)였습니다.

```text
NAME                           READY   STATUS
eks-pod-identity-agent-k8gl4   0/1     Init:ImagePullBackOff
```

그대로 둔 노드의 Pod Identity는 60분 뒤에 돌아왔지만, 이 노드는 이미지 받기가 풀린 뒤인 **4시간 22분**에야 돌아왔습니다.

**재부팅과 교체는 통했습니다.** 재부팅한 2대는 1~3분 안에 모든 기능이 돌아왔고, 끊은 뒤에 새로 켠 1대는 처음부터 정상이었습니다. 재부팅하면 그 노드의 파드가 모두 멈췄다 다시 뜹니다. 여러 대라면 차례로 하세요.

<div class="callout"><strong>확인 문제 3</strong>세션을 끊고 5분 뒤 <code>kubectl get nodes</code>를 보니 모두 <code>Ready</code>입니다. 정상 노드에는 피해가 없는 걸까요?
<details><summary>답 보기</summary>아닙니다. kubelet의 신분 확인에 쓰는 <code>GetCallerIdentity</code>는 <a href="https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html">정책으로 거부할 수 없어</a> <code>Ready</code>가 유지됩니다. 새 파드를 하나 띄워 이미지를 받는지, IP를 얻는지, Pod Identity가 되는지 봐야 합니다. 배포나 자동 확장이 일어나는 순간 고장이 드러납니다.</details></div>

<h2 id="order">8. 사고 때의 순서</h2>

<figure class="diagram" id="fig-order">
  <a href="/assets/node-cred-order.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/node-cred-order-mobile.svg" width="360" height="546">
    <img class="node-cred-figure" src="/assets/node-cred-order.svg" width="960" height="324" loading="lazy" alt="1. 막는다: 켜진 노드와 템플릿을 hop limit 1로. 주의할 점: 먼저 끊으면 새 자격 증명을 또 받아 감. 2. 끊는다: 노드 역할에 세션 끊기 정책. 주의할 점: 막기만 하면 가져간 자격 증명이 통함. 3. 바꾼다: 노드를 새것으로 차례로 교체. 주의할 점: 두면 정상 노드가 오래 고장. 4. 좁힌다: 앱 권한을 노드 역할에서 파드 역할로. 주의할 점: 다음 사고의 피해가 그대로.">
  </picture></a>
  <figcaption>1~3단계의 순서를 바꾸거나 빠뜨렸을 때 생기는 일은 시험에서 확인했습니다. 네 번째는 다음 사고에 대비하는 일입니다. <a href="/assets/node-cred-order.svg">데스크톱 그림 확대</a> · <a href="/assets/node-cred-order-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

1. **막는다.** 켜진 노드 모두에 hop limit 1을 적용하고, 시작 템플릿에도 적습니다(5장의 명령). 켜진 노드에는 재부팅 없이 적용됩니다. **문제의 파드도 내리거나 격리합니다.** hostNetwork 파드라면 hop limit으로 막히지 않아 새 자격 증명을 또 받습니다
2. **끊는다.** 노드 역할에 6장의 정책을 붙입니다. 20분쯤 그 역할의 AWS 호출을 지켜보고, 켜 두었다면 클러스터 감사 로그에서 노드 신분의 요청도 봅니다
3. **바꾼다.** 노드를 새 템플릿으로 차례로 교체합니다. 5장의 `update-nodegroup-version`이 이 일을 합니다. 조사할 노드는 교체하기 전에 따로 떼어 디스크를 보존하세요
4. **좁힌다.** 노드 역할에서 앱의 권한을 빼고 파드 역할로 옮깁니다. 이 시험에서 버킷이 읽힌 것은 노드 역할에 버킷 권한이 있었기 때문입니다

정책은 옛 자격 증명이 모두 만료된 뒤에 떼세요. 시험 노드의 자격 증명은 발급하고 6시간에서 6시간 35분쯤 뒤에 만료되도록 나왔습니다. 옛 자격 증명으로 받은 ECR 로그인은 12시간짜리이니 **12시간 넘게 두는 편이** 안전합니다. 먼저 떼면 가져간 자격 증명을 다시 쓸 수 있게 됩니다. 실제로 시험에서 정책을 떼자 같은 자격 증명이 다시 통했습니다.

```bash
aws iam delete-role-policy --role-name <노드 역할> --policy-name RevokeOlderSessions
```

한 역할을 여러 노드 그룹이나 클러스터가 함께 쓰면 끊을 때 모두 영향을 받습니다. **노드 그룹마다 역할을 나눠 두면** 사고 때 끊을 범위가 작아집니다.

알아차리는 쪽은 AWS의 위협 탐지 서비스 GuardDuty가 맡습니다. 노드의 자격 증명이 AWS 밖이나 다른 AWS 계정에서 쓰이면 [알려 줍니다](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-iam.html). 이 탐지는 문서로만 확인했습니다. **같은 노드 안의 파드가 쓰는 것은 이 두 경우가 아닙니다.** 시험을 마친 뒤 클러스터 이름과 노드 역할 이름으로 각각 조회한 GuardDuty 결과는 0건이었습니다. 한 번의 시험이라, 탐지되지 않는다는 증명은 아닙니다. 자격 증명을 [그 서버 밖에서 못 쓰게 하는 정책](https://aws.amazon.com/blogs/security/how-to-use-policies-to-restrict-where-ec2-instance-credentials-can-be-used-from/)도 있습니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 노드를 만든 방법 3가지의 기본값(각 1대), hop limit 1과 2(노드 3대), 네트워크 정책 3가지(노드 3대), 정책이 걸리는 시간(10번), 새 파드에 정책이 적용되기 전의 시간(20개씩), 세션 끊기(12분씩 4번, 노드 2대), 정상 노드의 회복(노드 7대, 4시간 22분) |
| 문서와 소스로만 확인한 것 | 일부 SDK가 IMDSv1로 바꿔 시도한다는 것, VPC CNI가 eBPF로 정책을 거는 것, 커스텀 AMI·Karpenter·Auto Mode의 기본값, GuardDuty의 탐지, kubelet이 ECR 로그인을 다시 쓰는 시간, `strict` 방식, Load Balancer Controller의 조건, 콘솔 버튼의 30초, 템플릿 없는 그룹의 제한 |
| 추정한 것 | IMDSv1을 허용한 노드에서 hop limit 1이 통하지 않는다는 것(토큰 없는 GET의 답이 파드까지 오는 것은 확인), S3 호출이 한동안 이따금 통한 원인이 IAM의 전파라는 것, IP와 Pod Identity의 프로그램이 새 자격 증명을 읽는 주기, 비용, 다른 저장소의 이미지를 받으려고 ECR에 로그인한 때 |
| 확인하지 못한 것 | IMDSv1, 끊은 뒤 훔친 자격 증명으로 클러스터 API에 로그인할 수 있는지, 기존 eksctl 노드 그룹의 수정, 다른 리전과 다른 버전, 큰 클러스터, 실제 공격 |

회복은 **조건마다 노드 1~2대, 한 번**씩 본 것이라 시간을 그대로 믿기보다 순서와 경향으로 읽어 주세요. IP를 모두 소진하려고 파드를 가득 채운 3대에서는 파드 수 한도 때문에 다른 시험 파드가 자주 뜨지 못했습니다. 그 회차는 집계에서 뺐으므로, Pod Identity와 이미지의 결과는 주로 가득 채우지 않은 노드에서 나왔습니다. 새 IP는 채운 노드에서만 쟀고, 15분째에 채운 파드를 2대에서 줄였습니다. 버전은 EKS 1.37, 노드 이미지 1.37.4-20261220(arm64), VPC CNI 1.23.3, Pod Identity 에이전트 애드온 1.4.1입니다. 2026년 12월 26일 서울 리전에서 쟀습니다.

시험은 직접 만든 클러스터와 가짜 데이터로만 했고, 자격 증명을 서버 밖으로 옮기지 않았습니다. 스크립트는 역할 이름과 발급 시각, 성공 여부만 적습니다. 비용은 약 4달러로 추정합니다. 끝난 뒤 자원을 지우고 [없어진 것을 확인했습니다](/assets/data/pod-node-credentials/measured/teardown.txt).

<h2 id="refs">10. 참고 자료</h2>

- 메타데이터: [설정 항목](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html) · [EKS 보안 모범 사례](https://docs.aws.amazon.com/eks/latest/best-practices/identity-and-access-management.html) · [AL2023 노드의 기본값](https://docs.aws.amazon.com/eks/latest/userguide/al2023.html)
- 네트워크 정책: [VPC CNI 설정](https://docs.aws.amazon.com/eks/latest/userguide/cni-network-policy-configure.html) · [ClusterNetworkPolicy 발표](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-eks-enhanced-network-security-policies/)
- 끊기: [역할의 활성 세션 취소](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_revoke-sessions.html)
- 발표: [re:Invent 2026 IND3350](https://youtu.be/U-u1nGpLzyY)
- 이 글의 [스크립트와 원자료](/assets/data/pod-node-credentials/README.md)

