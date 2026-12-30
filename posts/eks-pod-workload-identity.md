---
title: "Pod 단위 워크로드 ID"
date: 2026-12-21
updated: 2026-12-29
description: "여러 EKS Pod가 IAM 역할 하나를 함께 쓸 때 누가 불렀는지 가리는 방법으로, IAM agent and workload identity(프리뷰)의 구조와 S3 버킷 정책, CloudTrail 기록, ID 발급 중단 방법을 공개 문서를 바탕으로 정리했습니다."
tags: eks, iam, pod-identity, security, spiffe, reinvent
---

# Pod 단위 워크로드 ID

<div class="callout"><strong>안내</strong>프리뷰 기능의 시험 결과는 제외하고 공개 문서를 바탕으로 다시 정리했습니다(2026-12-23).</div>

<p class="lead">EKS에서 여러 Pod가 IAM 역할 하나를 함께 쓰면 권한은 나눠 가질 수 있지만, 역할만 보고는 누가 불렀는지 가리기 어렵습니다. 2026년 12월 현재 프리뷰인 <strong>IAM agent and workload identity</strong>(EKS 문서에서는 IAM for agents)는 역할 세션에 워크로드의 이름도 넣습니다. 이 글은 그 이름이 어떻게 만들어지고, S3 버킷 정책과 CloudTrail에서 어떻게 쓰이며, 더는 주지 않으려면 무엇을 해야 하는지를 AWS 공개 문서를 따라 설명합니다.</p>

<div class="callout warn"><strong>먼저 요점: 역할은 "무엇을 할 수 있나", 워크로드 ID는 "누구인가"</strong><ul><li>워크로드 ID는 IAM 역할을 대신하지 않고 역할 세션에 이름을 더합니다.</li><li>기본 설정의 이름은 <strong>서비스 계정 단위</strong>입니다. Pod마다 다른 이름이 필요하면 template을 직접 만들어야 합니다.</li><li>정책에서는 이름(<code>Subject</code>)과 발급자(<code>Issuer</code>)를 함께 확인합니다.</li><li>발급을 멈춰도 실행 중인 Pod가 가진 자격 증명은 바로 사라지지 않습니다. 급하면 발급 중단과 접근 거부를 함께 씁니다.</li></ul></div>

<nav class="toc" markdown="1">

**목차**

