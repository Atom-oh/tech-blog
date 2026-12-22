---
title: "Pod 단위 워크로드 ID"
date: 2026-12-21
updated: 2026-12-22
description: "같은 IAM 역할을 쓰는 EKS Pod들을 IAM agent and workload identity(프리뷰)로 서로 다른 SPIFFE ID로 나눠, S3 버킷 정책에서 허용·거부하고 CloudTrail에서 추적하고, 그 ID를 세 가지 방법으로 거뒀을 때 몇 초 만에 막히는지 서울 리전에서 실측했습니다."
tags: eks, iam, pod-identity, security, spiffe
---

# Pod 단위 워크로드 ID

<p class="lead">EKS에서 여러 Pod가 IAM 역할 하나를 함께 쓰면, S3는 그 역할만 봅니다. 어느 Pod가 불렀는지 가리려면 CloudTrail의 세션 이름을 뒤져야 하고, 한 Pod만 막으려면 역할을 쪼개야 합니다. re:Invent 2026에서 프리뷰로 나온 <strong>IAM agent and workload identity</strong>는 역할 세션에 워크로드의 이름(SPIFFE ID)을 함께 싣습니다. 이 글에서는 같은 역할을 쓰는 Pod들을 S3 버킷 정책에서 Pod 단위로 허용·거부할 수 있는지, CloudTrail에 그 이름이 어떻게 남는지, 그리고 그 ID를 거두면 몇 초 만에 막히는지를 서울 리전에서 쟀습니다. 측정은 2026년 12월 21일 UTC 05시 20분부터 06시 46분 사이에 했습니다.</p>

