---
title: "시크릿 없는 외부 API 호출"
date: 2026-12-22
updated: 2026-12-29
description: "EKS Pod에 API 키를 저장하지 않고 IAM agent and workload identity(프리뷰)의 수명이 짧은 JWT로 AWS 밖 API에 인증하는 구조를 정리했습니다. 토큰을 받는 두 경로, 외부 서비스의 검증 항목, 수명과 발급 중단을 공개 문서로 설명합니다."
tags: eks, iam, pod-identity, security, jwt, spiffe, reinvent
---

# 시크릿 없는 외부 API 호출

<div class="callout"><strong>안내</strong>프리뷰 기능의 시험 결과는 내리고 공개 문서를 바탕으로 다시 정리했습니다(2026-12-23).</div>

<p class="lead">Pod가 AWS 밖의 API를 부를 때는 보통 오래 쓰는 API 키를 나눠 줍니다. EKS 문서는 이런 키가 시크릿 저장소, 환경 변수, CI 시스템 여러 곳에 저장되고, 유출되기 쉬우며 교체하기도 어렵다고 설명합니다. 2026년 12월 현재 프리뷰인 <strong>IAM agent and workload identity</strong>(EKS 문서에서는 IAM for agents)를 쓰면 Pod가 키 대신 자기 이름이 적힌, 수명이 짧은 JWT로 인증할 수 있습니다. 이 글은 그 토큰을 받고, 외부 서비스가 검증하고, 더는 주지 않는 방법을 공개 문서를 따라 설명합니다.</p>

<div class="callout warn"><strong>먼저 요점: 키를 나눠 주는 대신 외부 서비스가 이름을 확인합니다</strong><ul><li>외부 서비스는 AWS 자격 증명 없이 공개 키로 토큰을 검증합니다. 다만 provider를 신뢰하고 어느 워크로드를 허용할지 <strong>미리 설정해야</strong> 합니다.</li><li>토큰을 받는 경로는 AWS SDK와 Pod Identity Agent 두 가지입니다. 토큰을 한 번만 받는 서비스에는 AWS SDK를 씁니다.</li><li>JWT는 길어야 1시간 동안 유효합니다. 그 전에 취소하는 방법은 없으므로 수명을 짧게 정합니다.</li><li>외부 서비스가 JWT를 받지 않으면 이 방법을 쓸 수 없습니다.</li></ul></div>

<nav class="toc" markdown="1">

**목차**