1. [역할과 이름의 차이](#who)
2. [이름이 만들어지는 과정](#flow)
3. [서비스 계정 단위와 Pod 단위](#perpod)
4. [S3 버킷 정책에서 워크로드 고르기](#access)
5. [CloudTrail에 남는 이름](#trail)
6. [AWS 밖에서 쓰는 JWT와 X.509](#svid)
7. [ID 발급 중단과 접근 거부](#revoke)
8. [켜기 전 확인과 켜는 명령](#prereq)
9. [참고 자료](#refs)

</nav>

<h2 id="who">1. 역할과 이름의 차이</h2>

EKS 문서는 둘의 관계를 [무엇(what)과 누구(who)](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-relationship)로 설명합니다. EKS Pod Identity나 IRSA(서비스 계정용 IAM 역할)가 주는 IAM 역할은 워크로드가 AWS에서 할 수 있는 일을 정합니다. 워크로드 ID는 그 일을 하는 워크로드가 누구인지를 나타냅니다. 둘은 함께 쓰는 관계라서, ID를 켜도 기존 association(서비스 계정과 IAM 역할을 잇는 설정)은 전과 같이 AWS 자격 증명을 제공합니다.

이름의 형식은 공개 표준인 [SPIFFE](https://spiffe.io/)를 따릅니다. `spiffe://<trust domain>/<경로>` 꼴의 문자열이고, 이를 SPIFFE ID라고 부릅니다. IAM 역할은 AWS 안에서만 사용되지만, SPIFFE ID는 이 표준을 지원하는 AWS 밖의 시스템에서도 신원 확인에 쓸 수 있습니다.

AWS 안에서 Pod를 구분할 방법이 이것뿐인 것은 아닙니다. EKS Pod Identity는 원래 역할 세션에 `kubernetes-namespace`, `kubernetes-service-account`, `kubernetes-pod-name` 같은 [세션 태그](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-abac.html#pod-id-abac-tags)를 붙이고, 정책에서는 `aws:PrincipalTag/…`로 참조합니다. EKS 문서도 AWS 안에서 워크로드별로 행동을 추적하는 일은 지금의 Pod Identity로 할 수 있다고 적고 있습니다. 워크로드 ID가 더하는 것은 [AWS 안팎에서 똑같이 쓰는 이름 하나](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-faq)입니다.

<h2 id="flow">2. 이름이 만들어지는 과정</h2>

<figure class="diagram" id="flow-figure">
  <a href="/assets/eks-pod-wid-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/eks-pod-wid-flow-mobile.svg" width="360" height="777">
    <img class="configmap-stale-figure" src="/assets/eks-pod-wid-flow.svg" width="960" height="430" loading="lazy" alt="EKS 노드에는 같은 IAM 역할을 쓰지만 서비스 계정이 다른 Pod 두 개와 EKS Pod Identity Agent가 있습니다. 에이전트가 EKS Auth에 자격 증명을 요청하면 EKS가 Pod의 사실을 확인해 STS에 보내고, STS가 attestation 정책을 평가해 template으로 이름을 만듭니다. EKS는 이 이름이 포함된 역할 세션을 받아 에이전트에 반환하고, 에이전트가 이를 Pod에 전달합니다. S3 버킷 정책이 Subject와 Issuer를 확인하고, CloudTrail은 onBehalfOf에 이름을 남기며, AWS 밖의 서비스는 공개 키로 JWT나 X.509 인증서를 검증합니다.">
  </picture></a>
  <figcaption>IAM과 EKS 사용 설명서의 설명을 옮긴 흐름입니다. <a href="/assets/eks-pod-wid-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-pod-wid-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

먼저 알아 둘 용어는 세 가지입니다. 정의는 [IAM 사용 설명서의 용어 목록](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html#awi-terminology)을 따랐습니다.

- **provider**: ID의 발급자이자 신뢰 경계입니다. 이름의 앞부분인 trust domain을 정합니다.
- **template**: 확인된 사실로 이름을 만드는 규칙입니다.
- **attestation 정책**: 어떤 AWS 서비스가 워크로드를 보증할 수 있고, 어떤 사실이 맞아야 하는지를 정합니다. 이 정책이 없으면 ID가 발급되지 않습니다.

attestation은 워크로드가 스스로 신원을 주장하는 대신, 워크로드를 실행하는 플랫폼이 사실을 확인해 보고하는 절차입니다. EKS에서는 [다음 순서](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html#awi-at-runtime)로 진행됩니다.

1. EKS Pod Identity Agent가 Pod의 서비스 계정 토큰을 보내 EKS Auth API의 [`AssumeRoleForPodIdentity`](https://docs.aws.amazon.com/eks/latest/APIReference/API_auth_AssumeRoleForPodIdentity.html)를 호출합니다. EKS는 토큰을 검증하고 Pod의 사실을 모읍니다. [EKS가 확인하는 사실](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-attestation)은 클러스터 이름과 ARN, 네임스페이스, 서비스 계정, Pod 이름과 UID, 노드 이름입니다.
2. EKS가 [`sts:IssueWorkloadIdentityContext`](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-how)를 호출해 이 사실과 template 참조를 STS(AWS Security Token Service)에 보냅니다. STS는 사실을 attestation 정책과 비교하고, 맞으면 template에 따라 이름을 만들어 서명된 context를 돌려줍니다.
3. EKS는 이 context로 `AssumeRole`을 호출해 그 이름이 포함된 역할 세션을 받습니다. EKS Pod Identity Agent는 EKS Auth 응답으로 이 자격 증명을 받아 Pod에 전달합니다.
4. Pod는 평소처럼 AWS 서비스를 부릅니다. AWS SDK가 쓰던 [Pod Identity 자격 증명에 ID가 포함되므로](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html#wi-eks-use-creds) 애플리케이션 코드는 바꾸지 않습니다.

<h2 id="perpod">3. 서비스 계정 단위와 Pod 단위</h2>

EKS 콘솔이 제공하는 기본 template의 [경로](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-template)는 다음과 같습니다.

```
{aws:RequestedRegion}/eks/{ClusterName}/ns/{Namespace}/sa/{ServiceAccount}
```

Pod 이름이 들어 있지 않으므로 같은 서비스 계정을 쓰는 Pod는 모두 같은 ID를 받습니다. 그래서 EKS 문서는 워크로드마다 전용 서비스 계정을 두라고 권합니다.

더 잘게 나누려면 Pod 이름, Pod UID, 노드 이름 가운데 필요한 것을 넣은 사용자 template을 만듭니다. EKS 콘솔은 기본 template만 제공하므로 IAM 콘솔, AWS CLI, CloudFormation 가운데 하나를 써야 합니다. 저장되는 template에는 `{aws:WorkloadAttestation/aws/eks/PodName}`처럼 키 이름을 모두 적습니다.

주의할 점은 Pod가 교체될 때입니다. EKS 문서에 따르면 Pod UID는 새로 만들 때마다 바뀌고, Deployment의 Pod는 교체되면 이름도 바뀝니다. 특정 Pod의 ID를 그대로 적은 정책은 배포 뒤에 더는 맞지 않습니다. 이름이 유지되는 StatefulSet이 Pod 이름을 쓰는 template에 더 알맞습니다.

리전으로 시작하는 위의 기본 경로에는 계정이 없습니다. provider를 계정 하나에서 쓰도록 만들면 기본 trust domain인 `<계정 ID>.aws.internal`에 계정이 들어 있기 때문입니다. AWS Organizations 조직 전체가 함께 쓰도록 만들면 계정이 [경로의 맨 앞에 들어갑니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-templates.html). 이름 전체에서 계정, 리전, 클러스터처럼 워크로드를 구분하는 부분이 빠지면 서로 다른 곳의 워크로드가 [같은 이름을 받아 접근 권한도 함께 쓰게 됩니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-templates.html#wi-tpl-custom). template의 경로는 만든 뒤에 바꿀 수 없습니다.

<h2 id="access">4. S3 버킷 정책에서 워크로드 고르기</h2>

ID가 포함된 역할 세션에는 조건 키가 붙습니다. 정책에서 주로 쓰는 키는 두 개입니다.

| 조건 키 | 값 |
|---|---|
| `aws:OriginIdentity/Subject` | 워크로드의 이름(SPIFFE ID) |
| `aws:OriginIdentity/Issuer` | 이름을 발급한 provider의 ARN |

이름은 provider 안에서만 고유합니다. 그래서 IAM 문서는 리소스 정책에서 [두 키를 항상 함께 확인하라](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-control-access.html)고 합니다. 워크로드 ID는 IAM 보안 주체가 아니므로 `Principal`이 아니라 `Condition`에 적습니다. `Issuer` 값은 ARN이지만 `StringEquals` 같은 문자열 연산자로 비교합니다.

아래는 [EKS 시작하기 문서](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html#pod-id-wi-get-started)의 예시입니다. `payments` 네임스페이스의 `checkout-sa` 서비스 계정 ID가 포함된 세션에 객체 읽기를 허용합니다.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowCheckoutWorkload",
      "Effect": "Allow",
      "Principal": "*",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::amzn-s3-demo-bucket/*",
      "Condition": {
        "StringEquals": {
          "aws:PrincipalAccount": "111122223333",
          "aws:OriginIdentity/Subject": "spiffe://payments-prod.111122223333.aws.internal/us-west-2/eks/prod-cluster-1/ns/payments/sa/checkout-sa",
          "aws:OriginIdentity/Issuer": "arn:aws:iam::111122223333:workload-identity-provider/payments-prod"
        }
      }
    }
  ]
}
```

`Subject`의 `payments-prod.111122223333.aws.internal`이 trust domain입니다. 접두어 `payments-prod`는 이 EKS 예시에서 만든 provider의 이름이며, `Issuer` ARN 끝의 이름과 같습니다. 하지만 trust domain이 항상 provider 이름으로 시작하는 것은 아닙니다. [IAM 시작하기 문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-getting-started.html)는 같은 이름 `payments-prod`로 provider를 만들고 기본값을 두면 콘솔이 `111122223333.aws.internal`을 생성한다고 적어, EKS 예시와 다릅니다. trust domain은 provider를 만들 때 [기본값을 두거나 직접 입력해 정하고 나중에 바꿀 수 없으므로](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-manage-providers.html#wi-mp-scheme-domain), 정책에는 자기 provider의 실제 값을 적습니다. 이 값은 다음 명령 응답의 [`WorkloadIdentityDomain`](https://docs.aws.amazon.com/IAM/latest/APIReference/API_GetWorkloadIdentityProvider.html)에서 확인합니다.

```bash
aws iam get-workload-identity-provider \
  --workload-identity-provider-arn arn:aws:iam::111122223333:workload-identity-provider/payments-prod
```

이 예시를 쓸 때는 두 가지를 확인해야 합니다.

- **`aws:PrincipalAccount`를 빼지 않습니다.** 이 조건이 없으면 S3 퍼블릭 액세스 차단이 `"Principal": "*"`인 정책을 공개 정책으로 보고 거부합니다.
- **다른 허용 경로가 없는지 봅니다.** 이 `Allow` 문 하나로는 읽는 주체가 `checkout-sa`로 제한되지 않습니다. 같은 계정에서는 ID 기반 정책과 리소스 기반 정책 [어느 한쪽이 허용하면 접근할 수 있습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html). 역할 정책이나 버킷 정책의 다른 문이 `s3:GetObject`를 허용하면, 다른 서비스 계정의 Pod나 워크로드 ID가 없는 주체도 읽을 수 있습니다. EKS 문서가 같은 역할을 쓰는 다른 서비스 계정의 요청이 `AccessDenied`가 된다고 적은 것도 역할 자체가 버킷 접근을 허용하지 않을 때입니다. 이 서비스 계정만 읽게 하려면 다른 허용을 없애거나 명시적 `Deny`를 더해야 합니다.

특정 경로 밖의 워크로드를 거부하는 [Deny 예시](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-control-access.html#wi-ca-rb-deny)도 있습니다. 이 예시는 `StringNotLike`와 `spiffe://…/prod-cluster-1/*`처럼 끝에 와일드카드를 붙인 값을 쓰고, 다른 provider의 ID를 거부하는 문장을 하나 더 둡니다. 두 문장에는 `Null` 조건이 있어 워크로드 ID가 포함된 세션에만 적용됩니다. ID가 없는 세션은 이 Deny로 거부되지 않습니다. 범위도 서비스 계정 하나가 아니라 경로 단위이므로, 이 예시를 그대로 더하는 것만으로는 `checkout-sa` 하나로 제한되지 않습니다.

<h2 id="trail">5. CloudTrail에 남는 이름</h2>

[IAM 문서의 로깅 페이지](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html#wi-lm-events)에 따르면 역할 세션을 만드는 `AssumeRole` 이벤트의 `userIdentity.onBehalfOf`에 이름, 발급자, template이 남습니다. 그 세션으로 부른 다른 AWS 서비스의 이벤트에도 같은 필드가 있습니다. 문서의 예시에서 해당 부분만 옮기면 다음과 같습니다.

```json
"onBehalfOf": {
  "workloadIdentityTemplateArn": "arn:aws:iam::111122223333:workload-identity-template/eks-prod-1",
  "subject": "spiffe://111122223333.aws.internal/us-east-1/eks/prod-cluster-1/ns/payments/sa/checkout-sa",
  "subjectType": "workload",
  "issuer": "arn:aws:iam::111122223333:workload-identity-provider/payments-prod"
}
```

4장과는 다른 문서의 예시라 trust domain과 리전이 다릅니다. 실제로는 여기 남는 `subject`와 정책에 적은 값이 같아야 조건이 맞습니다.

추적할 때 놓치기 쉬운 점도 [같은 문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html#wi-lm-trace-one)에 있습니다.

- **S3 객체 접근은 이벤트 기록(Event history)에 없습니다.** `GetObject` 같은 데이터 이벤트를 보려면 이를 기록하는 trail을 따로 만들어야 합니다.
- **이벤트 기록에는 `onBehalfOf` 필터가 없습니다.** 이름으로 바로 찾으려면 trail을 CloudWatch Logs로 보내 Logs Insights로 조회합니다.
- **여러 Pod가 ID 하나를 함께 쓸 수 있습니다.** 이때는 이벤트의 역할 세션 ARN을 봅니다. EKS에서는 여기에 Pod 이름이 들어갑니다.
- **`onBehalfOf`가 없는 이벤트도 있을 수 있습니다.** 그때는 세션의 액세스 키 ID로 `AssumeRole` 이벤트를 찾아 연결합니다.

<h2 id="svid">6. AWS 밖에서 쓰는 JWT와 X.509</h2>

같은 이름을 [세 가지 형태](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-credentials)로 받을 수 있습니다. SVID(SPIFFE Verifiable Identity Document)는 SPIFFE ID를 증명하는 문서이고, JWT와 X.509 인증서 두 형식이 있습니다.

| 형태 | 쓰는 곳 | 준비할 것 |
|---|---|---|
| ID가 포함된 역할 세션(SigV4) | AWS 서비스 호출 | 없음. SDK가 쓰던 자격 증명에 포함됨 |
| JWT-SVID | API, 외부 서비스에 토큰으로 인증 | 서명 키는 AWS가 관리. 역할에 `sts:GetWebIdentityToken`과 `sts:GetTrustBundles` 허용 |
| X.509-SVID | 서비스 사이의 상호 TLS | AWS Private CA를 provider에 연결. 역할에 `sts:GetCertificate`, `sts:GetTrustBundles`, CA 사용 권한 허용 |

JWT-SVID로 외부 API를 부르는 방법은 [시크릿 없는 외부 API 호출](/eks-secretless-external-api/)에서 따로 다룹니다.

X.509 인증서를 쓰려면 CA 준비가 필요합니다. [AWS Private CA 문서](https://docs.aws.amazon.com/privateca/latest/userguide/PcaWorkloadIdentity.html)는 IAM for agents 전용(service-affiliated) CA를 us-east-1에 만들고, 워크로드가 도는 리전마다 복제하라고 안내합니다. provider에 새 CA를 붙인 뒤 서명을 시작할 때까지는 [기본 1시간](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-signing-trust-bundle.html#wi-sign-status)을 기다립니다. 인증서를 요청할 때 보내는 CSR(인증서 서명 요청)에 다른 이름을 적어도 STS는 [이를 무시하고 세션의 SPIFFE ID를 넣습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html#wi-ae-get-x509).

<h2 id="revoke">7. ID 발급 중단과 접근 거부</h2>

IAM 문서는 [두 가지 일을 구분](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke)합니다. 하나는 새로 생성되는 워크로드에 ID를 주지 않는 것이고, 다른 하나는 이미 ID를 가진 워크로드의 접근을 막는 것입니다. 빨리 차단해야 하면 둘을 함께 쓰라고 합니다.

| 방법 | 새 Pod | 실행 중인 Pod |
|---|---|---|
| attestation 정책에서 제외 | ID를 받지 못함. AWS 자격 증명, JWT, X.509도 받지 못함 | EKS가 역할 세션을 갱신할 때까지 자격 증명을 유지하고 JWT도 계속 받음 |
| 역할에 이 ID의 모든 작업을 Deny | AWS 호출이 실패하고 JWT와 X.509를 받지 못함 | AWS 호출이 실패하고 새 JWT와 X.509를 받지 못함 |
| 역할에 이 ID의 `sts:GetWebIdentityToken`을 Deny | 새 JWT를 받지 못함 | 새 JWT만 받지 못함. AWS 호출과 인증서는 계속됨 |
| template 삭제(이 template의 모든 ID) | 새 ID가 발급되지 않음 | 세션을 갱신할 수 없고 새 JWT와 X.509를 받지 못함 |
| association에서 ID 끄기 | [AWS 자격 증명은 받고 ID는 받지 못함](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html#pod-id-wi-enable) | 다시 만들 때까지 그대로 |

template 삭제는 워크로드 하나를 고르는 방법이 아닙니다. [IAM 문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke)는 그 template의 모든 ID 발급이 중단된다고 적습니다. template 하나를 여러 서비스 계정이 함께 쓰면 모두에 영향이 있습니다. 워크로드 하나만 대상으로 하려면 attestation 정책에서 그 워크로드를 제외하거나 역할에 `Deny`를 넣습니다. 문서는 이 두 방법이 다른 워크로드에는 영향을 주지 않는다고 설명합니다.

attestation 정책을 바꾼 뒤 실행 중인 Pod가 ID를 유지하는 시간은 [최대 6시간](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke-running)입니다. IAM 문서는 target role(Pod Identity가 이어서 맡는 두 번째 역할)을 지정한 association이면 59분이라고 적지만, EKS API 참조는 [워크로드 ID를 켠 association에는 `targetRoleArn`을 함께 쓸 수 없다](https://docs.aws.amazon.com/eks/latest/APIReference/API_UpdatePodIdentityAssociation.html)고 합니다. 따라서 최대 6시간을 기준으로 잡습니다. 더 빨리 적용하려면 Pod를 다시 시작합니다. IAM 문서는 표의 앞 세 가지 방법이 보통 1분 안에 적용된다고 적고 있습니다. attestation 정책은 이때부터 새 Pod에 적용된다는 뜻입니다.

이미 발급된 자격 증명을 취소하는 방법은 없습니다. JWT-SVID는 최대 1시간, EKS의 X.509-SVID는 12시간인 만료 시각까지 유효합니다. AWS 밖의 서비스는 이 시간 동안 계속 받아들일 수 있습니다.

역할에 넣는 Deny는 [문서의 예시](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke-deny)처럼 `Subject`와 `Issuer`를 조건으로 겁니다. 같은 역할을 쓰는 다른 워크로드에는 영향이 없습니다.

<h2 id="prereq">8. 켜기 전 확인과 켜는 명령</h2>

[EKS 사전 요건](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html#pod-id-wi-prereqs)과 [고려 사항](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-considerations)에서 먼저 볼 항목을 골랐습니다.

- **에이전트 버전**: EKS Pod Identity Agent 애드온이 `v1.5.0-eksbuild.3` 이상이어야 합니다. EKS Auto Mode는 2026년 11월 18일 이후 AMI가 필요합니다.
- **노드 운영체제**: AL2023 기반 EKS 최적화 AMI와 Bottlerocket을 지원하고, Amazon Linux 2는 지원하지 않습니다.
- **노드 역할**: `AmazonEKSWorkerNodePolicy`와 별도로 `sts:GetTrustBundles` 권한을 더합니다.
- **IMDS(인스턴스 메타데이터 서비스)**: 홉 제한을 1로 두어 Pod 네트워크를 쓰는 Pod가 노드의 IAM 역할을 쓰지 못하게 합니다.
- **적용 시점**: ID는 Pod를 만들 때 적용됩니다. association을 바꾼 뒤에는 Pod를 다시 시작해야 합니다.
- **지원하지 않는 구성**: Istio ambient 모드, Nitro Sandbox, 이 경로로 다른 계정의 역할을 맡는 구성은 아직 지원하지 않습니다.
- **리전과 비용**: EKS에서는 바레인과 UAE를 뺀 상용 리전에서 쓸 수 있습니다. 프리뷰 동안 추가 요금은 없지만, X.509를 쓰면 AWS Private CA 요금이 듭니다.

보안 경계도 분명히 알아 둬야 합니다. EKS 문서는 attestation이 **발급하는 순간의 출처를 증명할 뿐, 발급된 자격 증명을 그 워크로드만 가지도록 보장하지는 않는다고** 설명합니다. Pod의 서비스 계정 토큰을 얻은 주체는 그 워크로드의 ID도 얻을 수 있습니다. 따라서 `serviceaccounts/token` 생성 권한, 노드 접근, `hostNetwork` Pod를 함께 제한해야 합니다. 컨테이너 이미지는 EKS가 확인하는 사실에 들어 있지 않아, 특정 이미지에만 ID를 주는 조건은 만들 수 없습니다.

<h3 id="enable">켜는 명령</h3>

워크로드 ID는 Pod Identity association 단위로 켭니다. provider와 template을 먼저 만든 뒤, 기존 association에는 [다음 명령](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html#pod-id-wi-get-started)으로 `workloadIdentityConfig`를 설정합니다. 실행하기 전에 아래의 [역할 신뢰 정책 설명](#permissions)을 먼저 확인하세요.

```bash
aws eks update-pod-identity-association \
  --cluster-name prod-cluster-1 \
  --association-id <association-id> \
  --workload-identity-config '{
    "enabled": true,
    "templateArn": "arn:aws:iam::111122223333:workload-identity-template/eks-prod-1",
    "providerArn": "arn:aws:iam::111122223333:workload-identity-provider/payments-prod"
  }'
```

켤 때는 `templateArn`과 `providerArn`을 함께 보냅니다. association을 새로 만든다면 `create-pod-identity-association`에 [같은 옵션](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html#wi-eks-setup-cli)을 붙입니다. 이미 실행 중인 Pod에는 적용되지 않으므로 `kubectl rollout restart deployment checkout -n payments`처럼 다시 시작합니다.

<h3 id="permissions">권한이 확인되는 곳</h3>

설정하는 사람의 권한과 발급할 때 쓰이는 권한은 서로 다른 정책에 있습니다.

- **association 생성·변경**: 명령을 실행하는 주체의 ID 기반 정책에 `eks:CreatePodIdentityAssociation` 또는 `eks:UpdatePodIdentityAssociation`, 역할에 대한 `iam:PassRole`과 `iam:GetRole`이 필요합니다.
- **template 지정**: 같은 주체에게 template에 대한 `iam:PassWorkloadIdentityTemplate`, `iam:GetWorkloadIdentityTemplate`, `iam:GetWorkloadIdentityTemplateAttestationPolicy`와 provider에 대한 `iam:GetWorkloadIdentityProvider`가 필요합니다.
- **ID 발급**: template의 attestation 정책이 `pods.eks.amazonaws.com`에 `sts:IssueWorkloadIdentityContext`를 허용해야 합니다.

EKS는 association을 [저장하기 전에 설정자의 권한을 확인](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html#wi-eks-setup-cli)합니다. `iam:PassWorkloadIdentityTemplate`에 조건을 건다면 `iam:PassedToService`는 `pods.eks.amazonaws.com`입니다. 이 [전달 검사는 저장할 때 한 번](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html)이라, 나중에 권한을 빼도 이미 설정한 association은 template을 그대로 씁니다. 발급할 때는 EKS가 `sts:IssueWorkloadIdentityContext`를 호출하고, [STS가 attestation 정책을 평가](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html)합니다. 워크로드의 역할에 이 작업을 넣는 것이 아닙니다.

역할의 신뢰 정책은 문서끼리 설명이 다릅니다. [IAM 문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-control-access.html)는 Pod Identity용 신뢰 정책을 바꿀 필요가 없다고 하고, [EKS API 참조](https://docs.aws.amazon.com/eks/latest/APIReference/API_UpdatePodIdentityAssociation.html)는 `sts:SetContext`를 허용해야 한다고 적습니다. [EKS의 생성 API 참조](https://docs.aws.amazon.com/eks/latest/APIReference/API_CreatePodIdentityAssociation.html)는 `sts:SetContext`가 없으면 이 association을 쓰는 워크로드의 자격 증명 요청이 실패한다고까지 적습니다. 운영 클러스터에 적용하기 전에 두 문서의 최신 내용을 확인하고, 시험용 클러스터에서 먼저 확인하세요.

프리뷰 기능이라 내용이 바뀔 수 있으니 적용할 때는 링크한 문서의 최신 내용을 확인하세요.

<h2 id="refs">9. 참고 자료</h2>

- IAM: [Agent and workload identity (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/agent-workload-identity.html) · [Amazon EKS](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html) · [template](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-templates.html) · [attestation 정책](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html) · [접근 제어](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-control-access.html) · [로깅과 모니터링](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html)
- EKS: [IAM for agents로 EKS 워크로드에 검증 가능한 ID 주기](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html) · [클러스터에서 켜기](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html) · [세션 태그](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-abac.html)
- AWS Private CA: [IAM for agents와 함께 쓰기](https://docs.aws.amazon.com/privateca/latest/userguide/PcaWorkloadIdentity.html)
- 이 블로그의 관련 글: [시크릿 없는 외부 API 호출](/eks-secretless-external-api/) · [EKS 노드 역할에 붙인 앱 권한을 IRSA와 Pod Identity로 옮겨 봤습니다](/eks-workload-identity-migration/)