<div class="callout warn"><strong>먼저 결론: 버킷 정책은 초 단위, 발급 쪽 회수는 새 Pod부터(S3 접근 기준)</strong>같은 IAM 역할을 쓰는 Pod 세 개 중 <code>research</code> 서비스 계정만 S3 목록을 볼 수 있게 버킷 정책을 쓰자, 3회 모두 <code>research</code>만 성공하고 나머지는 <code>AccessDenied</code>였습니다. ID 없이 같은 역할을 쓰던 대조군에서는 셋 다 성공했습니다. CloudTrail의 <code>userIdentity.onBehalfOf.subject</code>에는 거부된 요청까지 Pod의 ID가 남았습니다. ID를 거두는 방법에 따라 막히는 대상과 시간이 달랐습니다. <strong>버킷 정책에서 거부하면 이미 떠 있는 Pod가 약 2초(5회 중앙값 2.0초) 만에 막혔지만</strong>, 5회 중 4회는 그 뒤 최대 49초 동안 성공이 가끔 섞였습니다. <strong>attestation 정책을 바꾸거나 template을 지우거나 association에서 ID를 끄면, 떠 있는 Pod는 150초 동안 막히지 않았습니다(S3 접근 기준)</strong>. 노드의 에이전트가 역할 세션(만료 6시간)을 Pod별로 캐시해 두고 다시 내주기 때문이고, 로그에 남은 캐시 갱신 주기는 3시간이었습니다. S3 접근은 새로 만든 Pod만 영향을 받았는데, attestation 변경 뒤 5~11초, template 삭제 뒤 6~9초 사이에 만든 Pod부터는 ID는 물론 AWS 자격 증명 자체를 받지 못했고, association을 끄면 바로 다음 Pod부터 ID 없는 역할 세션을 받았습니다. 기본 template의 ID는 서비스 계정 단위라서, 같은 서비스 계정의 Pod를 나누려면 Pod 이름을 넣은 사용자 template이 필요했습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [무엇을, 어떻게 쟀나](#env)
2. [흐름: 역할은 같고 이름은 다르다](#flow)
3. [대조군과 측정 A: 같은 역할, 한 Pod만 거부](#access)
4. [서비스 계정 단위와 Pod 단위](#perpod)
5. [측정 B: CloudTrail에 남는 이름](#trail)
6. [측정 C: 네임스페이스를 와일드카드로 묶기](#wildcard)
7. [측정 D: AWS 밖에서 쓰는 JWT와 X.509](#svid)
8. [측정 E: ID를 거두면 몇 초 만에 막히나](#revoke)
9. [노드 안에서 일어나는 일](#node)
10. [구성하며 막혔던 지점](#pitfalls)
11. [정리와 비용](#cleanup)
12. [참고 자료](#refs)

</nav>

<h2 id="env">1. 무엇을, 어떻게 쟀나</h2>

발표는 SEC394 「AWS IAM for agents: Introducing agent and workload identity」입니다. 발표자는 마지막에 세 가지를 당부했습니다. 첫째가 `"First, give every workload an identity"`, 둘째가 `"access controls grant permissions based upon workload identity or agent identity and not just iam roles"`입니다. 기능은 `"It's available in public preview today as a service"`라고 소개했고, 발표에서는 리전을 말하지 않았습니다. [IAM 사용 설명서](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html)는 프리뷰 동안 모든 상용 리전에서 쓸 수 있다고 적고 있고, [EKS 사용 설명서](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html)는 바레인·UAE 리전을 뺀 상용 리전이라고 적고 있습니다. 같은 주간의 AIM3321 「Govern your whole agent fleet with AWS Agent Registry」에서는 Agent Registry 레코드에 이 기능의 template과 렌더링된 ID가 표시된다고 소개했습니다. Registry는 이번에 재지 않았습니다.

서울에서 `ListWorkloadIdentityProviders`가 응답하고 EKS Pod Identity Agent 애드온 `v1.5.0-eksbuild.3`이 제공되는 것을 확인한 뒤 리소스를 만들었습니다.

<div class="callout"><strong>시험 환경 요약</strong>서울 리전 기존 VPC의 사설 서브넷 두 개에 <strong>사설 엔드포인트 전용</strong> EKS 1.36 클러스터 <code>ep06-wid</code>를 새로 만들고, 관리형 노드 그룹에 t4g.medium 2대(Amazon Linux 2023 ARM, IMDSv2 필수·hop limit 1, 공인 IP 없음)를 붙였습니다. 기존 클러스터는 Pod Identity Agent가 v1.4.0이라 공용 DaemonSet과 노드 역할을 바꿔야 해서 쓰지 않았습니다. 작업 PC는 노드 한 대를 거치는 SSM 포트 포워딩으로 API에 붙었고, 새 VPC·NAT·공인 IP·인바운드 보안 그룹 규칙은 만들지 않았습니다. 모든 Pod는 같은 IAM 역할 <code>ep06-wid-pod-role</code>을 쓰고, 이 역할 자체가 테스트 버킷의 <code>s3:ListBucket</code>과 <code>s3:GetObject</code>를 허용합니다. 탐침 이미지는 <code>public.ecr.aws/aws-cli/aws-cli:2.44.5</code>입니다(이전 버전 CLI에는 workload identity 명령이 없습니다).</div>

provider는 계정 범위, scheme은 SPIFFE, trust domain은 `ep06.lab.internal`로 직접 정했습니다. template은 두 개입니다. 하나는 AWS가 제공하는 EKS 기본 정의(`account-provider-default:1`)로 만든 서비스 계정 단위 template이고, 다른 하나는 경로 끝에 Pod 이름을 붙이고 attestation 정책을 이 클러스터로 좁힌 사용자 template입니다.

| 측정 | 무엇을 | 반복 |
|---|---|---|
| 대조군 | ID 없이 같은 역할을 쓰는 Pod 세 개의 S3 목록 | 1회 × 3 Pod |
| A | 버킷 정책이 `research` ID만 허용할 때 | 3회 × 3 Pod |
| P·S | 같은 서비스 계정의 Pod 두 개를 Pod 단위 template로, 그리고 기존 세션 태그로 나누기 | 3회 × 2 Pod, 1회 × 3 Pod |
| B | CloudTrail에서 ID가 남는 필드와 조회되기까지의 시간 | 3회 × 2 Pod |
| C | 네임스페이스 와일드카드 | 3회 × 3 Pod |
| D | JWT-SVID를 공개 JWKS로 검증, 수명 | RS256·ES384 각 1회, 캐시 2회 |
| E | 버킷 정책 거부, attestation 변경, template 삭제, association 끄기 | 방법마다 5회 |
| X.509 | Private CA 서명 인증서의 URI와 만료, CSR의 SAN을 따르는지 | STS 2회(1시간·기본), 소켓 2회 |

S3 호출은 모두 `aws s3api list-objects-v2`이고, 결과를 성공(`ok`), 거부(`denied`, `AccessDenied`), 자격 증명 오류로 나눠 JSON 한 줄씩 남겼습니다. 스크립트와 원본 결과는 [데이터 폴더](/assets/data/eks-pod-workload-identity/)에 있습니다.

<h2 id="flow">2. 흐름: 역할은 같고 이름은 다르다</h2>

<figure class="diagram" id="flow-figure">
  <a href="/assets/eks-pod-wid-flow.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-pod-wid-flow-mobile.svg" width="360" height="618">
    <img src="/assets/eks-pod-wid-flow.svg" width="960" height="640" loading="lazy" alt="왼쪽 EKS 노드에는 같은 IAM 역할 ep06-wid-pod-role을 쓰는 research-1과 analytics-1 Pod, 그리고 Pod Identity Agent가 있습니다. 가운데에서 EKS Auth가 서비스 계정 토큰을 검증하고 Pod 사실을 보고하면, STS가 template의 attestation 정책을 통과한 Pod의 6시간짜리 역할 세션에 aws:OriginIdentity/Subject와 Issuer를 싣습니다. 오른쪽에서 S3 버킷 정책은 research만 허용하고 analytics는 AccessDenied, CloudTrail은 userIdentity.onBehalfOf에 ID를 남기며, 바깥 서비스는 공개 JWKS로 JWT-SVID를 검증합니다.">
  </picture></a>
  <figcaption>이 측정에서 확인한 값으로 그린 흐름. Pod가 받는 이름은 JWT의 <code>sub</code>, X.509의 URI SAN, 역할 세션의 조건 키에서 같은 값입니다. <a href="/assets/eks-pod-wid-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-pod-wid-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

애플리케이션 쪽에서는 바뀌는 것이 거의 없습니다. Pod Identity association에 `workloadIdentityConfig`(provider ARN과 template ARN)를 넣고 Pod를 다시 띄우면, AWS CLI는 예전과 같은 `AWS_CONTAINER_CREDENTIALS_FULL_URI`(`169.254.170.23`)에서 자격 증명을 받습니다. 달라진 점은 세 가지였습니다.

- 세션 토큰 길이가 1,200자에서 2,040자로 늘었습니다. 만료는 둘 다 약 6시간 뒤입니다([cred-shape-no-wid.txt](/assets/data/eks-pod-workload-identity/results/cred-shape-no-wid.txt), [cred-shape-wid.txt](/assets/data/eks-pod-workload-identity/results/cred-shape-wid.txt)).
- Pod에 `SPIFFE_ENDPOINT_SOCKET=unix:///var/run/secrets/pods.eks.amazonaws.com/workloadidentity/agent.sock` 환경 변수와 CSI 볼륨 `eks-workload-identity-socket`이 들어왔습니다([pod-spec-wid-injected.txt](/assets/data/eks-pod-workload-identity/results/pod-spec-wid-injected.txt)).
- `aws sts get-web-identity-token --token-type JWT_SVID`가 Pod마다 다른 `sub`를 돌려줬습니다. `research-1`은 `spiffe://ep06.lab.internal/ap-northeast-2/eks/ep06-wid/ns/ep06/sa/research`, `analytics-1`은 같은 경로의 `sa/analytics`였습니다.

<h2 id="access">3. 대조군과 측정 A: 같은 역할, 한 Pod만 거부</h2>

먼저 ID를 켜지 않은 상태에서, 버킷 정책 없이 세 Pod가 같은 역할로 S3 목록을 불렀습니다. 셋 다 성공했습니다([A0-control.jsonl](/assets/data/eks-pod-workload-identity/results/A0-control.jsonl)). 역할이 같으니 당연한 결과이고, 이 상태에서 한 Pod만 막으려면 역할을 나눠야 합니다.

다음으로 association 세 개에 ID를 켜고 버킷 정책을 붙였습니다. 이 역할의 세션 중 `research` ID가 아닌 것은 거부합니다. 역할이 같은 계정에 있고 역할 정책이 이미 S3를 허용하므로, 버킷 정책에는 Deny만 두면 됩니다. `aws:PrincipalArn` 조건을 함께 걸어 관리자 등 다른 주체는 영향을 받지 않게 했습니다.

```json
{
  "Sid": "DenyOtherWorkloadsOfPodRole",
  "Effect": "Deny",
  "Principal": "*",
  "Action": ["s3:ListBucket", "s3:GetObject"],
  "Resource": ["arn:aws:s3:::ep06-wid-data-<ACCOUNT_ID>", "arn:aws:s3:::ep06-wid-data-<ACCOUNT_ID>/*"],
  "Condition": {
    "ArnEquals": {"aws:PrincipalArn": "arn:aws:iam::<ACCOUNT_ID>:role/ep06-wid-pod-role"},
    "StringNotEquals": {"aws:OriginIdentity/Subject": "spiffe://ep06.lab.internal/ap-northeast-2/eks/ep06-wid/ns/ep06/sa/research"}
  }
}
```

같은 형태로 `aws:OriginIdentity/Issuer`가 이 provider가 아니면 거부하는 문장을 하나 더 넣었습니다. 문서가 권하는 대로, ID는 provider 안에서만 고유하므로 두 키를 함께 확인합니다. 전체 정책은 [bp-research-only.json](/assets/data/eks-pod-workload-identity/policies/bp-research-only.json)에 있습니다.

| Pod | 네임스페이스 / 서비스 계정 | IAM 역할 | ID 없음, 정책 없음 | `research`만 허용 (3회) |
|---|---|---|---|---|
| `research-1` | `ep06` / `research` | `ep06-wid-pod-role` | 성공 | 성공 3/3 |
| `analytics-1` | `ep06` / `analytics` | 같음 | 성공 | 거부 3/3 |
| `other-research-1` | `ep06-other` / `research` | 같음 | 성공 | 거부 3/3 |

서비스 계정 이름이 같아도 네임스페이스가 다르면 ID가 다르므로 `other-research-1`도 거부됐습니다([A-research-only.jsonl](/assets/data/eks-pod-workload-identity/results/A-research-only.jsonl)). 발표 데모에서 발표자가 `"I run that again with a different service account analytics, and it's not allowed"`라고 보여 준 장면을 같은 결과로 재현했습니다. ID가 없는 세션은 `aws:OriginIdentity/Subject` 키가 없어서 `StringNotEquals`가 참이 되고 Deny에 걸립니다. 측정 E의 association 끄기 결과에서 이를 다시 확인합니다.

<figure class="diagram" id="access-figure">
  <a href="/assets/eks-pod-wid-access.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-pod-wid-access-mobile.svg" width="360" height="966">
    <img src="/assets/eks-pod-wid-access.svg" width="960" height="534" loading="lazy" alt="같은 IAM 역할 ep06-wid-pod-role을 쓰는 다섯 Pod의 S3 목록 결과 표. ID와 버킷 정책이 없을 때는 research-1, analytics-1, other-research-1이 모두 허용되었습니다. Subject를 research로 고정하면 research-1만 3/3 허용, 나머지 둘은 3/3 거부였습니다. 네임스페이스 와일드카드에서는 ep06의 두 Pod가 허용되고 ep06-other의 Pod가 거부되었습니다. Pod 단위 template에서는 worker-a만 허용되고 worker-b는 거부되었고, 세션 태그 kubernetes-pod-name 조건으로도 worker-a만 허용되었습니다.">
  </picture></a>
  <figcaption>정책마다 Pod별 S3 목록 결과. 칸 안의 숫자는 성공 또는 거부 횟수/시도 횟수이고, 빈칸(—)은 그 조건에서 재지 않은 조합입니다. 4장과 비교 상자의 결과도 함께 실었습니다. <a href="/assets/eks-pod-wid-access.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-pod-wid-access-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h2 id="perpod">4. 서비스 계정 단위와 Pod 단위</h2>

제목의 "Pod 단위"에는 단서가 필요합니다. 기본 template의 경로는 `{aws:RequestedRegion}/eks/{ClusterName}/ns/{Namespace}/sa/{ServiceAccount}`라서, <strong>같은 서비스 계정을 쓰는 Pod는 모두 같은 ID를 받습니다</strong>. 앞의 측정 A가 가른 것은 엄밀히 말해 서비스 계정입니다. 같은 서비스 계정의 Pod를 나누려면 경로에 Pod 이름이나 UID를 넣은 사용자 template이 필요합니다. 이 template은 EKS 콘솔이 아니라 IAM 쪽(콘솔, CLI, CloudFormation)에서 만듭니다.

```bash
aws iam create-workload-identity-template --name ep06-eks-pod \
  --workload-identity-provider-arn arn:aws:iam::<ACCOUNT_ID>:workload-identity-provider/ep06-wid \
  --path-pattern '{aws:RequestedRegion}/eks/{aws:WorkloadAttestation/aws/eks/ClusterName}/ns/{aws:WorkloadAttestation/aws/eks/Namespace}/sa/{aws:WorkloadAttestation/aws/eks/ServiceAccount}/pod/{aws:WorkloadAttestation/aws/eks/PodName}' \
  --attestation-policy file://attest-pod.json
```

서비스 계정 `worker`의 association에 이 template을 붙이고 Pod 두 개를 띄우자 ID가 `…/sa/worker/pod/worker-a`와 `…/sa/worker/pod/worker-b`로 갈렸습니다. 버킷 정책에서 `worker-a`만 남기자 3회 모두 `worker-a`만 성공했습니다([P-per-pod-subjects.jsonl](/assets/data/eks-pod-workload-identity/results/P-per-pod-subjects.jsonl), [P-per-pod-access.jsonl](/assets/data/eks-pod-workload-identity/results/P-per-pod-access.jsonl)). Pod 이름은 Deployment가 Pod를 바꿀 때마다 달라지므로, 이런 정책은 StatefulSet처럼 이름이 고정된 Pod에 맞습니다. 같은 이름으로 다시 만든 Pod는 같은 ID를 받는다는 점도 기억해야 합니다.

<div class="callout"><strong>공정하게 비교하면: AWS 안에서는 세션 태그로도 Pod를 나눌 수 있었습니다</strong>EKS Pod Identity는 원래부터 역할 세션에 <code>kubernetes-namespace</code>, <code>kubernetes-service-account</code>, <code>kubernetes-pod-name</code>, <code>kubernetes-pod-uid</code> 같은 세션 태그를 붙입니다. CloudTrail의 <code>AssumeRole</code> 요청에서 이 태그를 확인했고, 버킷 정책을 <code>aws:PrincipalTag/kubernetes-pod-name</code>으로 바꿔도 <code>worker-a</code>만 성공했습니다(<a href="/assets/data/eks-pod-workload-identity/results/S-session-tag.jsonl">S-session-tag.jsonl</a>). 그러니 "같은 역할의 Pod를 S3에서 나눈다"는 것만이 목적이라면 새 기능이 꼭 필요하지는 않습니다. 이번 측정에서 workload identity가 더한 것은 ① 같은 이름을 JWT와 X.509로 AWS 밖까지 들고 나가 검증받을 수 있다는 점, ② 발급 자체를 attestation 정책과 template으로 통제하고 거둘 수 있다는 점, ③ CloudTrail에 <code>onBehalfOf</code>라는 별도 필드로 이름과 발급자가 남는다는 점이었습니다.</div>

<h2 id="trail">5. 측정 B: CloudTrail에 남는 이름</h2>

ID는 두 곳에 남았습니다. 첫째는 Pod가 자격 증명을 받을 때 서울 리전에 기록되는 STS `AssumeRole` 관리 이벤트입니다. `invokedBy`는 `pods.eks.amazonaws.com`이고, `userIdentity.onBehalfOf`에 이름과 발급자, template이 들어 있었습니다(이벤트 원문 [B-assumerole-event.json](/assets/data/eks-pod-workload-identity/results/B-assumerole-event.json)).

```json
"onBehalfOf": {
  "workloadIdentityTemplateArn": "arn:aws:iam::<ACCOUNT_ID>:workload-identity-template/ep06-eks-sa",
  "subject": "spiffe://ep06.lab.internal/ap-northeast-2/eks/ep06-wid/ns/ep06/sa/analytics",
  "subjectType": "workload",
  "issuer": "arn:aws:iam::<ACCOUNT_ID>:workload-identity-provider/ep06-wid"
}
```

둘째는 S3 데이터 이벤트입니다. 같은 `onBehalfOf`가 `ListObjects` 기록에도 있었고, `errorCode: AccessDenied`로 거부된 요청에도 있었습니다. 다만 S3 데이터 이벤트는 CloudTrail 이벤트 기록(Event history)에 나오지 않습니다. 계정에 있던 trail은 관리 이벤트만 기록하고 있어서, 테스트 버킷만 고급 이벤트 선택기로 지정한 단일 리전 trail을 따로 만들었습니다. 거부된 요청의 오류 메시지 자체에는 역할 세션 이름만 나오고 ID는 나오지 않으므로, 누가 거부됐는지는 `onBehalfOf`에서 봐야 합니다.

회차마다 새 Pod 두 개(`research`, `analytics`)를 띄워 S3를 한 번씩 부르고, 그 기록이 조회되기까지 10초 간격으로 확인했습니다. `research`는 성공, `analytics`는 거부된 요청입니다.

| 기록 | 어디서 | 조회되기까지 (6건) |
|---|---|---|
| `AssumeRole` (ID 발급) | 이벤트 기록 `lookup-events`, 서울 | 11.9~114.8초, 중앙값 약 26초 |
| S3 `ListObjects` (허용·거부) | 전용 trail → S3 로그 파일 | 133.5~309.1초, 중앙값 약 278초 |

원본은 [B-cloudtrail-latency.jsonl](/assets/data/eks-pod-workload-identity/results/B-cloudtrail-latency.jsonl)에 있습니다. 사고 대응에서 "어느 Pod가 이 객체를 읽었나"를 물을 때, 데이터 이벤트는 몇 분 늦게 도착한다는 것을 감안해야 합니다.

<h2 id="wildcard">6. 측정 C: 네임스페이스를 와일드카드로 묶기</h2>

발표자는 `"this is a hierarchical identifier so you can use a wildcard"`라고 했습니다. 버킷 정책의 Deny 조건을 `StringNotLike`와 `…/ns/ep06/*`로 바꾸자 `ep06` 네임스페이스의 `research-1`과 `analytics-1`은 3회 모두 성공했고, `ep06-other`의 `other-research-1`은 3회 모두 거부됐습니다([C-ns-wildcard.jsonl](/assets/data/eks-pod-workload-identity/results/C-ns-wildcard.jsonl)). Allow 쪽만 `StringLike`로 바꾸고 Deny를 `StringNotEquals`로 남겨 두면 Deny가 계속 막으므로, 두 문장을 같이 바꿔야 합니다.

<h2 id="svid">7. 측정 D: AWS 밖에서 쓰는 JWT와 X.509</h2>

Pod는 같은 이름을 JWT-SVID로 받아 AWS 밖의 서비스에 보여 줄 수 있습니다. 발표자는 검증에 `"You do not need AWS call to do that"`이라고 했습니다. provider를 만들면 IAM이 RS256과 ES384 서명 키를 하나씩 만들고, 공개 OIDC discovery와 JWKS 주소를 줍니다. 작업 PC에서 JWKS를 한 번 받은 뒤(42~72ms) 서명, `iss`, `aud`, `exp`를 확인했습니다. AWS API는 부르지 않았고, 토큰은 파일에 쓰지 않고 파이프로만 넘겼습니다.

| 경로 | 수명 | 같은 요청을 반복하면 | 검증 |
|---|---|---|---|
| STS `GetWebIdentityToken` (`--token-type JWT_SVID`) | 기본 300초, 요청한 900초도 발급 | 매번 새 `jti` | RS256 0.71ms, ES384 2.5ms. 다른 `aud`와 서명 변조는 거부 |
| 에이전트 소켓 (SPIFFE Workload API) | 3,600초 고정 | 같은 `jti`를 돌려줌(캐시) | 같은 JWKS로 검증 가능 |

([D-jwt-verify.jsonl](/assets/data/eks-pod-workload-identity/results/D-jwt-verify.jsonl), [D-jwt-socket-cache.jsonl](/assets/data/eks-pod-workload-identity/results/D-jwt-socket-cache.jsonl)) 토큰의 클레임은 `iss`, `sub`, `aud`, `exp`, `iat`, `jti` 여섯 개뿐이었습니다. 소켓은 SPIRE 1.16.1의 `spire-agent api fetch jwt`로 불렀습니다. 같은 `jti`를 한 번만 받는 서비스라면 소켓이 아니라 STS 경로를 써야 합니다.

역할 정책에서 `sts:GetWebIdentityToken`을 `aws:OriginIdentity/Subject`가 `…/ns/ep06/*`인 세션에만 허용했으므로, 같은 역할이지만 `ep06-other` 네임스페이스의 Pod는 JWT를 받지 못하고 `AccessDenied`였습니다. 같은 역할 정책 안에서도 ID로 권한을 나눌 수 있다는 뜻입니다.

### X.509-SVID: 같은 이름을 인증서로

발표자는 `"we also introduce X509 certificates within STS service"`라고 했고, 데모에서 SPIRE agent로 받은 인증서를 보여 주며 `"Expiration is 12 hours"`라고 했습니다. 인증서를 받으려면 IAM for agents 전용(service-affiliated) Private CA가 있어야 합니다. 이 CA는 us-east-1에 primary를 만들고 서울로 복제한 뒤, provider에 X.509 outbound signer로 붙였습니다. signer는 붙인 뒤 1시간(06:45:20 UTC)부터 서명을 시작했습니다. 그 전에는 소켓 요청이 `FailedPrecondition`(`RegionalSignerUnavailableException`)이었습니다([H-x509-socket-before-signer.txt](/assets/data/eks-pod-workload-identity/results/H-x509-socket-before-signer.txt)).

`research-1` Pod에서 두 경로로 받았습니다. STS 경로는 `aws sts get-certificate`에 CSR을 넘기는 방식입니다. CSR에는 일부러 다른 서비스 계정 이름(`…/sa/admin`)을 URI SAN으로 넣었습니다.

| 경로 | 걸린 시간 | 유효 기간 | 인증서의 URI SAN |
|---|---|---|---|
| STS `GetCertificate`, `--max-duration-seconds 3600` | 1.36초(CLI 실행 포함) | 발급 5분 전 ~ 발급 1시간 뒤 | `…/ns/ep06/sa/research` |
| STS `GetCertificate`, 기본값 | 1.09초 | 발급 5분 전 ~ 발급 12시간 뒤 | `…/ns/ep06/sa/research` |
| 에이전트 소켓(`spire-agent api fetch x509`) | 0.18초, 3초 뒤 다시 0.04초 | 발급 5분 전 ~ 발급 12시간 뒤 | `…/ns/ep06/sa/research` |

STS는 CSR의 SAN을 무시하고 세션의 ID를 넣었습니다. CSR에서 가져온 것은 공개 키뿐이었습니다(인증서와 CSR의 공개 키 해시가 같았습니다). 인증서의 subject는 비어 있고, 이름은 critical로 표시된 URI SAN에만 있습니다. 용도는 클라이언트·서버 인증 둘 다이고, 서명은 CA 설정대로 P-256 ECDSA였습니다. 소켓으로 두 번 받은 인증서는 일련번호가 같아서, JWT처럼 에이전트가 캐시해 둔 것을 돌려줬습니다. 세 인증서 모두 소켓이 준 trust bundle로 `openssl verify -purpose sslclient`를 통과했습니다. 역할 정책이 `sts:GetCertificate`를 `…/ns/ep06/*`에만 허용하므로 `ep06-other`의 Pod는 `AccessDenied`였습니다([H-x509.jsonl](/assets/data/eks-pod-workload-identity/results/H-x509.jsonl), 인증서 원본은 `results/H-x509-*.pem`).

X.509는 이 글의 질문(S3에서 Pod를 가르기)에는 필요하지 않았습니다. AWS 밖의 mTLS에서 같은 이름을 쓰려는 경우에만 CA 비용을 낼 이유가 생깁니다.

<h2 id="revoke">8. 측정 E: ID를 거두면 몇 초 만에 막히나</h2>

발표자는 에이전트를 멈추는 방법이 세 가지라고 했습니다(`"there's three things you can do"`). 리소스 쪽에서 그 ID를 거부하기, template 삭제나 attestation 규칙 변경으로 ID를 회수하기, 자격 증명을 짧게 유지하기입니다. 앞의 두 가지를 association 끄기와 함께 각각 5회씩 재 봤습니다. 대상은 측정 A·B와 겹치지 않는 별도 서비스 계정입니다.

회차마다 이미 떠 있는 Pod 안에서 폴러 두 개를 돌렸습니다. `fresh`는 매번 새 CLI 프로세스를 띄워 에이전트에 자격 증명을 다시 묻고, `cached`는 시작할 때 받은 자격 증명을 계속 씁니다(오래 사는 SDK 클라이언트와 같습니다). 호출 간격은 회차별 평균 1.18~1.37초이고, 이것이 시간 측정의 해상도입니다. 동작을 건 직후부터 약 5~10초 간격으로 새 Pod도 띄워, 무엇을 받는지(자격 증명, JWT의 `sub`) 확인했습니다. 동작 시각은 작업 PC에서, 폴러 시각은 노드에서 쟀습니다. 작업 PC는 Amazon Time Sync(`169.254.169.123`)에 맞춰져 있는 것을 확인했고, 노드는 EKS AL2023 AMI의 기본 시간 설정을 그대로 두었지만 따로 확인하지는 않았습니다.

| 방법 (API) | API 응답 | 떠 있는 Pod의 S3 접근 (fresh / cached) | 동작 뒤 새로 만든 Pod | 되돌린 뒤 |
|---|---|---|---|---|
| 버킷 정책에서 거부 (`PutBucketPolicy`) | 0.62~0.65초 | 처음 거부 1.84~2.48초 / 1.87~2.65초, 중앙값 2.02초 / 2.08초. 4회는 그 뒤 10~49초 사이에도 성공이 섞임 | 5회 모두 ID를 받음(발급은 막지 않음) | 복구 폴러가 시작한 약 6.7초에 이미 성공. 4회는 28초까지 거부가 2~3건 섞임 |
| attestation 정책 좁히기 (`PutWorkloadIdentityTemplateAttestationPolicy`) | 1.04~1.10초 | 150초 동안 막히지 않음(5회, 일시 거부 1건) | 0초 Pod는 5회 모두 ID를 받음. 처음 막힌 Pod는 5.1~10.6초에 만든 것이고, 자격 증명 자체를 못 받음 | 0초에 만든 Pod가 5회 모두 ID를 받음 |
| template 삭제 (`DeleteWorkloadIdentityTemplate`) | 1.06~1.11초 | S3 접근 기준 150초 동안 막히지 않음(5회) | 0초 Pod는 5회 모두 ID를 받음. 6.2~8.5초에 만든 Pod부터 자격 증명 자체를 못 받음 | 같은 이름으로 다시 만든 뒤, 2회는 0초 Pod가 바로 ID를 받았고 3회는 11.2~15.7초에 만든 Pod부터 받음 |
| association에서 끄기 (`UpdatePodIdentityAssociation`) | 1.73~2.30초 | 150초 동안 막히지 않음(5회) | 0초 Pod부터 ID 없는 역할 세션(토큰 1,196자). JWT 요청은 `AccessDenied`, S3는 거부 | 0초에 만든 Pod가 5회 모두 ID를 받음 |

원본은 [E1-bucket-deny.jsonl](/assets/data/eks-pod-workload-identity/results/E1-bucket-deny.jsonl), [E2-attestation.jsonl](/assets/data/eks-pod-workload-identity/results/E2-attestation.jsonl), [E3-template-delete.jsonl](/assets/data/eks-pod-workload-identity/results/E3-template-delete.jsonl), [E4-association-disable.jsonl](/assets/data/eks-pod-workload-identity/results/E4-association-disable.jsonl)에 있고, 폴러의 호출 하나하나는 같은 이름의 `-raw.jsonl`에 있습니다. 버킷 정책 거부는 관찰 창을 60초, 나머지는 150초로 잡았습니다. 버킷 정책 거부의 복구 폴러는 스크립트 순서 때문에 되돌린 뒤 약 6.7초에 시작해서, 그 전 몇 초 동안의 복구 시점은 재지 못했습니다.

<figure class="diagram" id="revoke-figure">
  <a href="/assets/eks-pod-wid-revoke.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-pod-wid-revoke-mobile.svg" width="360" height="1002">
    <img src="/assets/eks-pod-wid-revoke.svg" width="960" height="702" loading="lazy" alt="네 가지 회수 방법을 5회씩 잰 결과. 버킷 정책 거부는 떠 있는 Pod의 첫 거부가 약 2초(중앙값 2.0초)였고, 이후 성공이 다시 나오지 않은 시각은 회차에 따라 2초에서 52초까지 퍼졌습니다. 이때 새 Pod는 모두 ID를 받았습니다. attestation 정책 변경, template 삭제, association 끄기는 떠 있는 Pod를 150초 동안 막지 못했습니다. 새 Pod는 attestation 변경 뒤 5~11초, template 삭제 뒤 6~9초에 만든 것부터 자격 증명을 받지 못했고, association을 끄면 0초부터 ID 없는 역할 세션을 받았습니다.">
  </picture></a>
  <figcaption>방법마다 5회. 왼쪽은 떠 있는 Pod의 첫 거부(채운 점)와 이후 성공이 다시 나오지 않은 시각(속 빈 점), 오른쪽은 동작 뒤 새로 만든 Pod 하나하나가 받은 것입니다. 오른쪽 한 줄이 한 회차입니다. <a href="/assets/eks-pod-wid-revoke.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-pod-wid-revoke-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

숫자에서 읽은 것은 세 가지입니다.

**발급 쪽 회수는 이미 나간 역할 세션을 거두지 않았습니다.** 떠 있는 Pod의 `fresh` 폴러는 매번 새 CLI 프로세스로 에이전트에 자격 증명을 다시 물었는데도 150초 동안 한 번도 막히지 않았습니다. association을 끈 회차에서도 `batch-a`의 `fresh` 폴러가 `batch` ID를 요구하는 버킷 정책을 계속 통과했으니, 받은 것은 ID가 실린 예전 세션입니다. 이유는 에이전트 로그에 있었습니다. 에이전트는 EKS Auth에서 받은 세션을 Pod UID별로 `"Storing creds in cache"`하며 `credsDuration`과 `evictionTtl`을 약 6시간(21,599초), `refreshTtl`을 3시간(10,800초)으로 남겼고, Pod가 지워질 때 `"Pod deleted, dropping its cached credentials"`를 남겼습니다. 그러니 이미 받은 역할 세션으로 하는 S3 접근은 새 Pod가 뜨거나 에이전트가 세션을 다시 받을 때까지 바뀌지 않습니다. JWT 발급은 다릅니다. [7편](/eks-secretless-external-api/)에서 재니 template을 지운 지 7~9초 뒤 떠 있는 Pod의 새 JWT가 거부됐고, 한 번의 관찰에서는 약 28분 뒤 역할 자격 증명까지 잃었습니다(이 시점은 에이전트의 토큰 갱신 때에 따라 달라지는 것으로 보입니다). 반대로 attestation 변경과 association 끄기는 떠 있는 Pod가 약 176분 동안 새 JWT를 계속 받았습니다(각 1회 관찰). 이번 150초 창으로는 갱신 시점(로그상 3시간)까지 재지 못했고, 그 시점은 [7편의 회수 측정](/eks-secretless-external-api/#revoke)에서 확인했습니다. 떠 있는 Pod를 바로 막아야 한다면 이번 측정에서 효과가 있었던 것은 리소스 쪽 거부, 즉 버킷 정책뿐이었습니다. IAM의 활성 세션 취소처럼 역할 세션 자체를 무효로 만드는 방법은 이번에 재지 않았습니다.

<div class="callout"><strong>정정 (2026-12-22)</strong>처음에는 template 변경도 새 Pod가 뜨거나 캐시를 갱신할 때만 반영된다고 적었습니다. 7편에서 재니 떠 있는 Pod의 새 JWT 발급은 template을 지운 지 7~9초 뒤 막혀서 위 문단을 고쳤습니다. 결론 상자와 표, 그림에는 150초 결과가 S3 접근 기준이라는 점을 밝혔습니다. 측정값은 바뀌지 않았습니다.</div>

**버킷 정책 거부는 2초 만에 시작되지만 1분 가까이 흔들렸습니다.** 첫 거부는 fresh·cached 열 번 모두 2.7초 안이었지만, 네 번은 그 뒤 10~49초 사이에 성공이 다시 섞였습니다. 되돌릴 때도 거부가 28초까지 몇 건씩 섞였습니다. 사고 대응에서 "막았다"고 판단하려면 정책을 바꾼 뒤 1분쯤은 거부가 이어지는지 확인하는 편이 안전합니다.

**attestation에 걸린 새 Pod는 ID만 잃는 것이 아니라 역할 자체를 못 받았습니다.** template을 지웠을 때도 같았습니다. 반대로 association에서 ID를 끄면 Pod는 ID 없는 역할 세션을 받아 역할 정책이 허용하는 일은 계속 할 수 있었습니다. 이번 구성에서는 그 세션이 `aws:OriginIdentity/Subject` 키가 없어서 버킷 정책의 Deny에 걸렸습니다. 어떤 방법을 고르느냐에 따라 "이 ID로는 안 된다"와 "이 Pod는 AWS를 못 쓴다"가 갈립니다.

<h2 id="node">9. 노드 안에서 일어나는 일</h2>

애드온에 workload identity를 켜면 Pod Identity Agent DaemonSet에 CSI 드라이버 컨테이너가 하나 더 붙고, `spiffe.csi.eks.amazonaws.com` CSIDriver가 등록됩니다. 이 드라이버는 `podInfoOnMount: true`와 `tokenRequests`(audience `pods.eks.amazonaws.com`)를 선언합니다. kubelet이 Pod 볼륨을 붙일 때 Pod의 이름·네임스페이스·UID와 서비스 계정 토큰을 드라이버에 넘겨준다는 뜻입니다. 드라이버 로그에는 `/var/lib/kubelet/pods/<pod-uid>/volumes/kubernetes.io~csi/eks-workload-identity-socket/mount`처럼 Pod UID별 경로에 소켓을 게시한 기록이 남았습니다.

에이전트는 시작할 때 `"Workload identity is on: … X.509-SVID lifetime 12h0m0s, JWT-SVID lifetime 1h0m0s, renewal at 0.5 of the issued lifetime (jitter 0.1), SO_PEERPIDFD pinning true"`를 남겼습니다. 소켓으로 들어온 호출의 상대 프로세스를 `SO_PEERPIDFD`로 고정하고, 거부 로그에는 `"pod":"ep06/research-1"`과 `pod-uid`가 찍혔습니다. HTTP 자격 증명 경로(`169.254.170.23`)에서는 Pod가 projected 서비스 계정 토큰(`AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE`, audience `pods.eks.amazonaws.com`)을 함께 보내고, 로그에는 호출한 Pod의 IP가 `client-addr`로 찍혔습니다. 받아 온 세션은 Pod UID를 키로 캐시됐습니다(`refreshTtl` 3시간, 만료 약 6시간). X.509를 소켓으로 내줄 때도 `"Issued an X.509-SVID"`와 함께 `pod`, `pod-uid`, `not-after`가 남았습니다. 에이전트는 `hostNetwork`와 `hostPID`로 돌고 있었습니다. 프로세스가 어느 Pod의 것인지 판단하는 경로는 이 글의 범위를 넘으므로 따로 다룹니다.

<h2 id="pitfalls">10. 구성하며 막혔던 지점</h2>

**association에 ID를 켰더니 Pod가 `ContainerCreating`에서 멈췄습니다.** 이벤트는 `driver name spiffe.csi.eks.amazonaws.com not found in the list of registered CSI drivers`였습니다. 애드온 버전만 v1.5.0-eksbuild.3으로 맞춰서는 부족했고, 애드온 설정에 `{"workloadIdentity":{"enabled":true}}`를 넣어야 CSI 드라이버가 함께 배포됐습니다. 애드온 설정 스키마의 설명에도 `--enable-workload-identity` 인자만으로는 CSI 드라이버가 붙지 않으니 `workloadIdentity.enabled`를 쓰라고 적혀 있습니다. 발표 데모에서 발표자가 애드온 화면에서 켠 "플래그"가 이것으로 보입니다. association을 먼저 켜 두면 그 서비스 계정의 새 Pod가 모두 뜨지 못하므로, 순서는 애드온 설정 → association입니다.

**attestation에 걸린 Pod의 오류 메시지가 원인과 달랐습니다.** 에이전트 로그는 `AccessDeniedException: Unauthorized Exception! EKS does not have permissions to assume the associated role.`이었고, Pod에서는 `Error when retrieving credentials from container-role`이었습니다. 역할 신뢰 정책은 그대로였으므로, 이 메시지를 보면 template의 attestation 정책부터 확인하는 편이 빠릅니다.

**노드 역할에 `sts:GetTrustBundles`가 필요합니다.** `AmazonEKSWorkerNodePolicy`에는 없습니다. 기존 클러스터에서 켜려면 공용 노드 역할도 바꿔야 한다는 뜻이어서, 이번에는 새 클러스터를 만든 이유 중 하나가 됐습니다.

**X.509는 CA를 붙이고 최소 1시간을 기다려야 합니다.** `--signing-delay-in-hours`의 최솟값이 1이고, 그 전에는 `RegionalSignerUnavailableException`이 돌아옵니다. IAM for agents용 CA는 service-affiliated 모드여야 하고, primary를 반드시 us-east-1에 만든 뒤 워크로드가 도는 리전으로 복제해야 합니다.

**X.509 signer를 끄면 `INACTIVE`가 아니라 `VALIDATING`이 됐습니다.** 정리할 때 signer를 disable하자 상태가 `VALIDATING`으로 바뀌고 `EndSigningTime`(끈 시각)과 `DiscoveryExpirationTime`(그 12시간 뒤)이 붙었습니다. trust bundle을 인증서 수명만큼 더 공개해 두는 것으로 보입니다. `INACTIVE`를 기다리던 정리 스크립트는 10분 동안 진행하지 못했고, 도움말대로 `VALIDATING` 상태에서 signer를 지운 뒤 CA를 지웠습니다.

**S3 데이터 이벤트는 기존 trail에 없었습니다.** 계정의 trail이 관리 이벤트만 기록하고 있으면 S3 접근 기록에서 Pod의 이름을 찾을 수 없습니다.

**CloudTrail `lookup-events`는 결과가 많으면 앞쪽 50개만 보고 놓칩니다.** 측정 E가 새 Pod를 많이 띄우는 동안 측정 B 스크립트가 대상 이벤트를 찾지 못해 멈췄고, 시간 창을 좁히고 페이지를 끝까지 읽도록 고쳐 그 회차를 다시 쟀습니다.

<h2 id="cleanup">11. 정리와 비용</h2>

측정이 끝난 뒤(06:47~07:00 UTC) 만든 리소스를 의존 순서대로 지웠습니다. 삭제 중 상태로 끝내지 않고, 조회가 not found를 돌려줄 때까지 확인했습니다. 순서와 결과는 [teardown.sh](/assets/data/eks-pod-workload-identity/scripts/teardown.sh)와 [teardown.jsonl](/assets/data/eks-pod-workload-identity/results/teardown.jsonl), [teardown-verify.jsonl](/assets/data/eks-pod-workload-identity/results/teardown-verify.jsonl)에 있습니다.

| 리전 | 지운 리소스 | 확인 |
|---|---|---|
| 서울 | 버킷 정책, Pod Identity association 5개, 노드 그룹(노드 2대와 EBS), EKS 클러스터(애드온 포함), 시작 템플릿, SSM 포트 포워딩 세션, 전용 CloudTrail trail, S3 버킷 2개 | `DescribeCluster`·시작 템플릿·`GetTrail` NotFound, `HeadBucket` 404, 클러스터 태그의 인스턴스·볼륨·보안 그룹과 클러스터 ENI 조회 결과 없음 |
| 전역(IAM) | X.509 outbound signer, workload identity template 2개, provider, IAM 역할 3개와 정책 | template·provider·역할 조회 NoSuchEntity, provider 삭제 작업 `SUCCEEDED` |
| 서울 | Private CA 복제본 | `DELETED`(복제본은 복원할 수 없습니다) |
| us-east-1 | Private CA primary | 06:58:05 UTC에 `DELETED`. 복원 대기 기간 7일(최솟값)로 2026-12-28 06:58:05 UTC까지 복원할 수 있고, 그 뒤 영구 삭제됩니다. `DELETED` 상태에는 요금이 없습니다 |

클러스터를 만들 때 GuardDuty 런타임 모니터링이 애드온(`aws-guardduty-agent`)을 자동으로 붙였는데, 클러스터와 함께 지워졌습니다. 이 VPC의 GuardDuty용 VPC 엔드포인트는 이번 측정 전부터 있던 것이라 건드리지 않았습니다.

[Price List API](https://aws.amazon.com/pricing/)와 [Private CA 요금](https://aws.amazon.com/private-ca/pricing/)의 단가로 계산한 비용 추정은 다음과 같습니다.

| 항목 | 사용량 | 추정 |
|---|---|---|
| EKS 클러스터 ($0.10/시간) | 1.59시간 | $0.16 |
| t4g.medium 노드 2대 ($0.0416/시간) | 약 1.38시간 | $0.12 |
| EBS gp3 20 GB × 2 ($0.0912/GB-월) | 약 1.38시간 | $0.01 이하 |
| Private CA, service-affiliated 모드 ($20/월, 시간 비례로 계산) × primary·복제본 | 각 약 1.2시간 | $0.07 |
| X.509-SVID ($0.001233/유효 시간) | 3장, 합계 약 25시간 | $0.03 |
| CA 자체 인증서(30일 유효)가 유효 시간으로 과금된다면 | 약 721시간 | 최대 $0.89 |
| S3 요청과 CloudTrail 데이터 이벤트 | 각 약 4,300건 | $0.03 이하 |
| 기존 NAT 경유 이미지 내려받기 | 수백 MB | $0.05 이하 |
| 합계 | | 약 $0.4~1.4 |

IAM for agents 자체는 프리뷰 동안 추가 요금이 없습니다. CA 자체 인증서가 인증서 요금에 들어가는지는 요금표에서 확인하지 못해 위쪽 값으로 따로 적었습니다.

<h2 id="refs">12. 참고 자료</h2>

- 발표: [SEC394 AWS IAM for agents: Introducing agent and workload identity](https://youtu.be/a3sb33_5SO8) · [AIM3321 Govern your whole agent fleet with AWS Agent Registry](https://youtu.be/-pflqGQ0c1o)
- IAM: [Agent and workload identity (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html) · [시작하기](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-getting-started.html) · [Amazon EKS](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html) · [template](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-templates.html) · [attestation 정책](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html) · [보안 블로그](https://aws.amazon.com/blogs/security/aws-iam-now-gives-each-ai-agent-and-workload-its-own-identity-preview/)
- EKS: [IAM for agents로 EKS 워크로드에 검증 가능한 ID 주기](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html) · [클러스터에서 켜기](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html)
- Private CA: [IAM for agents와 함께 쓰기](https://docs.aws.amazon.com/privateca/latest/userguide/PcaWorkloadIdentity.html) · [CLI로 CA 준비](https://docs.aws.amazon.com/privateca/latest/userguide/PcaWorkloadIdentity-get-started.html) · [요금](https://aws.amazon.com/private-ca/pricing/)
- 이 블로그의 이전 글: [EKS 노드 역할에 붙인 앱 권한을 IRSA와 Pod Identity로 옮겨 봤습니다](/eks-workload-identity-migration/) · [AI가 만든 코드는 어디서 돌려야 할까](/ai-code-isolation-microvm-nitro/)
- 이 글의 [측정 스크립트, 정책, 원본 결과](/assets/data/eks-pod-workload-identity/)