1. [API 키와 JWT의 차이](#why)
2. [인증 흐름](#flow)
3. [토큰을 받는 두 경로](#paths)
4. [외부 서비스가 확인할 것](#verify)
5. [수명과 발급 중단](#revoke)
6. [외부 서비스에 등록할 것](#register)
7. [CloudTrail 기록과 토큰 추적](#audit)
8. [JWT를 받지 않는 서비스](#broker)
9. [참고 자료](#refs)

</nav>

<h2 id="why">1. API 키와 JWT의 차이</h2>

여기서 쓰는 JWT는 [JWT-SVID](https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/)입니다. 워크로드의 이름을 정하는 공개 표준 SPIFFE에서 그 이름을 JWT에 담는 형식입니다. SVID는 SPIFFE Verifiable Identity Document의 줄임말로, 이름을 증명하는 문서라는 뜻입니다.

이 글에는 다음 용어가 나옵니다. 이름(SPIFFE ID)이 만들어지는 과정은 [Pod 단위 워크로드 ID의 2장](/eks-pod-workload-identity/#flow)에서 설명했습니다.

- **provider**: 이름을 발급하고 토큰에 서명하는 IAM 리소스입니다. 토큰의 발급자(issuer)가 됩니다.
- **template**: Pod의 사실로 이름을 만드는 규칙입니다. 어떤 Pod에 이름을 줄지는 여기에 붙는 **attestation 정책**이 정합니다.
- **association**: 서비스 계정과 IAM 역할을 잇는 EKS Pod Identity 설정입니다.
- **OIDC(OpenID Connect)**: 발급자의 공개 키를 찾아 JWT를 검증하는 데 쓰는 공개 표준입니다.

| | Secret의 API 키 | JWT-SVID |
|---|---|---|
| Pod에 주는 것 | 키 자체 | 요청할 때 발급하는 서명된 토큰 |
| 클러스터에 저장되는 곳 | Secret. [같은 네임스페이스에 Pod를 만들 수 있는 사람은 읽을 수 있음](https://kubernetes.io/docs/concepts/configuration/secret/) | [클러스터에 정적 API 키를 두지 않음](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html) |
| 수명 | 키를 발급한 서비스가 정함 | [60~3,600초](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html) |
| 값이 바뀔 때 | Secret을 환경 변수로 읽는 컨테이너는 [다시 시작해야 새 값이 반영됨](https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/) | 새 토큰을 요청. 에이전트는 캐시를 갱신하지만, 이미 받은 토큰은 Pod가 만료 전에 새로 받아야 함 |
| 외부 서비스가 확인하는 것 | 키가 맞는지 | 어느 워크로드인지(`sub`)와 누구에게 주는 토큰인지(`aud`) |

JWT가 모든 위험을 없애지는 않습니다. SPIFFE 표준은 JWT-SVID가 [가진 사람이 그대로 쓸 수 있는 bearer 토큰](https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/)이라 재사용 공격에 노출된다고 설명합니다. 그래서 유효 시간을 짧게 하고, 받는 대상을 하나로 좁히고, 암호화된 연결로 보내라고 권합니다.

<h2 id="flow">2. 인증 흐름</h2>

<figure class="diagram" id="flow-figure">
  <a href="/assets/eks-jwt-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/eks-jwt-flow-mobile.svg" width="360" height="775">
    <img class="configmap-stale-figure" src="/assets/eks-jwt-flow.svg" width="960" height="430" loading="lazy" alt="EKS Pod는 저장된 API 키 없이 AWS SDK로 STS를 부르거나 Pod Identity Agent에 물어 JWT-SVID를 받습니다. AWS는 provider의 키로 토큰에 서명하고 공개 키를 공개 주소에 둡니다. Pod가 토큰을 보내면 외부 서비스는 공개 키를 가져와 서명, 발급자, 대상, 만료를 확인하고 sub로 허용할 워크로드인지 판단합니다.">
  </picture></a>
  <figcaption>IAM과 EKS 사용 설명서의 설명을 옮긴 흐름입니다. 실선은 요청과 토큰, 점선은 외부 서비스가 공개 주소에서 공개 키를 가져오는 흐름입니다. <a href="/assets/eks-jwt-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-jwt-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

[EKS 자습서](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html)의 순서를 요약하면 다음과 같습니다.

1. Pod가 시작하면 EKS가 Pod의 사실을 확인하고, AWS가 SPIFFE ID를 발급합니다.
2. Pod가 외부 서비스를 `aud`로 지정해 JWT-SVID를 받습니다.
3. 외부 서비스에는 provider의 issuer와 허용할 워크로드를 미리 등록해 둡니다.
4. Pod가 토큰을 보내면 외부 서비스가 검증합니다. 서비스에 따라 요청을 바로 받아들이거나, 짧게 쓰는 액세스 토큰으로 바꿔 줍니다.

자습서가 보여 주는 토큰의 내용은 이렇습니다.

```json
{
  "iss": "https://<issuer-id>.workloads.tokens.sts.global.api.aws",
  "sub": "spiffe://acme.prod/111122223333/us-west-2/eks/cluster-1/ns/inference/sa/agent-worker",
  "aud": "https://api.example.com",
  "iat": 1790000000,
  "exp": 1790003600,
  "jti": "<unique token ID>"
}
```

클러스터나 네임스페이스는 [별도 클레임으로 들어가지 않습니다](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-credentials). 외부 서비스는 `sub`에 적힌 이름으로 워크로드를 구분합니다. 기본 template의 이름은 서비스 계정 단위이므로 같은 서비스 계정의 Pod는 `sub`도 같습니다.

<h2 id="paths">3. 토큰을 받는 두 경로</h2>

어느 경로를 쓸지는 [토큰을 받는 서비스](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html#wi-ae-jwt-once)에 따라 정합니다.

| | AWS SDK로 STS 호출 | Pod Identity Agent |
|---|---|---|
| 부르는 방법 | `GetWebIdentityToken`, 토큰 종류는 `JWT_SVID` | 노드 안의 소켓(SPIFFE Workload API) |
| 반복해서 요청하면 | 매번 새 `jti`를 가진 새 토큰 | `aud`별로 캐시한 토큰. 갱신될 때까지 같은 토큰 |
| 수명 | 60~3,600초. [지정하지 않으면 300초](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetWebIdentityToken.html) | [1시간 고정](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-considerations) |
| 서명 알고리즘 | RS256 또는 ES384 | [RS256](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html#wi-eks-use-creds) |
| 맞는 곳 | 토큰을 한 번만 받는 서비스 | SPIFFE를 지원하는 대상 |

[EKS 문서](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-considerations)는 토큰을 한 번만 받는 서비스의 예로 Okta를 듭니다. 에이전트의 캐시는 끌 수 없습니다. 캐시된 토큰은 받기 최대 1시간 전에 발급됐을 수 있어, `iat`가 최근인지 확인하는 서비스도 거부할 수 있습니다.

AWS CLI로 요청하면 [IAM 문서의 예시](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html#wi-ae-get-jwt)처럼 됩니다.

```bash
aws sts get-web-identity-token \
  --token-type JWT_SVID \
  --signing-algorithm RS256 \
  --audience https://api.example.com \
  --duration-seconds 900
```

호출하기 전에 네 가지를 확인합니다.

- **대상**: JWT-SVID에는 `aud`를 [하나만](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetWebIdentityToken.html) 지정합니다.
- **권한**: Pod의 역할이 `sts:GetWebIdentityToken`을 허용해야 합니다. 문서의 [예시 정책](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-control-access.html#wi-ca-external-creds)은 `aws:OriginIdentity/Subject` 조건으로 특정 클러스터의 워크로드만 요청할 수 있게 좁힙니다. [EKS 사전 요건](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html#pod-id-wi-prereqs)은 Pod의 역할에 `sts:GetTrustBundles`도 허용하라고 합니다. 노드의 역할에도 `sts:GetTrustBundles`가 필요합니다.
- **엔드포인트**: 이 API는 [STS 전역 엔드포인트에서 쓸 수 없습니다](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetWebIdentityToken.html). SDK가 리전 엔드포인트를 쓰는지 확인합니다.
- **남은 세션 시간**: 요청한 수명이 역할 세션의 남은 시간보다 길면 요청이 실패합니다.

<h2 id="verify">4. 외부 서비스가 확인할 것</h2>

provider는 [공개 주소](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-signing-trust-bundle.html#wi-sign-trust-bundle)에 OIDC discovery 문서와 공개 키 목록(JWKS)을 둡니다. 읽는 데 AWS 자격 증명은 필요 없습니다. 외부 서비스는 이를 가져와 캐시하고, 요청을 받을 때 AWS를 부르지 않고 토큰을 검증합니다.

[IAM 문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html#wi-ae-relying-parties)가 확인하라고 하는 항목은 다음과 같습니다.

| 항목 | 확인할 내용 |
|---|---|
| 서명 | 토큰 헤더의 `kid`에 해당하는 공개 키로 검증 |
| `iss` | 등록해 둔 provider의 issuer인가 |
| `aud` | 우리 서비스에 주는 토큰인가 |
| `exp` | 만료되지 않았나 |
| `sub` | 허용한 워크로드인가 |

마지막 항목이 권한 판단입니다. 서명은 provider가 발급했다는 사실을 알려 줄 뿐, 그 워크로드의 요청을 허용할지는 정하지 않습니다. EKS 자습서는 `sub`를 [가능한 한 좁게 지정하고 `aud`를 반드시 요구하라](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html#pod-id-wi-external-step3)고 합니다. `aud`를 확인하지 않으면 다른 서비스에 주려고 만든 토큰까지 받아들일 수 있기 때문입니다.

서명 키는 IAM이 일정에 따라 교체합니다. [교체하는 동안](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-signing-trust-bundle.html#wi-sign-jwt-keys) JWKS에는 같은 알고리즘의 키가 두 개 있고 `kid`로 구분합니다. issuer 주소에서 키를 가져오게 하면 외부 서비스에 키를 직접 등록하거나 교체하지 않아도 됩니다.

<h2 id="revoke">5. 수명과 발급 중단</h2>

토큰을 막을 때는 **새 토큰을 받지 못하게 하는 일**과 **이미 발급한 토큰이 만료되는 때**를 나눠 생각해야 합니다.

새 JWT만 막으려면 역할에 `sts:GetWebIdentityToken`을 거부하는 문장을 넣고, 조건에 워크로드의 이름과 발급자를 적습니다. AWS 호출은 계속됩니다. attestation 정책에서 워크로드를 빼는 방법은 새 Pod에 적용되며, JWT만 막는 방법이 아닙니다. 제외한 뒤에 시작하는 Pod는 JWT-SVID와 X.509-SVID뿐 아니라 [AWS 자격 증명도 받지 못하므로](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke) 그 Pod의 AWS 호출은 실패할 수 있습니다. 실행 중인 Pod는 EKS가 역할 세션을 갱신할 때까지 지금의 자격 증명을 유지하며 [최대 6시간 동안 JWT를 계속 받을 수 있습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke-running). IAM 문서는 target role(Pod Identity가 이어서 맡는 두 번째 역할)을 지정한 association이면 59분이라고 적지만, EKS API 참조는 [워크로드 ID를 켠 association에는 `targetRoleArn`을 함께 쓸 수 없다](https://docs.aws.amazon.com/eks/latest/APIReference/API_UpdatePodIdentityAssociation.html)고 합니다. 따라서 최대 6시간을 기준으로 잡습니다. 갱신할 때는 [attestation 정책을 다시 평가하므로](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html), 다시 시작하지 않은 Pod도 갱신 뒤에 AWS 호출이 계속된다고 가정하면 안 됩니다. Pod를 다시 시작하면 이 시간을 기다리지 않고 바로 적용되지만, 다시 시작한 Pod도 AWS 자격 증명을 받지 못합니다. AWS 호출을 유지해야 한다면 attestation 정책을 바꾸지 말고 위의 `sts:GetWebIdentityToken` 거부 문장을 씁니다. template 삭제를 포함한 전체 비교는 [Pod 단위 워크로드 ID의 7장](/eks-pod-workload-identity/#revoke)에 있습니다.

어느 방법도 [이미 발급한 JWT를 취소하지 않습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html#wi-ap-revoke-running). 외부 서비스는 토큰이 만료될 때까지, 최대 1시간 동안 계속 받아들일 수 있습니다. 그래서 수명을 정하는 일이 곧 노출 시간을 정하는 일입니다.

- AWS SDK 경로에서는 `DurationSeconds`로 수명을 짧게 요청합니다.
- 역할 정책에서 [`sts:DurationSeconds` 조건 키](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-condition-keys.html#wi-ck-actions)로 요청할 수 있는 최대 수명을 제한합니다.
- 외부 서비스가 토큰을 자체 액세스 토큰으로 바꿔 준다면 그 토큰의 수명과 폐기 방법도 해당 서비스 문서에서 확인합니다.

provider 삭제는 급할 때 쓸 차단 수단으로 알맞지 않습니다. 문서에 따르면 삭제한 뒤에도 공개 키가 [12시간 동안 공개돼 있어](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-manage-providers.html#wi-mp-delete) 그 전에 발급한 토큰은 만료될 때까지 검증됩니다. 삭제한 provider는 복구할 수 없습니다. 이 provider를 쓰는 template이 하나라도 남아 있으면 삭제 자체가 실패하므로, template부터 지워야 합니다.

<h2 id="register">6. 외부 서비스에 등록할 것</h2>

외부 서비스가 OIDC 페더레이션을 지원해야 하고, 관리자가 신뢰 관계를 먼저 설정해야 합니다. 화면과 필드 이름은 서비스마다 다르지만 [필요한 정보](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html#pod-id-wi-external-step3)는 세 가지입니다.

1. **issuer 주소**: `https://<issuer-id>.workloads.tokens.sts.global.api.aws` 형식입니다. IAM 콘솔의 provider별 Outbound signer 페이지에서 찾을 수 있습니다.
2. **허용 규칙**: 허용할 `sub`와 `aud`입니다.
3. **연결할 대상**: 규칙에 맞는 워크로드가 외부 서비스에서 어떤 서비스 계정이나 역할로 동작할지 정합니다.

도입하기 전에 해당 서비스의 문서에서 다음을 확인하세요.

- 토큰을 한 번만 받는지, `iat`가 최근이어야 하는지
- RS256과 ES384 가운데 무엇을 받는지
- 만료 시각에 여유를 얼마나 두는지. SPIFFE 표준은 [작은 여유를 허용합니다](https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/)

다른 클라우드의 ID 체계에 이 ID를 직접 페더레이션하는 구성은 [아직 지원하지 않습니다](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-considerations).

<h2 id="audit">7. CloudTrail 기록과 토큰 추적</h2>

Pod가 JWT를 요청하면 CloudTrail에 [`GetWebIdentityToken` 이벤트](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-logging-monitoring.html#wi-lm-events)가 남아 어떤 세션이 요청했는지 알 수 있습니다. 외부 서비스에서는 토큰마다 고유한 `jti`를 기록할 수 있습니다. EKS 문서는 `jti`를 [재사용된 토큰을 찾거나 로그에서 특정 토큰을 추적하는 데](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html#pod-id-wi-credentials) 쓸 수 있다고 설명합니다. 토큰 원문은 만료 전까지 그대로 쓸 수 있으니 로그에 남기지 않습니다.

<h2 id="broker">8. JWT를 받지 않는 서비스</h2>

외부 서비스가 OAuth 클라이언트 시크릿이나 API 키만 받는다면 같은 프리뷰 단계의 [AWS IAM Credential Broker](https://docs.aws.amazon.com/IAM/latest/UserGuide/credential-broker.html)를 검토할 수 있습니다. 클라이언트 시크릿과 API 키를 AWS Secrets Manager에 보관하고, 워크로드가 IAM 자격 증명으로 요청하면 외부 서비스용 자격 증명을 돌려주는 서비스입니다.

방식에 따라 Pod가 받는 것이 다릅니다. OAuth라면 짧게 쓰는 액세스 토큰을 받고 클라이언트 시크릿은 다루지 않습니다. API 키 방식이라면 [Pod가 그 키를 받습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/credential-broker-api-keys.html). 키를 한곳에서 관리할 수는 있지만 Pod가 시크릿을 전혀 받지 않는 구조는 아닙니다. 문서는 외부 서비스가 AWS의 JWT를 받을 수 있으면 Credential Broker 대신 [outbound identity federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_outbound_getting_started.html)을 쓰라고 안내합니다. 이는 이 글의 워크로드 ID와는 별도 기능이고, JWT-SVID를 받으려고 [켤 필요는 없습니다](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html).

<h2 id="refs">9. 참고 자료</h2>

- EKS: [외부 시스템에 인증하는 자습서](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html) · [IAM for agents로 EKS 워크로드에 검증 가능한 ID 주기](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html) · [클러스터에서 켜기](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html)
- IAM: [AWS 밖의 서비스에 인증하기](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html) · [서명과 trust bundle](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-signing-trust-bundle.html) · [attestation 정책과 발급 중단](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-attestation-policies.html) · [Credential Broker (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/credential-broker.html)
- API: [STS GetWebIdentityToken](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetWebIdentityToken.html)
- 표준: [SPIFFE JWT-SVID](https://spiffe.io/docs/latest/spiffe-specs/jwt-svid/)
- Kubernetes: [Secret](https://kubernetes.io/docs/concepts/configuration/secret/)
- 이 블로그의 관련 글: [Pod 단위 워크로드 ID](/eks-pod-workload-identity/) · [EKS 노드 역할에 붙인 앱 권한을 IRSA와 Pod Identity로 옮겨 봤습니다](/eks-workload-identity-migration/)
